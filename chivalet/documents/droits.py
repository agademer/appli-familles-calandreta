"""Qui voit quoi : créer, suivre, gérer une demande ; ouvrir et valider un dépôt (règles de santé) ; listes visibles."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Classe, Demande, Depot, Enfant, Famille, Utilisateur
from .suivi import Ligne


def _classes_famille(f: Famille) -> set[int]:
    return {e.classe_id for e in f.enfants if e.classe_id and not e.ancien_eleve}


def peut_creer(u: Utilisateur) -> bool:
    return u.a_role("bureau") or u.a_role("direction") or bool(u.a_role("enseignant") and u.classes_ids)


def peut_suivre(u: Utilisateur, d: Demande) -> bool:
    if d.type == "paiement":  # les paiements ne regardent que le bureau (cahier des charges)
        return u.a_role("bureau")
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
    if d.type == "paiement":
        return u.a_role("bureau")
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
