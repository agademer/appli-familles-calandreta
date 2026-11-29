"""Dépôts des familles, validation ou « à refaire », relances, rappels automatiques, archive papier."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import fichiers
from ..models import Demande, Depot, Famille, FichierDepot, Relance, Utilisateur, maintenant
from ..services import Refus, journaliser
from .demandes import _prevenir
from .droits import filtrer, peut_gerer, peut_suivre, peut_traiter
from .suivi import Ligne, familles_concernees, lignes


def _ligne_de(db: Session, d: Demande, famille: Famille, enfant_id: int | None) -> Ligne:
    for ligne in lignes(db, d, [famille]):
        if (ligne.enfant.id if ligne.enfant else None) == enfant_id:
            return ligne
    raise Refus("Cette demande ne concerne pas cette famille (ou cet enfant).")


def deposer(db: Session, u: Utilisateur, d: Demande, famille: Famille, enfant_id: int | None,
            envois: list[tuple[str, bytes]]) -> tuple[Depot, list[str], list[str]]:
    """Renvoie (dépôt, fichiers créés, anciens fichiers à effacer après validation)."""
    if d.type == "paiement":
        raise Refus("Un paiement se règle sur HelloAsso (ou auprès du bureau), pas par un dépôt de fichier.")
    pour_le_bureau = u.famille_id != famille.id
    if pour_le_bureau and not u.a_role("bureau"):
        raise Refus("Vous ne pouvez déposer que pour votre famille.")
    if famille not in familles_concernees(db, d):
        raise Refus("Cette demande ne concerne pas cette famille.")
    ligne = _ligne_de(db, d, famille, enfant_id)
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
        dep = Depot(demande_id=d.id, famille_id=famille.id, enfant_id=enfant_id, statut="recu")
        db.add(dep)
    else:
        anciens = [f.fichier for f in dep.fichiers]
        dep.fichiers.clear()
    dep.statut = "recu" if d.validation else "rendu"
    dep.motif = ""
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
    nom = (f"{dep.enfant.prenom} " if dep.enfant else "") + dep.famille.nom
    if valider:
        dep.statut, dep.motif = "valide", ""
    else:
        motif = motif.strip()[:300]
        if len(motif) < 3:
            raise Refus("Expliquez à la famille ce qu'il faut refaire.")
        dep.statut, dep.motif = "refaire", motif
        _prevenir(db, dep.famille, d, f"Document à refaire : {d.titre}",
                  f"{u.nom} vous demande de refaire ce document" + (f" (pour {dep.enfant.prenom})" if dep.enfant else "")
                  + f" : {motif}\nÀ rendre avant le {d.date_limite.strftime('%d/%m/%Y')}.")
    dep.traite_par, dep.traite_le = u.nom, maintenant()
    journaliser(db, u, "document validé" if valider else "document à refaire", f"« {d.titre} » · {nom}")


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
        detail = ", ".join(lg.enfant.prenom for lg in lgs if lg.enfant)
        quand = ("était à régler le" if d.date_limite < date.today() else "est à régler avant le") if d.type == "paiement" else \
            ("était à rendre le" if d.date_limite < date.today() else "est à rendre avant le")
        titre = ("Rappel : " if automatique else "Relance : ") + d.titre
        _prevenir(db, f, d, titre, f"{d.titre}{(' (' + detail + ')') if detail else ''} {quand} "
                                   f"{d.date_limite.strftime('%d/%m/%Y')}." + (" Le lien de paiement est dans l'appli." if d.type == "paiement" else " Merci de le déposer dans l'appli."))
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
