"""Mot de passe oublié et changement de mot de passe."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import mail
from ..models import JetonMotDePasse, Utilisateur, maintenant
from ..securite import empreinte, hacher_mot_de_passe, normaliser_email, nouveau_jeton, probleme_mot_de_passe
from .base import Refus, journaliser, lien

DUREE_JETON_MDP = timedelta(hours=1)


def demander_nouveau_mot_de_passe(db: Session, email: str) -> None:
    """Envoie un lien si le compte existe ; ne dit jamais si le mail est connu."""
    u = db.scalar(select(Utilisateur).where(Utilisateur.email == normaliser_email(email), Utilisateur.actif.is_(True)))
    if not u:
        return
    recents = db.scalar(
        select(func.count()).select_from(JetonMotDePasse).where(
            JetonMotDePasse.utilisateur_id == u.id, JetonMotDePasse.expire_le > maintenant()
        )
    )
    if recents and recents >= 3:
        return
    jeton = nouveau_jeton()
    db.add(JetonMotDePasse(utilisateur_id=u.id, jeton_empreinte=empreinte(jeton), expire_le=maintenant() + DUREE_JETON_MDP))
    mail.mettre_en_file(
        db,
        u.email,
        "Choisir un nouveau mot de passe",
        f"Bonjour {u.prenom},\n\nPour choisir un nouveau mot de passe, ouvrez ce lien (valable une heure) :\n"
        f"{lien('/mot-de-passe/' + jeton)}\n\nSi vous n'avez rien demandé, ignorez ce message : votre mot de passe ne change pas.",
        lien_secret=True,
    )


def jeton_mot_de_passe(db: Session, jeton: str) -> JetonMotDePasse:
    j = db.scalar(select(JetonMotDePasse).where(JetonMotDePasse.jeton_empreinte == empreinte(jeton or "")))
    if not j or j.utilise_le or j.expire_le < maintenant() or not j.utilisateur.actif:
        raise Refus("Ce lien n'est plus valable. Redemandez un nouveau mot de passe.")
    return j


def changer_mot_de_passe(db: Session, u: Utilisateur, nouveau: str) -> None:
    pb = probleme_mot_de_passe(nouveau, u.email, u.nom)
    if pb:
        raise Refus(pb)
    u.mot_de_passe = hacher_mot_de_passe(nouveau)
    for j in db.scalars(select(JetonMotDePasse).where(JetonMotDePasse.utilisateur_id == u.id, JetonMotDePasse.utilise_le.is_(None))):
        j.utilise_le = maintenant()
    journaliser(db, u, "mot de passe changé", u.email)
