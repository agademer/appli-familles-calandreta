"""Règles des documents (livrable 3) : demandes, dépôts, validation, santé, relances, rappels.

Qui voit quoi (repris de la version PocketBase, relue les 11, 17 et 23 nov. 2026) :
- une famille : ses propres dépôts ;
- la direction : tout ;
- le bureau : tout, sauf le CONTENU des documents de santé (il voit seulement s'ils sont rendus) ;
- un enseignant : les demandes de ses classes, et les demandes de santé, mais seulement pour les élèves de ses
  classes (pas leurs frères et sœurs d'une autre classe).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import fichiers
from .models import (
    STATUTS,
    STATUTS_OK,
    Classe,
    Demande,
    Depot,
    Enfant,
    Famille,
    FichierDepot,
    Relance,
    Utilisateur,
    maintenant,
)
from .services import Refus, journaliser, notifier

RAPPELS = {0: "Pas de rappel", 3: "3 jours avant", 7: "7 jours avant"}


# ---------------------------------------------------------------- familles et enfants concernés

def familles_concernees(db: Session, d: Demande) -> list[Famille]:
    if d.destinataires == "familles":
        return list(d.familles_choisies)
    q = select(Enfant.famille_id).where(Enfant.ancien_eleve.is_(False), Enfant.classe_id.is_not(None))
    if d.destinataires == "classe":
        q = q.where(Enfant.classe_id == d.classe_id)
    return list(db.scalars(select(Famille).where(Famille.id.in_(q)).order_by(Famille.nom)))


def parents_concernes(f: Famille) -> list[Utilisateur]:
    """Les responsables légaux qui ont un compte actif dans la famille (pour une demande « un par parent »)."""
    return sorted((u for u in f.parents if u.actif), key=lambda u: u.nom.lower())


def enfants_concernes(d: Demande, f: Famille) -> list[Enfant]:
    enfants = [e for e in f.enfants if not e.ancien_eleve]
    if d.destinataires == "classe":
        return [e for e in enfants if e.classe_id == d.classe_id]
    if d.destinataires == "ecole":
        return [e for e in enfants if e.classe_id is not None]
    return enfants


@dataclass
class Ligne:
    """Une case du suivi : une famille (et un enfant, ou un parent, si la demande est par enfant ou par parent)."""

    famille: Famille
    enfant: Enfant | None
    depot: Depot | None
    statut: str
    parent: Utilisateur | None = None

    @property
    def qui(self) -> str:
        """Pour qui est cette case, dans la famille : le prénom de l'enfant, le nom du parent, ou rien."""
        return self.enfant.prenom if self.enfant else self.parent.nom if self.parent else ""

    @property
    def nom(self) -> str:
        if self.parent:
            return f"{self.parent.nom} (famille {self.famille.nom})"
        return (f"{self.enfant.prenom} " if self.enfant else "") + self.famille.nom

    @property
    def cle(self) -> str:
        return f"{self.famille.id}-{self.enfant.id if self.enfant else 0}-{self.parent.id if self.parent else 0}"


def statut(d: Demande, depot: Depot | None, aujourdhui: date | None = None) -> str:
    if depot:
        return depot.statut
    return "retard" if d.date_limite < (aujourdhui or date.today()) else "attente"


def lignes(db: Session, d: Demande, familles: list[Famille] | None = None) -> list[Ligne]:
    depots = {(x.famille_id, x.enfant_id, x.parent_id): x for x in d.depots}
    sortie = []
    for f in familles if familles is not None else familles_concernees(db, d):
        if d.par_parent:
            for p in parents_concernes(f):
                dep = depots.get((f.id, None, p.id))
                sortie.append(Ligne(f, None, dep, statut(d, dep), p))
            continue
        cibles = enfants_concernes(d, f) if d.par_enfant else [None]
        for e in cibles:
            dep = depots.get((f.id, e.id if e else None, None))
            sortie.append(Ligne(f, e, dep, statut(d, dep)))
    return sortie


