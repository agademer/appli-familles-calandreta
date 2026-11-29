"""Notifications sur l'écran du téléphone (Web Push, livrable 6).

Le téléphone s'abonne depuis « Mon compte » ; l'appli garde l'adresse d'envoi que lui donne le navigateur
(Google, Apple ou Mozilla) et deux clés. Le message est chiffré pour ce seul téléphone (RFC 8291) : le service
d'envoi ne peut pas le lire. L'appli se présente avec sa propre clé (VAPID), créée au premier démarrage dans le
dossier de données (``vapid-prive.pem``). Envoi par le travail de fond, comme les mails.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import time
import urllib.error
import urllib.request
from datetime import timedelta
from functools import lru_cache
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import reglages
from .db import nouvelle_session
from .models import AbonnementPush, EnvoiPush, Utilisateur, maintenant

log = logging.getLogger("chivalet.push")
ESSAIS_MAX = 3
ABONNEMENTS_MAX = 5  # téléphones et ordinateurs par compte
# Seuls les services d'envoi des navigateurs sont acceptés : le serveur n'écrit jamais à une adresse choisie
# librement par quelqu'un (sinon on pourrait s'en servir pour atteindre des machines internes).
SERVICES_PUSH = ("fcm.googleapis.com", "android.googleapis.com", ".push.services.mozilla.com", ".push.apple.com",
                 ".notify.windows.com")


def adresse_permise(endpoint: str) -> bool:
    m = urlsplit(endpoint)
    hote = (m.hostname or "").lower()
    return m.scheme == "https" and m.port in (None, 443) and not m.username and any(
        hote == s or (s.startswith(".") and hote.endswith(s)) for s in SERVICES_PUSH)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _deb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _vapid():
    return _vapid_de(str(reglages().dossier_donnees))


@lru_cache
def _vapid_de(dossier: str):
    from pathlib import Path

    from py_vapid import Vapid02

    fichier = Path(dossier) / "vapid-prive.pem"
    if not fichier.exists():
        v = Vapid02()
        v.generate_keys()
        v.save_key(str(fichier))
        try:
            os.chmod(fichier, 0o600)
        except OSError:
            pass
    return Vapid02.from_file(str(fichier))


def cle_publique() -> str:
    """Clé à donner au navigateur (applicationServerKey)."""
    from cryptography.hazmat.primitives import serialization

    v = _vapid()
    return _b64(v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


def abonner(db: Session, u: Utilisateur, endpoint: str, p256dh: str, auth: str, appareil: str = "") -> AbonnementPush:
    from .services import Refus

    endpoint = endpoint.strip()
    if len(endpoint) > 1000 or not adresse_permise(endpoint):
        raise Refus("Adresse d'abonnement incorrecte (service de notification inconnu).")
    try:
        if len(_deb64(p256dh)) != 65 or len(_deb64(auth)) != 16:
            raise ValueError
    except ValueError as e:
        raise Refus("Clés d'abonnement incorrectes.") from e
    a = db.scalar(select(AbonnementPush).where(AbonnementPush.endpoint == endpoint))
    if a is None:
        mes = db.scalars(select(AbonnementPush).where(AbonnementPush.utilisateur_id == u.id)
                         .order_by(AbonnementPush.cree_le)).all()
        for vieux in mes[: max(0, len(mes) - ABONNEMENTS_MAX + 1)]:
            db.delete(vieux)
        a = AbonnementPush(endpoint=endpoint)
        db.add(a)
    a.utilisateur_id, a.p256dh, a.auth, a.appareil = u.id, p256dh, auth, appareil[:120]
    if u.notifications not in ("telephone", "les_deux"):
        u.notifications = "les_deux" if u.notifications == "mail" else "telephone"
    return a


def desabonner(db: Session, u: Utilisateur, endpoint: str) -> bool:
    a = db.scalar(select(AbonnementPush).where(AbonnementPush.endpoint == endpoint, AbonnementPush.utilisateur_id == u.id))
    if a:
        db.delete(a)
    return a is not None


def a_un_appareil(db: Session, u: Utilisateur) -> bool:
    return db.scalar(select(AbonnementPush.id).where(AbonnementPush.utilisateur_id == u.id).limit(1)) is not None


def mettre_en_file(db: Session, u: Utilisateur, titre: str, texte: str, chemin: str) -> None:
    db.add(EnvoiPush(utilisateur_id=u.id, titre=titre[:200], texte=texte[:300], lien=chemin[:300]))


def chiffrer(a: AbonnementPush, donnees: bytes) -> bytes:
    import http_ece
    from cryptography.hazmat.primitives.asymmetric import ec

    cle_serveur = ec.generate_private_key(ec.SECP256R1())
    return http_ece.encrypt(donnees, salt=os.urandom(16), private_key=cle_serveur, dh=_deb64(a.p256dh),
                            auth_secret=_deb64(a.auth), version="aes128gcm")


def _envoyer(a: AbonnementPush, contenu: dict) -> int:
    if not adresse_permise(a.endpoint):
        return 410
    corps = chiffrer(a, json.dumps(contenu, ensure_ascii=False).encode())
    morceaux = urlsplit(a.endpoint)
    contact = reglages().contact or reglages().mail_expediteur or "contact@exemple.fr"
    entetes = _vapid().sign({"aud": f"{morceaux.scheme}://{morceaux.netloc}", "exp": int(time.time()) + 12 * 3600,
                             "sub": contact if contact.startswith(("mailto:", "https:")) else f"mailto:{contact}"})
    entetes.update({"TTL": "86400", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                    "Urgency": "normal"})
    req = urllib.request.Request(a.endpoint, data=corps, headers=entetes, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - adresse https vérifiée à l'abonnement
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def traiter_file(envoyer=_envoyer) -> int:
    """Envoie les notifications en attente. Un abonnement refusé (404, 410) est supprimé."""
    n = 0
    with nouvelle_session() as db:
        for e in db.scalars(select(EnvoiPush).where(EnvoiPush.statut == "a_envoyer").order_by(EnvoiPush.id).limit(50)):
            n += 1
            abonnements = db.scalars(select(AbonnementPush).where(AbonnementPush.utilisateur_id == e.utilisateur_id)).all()
            contenu = {"titre": e.titre, "texte": e.texte, "lien": e.lien or "/notifications"}
            reussi = False
            for a in abonnements:
                try:
                    code = envoyer(a, contenu)
                except OSError as err:
                    log.warning("Notification non envoyée (%s) : %s", a.endpoint[:40], err)
                    code = 0
                if code in (404, 410):
                    db.delete(a)
                elif 200 <= code < 300:
                    reussi = True
            e.essais += 1
            e.statut = "envoye" if reussi or not abonnements else ("a_envoyer" if e.essais < ESSAIS_MAX else "echec")
        for vieux in db.scalars(select(EnvoiPush).where(EnvoiPush.cree_le < maintenant() - timedelta(days=30)).limit(500)):
            db.delete(vieux)
        db.commit()
    return n
