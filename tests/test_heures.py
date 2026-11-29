"""Tests du livrable 5 : heures associatives (Oras).

Données d'exemple : événement 1 « Castanhada » (passé, porteuse Ana ; tâches 1 Griller 3 h / 4 places, 2 Buvette),
événement 2 « Loto de Nadal » (à venir, porteuse Ana ; tâches 3 Installer, 4 Tenir la buvette 3 places, 5 Lots),
événement 3 « Conseil d'administration » (à venir, ne compte pas d'heures).
Ana est responsable de « Eveniments Lucratifs » (commission 2), Sofia de « Burèu » (1) ; Claire est membre de 2 et 7.
Déclarations : 1 Claire Castanhada (attente), 2 Ana Castanhada (attente), 3 Claire commission (validée), 4 Karim (validée).
Sofia est au forfait.
"""
from __future__ import annotations

import io
import json
from datetime import date, timedelta

from conftest import session_db
from openpyxl import load_workbook
from sqlalchemy import func, select

from chivalet.models import (
    Commission,
    Declaration,
    EvenementHeures,
    Inscription,
    MembreCommission,
    Notification,
    ReglageHeures,
    SituationHeures,
    Utilisateur,
)

CLAIRE, SOFIA, KARIM, ANA = 1, 2, 3, 4


def parent(nav, email):
    n = nav()
    n.connexion(email)
    return n


