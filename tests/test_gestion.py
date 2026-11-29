"""Tests du livrable 4 : paiements HelloAsso, passage d'année, exports.

Demande 4 d'exemple : « Adhésion à l'association » (paiement 30 €, formulaire « adhesion-annuelle ») ;
Roux a payé sur HelloAsso, Benali par chèque.
"""
from __future__ import annotations

import io
import json
import re

from openpyxl import load_workbook
from sqlalchemy import select

from conftest import session_db

from chivalet.models import Depot, Enfant, FichierDepot, Paiement, Parametre


def adresse(nav_bureau):
    page = nav_bureau.get("/bureau/paiements").text
    return re.search(r'data-copier="https?://[^/"]+(/helloasso/notification\?cle=[^"]+)"', page).group(1)


def commande(email, slug="adhesion-annuelle", ident=1001, total=3000):
    return json.dumps({"eventType": "Order", "data": {
        "id": ident, "formSlug": slug, "formType": "Membership", "date": "2026-11-27T10:00:00+01:00",
        "amount": {"total": total}, "payer": {"email": email, "firstName": "Claire", "lastName": "Martin"}}})


def bureau(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    return b


def test_notification_helloasso_rattachee(nav):
    b = bureau(nav)
    url = adresse(b)
    r = b.c.post(url, content=commande("Claire.Martin@exemple.fr"), headers={"content-type": "application/json"})
    assert r.json() == {"ok": True, "rattache": True}
    with session_db() as db:
        dep = db.scalar(select(Depot).where(Depot.demande_id == 4, Depot.famille_id == 1))
        assert dep.statut == "paye" and dep.moyen_paiement == "HelloAsso"
        p = db.scalar(select(Paiement))
        assert p.montant == "30 €" and p.rattache
    # la même commande renvoyée n'est pas comptée deux fois
    b.c.post(url, content=commande("claire.martin@exemple.fr"))
    with session_db() as db:
        assert len(db.scalars(select(Paiement)).all()) == 1
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert "Payé le" in claire.get("/documents/4").text


def test_notification_sans_cle_refusee(nav):
    b = bureau(nav)
    url = adresse(b)
    assert b.c.post("/helloasso/notification?cle=fausse", content=commande("claire.martin@exemple.fr")).status_code == 403
    assert nav().c.post("/helloasso/notification", content=commande("x@y.fr")).status_code == 403
    assert b.c.post(url, content=b"pas du json").json()["rattache"] is False


def test_paiement_inconnu_a_rattacher(nav):
    b = bureau(nav)
    b.c.post(adresse(b), content=commande("autre.adresse@exemple.fr", ident=2002))
    page = b.get("/bureau/paiements").text
    assert "autre.adresse@exemple.fr" in page and "À rattacher" in page
    with session_db() as db:
        p = db.scalar(select(Paiement))
        assert not p.rattache and p.demande_id == 4
    b.post(f"/bureau/paiements/{p.id}/rattacher", {"demande": "4", "famille": "4"})
    with session_db() as db:
        assert db.scalar(select(Depot).where(Depot.demande_id == 4, Depot.famille_id == 4)).statut == "paye"


def test_paiement_a_la_main_et_droits(nav):
    b = bureau(nav)
    b.get("/documents/4")
    r = b.post("/documents/4/payee", {"famille": "1", "moyen": "Espèces"})
    assert "payé" in r.text
    with session_db() as db:
        assert db.scalar(select(Depot).where(Depot.demande_id == 4, Depot.famille_id == 1)).moyen_paiement == "Espèces"
    # la direction et les enseignants ne voient pas les paiements ; un parent ne marque pas payé
    d = nav()
    d.connexion("mirelha@exemple.fr")
    assert d.get("/documents/4").status_code == 404
    assert "Adhésion" not in d.get("/documents").text
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.get("/parent")
    with session_db() as db:
        n = len(db.scalars(select(Depot).where(Depot.demande_id == 4)).all())
    claire.post("/documents/4/payee", {"famille": "2", "moyen": "Chèque"})
    with session_db() as db:
        assert len(db.scalars(select(Depot).where(Depot.demande_id == 4)).all()) == n
    # pas de dépôt de fichier sur un paiement
    r = claire.c.post("/documents/4/deposer", data={"csrf": claire.csrf}, files=[("fichiers", ("a.pdf", b"%PDF-1.4", "application/pdf"))],
                      follow_redirects=True)
    assert "HelloAsso" in r.text


def test_seul_le_bureau_demande_un_paiement(nav):
    joan = nav()
    joan.connexion("joan@exemple.fr")
    joan.get("/documents/nouvelle")
    r = joan.post("/documents/nouvelle", {"type": "paiement", "titre": "Sortie", "date_limite": "2099-01-01",
                                          "destinataires": "classe-2", "montant": "5 €", "lien_paiement": "https://www.helloasso.com/x"})
    assert "Seul le bureau" in r.text


def test_passage_d_annee(nav):
    b = bureau(nav)
    page = b.get("/bureau/annee").text
    courante = re.search(r"Année (\d{4}-\d{4})", page).group(1)
    a, c = (int(x) for x in courante.split("-"))
    suivante = f"{a + 1}-{c + 1}"
    assert "document(s) de santé" in page
    with session_db() as db:
        noms_sante = [f.fichier for f in db.scalars(select(FichierDepot).join(Depot).where(Depot.demande_id == 2))]
        nour = db.scalar(select(Enfant).where(Enfant.prenom == "Nour"))  # CM1
        tom = db.scalar(select(Enfant).where(Enfant.prenom == "Tom"))  # MS
    assert noms_sante
    r = b.post("/bureau/annee", {"confirmation": "mauvaise", f"e_{nour.id}": "CM2"})
    assert "tapez la nouvelle année" in r.text
    r = b.post("/bureau/annee", {"confirmation": suivante, f"e_{tom.id}": "MS", f"e_{nour.id}": "out"})
    assert f"Bienvenue en {suivante}" in r.text
    with session_db() as db:
        assert db.get(Parametre, "annee").valeur == suivante
        tom2 = db.get(Enfant, tom.id)
        lina = db.scalar(select(Enfant).where(Enfant.prenom == "Lina"))  # CP → CE1 : classe CE1-CE2
        assert tom2.niveau == "MS" and tom2.classe.nom == "PS-MS"
        assert db.get(Enfant, nour.id).ancien_eleve
        assert lina.niveau == "CE1" and lina.classe.nom == "CE1-CE2"
        assert not db.scalars(select(FichierDepot).join(Depot).where(Depot.demande_id == 2)).all()
    # la nouvelle année part de zéro dans « Documents »
    assert "Aucune demande pour " + suivante in b.get("/documents").text


def test_exports_excel(nav):
    b = bureau(nav)
    r = b.get("/bureau/export/familles.xlsx")
    ws = load_workbook(io.BytesIO(r.content)).active
    valeurs = [[c.value for c in ligne] for ligne in ws.iter_rows()]
    assert valeurs[0][0] == "Famille" and any(v[1] == "Lina" for v in valeurs)
    # une formule piégée dans un nom est neutralisée
    b.post("/bureau/familles/1", {"nom": "=HYPERLINK(\"x\")", "contact_urgence": "", "droit_image": ""})
    ws = load_workbook(io.BytesIO(b.get("/bureau/export/familles.xlsx").content)).active
    assert all(c.data_type != "f" for ligne in ws.iter_rows() for c in ligne)
    assert any(c.value == '=HYPERLINK("x")' for ligne in ws.iter_rows() for c in ligne)  # gardé, mais comme du texte
    r = b.get("/documents/1/export.xlsx")
    assert r.status_code == 200
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert claire.get("/bureau/export/familles.xlsx").status_code == 403
    joan = nav()
    joan.connexion("joan@exemple.fr")
    ws = load_workbook(io.BytesIO(joan.get("/documents/2/export.xlsx").content)).active
    familles = {ligne[0].value for ligne in ws.iter_rows(min_row=2)}
    assert len(familles) == 2 and "Garcia" in familles  # seulement ses élèves (GS-CP : Martin renommée, Garcia)
