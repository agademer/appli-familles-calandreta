"""« Se repérer » : guides et documents d'accueil que les familles retrouvent à tout moment (livret d'accueil, plan, règlement…).

Qui voit quoi : une famille voit les guides de toute l'école et ceux des classes de ses enfants ; un enseignant ceux de
l'école et de ses classes ; le bureau et la direction voient tout. Qui ajoute : comme pour les publications.
"""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import fichiers
from . import informations as info
from .models import Guide, Utilisateur
from .services import Refus, journaliser

RUBRIQUES = ["Bien démarrer", "Vie de l'école", "Cantine et garderie", "Santé et sécurité", "Association", "Général"]


def visibles(db: Session, u: Utilisateur, espace: str) -> list[Guide]:
    if espace in ("bureau", "direction"):
        cond = Guide.id.is_not(None)
    elif espace == "enseignant":
        cond = or_(Guide.classe_id.is_(None), Guide.classe_id.in_(u.classes_ids))
    else:
        cond = or_(Guide.classe_id.is_(None), Guide.classe_id.in_(info.classes_de_la_famille(db, u.famille_id)))
    return list(db.scalars(select(Guide).where(cond).order_by(Guide.rubrique, Guide.titre)))


def peut_voir(db: Session, u: Utilisateur, g: Guide) -> bool:
    if u.a_role("bureau") or u.a_role("direction"):
        return True
    if g.classe_id is None:
        return bool(u.espaces)
    return g.classe_id in u.classes_ids or g.classe_id in info.classes_de_la_famille(db, u.famille_id)


def peut_gerer(u: Utilisateur, g: Guide | None = None) -> bool:
    if u.a_role("bureau") or u.a_role("direction"):
        return True
    return bool(g is None and info.peut_publier(u))


def ajouter(db: Session, u: Utilisateur, titre: str, description: str, rubrique: str, classe_id: int | None,
            envoi: tuple[str, bytes] | None) -> tuple[Guide, str]:
    """Renvoie (guide, fichier créé sur le disque, à effacer si la suite échoue)."""
    if not peut_gerer(u):
        raise Refus("Vous ne pouvez pas ajouter de guide.")
    titre = " ".join(titre.split())[:160]
    if len(titre) < 2:
        raise Refus("Indiquez le titre du guide.")
    if not envoi:
        raise Refus("Choisissez le fichier du guide (PDF, Word, LibreOffice, Excel ou image).")
    permises = {c.id if c else None for c in info.destinations_permises(db, u)}
    if classe_id not in permises:
        raise Refus("Vous ne pouvez pas publier pour ces destinataires.")
    try:
        e = fichiers.enregistrer_modele(*envoi, sous="guides")
    except fichiers.FichierRefuse as err:
        raise Refus(str(err)) from err
    g = Guide(titre=titre, description=description.strip()[:500], rubrique=(" ".join(rubrique.split())[:60] or "Général"),
              classe_id=classe_id, fichier=e.fichier, nom=e.nom, type=e.type, taille=e.taille, auteur_nom=u.nom)
    db.add(g)
    journaliser(db, u, "guide ajouté", f"« {g.titre} » · " + ("une classe" if classe_id else "toute l'école"))
    return g, e.fichier


def supprimer(db: Session, u: Utilisateur, g: Guide) -> str:
    if not peut_gerer(u, g):
        raise Refus("Seuls le bureau et la direction peuvent retirer un guide.")
    journaliser(db, u, "guide retiré", f"« {g.titre} »")
    nom = g.fichier
    db.delete(g)
    return nom