def bureau(nav):
    b = parent(nav, "sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    return b


def bilan(uid):
    from chivalet import heures as h

    with session_db() as db:
        b = h.bilan(db, db.get(Utilisateur, uid))
        return b.validees, b.attente, b.categories, b.a_jour


def test_pages_ouvertes_selon_les_roles(nav):
    c = parent(nav, "claire.martin@exemple.fr")
    r = c.get("/heures")
    assert r.status_code == 200 and "Loto de Nadal" in r.text and "4 h" in r.text  # 4 h validées en commission
    assert c.get("/heures/evenements/1").status_code == 200
    assert c.get("/heures/declarer").status_code == 200
    assert c.get("/heures/gestion").status_code == 403  # ni porteuse ni responsable
    assert c.get("/heures/bureau").status_code == 403
    a = parent(nav, "ana.garcia@exemple.fr")
    assert "Griller les châtaignes" in a.get("/heures/a-valider").text
    b = bureau(nav)
    for url in ["/heures/bureau", "/heures/gestion", "/heures/commissions", "/heures/commissions/2", "/heures/cautions",
                "/heures/reglages", "/heures/bilan", f"/heures/parents/{CLAIRE}", "/heures"]:
        assert b.get(url).status_code == 200, url
    j = parent(nav, "joan@exemple.fr")  # enseignant, pas parent
    assert j.get("/heures").status_code == 403


def test_inscription_et_desinscription(nav):
    c = parent(nav, "claire.martin@exemple.fr")
    r = c.post("/heures/taches/4/inscription", {"action": "inscrire"})
    assert "Vous êtes inscrit" in r.text and "Claire Martin" in r.text  # les noms des inscrits sont visibles
    r = c.post("/heures/taches/4/inscription", {"action": "retirer"})
    assert "Désinscription enregistrée" in r.text
    # tâche complète
    with session_db() as db:
        for uid in (KARIM, ANA, 5):
            db.add(Inscription(tache_id=4, utilisateur_id=uid))
        db.commit()
    r = c.post("/heures/taches/4/inscription", {"action": "inscrire"})
    assert "complète" in r.text
    # événement passé
    r = c.post("/heures/taches/2/inscription", {"action": "inscrire"})
    assert "passé" in r.text


def test_declarer_valider_refuser(nav):
    c = parent(nav, "claire.martin@exemple.fr")
    # pas inscrite à la buvette : refusé
    r = c.post("/heures/declarer", {"quoi": "evenement", "tache": "1-2", "participation": "2"})
    assert r.status_code == 400 and "pas inscrit" in r.text
    # événement à venir : refusé
    r = c.post("/heures/declarer", {"quoi": "evenement", "tache": "2-3", "participation": "2"})
    assert r.status_code == 400
    # déjà déclaré
    r = c.post("/heures/declarer", {"quoi": "evenement", "tache": "1-1", "participation": "3"})
    assert "déjà déclarées" in r.text
    # Ana (porteuse) valide la déclaration de Claire, pas la sienne
    a = parent(nav, "ana.garcia@exemple.fr")
    page = a.get("/heures/a-valider").text
    assert "Claire Martin" in page
    r = a.post("/heures/declarations/2/traiter", {"action": "valider"})
    assert "Personne ne valide ses propres heures" in r.text
    r = a.post("/heures/declarations/1/traiter", {"action": "valider"})
    assert "Heures validées" in r.text
    validees, attente, cats, _ = bilan(CLAIRE)
    assert validees == 8 and attente == 0 and cats["Culturel"] == "ok"
    # le bureau valide celle d'Ana ; refus avec motif d'une autre déclaration
    b = bureau(nav)
    assert "Heures validées" in b.post("/heures/declarations/2/traiter", {"action": "valider"}).text
    r = c.post("/heures/declarer", {"quoi": "commission", "commission": "2", "date": date.today().isoformat(),
                                    "libelle": "Recherche de lots", "preparation": "2"})
    assert "envoyée pour validation" in r.text
    with session_db() as db:
        did = db.scalar(select(func.max(Declaration.id)))
    r = a.post(f"/heures/declarations/{did}/traiter", {"action": "refuser", "motif": "Pas encore fait"})
    assert "refusées" in r.text
    # « corriger et renvoyer »
    assert "Pas encore fait" in c.get(f"/heures/declarer?modifier={did}").text
    c.post("/heures/declarer", {"modifier": str(did), "quoi": "commission", "commission": "2",
                                "date": date.today().isoformat(), "libelle": "Recherche de lots (faite)", "preparation": "2"})
    with session_db() as db:
        d = db.get(Declaration, did)
        assert d.statut == "attente" and d.libelle.endswith("(faite)")


def test_commission_obligatoire_et_heures_cedees(nav):
    c = parent(nav, "claire.martin@exemple.fr")
    r = c.post("/heures/declarer", {"quoi": "commission", "commission": "9", "date": date.today().isoformat(),
                                    "libelle": "Affiches", "preparation": "1"})
    assert "Rejoignez d" in r.text
    c.post("/heures/commissions/9/rejoindre", {"action": "rejoindre"})
    r = c.post("/heures/declarer", {"quoi": "commission", "commission": "9", "date": date.today().isoformat(),
                                    "libelle": "Affiches", "preparation": "1", "pour": "karim.benali@exemple.fr"})
    assert "envoyée" in r.text
    with session_db() as db:
        d = db.scalars(select(Declaration).order_by(Declaration.id.desc())).first()
        assert d.utilisateur_id == KARIM and d.declare_par_id == CLAIRE
    r = c.post("/heures/declarer", {"quoi": "commission", "commission": "9", "date": date.today().isoformat(),
                                    "libelle": "Affiches", "preparation": "1", "pour": "inconnu@exemple.fr"})
    assert "Aucun parent" in r.text


def test_noter_les_presents(nav):
    a = parent(nav, "ana.garcia@exemple.fr")
    with session_db() as db:
        db.add(Inscription(tache_id=1, utilisateur_id=KARIM))
        db.commit()
    r = a.post("/heures/taches/1/presents", {"presents": [str(CLAIRE), str(KARIM), str(ANA), "99"]})
    # Claire et Ana avaient déjà déclaré : seul Karim est ajouté, validé d'un coup
    assert "1 présence(s)" in r.text
    with session_db() as db:
        k = db.scalar(select(Declaration).where(Declaration.utilisateur_id == KARIM, Declaration.tache_id == 1))
        assert k.statut == "valide" and k.participation == 3 and k.source == "presence"
        assert db.scalar(select(func.count()).select_from(Declaration).where(Declaration.utilisateur_id == ANA,
                                                                             Declaration.tache_id == 1)) == 1
    # la porteuse qui se note elle-même reste en attente : personne ne valide ses propres heures
    with session_db() as db:
        db.delete(db.get(Declaration, 2))
        db.commit()
    a.post("/heures/taches/1/presents", {"presents": [str(ANA)]})
    with session_db() as db:
        assert db.scalar(select(Declaration.statut).where(Declaration.utilisateur_id == ANA, Declaration.tache_id == 1)) == "attente"
    c = parent(nav, "claire.martin@exemple.fr")
    assert c.post("/heures/taches/1/presents", {"presents": [str(KARIM)]}).status_code == 403


def test_evenements_et_taches(nav):
    c = parent(nav, "claire.martin@exemple.fr")
    assert c.get("/heures/evenements-nouveau").status_code == 403
    a = parent(nav, "ana.garcia@exemple.fr")
    jour = (date.today() + timedelta(days=40)).isoformat()
    r = a.post("/heures/evenements-nouveau", {"nom": "Vide-grenier", "date": jour, "commission": "2", "compte_heures": "1",
                                               "porteurs": [str(CLAIRE)]})
    assert "ajoutez maintenant ses tâches" in r.text
    with session_db() as db:
        ev = db.scalar(select(EvenementHeures).where(EvenementHeures.nom == "Vide-grenier"))
        assert ev.categorie == "Lucratif" and [p.id for p in ev.porteurs] == [CLAIRE]
        eid = ev.id
    # une responsable ne crée pas dans une commission qui n'est pas la sienne
    r = a.post("/heures/evenements-nouveau", {"nom": "Autre", "date": jour, "commission": "7"})
    assert r.status_code == 400
    r = a.post(f"/heures/evenements/{eid}/taches", {"nom": "Tenir un stand", "debut": "09:00", "fin": "12:30"})
    assert "Tâche ajoutée" in r.text and "3.5 h" in r.text
    # Claire, porteuse, gère les tâches
    assert "Gérer cette tâche" in c.get(f"/heures/evenements/{eid}").text
    r = a.post(f"/heures/evenements/{eid}/modifier", {"action": "supprimer"})
    assert "Événement supprimé" in r.text


def test_ecrire_et_contacter(nav):
    a = parent(nav, "ana.garcia@exemple.fr")
    assert "2 personne(s)" in a.get("/heures/ecrire?cible=evenement&id=2").text  # Sofia et Claire
    r = a.post("/heures/ecrire", {"cible": "evenement", "id": "2", "sujet": "Loto", "texte": "Rendez-vous à 17 h !"})
    assert "Message envoyé à 2" in r.text
    c = parent(nav, "claire.martin@exemple.fr")
    assert c.get("/heures/ecrire?cible=evenement&id=2").status_code == 403
    r = c.post("/heures/contacter", {"cible": "porteur", "id": "2", "texte": "Faut-il apporter des gâteaux ?"})
    assert "Question envoyée" in r.text
    with session_db() as db:
        n = db.scalars(select(Notification).where(Notification.utilisateur_id == ANA).order_by(Notification.id.desc())).first()
        assert "claire.martin@exemple.fr" in n.texte


def test_bureau_reglages_situation_caution_export(nav):
    b = bureau(nav)
    b.post("/heures/reglages", {"heures_dues": "10", "categories": ["Lucratif", "Culturel"], "montant_caution": "100 €",
                                "relances": "1"})
    with session_db() as db:
        from chivalet.annees import annee_courante

        r = db.get(ReglageHeures, annee_courante(db))
        assert r.heures_dues == 10 and r.liste_categories == ["Lucratif", "Culturel"] and not r.compter_commissions
    # le travail en commission ne compte plus
    assert bilan(CLAIRE)[0] == 0
    r = b.post(f"/heures/parents/{CLAIRE}", {"action": "ajuster", "heures": "5", "motif": "Peinture de la classe"})
    assert "Enregistré" in r.text
    b.post(f"/heures/parents/{KARIM}", {"action": "situation", "heures_dues": "", "forfait": "1", "motif": "dispense"})
    assert bilan(KARIM)[3] is True
    r = b.post("/heures/cautions/1", {"etat": "recue", "note": "chèque 123"})
    assert "Enregistré" in r.text
    x = b.get("/heures/export.xlsx")
    assert x.status_code == 200
    wb = load_workbook(io.BytesIO(x.content))
    assert wb["Parents"]["A1"].value == "Parent" and wb["Déclarations"].max_row > 3
    bil = b.get("/heures/bilan").text
    assert "Castanhada" in bil and "Claire" not in bil.split("<main")[1]  # aucun nom de parent dans le bilan
    assert "Pas à jour" in b.get("/heures/bureau?filtre=retard").text


def test_commissions_par_le_bureau(nav):
    b = bureau(nav)
    r = b.post("/heures/commissions", {"nom": "Jardin", "categorie": "Vie de l'école", "description": "Potager"})
    assert "Commission enregistrée" in r.text
    with session_db() as db:
        cid = db.scalar(select(Commission.id).where(Commission.nom == "Jardin"))
    b.post(f"/heures/commissions/{cid}/responsable", {"utilisateur": str(CLAIRE), "action": "nommer"})
    with session_db() as db:
        assert db.get(MembreCommission, (cid, CLAIRE)).responsable
    c = parent(nav, "claire.martin@exemple.fr")
    assert c.get("/heures/gestion").status_code == 200  # devenue responsable


def test_rappels_et_relances(appli):
    from chivalet import heures as h

    with session_db() as db:
        loto = db.get(EvenementHeures, 2)
        veille = loto.date - timedelta(days=1)
        assert h.rappels_veille(db, veille) == 2
        assert h.rappels_veille(db, veille) == 0  # une seule fois
        assert h.relances(db, date(2027, 1, 15)) == 0
        n = h.relances(db, date(2027, 2, 1))
        assert n >= 3 and h.relances(db, date(2027, 2, 1)) == 0
        db.commit()


def test_import_heures_asso(appli, tmp_path):
    from chivalet.import_heures import importer

    seeds = tmp_path / "seeds"
    seeds.mkdir()
    ecrire = lambda nom, v: (seeds / f"{nom}.json").write_text(json.dumps(v), "utf-8")  # noqa: E731
    ecrire("commissions", [{"id": 0, "name": "Burèu", "category": "Vie de l'école"}, {"id": 1, "name": "Jardin", "category": "Culturel"}])
    ecrire("school_years", [{"id": 0, "period": "2030-2031", "hours_to_reach": 12, "categories_to_validate": "Culturel"}])
    ecrire("events", [{"id": 0, "name": "Plantation", "description": "", "commission_id": 1, "count_hours": 1}])
    ecrire("event_sessions", [{"id": 0, "event_id": 0, "school_year_id": 0, "by_user_id": 1, "when": "2030-10-01 00:00:00"}])
    ecrire("users", [{"id": 1, "email": "Ana.Garcia@exemple.fr"}, {"id": 2, "email": "antoine@exemple.fr"}])
    ecrire("is_animator", [{"commission_id": 1, "user_id": 1, "school_year_id": 0}, {"commission_id": 0, "user_id": 2, "school_year_id": 0}])
    ecrire("submitted_hours", [{"id": 0, "session_id": 0, "preparation_hours": 1, "participation_hours": 2.5, "status": "OK",
                                "user_email": "claire.martin@exemple.fr", "submitted_by": "claire.martin@exemple.fr",
                                "validated_by": "ana.garcia@exemple.fr", "comment": "", "status_comment": ""}])
    with session_db() as db:
        r = importer(db, seeds)
        db.commit()
        assert (r.commissions, r.annees, r.evenements, r.responsables, r.heures) == (1, 1, 1, 1, 1)
        assert r.inconnus == {"antoine@exemple.fr"}
        assert db.get(ReglageHeures, "2030-2031").heures_dues == 12
        d = db.scalars(select(Declaration).where(Declaration.annee == "2030-2031")).one()
        assert d.total == 3.5 and d.statut == "valide"
        r2 = importer(db, seeds)  # relancé : rien n'est doublé
        assert (r2.commissions, r2.evenements, r2.heures) == (0, 0, 0)
    assert SituationHeures  # import utilisé


def test_espaces_commission_et_porteur(nav):
    """Comme dans la première version : la responsable de commission et la porteuse de projet ont leur espace."""
    a = parent(nav, "ana.garcia@exemple.fr")
    r = a.get("/parent")
    assert 'value="commission"' in r.text and 'value="porteur"' in r.text  # choix d'espace
    r = a.post("/compte/espace", {"espace": "commission"})
    assert r.url.path == "/heures/gestion" and "Heures à valider" in r.text and "Ma commission" in r.text
    assert "Eveniments Lucratifs" in a.get("/heures/mes-commissions").text
    # espace Commission : les événements de SA commission (le Loto), pas la Castanhada d'une autre commission
    r = a.get("/heures/gestion").text
    assert "Eveniments Lucratifs" in r and "Loto de Nadal" in r and "Castanhada" not in r
    assert "Claire Martin" not in a.get("/heures/a-valider").text  # ses heures de Castanhada ne concernent pas la commission
    # espace Porteur : ses projets (Castanhada et Loto), et les heures à valider sur ces projets
    a.post("/compte/espace", {"espace": "porteur"})
    r = a.get("/heures/gestion").text
    assert "Mes projets" in r and "Castanhada" in r and "Loto de Nadal" in r and "Nouvel événement" not in r
    assert "Claire Martin" in a.get("/heures/a-valider").text
    c = parent(nav, "claire.martin@exemple.fr")
    assert 'value="commission"' not in c.get("/parent").text
    assert c.post("/compte/espace", {"espace": "commission"}).url.path == "/parent"  # pas son espace


def test_fiche_personne_avec_tous_les_roles(nav):
    """La fiche d'une personne (Équipe) montre et règle aussi ses rôles d'heures associatives."""
    b = bureau(nav)
    r = b.get(f"/equipe/comptes/{ANA}")
    assert "Heures associatives" in r.text and "Loto de Nadal" in r.text  # porteuse
    b.post(f"/equipe/comptes/{CLAIRE}/commissions", {"responsable": ["7"]})
    with session_db() as db:
        assert db.get(MembreCommission, (7, CLAIRE)).responsable
    b.post(f"/equipe/comptes/{CLAIRE}/commissions", {})
    with session_db() as db:
        assert not db.get(MembreCommission, (7, CLAIRE)).responsable
    r = b.post(f"/equipe/comptes/{SOFIA}/commissions", {"responsable": ["2"]})
    assert "vous-même" in r.text  # personne ne se nomme soi-même
