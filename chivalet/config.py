"""Réglages de l'appli.

Tout se règle par des variables d'environnement ou, plus simplement, par un fichier
`.env` placé dans le dossier de données (voir `exemple.env`). Les mots de passe
(boîte mail notamment) ne vont jamais dans le code ni dans le zip distribué.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def _lire_env(fichier: Path) -> dict[str, str]:
    """Lit un fichier .env simple : une ligne CLE=valeur, # pour les commentaires."""
    valeurs: dict[str, str] = {}
    if not fichier.is_file():
        return valeurs
    for ligne in fichier.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, _, val = ligne.partition("=")
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        valeurs[cle.strip()] = val
    return valeurs


def _bool(v: str | None, defaut: bool = False) -> bool:
    if v is None or v == "":
        return defaut
    return v.strip().lower() in ("1", "oui", "yes", "true", "vrai", "on")


@dataclass(frozen=True)
class Reglages:
    dossier_donnees: Path
    url_publique: str
    cle_secrete: str
    production: bool
    nom_appli: str
    contact: str
    smtp_hote: str
    smtp_port: int
    smtp_utilisateur: str
    smtp_mot_de_passe: str
    smtp_securite: str  # "starttls", "ssl" ou "aucune"
    mail_expediteur: str
    hote: str
    port: int

    @property
    def fichier_base(self) -> Path:
        return self.dossier_donnees / "chivalet.db"

    @property
    def url_base(self) -> str:
        return f"sqlite:///{self.fichier_base.as_posix()}"

    @property
    def dossier_fichiers(self) -> Path:
        return self.dossier_donnees / "fichiers"

    @property
    def dossier_sauvegardes(self) -> Path:
        return self.dossier_donnees / "sauvegardes"

    @property
    def mail_configure(self) -> bool:
        return bool(self.smtp_hote and self.mail_expediteur)

    @property
    def cookies_securises(self) -> bool:
        return self.url_publique.startswith("https://")


def _cle_secrete(dossier: Path, valeur: str | None) -> str:
    """Clé qui signe les jetons : prise dans le .env, sinon créée une fois et gardée dans le dossier de données."""
    if valeur:
        return valeur
    fichier = dossier / "cle-secrete.txt"
    if fichier.is_file():
        return fichier.read_text(encoding="utf-8").strip()
    dossier.mkdir(parents=True, exist_ok=True)
    cle = secrets.token_urlsafe(48)
    fichier.write_text(cle, encoding="utf-8")
    try:
        os.chmod(fichier, 0o600)
    except OSError:
        pass
    return cle


@lru_cache
def reglages() -> Reglages:
    dossier = Path(os.environ.get("CHIVALET_DONNEES") or Path.cwd() / "donnees").expanduser().resolve()
    fichier_env = _lire_env(dossier / ".env")

    def v(cle: str, defaut: str = "") -> str:
        return os.environ.get(cle) or fichier_env.get(cle) or defaut

    dossier.mkdir(parents=True, exist_ok=True)
    return Reglages(
        dossier_donnees=dossier,
        url_publique=v("CHIVALET_URL", "http://127.0.0.1:8000").rstrip("/"),
        cle_secrete=_cle_secrete(dossier, v("CHIVALET_CLE_SECRETE")),
        production=_bool(v("CHIVALET_PRODUCTION"), False),
        nom_appli=v("CHIVALET_NOM", "Ma calandreta"),
        contact=v("CHIVALET_CONTACT", ""),
        smtp_hote=v("SMTP_HOTE"),
        smtp_port=int(v("SMTP_PORT", "587") or 587),
        smtp_utilisateur=v("SMTP_UTILISATEUR"),
        smtp_mot_de_passe=v("SMTP_MOT_DE_PASSE"),
        smtp_securite=v("SMTP_SECURITE", "starttls").lower(),
        mail_expediteur=v("MAIL_EXPEDITEUR"),
        # Alwaysdata (« Programme utilisateur ») donne l'adresse et le port dans IP et PORT
        hote=v("IP", v("CHIVALET_HOTE", "127.0.0.1")),
        port=int(v("PORT", v("CHIVALET_PORT", "8000")) or 8000),
    )
