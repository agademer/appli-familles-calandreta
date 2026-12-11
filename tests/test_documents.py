"""Tests du livrable 3 : documents.

Demandes d'exemple : 1 assurance (école, par famille, à vérifier) ; 2 fiche sanitaire (école, par enfant, SANTÉ) ;
3 autorisation de sortie (GS-CP, par enfant, sans vérification, date passée).
Dépôts : assurance Roux validée, Benali reçue (photo), Garcia à refaire ; fiche sanitaire de Lina Martin reçue ;
autorisation d'Iris Garcia rendue.
"""
from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta

from fpdf import FPDF
from pypdf import PdfReader
from sqlalchemy import select

from conftest import session_db

from chivalet.models import Demande, Depot, FichierDepot, Journal, Notification, Relance, Utilisateur


def pdf(texte="x") -> bytes:
    p = FPDF()
    p.add_page()
    p.set_font("Helvetica", size=12)
    p.cell(0, 10, texte)
    return bytes(p.output())


def envoyer(n, url, donnees, fichiers=()):
    d = dict(donnees)
    d.setdefault("csrf", n.csrf)
    files = [("fichiers", (nom, contenu, "application/octet-stream")) for nom, contenu in fichiers] or None
    return n.c.post(url, data=d, files=files, follow_redirects=True)


def fichier_de(famille_nom, demande_id):
    with session_db() as db:
        for dep in db.scalars(select(Depot).where(Depot.demande_id == demande_id)):
            if dep.famille.nom == famille_nom:
                return dep.fichiers[0].id
    raise AssertionError