@dataclass
class Compte:
    total: int = 0
    par_statut: dict[str, int] = field(default_factory=dict)

    @property
    def complets(self) -> int:
        return sum(n for s, n in self.par_statut.items() if s in STATUTS_OK)

    @property
    def a_verifier(self) -> int:
        return self.par_statut.get("recu", 0)

    @property
    def manquants(self) -> int:
        return sum(self.par_statut.get(s, 0) for s in ("attente", "retard", "refaire"))


def compter(ls: list[Ligne]) -> Compte:
    c = Compte(total=len(ls))
    for ligne in ls:
        c.par_statut[ligne.statut] = c.par_statut.get(ligne.statut, 0) + 1
    return c


# ---------------------------------------------------------------- droits

def _classes_famille(f: Famille) -> set[int]:
    return {e.classe_id for e in f.enfants if e.classe_id and not e.ancien_eleve}


def peut_creer(u: Utilisateur) -> bool:
    return u.a_role("bureau") or u.a_role("direction") or bool(u.a_role("enseignant") and u.classes_ids)


def peut_suivre(u: Utilisateur, d: Demande) -> bool:
    if u.a_role("bureau") or u.a_role("direction"):
        return True
    if u.a_role("enseignant"):
        return (d.classe_id is not None and d.classe_id in u.classes_ids) or d.sante
    return False


def peut_gerer(u: Utilisateur, d: Demande) -> bool:
    """Modifier, supprimer, archiver, joindre un modèle."""
    return u.a_role("bureau") or u.a_role("direction") or (d.auteur_id is not None and d.auteur_id == u.id)


def ligne_visible(u: Utilisateur, d: Demande, famille: Famille, enfant: Enfant | None) -> bool:
    """La personne de l'équipe peut-elle voir cette case (et ouvrir ses fichiers, sauf santé pour le bureau) ?"""
    if u.a_role("bureau") or u.a_role("direction"):
        return True
    if not u.a_role("enseignant"):
        return False
    if not ((d.classe_id is not None and d.classe_id in u.classes_ids) or d.sante):
        return False
    if enfant is not None:
        return enfant.classe_id in u.classes_ids
    return bool(_classes_famille(famille) & u.classes_ids)


def filtrer(u: Utilisateur, d: Demande, ls: list[Ligne]) -> list[Ligne]:
    return [ligne for ligne in ls if ligne_visible(u, d, ligne.famille, ligne.enfant)]


def peut_ouvrir(u: Utilisateur, depot: Depot) -> bool:
    d = depot.demande
    if u.famille_id == depot.famille_id:
        return True
    if u.a_role("direction"):
        return True
    if u.a_role("bureau") and not d.sante:
        return True
    return u.a_role("enseignant") and ligne_visible(_sans_bureau(u), d, depot.famille, depot.enfant)


def peut_traiter(u: Utilisateur, depot: Depot) -> bool:
    """Valider ou faire refaire : comme ouvrir, mais jamais pour sa propre famille (sauf direction/enseignant concerné)."""
    d = depot.demande
    if u.a_role("direction"):
        return True
    if u.a_role("bureau") and not d.sante:
        return True
    return u.a_role("enseignant") and ligne_visible(_sans_bureau(u), d, depot.famille, depot.enfant)


class _sans_bureau:
    """Vue d'un compte limitée à son rôle d'enseignant (un membre du bureau qui enseigne ne gagne rien de plus)."""

    def __init__(self, u: Utilisateur) -> None:
        self._u = u
        self.classes_ids = u.classes_ids

    def a_role(self, r: str) -> bool:
        return r == "enseignant" and self._u.a_role("enseignant")


