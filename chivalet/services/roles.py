"""Rôles, classes des enseignants (validées par la direction), activation des comptes."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Classe, DemandeEnseignant, EnseignantClasse, RoleUtilisateur, Utilisateur
from .base import Refus, comptes_avec_role, fermer_sessions, journaliser, lien, notifier, prevenir_role


def _noms_classes(db: Session, ids: set[int]) -> str:
    if not ids:
        return ""
    return ", ".join(c.nom for c in db.scalars(select(Classe).where(Classe.id.in_(ids)).order_by(Classe.ordre, Classe.nom)))


def changer_roles(
    db: Session,
    auteur: Utilisateur,
    cible: Utilisateur,
    roles_voulus: set[str],
    classes_voulues: set[int],
    fonction: str | None = None,
) -> list[str]:
    """Applique les rôles et classes demandés. Renvoie la liste des changements (pour le message).

    - personne ne change ses propres rôles ou classes ;
    - seul le bureau gère les rôles ; seule la direction donne ou retire le rôle direction ;
    - rôle enseignant ou classe en plus, donnés par quelqu'un d'autre que la direction : mis en attente
      de la direction ; retirer un rôle ou une classe est immédiat.
    """
    if not (auteur.a_role("bureau") or auteur.a_role("direction")):
        raise Refus("Réservé au bureau et à la direction.")
    if auteur.id == cible.id:
        raise Refus("Vous ne pouvez pas changer vos propres rôles ou classes : demandez à un autre membre du bureau.")
    ch = _Changements(db, auteur, cible)
    roles_voulus &= {"enseignant", "direction", "bureau"}
    classes_voulues &= {c.id for c in db.scalars(select(Classe))}
    _role_bureau(ch, "bureau" in roles_voulus)
    _role_direction(ch, "direction" in roles_voulus)
    if not _role_enseignant(ch, "enseignant" in roles_voulus):
        classes_voulues = set()
    _classes(ch, classes_voulues)
    if fonction is not None and fonction != cible.fonction:
        cible.fonction = fonction[:80]
        ch.liste.append(f"fonction : {fonction or '(aucune)'}")
    if ch.liste:
        db.flush()
        db.expire(cible, ["roles_lignes", "classes_lignes"])
        detail = f"{cible.nom} ({cible.email}) : " + " ; ".join(ch.liste)
        journaliser(db, auteur, "rôles", detail)
        prevenir_role(db, "direction", f"Rôles modifiés : {cible.nom}",
                      f"{auteur.nom} a modifié les droits de {detail}.\n{lien('/direction/validations')}", sauf=auteur)
    return ch.liste


class _Changements:
    """Les changements en cours sur un compte, et leur liste pour le message et le journal."""

    def __init__(self, db: Session, auteur: Utilisateur, cible: Utilisateur) -> None:
        self.db, self.auteur, self.cible = db, auteur, cible
        self.avant = set(cible.roles)
        self.par_direction = auteur.a_role("direction")
        self.liste: list[str] = []

    def ajouter(self, r: str) -> None:
        self.db.add(RoleUtilisateur(utilisateur_id=self.cible.id, role=r))
        self.liste.append(f"rôle {r} donné")

    def retirer(self, r: str) -> None:
        for ligne in list(self.cible.roles_lignes):
            if ligne.role == r:
                self.cible.roles_lignes.remove(ligne)
        self.liste.append(f"rôle {r} retiré")


def _role_bureau(ch: _Changements, voulu: bool) -> None:
    if voulu == ("bureau" in ch.avant):
        return
    if not ch.auteur.a_role("bureau"):
        raise Refus("Seul le bureau donne ou retire le rôle bureau.")
    if voulu:
        ch.ajouter("bureau")
    elif len(comptes_avec_role(ch.db, "bureau")) <= 1:
        raise Refus("Il doit rester au moins un membre du bureau.")
    else:
        ch.retirer("bureau")


def _role_direction(ch: _Changements, voulu: bool) -> None:
    if voulu == ("direction" in ch.avant):
        return
    if not ch.par_direction:
        raise Refus("Seule la direction donne ou retire le rôle direction.")
    if voulu:
        ch.ajouter("direction")
    elif len(comptes_avec_role(ch.db, "direction")) <= 1:
        raise Refus("Il doit rester au moins une personne à la direction.")
    else:
        ch.retirer("direction")


def _role_enseignant(ch: _Changements, voulu: bool) -> bool:
    """Donné tout de suite par la direction, sinon demandé à la direction. Renvoie False si le rôle est retiré."""
    demande = ch.db.get(DemandeEnseignant, ch.cible.id)
    if not voulu:
        if "enseignant" in ch.avant:
            ch.retirer("enseignant")
        if demande:
            ch.db.delete(demande)
        return False
    if "enseignant" not in ch.avant:
        if ch.par_direction:
            ch.ajouter("enseignant")
            if demande:
                ch.db.delete(demande)
        elif not demande:
            ch.db.add(DemandeEnseignant(utilisateur_id=ch.cible.id, demande_par=ch.auteur.nom))
            ch.liste.append("rôle enseignant demandé (en attente de la direction)")
    return True


def _classes(ch: _Changements, voulues: set[int]) -> None:
    """Retirer une classe est immédiat ; en ajouter une attend la direction (sauf si c'est elle qui l'ajoute)."""
    cible, db = ch.cible, ch.db
    deja = cible.classes_ids | cible.classes_en_attente_ids
    for ligne in list(cible.classes_lignes):
        if ligne.classe_id not in voulues:
            cible.classes_lignes.remove(ligne)
            if not ligne.en_attente:
                ch.liste.append(f"classe {_noms_classes(db, {ligne.classe_id})} retirée")
    for cid in voulues - deja:
        db.add(EnseignantClasse(utilisateur_id=cible.id, classe_id=cid, en_attente=not ch.par_direction,
                                demande_par=ch.auteur.nom))
        ch.liste.append(f"classe {_noms_classes(db, {cid})} "
                        + ("donnée" if ch.par_direction else "demandée (en attente de la direction)"))


def demandes_enseignant(db: Session) -> list[tuple[Utilisateur, bool, str, str]]:
    """Comptes à valider par la direction : (compte, nouveau rôle ?, classes demandées, demandé par)."""
    ids = set(db.scalars(select(DemandeEnseignant.utilisateur_id)))
    ids |= set(db.scalars(select(EnseignantClasse.utilisateur_id).where(EnseignantClasse.en_attente.is_(True))))
    sortie = []
    for u in db.scalars(select(Utilisateur).where(Utilisateur.id.in_(ids)).order_by(Utilisateur.nom)):
        d = db.get(DemandeEnseignant, u.id)
        par = d.demande_par if d else next((c.demande_par for c in u.classes_lignes if c.en_attente), "")
        sortie.append((u, d is not None, _noms_classes(db, u.classes_en_attente_ids), par))
    return sortie


def valider_enseignant(db: Session, direction: Utilisateur, cible: Utilisateur, accepter: bool) -> None:
    if not direction.a_role("direction"):
        raise Refus("Réservé à la direction.")
    if direction.id == cible.id:
        raise Refus("Une autre personne de la direction doit valider vos propres droits.")
    demande = db.get(DemandeEnseignant, cible.id)
    attente = [c for c in cible.classes_lignes if c.en_attente]
    if not demande and not attente:
        raise Refus("Rien à valider pour ce compte.")
    noms = _noms_classes(db, {c.classe_id for c in attente})
    if accepter:
        if demande and not cible.a_role("enseignant"):
            db.add(RoleUtilisateur(utilisateur_id=cible.id, role="enseignant"))
        for c in attente:
            c.en_attente = False
        texte_ = f"{direction.nom} (direction) a validé {cible.nom} comme enseignant" + (f" pour : {noms}" if noms else "")
        notifier(db, cible, "equipe", "Votre compte enseignant est validé",
                 "La direction a validé votre accès" + (f" aux classes : {noms}" if noms else "") + ".", "/enseignant")
    else:
        for c in attente:
            cible.classes_lignes.remove(c)
        texte_ = f"{direction.nom} (direction) a refusé le rôle enseignant" + (f" ({noms})" if noms else "") + f" pour {cible.nom} ({cible.email})"
    if demande:
        db.delete(demande)
    journaliser(db, direction, "validation enseignant" if accepter else "refus enseignant", texte_)
    prevenir_role(db, "bureau", ("Compte enseignant validé : " if accepter else "Compte enseignant refusé : ") + cible.nom, texte_ + ".")
    db.flush()
    db.expire(cible, ["roles_lignes", "classes_lignes"])


def activer_compte(db: Session, auteur: Utilisateur, cible: Utilisateur, actif: bool) -> None:
    if not auteur.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if auteur.id == cible.id:
        raise Refus("Vous ne pouvez pas désactiver votre propre compte.")
    if not actif and cible.a_role("bureau") and len(comptes_avec_role(db, "bureau")) <= 1:
        raise Refus("Il doit rester au moins un membre du bureau.")
    cible.actif = actif
    if not actif:
        fermer_sessions(db, cible)
    journaliser(db, auteur, "compte activé" if actif else "compte désactivé", cible.email)
    prevenir_role(db, "direction", ("Compte réactivé : " if actif else "Compte désactivé : ") + cible.nom,
                  f"{auteur.nom} (bureau) a {'réactivé' if actif else 'désactivé'} le compte de {cible.nom} ({cible.email}).",
                  sauf=auteur)
