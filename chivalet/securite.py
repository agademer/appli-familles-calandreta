"""Mots de passe, jetons secrets et petites vérifications.

Mots de passe : algorithme scrypt de la bibliothèque standard de Python (aucune
dépendance à compiler, fonctionne sur Windows, macOS et Linux).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets

_N, _R, _P = 2**15, 8, 1
_MAXMEM = 64 * 1024 * 1024
LONGUEUR_MIN_MOT_DE_PASSE = 10


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    sel = secrets.token_bytes(16)
    h = hashlib.scrypt(mot_de_passe.encode("utf-8"), salt=sel, n=_N, r=_R, p=_P, maxmem=_MAXMEM, dklen=32)
    return f"scrypt${_N}${_R}${_P}${_b64(sel)}${_b64(h)}"


def verifier_mot_de_passe(mot_de_passe: str, empreinte: str) -> bool:
    try:
        algo, n, r, p, sel, h = empreinte.split("$")
        if algo != "scrypt":
            return False
        calcule = hashlib.scrypt(
            mot_de_passe.encode("utf-8"),
            salt=base64.b64decode(sel),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=_MAXMEM,
            dklen=len(base64.b64decode(h)),
        )
        return hmac.compare_digest(calcule, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


# Empreinte factice : on calcule quand même un scrypt quand le compte n'existe pas,
# pour que le temps de réponse ne révèle pas quels mails ont un compte.
EMPREINTE_FACTICE = hacher_mot_de_passe(secrets.token_urlsafe(16))


def probleme_mot_de_passe(mot_de_passe: str, email: str = "", nom: str = "") -> str | None:
    """Renvoie un message si le mot de passe ne convient pas, sinon None."""
    if len(mot_de_passe) < LONGUEUR_MIN_MOT_DE_PASSE:
        return f"Le mot de passe doit faire au moins {LONGUEUR_MIN_MOT_DE_PASSE} caractères."
    if len(mot_de_passe) > 200:
        return "Le mot de passe est trop long (200 caractères au plus)."
    bas = mot_de_passe.lower()
    if email and email.split("@")[0].lower() in bas and len(email.split("@")[0]) >= 4:
        return "Le mot de passe ne doit pas contenir votre adresse mail."
    if len(set(mot_de_passe)) < 4:
        return "Le mot de passe est trop simple."
    if bas in {"motdepasse", "motdepasse1", "azertyuiop", "1234567890", "0123456789", "password123", "calandreta"}:
        return "Ce mot de passe est trop courant."
    return None


def nouveau_jeton(octets: int = 32) -> str:
    return secrets.token_urlsafe(octets)


def empreinte(jeton: str) -> str:
    """Empreinte d'un jeton secret : on ne garde jamais le jeton lui-même en base."""
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


_MAIL = re.compile(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+$")


def normaliser_email(email: str) -> str:
    return (email or "").strip().lower()


def email_valide(email: str) -> bool:
    return bool(_MAIL.match(email)) and len(email) <= 254


def egal(a: str, b: str) -> bool:
    return hmac.compare_digest((a or "").encode(), (b or "").encode())