def destinations(db: Session, u: Utilisateur) -> list[tuple[str, int | None, str]]:
    """(destinataires, classe_id, libellé) permis pour une nouvelle demande."""
    classes = list(db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)))
    if u.a_role("bureau") or u.a_role("direction"):
        return [("ecole", None, "Toute l'école")] + [("classe", c.id, f"Classe {c.nom}") for c in classes] + \
            [("familles", None, "Quelques familles (à choisir)")]
    return [("classe", c.id, f"Classe {c.nom}") for c in classes if c.id in u.classes_ids]


def demandes_de_la_famille(db: Session, famille: Famille, annee: str | None = None) -> list[Demande]:
    classes = _classes_famille(famille)
    q = select(Demande).order_by(Demande.date_limite)
    if annee:
        q = q.where(Demande.annee == annee)
    sortie = []
    for d in db.scalars(q):
        if d.destinataires == "ecole" and classes:
            sortie.append(d)
        elif d.destinataires == "classe" and d.classe_id in classes:
            sortie.append(d)
        elif d.destinataires == "familles" and famille in d.familles_choisies:
            sortie.append(d)
    return sortie


def demandes_visibles(db: Session, u: Utilisateur, annee: str | None = None) -> list[Demande]:
    q = select(Demande).order_by(Demande.date_limite.desc())
    if annee:
        q = q.where(Demande.annee == annee)
    return [d for d in db.scalars(q) if peut_suivre(u, d)]


# ---------------------------------------------------------------- créer, modifier, supprimer

@dataclass
class SaisieDemande:
    titre: str
    explication: str
    date_limite: date | None
    destinataires: str
    classe_id: int | None
    familles_ids: list[int]
    par_enfant: bool
    validation: bool
    sante: bool
    rappel_jours: int
    par_parent: bool = False


def _verifier(s: SaisieDemande) -> None:
    if len(s.titre.strip()) < 2:
        raise Refus("Indiquez le nom du document demandé.")
    if not s.date_limite:
        raise Refus("Indiquez la date limite.")
    if s.rappel_jours not in RAPPELS:
        raise Refus("Rappel inconnu.")
    if s.par_parent and s.par_enfant:
        raise Refus("Choisissez : un document par famille, par enfant ou par parent.")
    if s.par_parent and s.sante:
        raise Refus("Les données de santé se demandent par enfant (ou par famille), pas par parent.")


def creer(db: Session, u: Utilisateur, s: SaisieDemande, modele: tuple[str, bytes] | None, prevenir: bool) -> tuple[Demande, str]:
    if not peut_creer(u):
        raise Refus("Vous ne pouvez pas demander de documents.")
    _verifier(s)
    if s.date_limite < date.today():
        raise Refus("La date limite est déjà passée.")
    permis = {(dest, cid) for dest, cid, _ in destinations(db, u)}
    if (s.destinataires, s.classe_id if s.destinataires == "classe" else None) not in permis:
        raise Refus("Vous ne pouvez pas demander de documents à ces destinataires.")
    d = Demande(titre=s.titre.strip()[:160], explication=s.explication.strip()[:2000], date_limite=s.date_limite,
                destinataires=s.destinataires, classe_id=s.classe_id if s.destinataires == "classe" else None,
                par_enfant=s.par_enfant, par_parent=s.par_parent, validation=s.validation, sante=s.sante,
                rappel_jours=s.rappel_jours, auteur_id=u.id, auteur_nom=u.nom)
    if s.destinataires == "familles":
        choisies = list(db.scalars(select(Famille).where(Famille.id.in_(s.familles_ids))))
        if not choisies:
            raise Refus("Choisissez au moins une famille.")
        d.familles_choisies = choisies
    db.add(d)
    db.flush()
    modele_cree = ""
    if modele:
        try:
            e = fichiers.enregistrer_modele(*modele)
        except fichiers.FichierRefuse as err:
            raise Refus(str(err)) from err
        d.modele_fichier, d.modele_nom, modele_cree = e.fichier, e.nom, e.fichier
    journaliser(db, u, "demande de document", f"« {d.titre} » · {destinataires_texte(d)}" + (" · santé" if d.sante else ""))
    if prevenir:
        for f in familles_concernees(db, d):
            _prevenir(db, f, d, f"Document demandé : {d.titre}",
                      f"À rendre avant le {d.date_limite.strftime('%d/%m/%Y')}." + (f"\n\n{d.explication}" if d.explication else "")
                      + ("\n\nUn modèle à remplir est joint dans l'appli." if d.modele_fichier else ""))
    return d, modele_cree


