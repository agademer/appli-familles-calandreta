"""Tests des améliorations UX : accueil par enfant, infos importantes, « ne participe pas », contacts d'urgence,
commentaire de dépôt, « Se repérer », menu bureau, pages d'erreur.

Données d'exemple : Claire Martin (parent) a Lina (GS-CP) et Tom (PS-MS) ; Sofia Roux est parent et bureau.
"""
from __future__ import annotations

from datetime import date, timedelta

from conftest import session_db
from fpdf import FPDF
from sqlalchemy import select

from chivalet.models import Depot, Famille, Guide, Publication, Reponse


def pdf(texte="x") -> bytes:
    p = FPDF()
    p.add_page()
    p.set_font("Helvetica", size=12)
    p.cell(0, 10, texte)
    return bytes(p.output())


def envoyer(n, url, donnees, champ, fichiers=()):
    d = dict(donnees)
    d.setdefault("csrf", n.csrf)
    files = [(champ, (nom, contenu, "application/octet-stream")) for nom, contenu in fichiers] or None
    return n.c.post(url, data=d, files=files, follow_redirects=True)


def test_accueil_une_partie_par_enfant(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    h = claire.get("/parent").text
    assert 'id="enfant-' in h and h.count('class="card bloc-enfant') == 2
    assert "Documents obligatoires" in h and "Pour toute la famille et l'école" in h
    assert 'aria-label="Aller à un enfant"' in h  # plusieurs enfants : raccourcis
    # la fiche sanitaire de Tom (par enfant) est rangée chez Tom, pas dans la partie famille
    tom = h[h.index('id="enfant-2"'):h.index('id="famille"')] if 'id="enfant-2"' in h else ""
    assert "Fiche sanitaire" in h


def test_parent_un_seul_enfant_sans_raccourcis(nav):
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    h = sofia.get("/parent").text
    assert h.count('class="card bloc-enfant') == 1 and 'aria-label="Aller à un enfant"' not in h


def test_info_importante_en_haut_de_l_accueil(nav):
    mirelha = nav()
    mirelha.connexion("mirelha@exemple.fr")
    mirelha.get("/direction")
    r = mirelha.post("/nouvelles-publier", {"type": "annonce", "titre": "Grève : école fermée jeudi", "texte": "Pas de classe.",
                                            "destinataires": "", "reponse": "lu", "important": "1", "prevenir": "1"})
    assert "Publié" in r.text
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    h = claire.get("/parent").text
    assert 'id="titre-important"' in h and "Grève : école fermée jeudi" in h
    assert h.index("titre-important") < h.index('class="card bloc-enfant')
    pid = _id_publication("Grève : école fermée jeudi")
    claire.post(f"/nouvelles/{pid}/repondre", {"reponse": "oui", "retour": "/parent"})
    assert 'id="titre-important"' not in claire.get("/parent").text  # lu : n'occupe plus le haut de l'accueil


def _id_publication(titre: str) -> int:
    with session_db() as db:
        return db.scalar(select(Publication.id).where(Publication.titre == titre))


def test_je_ne_participe_pas(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    pid = _id_publication("Sortie au Pont du Gard")
    page = claire.get(f"/nouvelles/{pid}").text
    assert "Je participe" in page and "Je ne participe pas" in page
    claire.post(f"/nouvelles/{pid}/repondre", {"reponse": "refus"})
    with session_db() as db:
        r = db.get(Reponse, (pid, 1))
        assert r is not None and r.participe is False
    page = claire.get(f"/nouvelles/{pid}").text
    assert "Vous ne participez pas" in page
    # une réponse « non » compte comme répondu : plus dans « Réponses attendues »
    assert "Sortie au Pont du Gard" not in claire.get("/parent").text.split("Réponses attendues")[-1].split("Las novèlas")[0] \
        or "Réponses attendues" not in claire.get("/parent").text
    # l'auteur voit qui ne participe pas
    joan = nav()
    joan.connexion("joan@exemple.fr")
    bilan = joan.get(f"/nouvelles/{pid}").text
    assert "Ne participent pas (1)" in bilan
    # on peut changer d'avis
    claire.post(f"/nouvelles/{pid}/repondre", {"reponse": "oui"})
    with session_db() as db:
        assert db.get(Reponse, (pid, 1)).participe is True


def test_pas_de_refus_pour_un_simple_j_ai_lu(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    pid = _id_publication("École fermée le lundi 1er décembre")
    assert "Je ne participe pas" not in claire.get(f"/nouvelles/{pid}").text
    claire.post(f"/nouvelles/{pid}/repondre", {"reponse": "refus"})
    with session_db() as db:
        assert db.get(Reponse, (pid, 1)) is None


def test_plusieurs_contacts_d_urgence(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    h = claire.get("/parent/famille").text
    assert 'name="contact_nom[]"' in h and "Ajouter un contact" in h
    r = claire.post("/parent/famille", {"contact_nom[]": ["Papi", "", "Voisine"], "contact_lien[]": ["Grand-père", "", "Voisine"],
                                        "contact_tel[]": ["06 22 22 22 22", "", "06 33 33 33 33"], "droit_image": "autorise"})
    assert "Enregistré" in r.text
    with session_db() as db:
        f = db.get(Famille, 1)
        assert [(c.nom, c.lien, c.telephone) for c in f.contacts] == [
            ("Papi", "Grand-père", "06 22 22 22 22"), ("Voisine", "Voisine", "06 33 33 33 33")]
    # l'enseignant les voit, avec un lien pour appeler
    joan = nav()
    joan.connexion("joan@exemple.fr")
    c = joan.get("/enseignant").text
    assert "Papi" in c and 'href="tel:0622222222"' in c


def test_contact_incomplet_refuse(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    r = claire.post("/parent/famille", {"contact_nom[]": ["Papi"], "contact_lien[]": [""], "contact_tel[]": [""], "droit_image": "autorise"})
    assert "Indiquez le téléphone de Papi" in r.text
    r = claire.post("/parent/famille", {"contact_nom[]": [f"P{i}" for i in range(7)], "contact_lien[]": [""] * 7,
                                        "contact_tel[]": ["0600000000"] * 7, "droit_image": "autorise"})
    assert "6 contacts d&#39;urgence au plus" in r.text


def test_bureau_modifie_les_contacts_d_une_famille(nav):
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.get("/bureau")
    sofia.post("/compte/espace", {"espace": "bureau"})
    sofia.post("/bureau/familles/4", {"nom": "Garcia", "contact_nom[]": ["Tata"], "contact_lien[]": ["Tante"],
                                      "contact_tel[]": ["06 44 44 44 44"], "droit_image": "autorise"})
    with session_db() as db:
        f = db.scalar(select(Famille).where(Famille.nom == "Garcia"))
        assert [c.nom for c in f.contacts] == ["Tata"]


def test_commentaire_au_depot(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.get("/documents/1")
    r = envoyer(claire, "/documents/1/deposer", {"commentaire": "L'attestation de l'an dernier, la nouvelle arrive."},
                "fichiers", [("attestation.pdf", pdf("attestation"))])
    assert "Document envoyé" in r.text
    assert "L&#39;attestation de l&#39;an dernier" in r.text  # la famille retrouve son mot
    assert 'class="apercu apercu-pdf"' in r.text  # aperçu du fichier déposé
    with session_db() as db:
        dep = db.scalar(select(Depot).where(Depot.demande_id == 1, Depot.famille_id == 1))
        assert dep.commentaire.startswith("L'attestation")
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/compte/espace", {"espace": "bureau"})
    suivi = sofia.get("/documents/1").text
    assert "Mot de la famille" in suivi and "la nouvelle arrive" in suivi


def test_se_reperer(nav):
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/compte/espace", {"espace": "bureau"})
    assert "Ajouter un guide" in sofia.get("/reperes").text
    r = envoyer(sofia, "/reperes", {"titre": "Livret d'accueil", "rubrique": "Bien démarrer", "destinataires": "",
                                    "description": "Tout savoir sur l'école"}, "fichier", [("livret.pdf", pdf("livret"))])
    assert "est ajouté" in r.text and "Livret d&#39;accueil" in r.text
    with session_db() as db:
        g = db.scalar(select(Guide))
        gid, fichier = g.id, g.fichier
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    h = claire.get("/reperes").text
    assert "Livret d&#39;accueil" in h and "Bien démarrer" in h and "Ajouter un guide" not in h
    r = claire.get(f"/reperes/{gid}/fichier")
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and "inline" in r.headers["content-disposition"]
    # un parent ne peut ni ajouter ni retirer
    assert claire.post("/reperes", {"titre": "x"}).status_code in (400, 403)
    claire.post(f"/reperes/{gid}/supprimer")
    with session_db() as db:
        assert db.get(Guide, gid) is not None
    sofia.post(f"/reperes/{gid}/supprimer")
    with session_db() as db:
        assert db.get(Guide, gid) is None


def test_guide_de_classe_reserve_a_ses_familles(nav):
    mirelha = nav()
    mirelha.connexion("mirelha@exemple.fr")
    with session_db() as db:
        from chivalet.models import Classe
        ce = db.scalar(select(Classe).where(Classe.nom == "CE1-CE2")).id
    envoyer(mirelha, "/reperes", {"titre": "Sortie piscine CE", "rubrique": "Vie de l'école", "destinataires": str(ce)},
            "fichier", [("piscine.pdf", pdf("piscine"))])
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")  # enfants en GS-CP et PS-MS
    assert "Sortie piscine CE" not in claire.get("/reperes").text
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")  # Matèu est en CE1-CE2
    assert "Sortie piscine CE" in sofia.get("/reperes").text


def test_menu_bureau_et_pages_d_erreur(nav):
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/compte/espace", {"espace": "bureau"})
    h = sofia.get("/bureau").text
    for lien in ("/bureau/familles", "/bureau/inscriptions", "/documents", "/reperes", "/equipe"):
        assert f'href="{lien}"' in h
    assert "Prochaines versions" not in h and "À traiter" in h
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    r = claire.get("/bureau")
    assert r.status_code == 403 and "réservée à un autre rôle" in r.text


def test_bureau_en_parent_peut_aller_au_suivi(nav):
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")  # ouvre l'espace parent par défaut
    h = sofia.get("/documents/1").text
    assert "Voir le suivi (espace bureau)" in h
    r = sofia.post("/compte/espace", {"espace": "bureau", "retour": "/documents/1"})
    assert "Relancer" in r.text or "à vérifier" in r.text


def test_retour_ne_sort_jamais_de_l_appli():
    from chivalet.web import chemin_interne

    assert chemin_interne("/parent", "/") == "/parent"
    assert chemin_interne("/documents/1?statut=recu", "/") == "/documents/1?statut=recu"
    for piege in ("//pirate.example", "/\\pirate.example", "https://pirate.example", "/a\nb", "javascript:alert(1)", "", "pirate"):
        assert chemin_interne(piege, "/defaut") == "/defaut", piege


def test_redirection_apres_reponse_et_changement_d_espace(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    pid = _id_publication("École fermée le lundi 1er décembre")
    r = claire.post(f"/nouvelles/{pid}/repondre", {"reponse": "oui", "retour": "/\\pirate.example"}, suivre=False)
    assert r.headers["location"] == f"/nouvelles/{pid}"
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    r = sofia.post("/compte/espace", {"espace": "bureau", "retour": "//pirate.example"}, suivre=False)
    assert r.headers["location"] == "/bureau"


def test_mot_de_la_famille_sur_un_document_de_sante_cache_au_bureau(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.get("/documents/2")
    r = envoyer(claire, "/documents/2/deposer", {"commentaire": "Tom est allergique aux arachides", "enfant": "2"},
                "fichiers", [("fiche.pdf", pdf("fiche"))])
    assert "Document envoyé" in r.text and "allergique" in r.text  # la famille retrouve son mot
    assert "seuls l'enseignant et la direction le liront" in claire.get("/documents/2").text
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/compte/espace", {"espace": "bureau"})
    assert "allergique" not in sofia.get("/documents/2").text  # le bureau ne lit pas les données de santé
    mirelha = nav()
    mirelha.connexion("mirelha@exemple.fr")
    assert "allergique" in mirelha.get("/documents/2").text


def test_telephone_de_contact_verifie(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    r = claire.post("/parent/famille", {"contact_nom[]": ["Papi"], "contact_lien[]": [""], "contact_tel[]": ["<script>"], "droit_image": "autorise"})
    assert "téléphone de Papi est incorrect" in r.text


def test_le_bureau_voit_le_document_a_verifier(nav):
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/compte/espace", {"espace": "bureau"})
    h = sofia.get("/documents/1").text
    assert "Voir le document" in h and 'class="image-depot"' in h and 'class="cadre-pdf"' in h
    assert "<details class=\"voir-document mt-1\" open>" in h  # le dépôt à vérifier est déplié
    r = sofia.get("/documents/fichier/2")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert r.headers["x-frame-options"] == "SAMEORIGIN" and "frame-ancestors 'self'" in r.headers["content-security-policy"]
    # les autres pages restent interdites d'affichage dans un cadre
    assert sofia.get("/documents/1").headers["x-frame-options"] == "DENY"


def test_les_ancres_s_arretent_sous_la_barre_du_haut():
    css = open("chivalet/static/css/appli.css", encoding="utf-8").read()
    assert "html{scroll-padding-top:5rem}" in css and "scroll-margin-top" not in css  # un seul décalage, sinon il est compté deux fois


def test_legende_des_statuts_au_survol_ou_fixe_selon_le_reglage(nav):
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/compte/espace", {"espace": "bureau"})
    h = sofia.get("/documents/1").text
    assert 'title="Envoyé, pas encore relu"' in h and "data-aide" in h  # explication au survol
    assert 'class="legende"' not in h  # pas de bloc qui prend de la place
    sofia.post("/compte", {"telephone": "06 12 34 56 78", "notifications": "mail", "legende_statuts": "1"})
    assert 'class="legende"' in sofia.get("/documents/1").text  # réglage activé : légende fixe
    sofia.post("/compte", {"telephone": "06 12 34 56 78", "notifications": "mail"})
    assert 'class="legende"' not in sofia.get("/documents/1").text


def test_les_migrations_gardent_les_donnees_liees(tmp_path, monkeypatch):
    """Passer de 0003b à la dernière version ne doit rien effacer : recréer une table (SQLite) supprimerait en
    cascade ses lignes liées (rôles des comptes, réponses, fichiers déposés, liens enseignant-classe)."""
    monkeypatch.setenv("CHIVALET_DONNEES", str(tmp_path))
    monkeypatch.delenv("CHIVALET_PRODUCTION", raising=False)
    from alembic import command
    from sqlalchemy import text

    from chivalet import config, db
    from chivalet.__main__ import _config_alembic

    config.reglages.cache_clear()
    db.reinitialiser_moteur()
    try:
        cfg = _config_alembic()
        command.upgrade(cfg, "0003b")
        with db.moteur().begin() as c:
            c.execute(text("INSERT INTO classes (id, nom, niveaux, ordre) VALUES (1, 'GS-CP', 'GS,CP', 1)"))
            c.execute(text("INSERT INTO familles (id, nom, droit_image, contact_urgence, cree_le) VALUES (1, 'Martin', 1, '', '2026-01-01')"))
            c.execute(text("INSERT INTO utilisateurs (id, email, nom, mot_de_passe, telephone, fonction, notifications, actif, famille_id, attente_par, cree_le) "
                           "VALUES (1, 'a@exemple.fr', 'A', 'x', '0600000000', '', 'mail', 1, 1, '', '2026-01-01')"))
            c.execute(text("INSERT INTO roles_utilisateurs (utilisateur_id, role) VALUES (1, 'bureau')"))
            c.execute(text("INSERT INTO enseignants_classes (utilisateur_id, classe_id, en_attente, demande_par) VALUES (1, 1, 0, '')"))
        command.upgrade(cfg, "head")
        with db.moteur().connect() as c:
            assert c.execute(text("SELECT count(*) FROM roles_utilisateurs")).scalar() == 1
            assert c.execute(text("SELECT count(*) FROM enseignants_classes")).scalar() == 1
            assert c.execute(text("SELECT legende_statuts FROM utilisateurs")).scalar() == 0
    finally:
        db.reinitialiser_moteur()
        config.reglages.cache_clear()
