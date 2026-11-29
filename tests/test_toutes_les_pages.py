"""Parcourt toutes les pages accessibles à chaque rôle (liens trouvés dans les pages) : aucune ne doit planter.

Filet de sécurité pour les rangements du code : une page oubliée, un nom mal recopié se voient ici."""
from __future__ import annotations

import re

import pytest

COMPTES = ["claire.martin@exemple.fr", "sofia.roux@exemple.fr", "ana.garcia@exemple.fr", "joan@exemple.fr", "mirelha@exemple.fr"]
EVITER = ("/deconnexion", "/langue/", ".xlsx", ".zip", "/pdf", "/fichier/", "/photos/", "/static/", "mailto:", "tel:", "#", "http")


@pytest.mark.parametrize("email", COMPTES)
def test_aucune_page_ne_plante(nav, email):
    n = nav()
    n.connexion(email)
    vues, a_voir = set(), ["/"]
    for espace in ["parent", "bureau", "enseignant", "direction"]:
        n.post("/compte/espace", {"espace": espace})
        a_voir.append("/")
        while a_voir and len(vues) < 400:
            url = a_voir.pop()
            if url in vues:
                continue
            vues.add(url)
            r = n.get(url)
            assert r.status_code < 500, f"{email} · {url} → {r.status_code}"
            if "text/html" in r.headers.get("content-type", ""):
                for lien in re.findall(r'href="(/[^"]*)"', r.text):
                    lien = lien.replace("&amp;", "&")
                    if not lien.startswith(EVITER) and not any(x in lien for x in EVITER[:8]) and lien not in vues:
                        a_voir.append(lien)
    print(email, len(vues), "pages")
    assert len(vues) > 15