def destinataires_texte(d: Demande) -> str:
    if d.destinataires == "classe" and d.classe:
        return f"classe {d.classe.nom}"
    if d.destinataires == "familles":
        return f"{len(d.familles_choisies)} famille(s)"
    return "toute l'école"


def _prevenir(db: Session, f: Famille, d: Demande, titre: str, texte: str) -> None:
    for u in f.parents:
        if u.actif:
            notifier(db, u, "demande", titre, texte, f"/documents/{d.id}")


def modifier(db: Session, u: Utilisateur, d: Demande, titre: str, explication: str, date_limite: date | None,
             rappel_jours: int, modele: tuple[str, bytes] | None, retirer_modele: bool) -> list[str]:
    """Destinataires, « par enfant » / « par parent », validation et santé ne changent pas. Renvoie les fichiers à effacer."""
    if not peut_gerer(u, d):
        raise Refus("Vous ne pouvez pas modifier cette demande.")
    s = SaisieDemande(titre, explication, date_limite, d.destinataires, d.classe_id, [], d.par_enfant, d.validation,
                      d.sante, rappel_jours, d.par_parent)
    _verifier(s)
    a_effacer = []
    d.titre, d.explication, d.date_limite, d.rappel_jours = titre.strip()[:160], explication.strip()[:2000], date_limite, rappel_jours
    if (retirer_modele or modele) and d.modele_fichier:
        a_effacer.append(d.modele_fichier)
        d.modele_fichier, d.modele_nom = "", ""
    if modele:
        try:
            e = fichiers.enregistrer_modele(*modele)
        except fichiers.FichierRefuse as err:
            raise Refus(str(err)) from err
        d.modele_fichier, d.modele_nom = e.fichier, e.nom
    journaliser(db, u, "demande modifiée", f"« {d.titre} »")
    return a_effacer


def supprimer(db: Session, u: Utilisateur, d: Demande) -> list[tuple[str, str]]:
    if not peut_gerer(u, d):
        raise Refus("Vous ne pouvez pas supprimer cette demande.")
    a_effacer = [("depots", f.fichier) for dep in d.depots for f in dep.fichiers]
    if d.modele_fichier:
        a_effacer.append(("modeles", d.modele_fichier))
    journaliser(db, u, "demande supprimée", f"« {d.titre} » · {len(d.depots)} dépôt(s)")
    db.delete(d)
    return a_effacer


# ---------------------------------------------------------------- déposer, valider

def _ligne_de(db: Session, d: Demande, famille: Famille, enfant_id: int | None, parent_id: int | None = None) -> Ligne:
    for ligne in lignes(db, d, [famille]):
        if (ligne.enfant.id if ligne.enfant else None) == enfant_id and (ligne.parent.id if ligne.parent else None) == parent_id:
            return ligne
    raise Refus("Cette demande ne concerne pas cette famille (ou cet enfant, ou ce parent).")


