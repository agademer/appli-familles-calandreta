"""Outils communs : refus, journal, liens, notifications (cloche, mail, téléphone)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import mail
from ..config import reglages
from ..models import Enfant, Famille, Journal, Notification, RoleUtilisateur, SessionConnexion, Utilisateur


class Refus(Exception):
    """Action refusée ; le message est montré tel quel à la personne."""


def journaliser(db: Session, qui: Utilisateur | None, action: str, detail: str = "") -> None:
    db.add(Journal(utilisateur_id=qui.id if qui else None, qui=qui.nom if qui else "Appli", action=action, detail=detail[:2000]))


def lien(chemin: str) -> str:
    return reglages().url_publique + chemin


def comptes_avec_role(db: Session, role: str) -> list[Utilisateur]:
    return list(
        db.scalars(
            select(Utilisateur)
            .join(RoleUtilisateur)
            .where(RoleUtilisateur.role == role, Utilisateur.actif.is_(True))
            .order_by(Utilisateur.nom)
        )
    )


def notifier(db: Session, u: Utilisateur, type_: str, titre: str, texte_: str = "", chemin: str = "",
             par_mail: bool = True) -> None:
    """Notification sous la cloche, plus selon le choix de la personne : mail, téléphone, les deux, ou rien de plus.

    Choix « téléphone » sans téléphone abonné : le mail part à la place, pour que rien ne se perde.
    ``par_mail=False`` (simple information) : ni mail ni téléphone."""
    from .. import push

    db.add(Notification(utilisateur_id=u.id, type=type_, titre=titre[:200], texte=texte_[:3000], lien=chemin[:300]))
    if not par_mail or not u.actif:
        return
    pref = u.notifications
    telephone = pref in ("telephone", "les_deux") and push.a_un_appareil(db, u)
    if telephone:
        push.mettre_en_file(db, u, titre, texte_, chemin)
    if pref in ("mail", "les_deux") or (pref == "telephone" and not telephone):
        corps = texte_ + (f"\n\n{lien(chemin)}" if chemin else "")
        mail.mettre_en_file(db, u.email, titre, corps)


def prevenir_role(db: Session, role: str, sujet: str, corps: str, sauf: Utilisateur | None = None, chemin: str = "") -> None:
    for u in comptes_avec_role(db, role):
        if sauf is None or u.id != sauf.id:
            notifier(db, u, "equipe", sujet, corps, chemin)


def prevenir_famille(db: Session, famille: Famille, sujet: str, corps: str, sauf: Utilisateur | None = None,
                     chemin: str = "") -> None:
    for u in famille.parents:
        if u.actif and (sauf is None or u.id != sauf.id):
            notifier(db, u, "famille", sujet, corps, chemin)


def famille_a_des_parents(db: Session, famille_id: int) -> bool:
    return bool(db.scalar(select(func.count()).select_from(Utilisateur).where(Utilisateur.famille_id == famille_id)))


def famille_a_des_enfants(db: Session, famille_id: int) -> bool:
    return bool(db.scalar(select(func.count()).select_from(Enfant).where(Enfant.famille_id == famille_id)))


def fermer_sessions(db: Session, u: Utilisateur) -> None:
    for s in db.scalars(select(SessionConnexion).where(SessionConnexion.utilisateur_id == u.id)):
        db.delete(s)