def test_parent_depose_et_voit_son_statut(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    accueil = claire.get("/parent").text
    assert "Attestation d&#39;assurance scolaire" in accueil and "Déposer" in accueil
    claire.get("/documents/1")
    r = envoyer(claire, "/documents/1/deposer", {}, [("assurance.pdf", pdf())])
    assert "Document envoyé" in r.text and "À vérifier" in r.text
    # un faux fichier est refusé, sans dépôt fantôme
    r = envoyer(claire, "/documents/2/deposer", {"enfant": "2"}, [("fiche.pdf", b"<script>pas un pdf</script>")])
    assert "ni un PDF ni une photo lisible" in r.text
    with session_db() as db:
        assert not db.scalar(select(Depot).where(Depot.demande_id == 2, Depot.enfant_id == 2))


def test_parent_ne_depose_pas_pour_une_autre_famille(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.get("/documents/1")
    r = envoyer(claire, "/documents/1/deposer", {"famille": "2"}, [("a.pdf", pdf())])
    assert "que pour votre famille" in r.text
    # ni pour un enfant d'une autre famille
    r = envoyer(claire, "/documents/2/deposer", {"enfant": "3"}, [("a.pdf", pdf())])
    assert "ne concerne pas" in r.text
    # ni une demande d'une autre classe (Lucia : Inès sans classe → aucune demande)
    lucia = nav()
    lucia.connexion("lucia.lopez@exemple.fr")
    assert lucia.get("/documents/1").status_code == 404


def test_fichiers_proteges(nav):
    benali = fichier_de("Benali", 1)
    sante_lina = fichier_de("Martin", 2)
    # la famille ouvre le sien, pas celui des autres
    karim = nav()
    karim.connexion("karim.benali@exemple.fr")
    assert karim.get(f"/documents/fichier/{benali}").status_code == 200
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert claire.get(f"/documents/fichier/{benali}").status_code == 404
    assert claire.get(f"/documents/fichier/{sante_lina}").status_code == 200
    # santé : pas le bureau (Sofia), oui la direction, oui l'enseignant de la classe de Lina (Joan), pas Marie
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    assert sofia.get(f"/documents/fichier/{benali}").status_code == 200
    assert sofia.get(f"/documents/fichier/{sante_lina}").status_code == 404
    mirelha = nav()
    mirelha.connexion("mirelha@exemple.fr")
    assert mirelha.get(f"/documents/fichier/{sante_lina}").status_code == 200
    joan = nav()
    joan.connexion("joan@exemple.fr")
    assert joan.get(f"/documents/fichier/{sante_lina}").status_code == 200
    assert joan.get(f"/documents/fichier/{benali}").status_code == 404  # assurance école : pas sa classe
    marie = nav()
    marie.connexion("marie@exemple.fr")
    assert marie.get(f"/documents/fichier/{sante_lina}").status_code == 404
    with session_db() as db:  # ouverture d'un document de santé enregistrée
        assert db.scalar(select(Journal).where(Journal.action == "document de santé ouvert", Journal.qui == "Joan Vidal"))
    # sans connexion
    assert nav().get(f"/documents/fichier/{benali}", follow_redirects=False).status_code == 303


def test_enseignant_ne_voit_que_ses_eleves_dans_la_fiche_sanitaire(nav):
    joan = nav()  # GS-CP : Lina, Iris
    joan.connexion("joan@exemple.fr")
    page = joan.get("/documents/2").text
    assert "Lina Martin" in page and "Iris Garcia" in page
    assert "Tom Martin" not in page and "Matèu" not in page  # frère en PS-MS, autre classe
    assert joan.get("/documents/1").status_code == 404  # assurance école (pas santé, pas sa classe)


def test_bureau_ne_valide_pas_la_sante(nav):
    with session_db() as db:
        dep = db.scalar(select(Depot).where(Depot.demande_id == 2))
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/compte/espace", {"espace": "bureau"})
    r = sofia.post(f"/documents/depot/{dep.id}/traiter", {"action": "valider"})
    assert "ne pouvez pas valider" in r.text
    joan = nav()
    joan.connexion("joan@exemple.fr")
    joan.get("/documents/2")
    joan.post(f"/documents/depot/{dep.id}/traiter", {"action": "valider"})
    with session_db() as db:
        assert db.get(Depot, dep.id).statut == "valide"


def test_a_refaire_previent_la_famille(nav):
    with session_db() as db:
        dep = db.scalar(select(Depot).join(Depot.famille).where(Depot.demande_id == 1, Depot.statut == "recu"))
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/compte/espace", {"espace": "bureau"})
    r = sofia.post(f"/documents/depot/{dep.id}/traiter", {"action": "refaire", "motif": ""})
    assert "Expliquez" in r.text
    sofia.post(f"/documents/depot/{dep.id}/traiter", {"action": "refaire", "motif": "Photo floue"})
    with session_db() as db:
        assert db.get(Depot, dep.id).statut == "refaire"
        karim = db.scalar(select(Utilisateur).where(Utilisateur.email == "karim.benali@exemple.fr"))
        assert db.scalar(select(Notification).where(Notification.utilisateur_id == karim.id,
                                                    Notification.titre.like("Document à refaire%")))


def test_parent_ne_valide_pas(nav):
    with session_db() as db:
        dep = db.scalar(select(Depot).where(Depot.demande_id == 1, Depot.statut == "recu"))
    ana = nav()
    ana.connexion("ana.garcia@exemple.fr")
    ana.get("/parent")
    r = ana.post(f"/documents/depot/{dep.id}/traiter", {"action": "valider"})
    assert "ne pouvez pas valider" in r.text


def test_nouvelle_demande_et_droits_de_creation(nav):
    joan = nav()
    joan.connexion("joan@exemple.fr")
    joan.get("/documents/nouvelle")
    jour = (date.today() + timedelta(days=9)).isoformat()
    r = envoyer(joan, "/documents/nouvelle", {"titre": "Pour l'école", "date_limite": jour, "destinataires": "ecole", "rappel_jours": "3"})
    assert r.status_code == 400 and "ces destinataires" in r.text
    r = envoyer(joan, "/documents/nouvelle", {"titre": "Cahier de liaison signé", "date_limite": jour,
                                               "destinataires": "classe-2", "rappel_jours": "0", "par": "enfant",
                                               "validation": "1", "prevenir": "1"})
    assert "Demande créée" in r.text
    with session_db() as db:
        d = db.scalar(select(Demande).where(Demande.titre == "Cahier de liaison signé"))
        dest = {db.get(Utilisateur, n.utilisateur_id).email for n in db.scalars(
            select(Notification).where(Notification.titre.like("Document demandé : Cahier%")))}
    assert dest == {"claire.martin@exemple.fr", "ana.garcia@exemple.fr"} and d.classe_id == 2
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert claire.get("/documents/nouvelle").status_code == 403


def test_quelques_familles(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    b.get("/documents/nouvelle")
    jour = (date.today() + timedelta(days=9)).isoformat()
    r = envoyer(b, "/documents/nouvelle", {"titre": "Justificatif de quotient familial", "date_limite": jour,
                                            "destinataires": "familles", "familles": ["1", "3"], "rappel_jours": "0"})
    assert "Demande créée" in r.text
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert "quotient familial" in claire.get("/documents").text
    ana = nav()
    ana.connexion("ana.garcia@exemple.fr")
    assert "quotient familial" not in ana.get("/documents").text


def test_relance_et_rappel_automatique(nav):
    from chivalet import documents as doc
    from chivalet.db import nouvelle_session

    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    r = b.post("/documents/1/relancer")
    assert "Relance envoyée à 2 famille(s)" in r.text  # Martin (attente) et Garcia (à refaire)
    # rappel automatique : J-3 pour l'assurance (date limite dans 10 jours)
    with nouvelle_session() as db:
        d = db.get(Demande, 1)
        jour = d.date_limite - timedelta(days=3)
        assert doc.rappels_du_jour(db, jour) == 2
        db.commit()
        assert doc.rappels_du_jour(db, jour) == 0  # pas deux fois
        assert db.scalar(select(Relance).where(Relance.demande_id == 1, Relance.automatique.is_(True)))


def test_zip_et_pdf(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    r = b.get("/documents/1/zip")
    assert r.status_code == 200
    noms = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert len(noms) == 3 and any("Benali" in n for n in noms)
    # santé : le bureau n'obtient aucun fichier
    r = b.get("/documents/2/zip")
    assert zipfile.ZipFile(io.BytesIO(r.content)).namelist() == []
    r = b.get("/documents/1/pdf")
    assert r.headers["content-type"] == "application/pdf"
    lecteur = PdfReader(io.BytesIO(r.content))
    texte = lecteur.pages[0].extract_text()
    assert "Manquants (2)" in texte and "Martin" in texte  # page de garde (Martin, Garcia à refaire)
    assert len(lecteur.pages) == 4  # garde + 3 documents d'une page
    assert "Benali" in "".join(p.extract_text() for p in lecteur.pages[1:])  # bandeau ou titre


def test_archive_papier(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    b.post("/documents/1/archiver")
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.get("/documents/1")
    envoyer(claire, "/documents/1/deposer", {}, [("assurance.pdf", pdf())])
    assert "1 arrivé depuis" in b.get("/documents/1").text


def test_supprimer_demande_efface_les_fichiers(nav, tmp_path):
    with session_db() as db:
        noms = [f.fichier for f in db.scalars(select(FichierDepot).join(Depot).where(Depot.demande_id == 1))]
    assert all((tmp_path / "fichiers" / "depots" / n).is_file() for n in noms)
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    r = b.post("/documents/1/supprimer", {"confirmation": "non"})
    assert "SUPPRIMER" in r.text
    b.post("/documents/1/supprimer", {"confirmation": "supprimer"})
    assert not any((tmp_path / "fichiers" / "depots" / n).is_file() for n in noms)


def test_tableau_et_retard(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    page = b.get("/documents-tableau").text
    assert "Fiche sanitaire" in page and "Benali" in page
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert "En retard" in claire.get("/parent").text  # autorisation de sortie de Lina : date passée


def test_document_par_parent(nav):
    """Demande 7 de l'issue #3 : un document par parent (fiche d'adhésion à l'association…)."""
    from chivalet.models import Famille

    with session_db() as db:
        claire = db.scalar(select(Utilisateur).where(Utilisateur.email == "claire.martin@exemple.fr"))
        pierre = Utilisateur(email="pierre.martin@exemple.fr", nom="Pierre Martin", mot_de_passe=claire.mot_de_passe,
                             famille_id=claire.famille_id, actif=True, telephone="06 22 33 44 55")
        db.add(pierre)
        db.commit()
        fid, cid, pid = claire.famille_id, claire.id, pierre.id
    bureau = nav()
    bureau.connexion("sofia.roux@exemple.fr")
    bureau.post("/compte/espace", {"espace": "bureau"})
    assert 'value="parent"' in bureau.get("/documents/nouvelle").text
    jour = (date.today() + timedelta(days=9)).isoformat()
    # la santé ne se demande pas par parent
    r = envoyer(bureau, "/documents/nouvelle", {"titre": "Fiche santé parent", "date_limite": jour, "destinataires": "familles",
                                                "familles": [str(fid)], "rappel_jours": "0", "par": "parent", "sante": "1"})
    assert r.status_code == 400 and "par enfant" in r.text
    r = envoyer(bureau, "/documents/nouvelle", {"titre": "Fiche d'adhésion", "date_limite": jour, "destinataires": "familles",
                                                "familles": [str(fid)], "rappel_jours": "0", "par": "parent", "validation": "1"})
    assert "Demande créée" in r.text
    with session_db() as db:
        d = db.scalar(select(Demande).where(Demande.titre == "Fiche d'adhésion"))
        assert d.par_parent and not d.par_enfant
        did = d.id
    suivi = bureau.get(f"/documents/{did}").text
    assert "Claire Martin (famille Martin)" in suivi and "Pierre Martin (famille Martin)" in suivi and "un par parent" in suivi
    # Claire rend la sienne, puis celle de Pierre (même famille)
    c = nav()
    c.connexion("claire.martin@exemple.fr")
    page = c.get(f"/documents/{did}").text
    assert "Claire Martin" in page and "Pierre Martin" in page
    envoyer(c, f"/documents/{did}/deposer", {"parent": str(cid)}, [("adhesion.pdf", pdf())])
    envoyer(c, f"/documents/{did}/deposer", {"parent": str(pid)}, [("adhesion-pierre.pdf", pdf())])
    with session_db() as db:
        deps = {x.parent_id: x for x in db.scalars(select(Depot).where(Depot.demande_id == did))}
        assert set(deps) == {cid, pid} and all(x.statut == "recu" and x.enfant_id is None for x in deps.values())
        dep_pierre = deps[pid].id
    # un parent d'une autre famille ne peut pas déposer pour Pierre
    a = nav()
    a.connexion("ana.garcia@exemple.fr")
    r = envoyer(a, f"/documents/{did}/deposer", {"parent": str(pid)}, [("x.pdf", pdf())])
    assert r.status_code in (400, 403, 404)
    # à refaire : le message dit pour qui
    envoyer(bureau, f"/documents/depot/{dep_pierre}/traiter", {"action": "refaire", "motif": "Pas signée"})
    with session_db() as db:
        n = db.scalar(select(Notification).where(Notification.titre == "Document à refaire : Fiche d'adhésion"))
        assert "(celui de Pierre Martin)" in n.texte
        assert db.get(Famille, fid) is not None
    # tableau familles × demandes : une pastille par parent
    tableau = bureau.get("/documents-tableau").text
    assert "Pierre Martin" in tableau


def test_fichiers_de_sante_effaces_en_fin_d_annee(nav):
    """Demande 8 de l'issue #3 : à partir du 1er août, les fichiers des demandes « santé » des années passées sont
    effacés automatiquement (disque et base) ; la demande et l'état des dépôts restent ; les autres documents aussi."""
    from chivalet import documents as doc
    from chivalet import fichiers
    from chivalet.models import annee_scolaire

    with session_db() as db:
        sante = db.get(Demande, 2)
        assert sante.sante and sante.depots and sante.depots[0].fichiers
        annee = sante.annee
        debut = int(annee[:4])
        noms = [f.fichier for dep in sante.depots for f in dep.fichiers]
        assert all(fichiers.chemin("depots", n).exists() for n in noms)
        autres = [f.fichier for dep in db.get(Demande, 1).depots for f in dep.fichiers]
        # le 31 juillet : rien
        assert doc.effacer_sante_annees_passees(db, date(debut + 1, 7, 31)) == []
        assert annee_scolaire(date(debut + 1, 8, 1)) != annee
        # le 1er août : les fichiers de santé de l'année finie
        a_effacer = doc.effacer_sante_annees_passees(db, date(debut + 1, 8, 1))
        db.commit()
        assert sorted(a_effacer) == sorted(noms)
    for n in a_effacer:
        fichiers.supprimer("depots", n)
    with session_db() as db:
        sante = db.get(Demande, 2)
        assert sante.depots and all(not dep.fichiers for dep in sante.depots)  # l'état reste, plus de fichier
        assert not db.scalars(select(FichierDepot).where(FichierDepot.fichier.in_(noms))).all()
        assert all(f.fichier in autres for dep in db.get(Demande, 1).depots for f in dep.fichiers)
        j = db.scalar(select(Journal).where(Journal.action == "santé effacée (fin d'année)"))
        assert j is not None and j.qui == "Appli"
        # une seconde fois : plus rien à faire
        assert doc.effacer_sante_annees_passees(db, date(debut + 1, 8, 2)) == []
    assert not any(fichiers.chemin("depots", n).exists() for n in noms)
    assert all(fichiers.chemin("depots", n).exists() for n in autres)