def deposer(db: Session, u: Utilisateur, d: Demande, famille: Famille, enfant_id: int | None,
            envois: list[tuple[str, bytes]], parent_id: int | None = None,
            commentaire: str = "") -> tuple[Depot, list[str], list[str]]:
    """Renvoie (dépôt, fichiers créés, anciens fichiers à effacer après validation)."""
    pour_le_bureau = u.famille_id != famille.id
    if pour_le_bureau and not u.a_role("bureau"):
        raise Refus("Vous ne pouvez déposer que pour votre famille.")
    if famille not in familles_concernees(db, d):
        raise Refus("Cette demande ne concerne pas cette famille.")
    ligne = _ligne_de(db, d, famille, enfant_id, parent_id)
    if ligne.statut == "valide":
        raise Refus("Ce document est déjà validé. Pour le remplacer, demandez à la personne qui l'a validé.")
    if not envois:
        raise Refus("Choisissez au moins un fichier (PDF ou photo).")
    if len(envois) > fichiers.FICHIERS_PAR_DEPOT:
        raise Refus(f"{fichiers.FICHIERS_PAR_DEPOT} fichiers au plus (par exemple recto et verso).")
    crees: list[str] = []
    try:
        enregistres = []
        for nom, contenu in envois:
            e = fichiers.enregistrer_depot(nom, contenu)
            crees.append(e.fichier)
            enregistres.append(e)
    except fichiers.FichierRefuse as err:
        for n in crees:
            fichiers.supprimer("depots", n)
        raise Refus(str(err)) from err
    dep = ligne.depot
    anciens: list[str] = []
    if dep is None:
        dep = Depot(demande_id=d.id, famille_id=famille.id, enfant_id=enfant_id, parent_id=parent_id, statut="recu")
        db.add(dep)
    else:
        anciens = [f.fichier for f in dep.fichiers]
        dep.fichiers.clear()
    dep.statut = "recu" if d.validation else "rendu"
    dep.motif = ""
    dep.commentaire = commentaire.strip()[:500]
    dep.depose_par = u.nom + (" (bureau, pour la famille)" if pour_le_bureau else "")
    dep.depose_le = maintenant()
    dep.traite_par, dep.traite_le = "", None
    for e in enregistres:
        dep.fichiers.append(FichierDepot(fichier=e.fichier, nom=e.nom, type=e.type, taille=e.taille))
    if pour_le_bureau:
        journaliser(db, u, "dépôt pour une famille", f"« {d.titre} » · famille {famille.nom}")
    return dep, crees, anciens


def traiter(db: Session, u: Utilisateur, dep: Depot, valider: bool, motif: str = "") -> None:
    if not peut_traiter(u, dep):
        raise Refus("Vous ne pouvez pas valider ce document.")
    if dep.statut not in ("recu", "rendu", "valide", "refaire"):
        raise Refus("Rien à valider.")
    d = dep.demande
    nom = (f"{dep.enfant.prenom} " if dep.enfant else f"{dep.parent.nom}, " if dep.parent else "") + dep.famille.nom
    if valider:
        dep.statut, dep.motif = "valide", ""
    else:
        motif = motif.strip()[:300]
        if len(motif) < 3:
            raise Refus("Expliquez à la famille ce qu'il faut refaire.")
        dep.statut, dep.motif = "refaire", motif
        _prevenir(db, dep.famille, d, f"Document à refaire : {d.titre}",
                  f"{u.nom} vous demande de refaire ce document"
                  + (f" (pour {dep.enfant.prenom})" if dep.enfant else f" (celui de {dep.parent.nom})" if dep.parent else "")
                  + f" : {motif}\nÀ rendre avant le {d.date_limite.strftime('%d/%m/%Y')}.")
    dep.traite_par, dep.traite_le = u.nom, maintenant()
    journaliser(db, u, "document validé" if valider else "document à refaire", f"« {d.titre} » · {nom}")


# ---------------------------------------------------------------- relances et rappels

