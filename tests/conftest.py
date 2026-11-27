"""Préparation des tests : une base neuve, remplie avec les familles inventées, pour chaque test."""
from __future__ import annotations

import re
import warnings

import pytest

warnings.filterwarnings("ignore", category=DeprecationWarning)


@pytest.fixture()
def appli(tmp_path, monkeypatch):
    monkeypatch.setenv("CHIVALET_DONNEES", str(tmp_path))
    monkeypatch.delenv("CHIVALET_PRODUCTION", raising=False)
    from chivalet import config, db

    config.reglages.cache_clear()
    db.reinitialiser_moteur()
    from chivalet.__main__ import mettre_a_jour_base
    from chivalet.exemple import remplir

    mettre_a_jour_base()
    remplir()
    from chivalet.app import creer_app

    yield creer_app(travail_mails=False)
    db.reinitialiser_moteur()
    config.reglages.cache_clear()


class Navigateur:
    """Un visiteur : garde ses cookies et sait remplir les formulaires (jeton CSRF compris)."""

    def __init__(self, appli):
        from fastapi.testclient import TestClient

        self.c = TestClient(appli)
        self.csrf = ""

    def get(self, url, **kw):
        r = self.c.get(url, **kw)
        m = re.search(r'name="csrf" value="([^"]+)"', r.text)
        if m:
            self.csrf = m.group(1)
        return r

    def post(self, url, donnees=None, suivre=True, avec_csrf=True, **kw):
        if not self.csrf:
            self.get("/connexion")
        d = dict(donnees or {})
        if avec_csrf:
            d.setdefault("csrf", self.csrf)
        r = self.c.post(url, data=d, follow_redirects=suivre, **kw)
        m = re.search(r'name="csrf" value="([^"]+)"', r.text)
        if m:
            self.csrf = m.group(1)
        return r

    def connexion(self, email, mdp="essai-chivalet"):
        self.get("/connexion")
        r = self.post("/connexion", {"email": email, "mot_de_passe": mdp})
        assert "Se déconnecter" in r.text, r.text[:500]
        return r


@pytest.fixture()
def nav(appli):
    return lambda: Navigateur(appli)


def dernier_lien(chemin: str) -> str:
    """Dernier lien personnel envoyé par mail (lu dans la file des mails)."""
    from sqlalchemy import select

    from chivalet.db import nouvelle_session
    from chivalet.models import Mail

    with nouvelle_session() as db:
        for m in db.scalars(select(Mail).order_by(Mail.id.desc())):
            t = re.search(r"https?://[^/\s]+(" + re.escape(chemin) + r"[^\s]+)", m.corps)
            if t:
                return t.group(1)
    raise AssertionError("aucun lien trouvé")


def session_db():
    from chivalet.db import nouvelle_session

    return nouvelle_session()