def relancer(db: Session, u: Utilisateur | None, d: Demande, famille: Famille | None = None,
             automatique: bool = False) -> int:
    """Prévient les familles à qui il manque quelque chose. Renvoie le nombre de familles prévenues."""
    if u is not None and not peut_suivre(u, d):
        raise Refus("Vous ne pouvez pas relancer pour cette demande.")
    ls = lignes(db, d, [famille] if famille else None)
    if u is not None:
        ls = filtrer(u, d, ls)
    manque: dict[int, list[Ligne]] = {}
    for ligne in ls:
        if ligne.statut in ("attente", "retard", "refaire"):
            manque.setdefault(ligne.famille.id, []).append(ligne)
    for lgs in manque.values():
        f = lgs[0].famille
        detail = ", ".join(lg.qui for lg in lgs if lg.qui)
        quand = "était à rendre le" if d.date_limite < date.today() else "est à rendre avant le"
        titre = ("Rappel : " if automatique else "Relance : ") + d.titre
        _prevenir(db, f, d, titre, f"{d.titre}{(' (' + detail + ')') if detail else ''} {quand} "
                                   f"{d.date_limite.strftime('%d/%m/%Y')}. Merci de le déposer dans l'appli.")
    db.add(Relance(demande_id=d.id, famille_id=famille.id if famille else None, nombre=len(manque),
                   automatique=automatique, auteur_nom=u.nom if u else "Rappel automatique"))
    if u is not None and manque:
        journaliser(db, u, "relance", f"« {d.titre} » · {len(manque)} famille(s)")
    return len(manque)


def rappels_du_jour(db: Session, jour: date | None = None) -> int:
    """Rappels automatiques : à J-3 ou J-7 de la date limite, une fois, aux familles à qui il manque quelque chose."""
    jour = jour or date.today()
    total = 0
    for d in db.scalars(select(Demande).where(Demande.rappel_jours > 0, Demande.date_limite >= jour)):
        if d.date_limite - timedelta(days=d.rappel_jours) != jour:
            continue
        if db.scalar(select(Relance.id).where(Relance.demande_id == d.id, Relance.automatique.is_(True)).limit(1)):
            continue  # déjà fait
        total += relancer(db, None, d, automatique=True)  # enregistre aussi la relance (même à 0) : pas deux fois
    return total


def effacer_sante_annees_passees(db: Session, jour: date | None = None) -> list[str]:
    """Fin d'année scolaire, automatique : à partir du 1er août, les FICHIERS déposés pour les demandes « données de
    santé » des années scolaires passées sont effacés (le disque et leur trace en base).

    Restent, pour l'historique : la demande (titre, dates) et l'état de chaque dépôt (« Validé », « Rendu »…), sans
    fichier. Rien d'autre n'est effacé ici (les autres documents suivent le passage d'année, livrable 4).
    Renvoie les noms des fichiers à effacer du disque, après l'enregistrement en base."""
    from .models import annee_scolaire

    annee = annee_scolaire(jour)
    a_effacer: list[str] = []
    demandes = 0
    for d in db.scalars(select(Demande).where(Demande.sante.is_(True), Demande.annee < annee)):
        n = 0
        for dep in d.depots:
            for f in list(dep.fichiers):
                a_effacer.append(f.fichier)
                dep.fichiers.remove(f)
                n += 1
        demandes += 1 if n else 0
    if a_effacer:
        journaliser(db, None, "santé effacée (fin d'année)",
                    f"{len(a_effacer)} fichier(s) de {demandes} demande(s) des années avant {annee}")
    return a_effacer


def archiver(db: Session, u: Utilisateur, d: Demande) -> None:
    if not peut_gerer(u, d) and not peut_suivre(u, d):
        raise Refus("Vous ne pouvez pas archiver cette demande.")
    if d.sante and not (u.a_role("direction") or u.a_role("enseignant")):
        raise Refus("Les documents de santé sont archivés par la direction ou l'enseignant.")
    d.archive_le = maintenant()
    journaliser(db, u, "archivé sur papier", f"« {d.titre} »")


def nouveaux_depuis_archive(d: Demande) -> int:
    if not d.archive_le:
        return 0
    return sum(1 for dep in d.depots if dep.depose_le > d.archive_le and dep.fichiers)


STATUTS_TEXTE = STATUTS
