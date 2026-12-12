"""Tests du livrable 2 : publications, photos, réponses, agenda, cloche.

Publications d'exemple : 1 AG (école, événement, « Je participe ») ; 2 école fermée (annonce, « J'ai lu ») ;
3 atelier castanhas (vie de classe GS-CP) ; 4 sortie Pont du Gard (événement GS-CP).
"""
from __future__ import annotations

import io
from datetime import date, timedelta

from PIL import Image
from sqlalchemy import select

from conftest import session_db

from chivalet.models import Notification, Photo, Publication, Reponse, Utilisateur


def photo_jpeg(gps: bool = True) -> bytes:
    img = Image.new("RGB", (3000, 2000), (200, 80, 60))
    b = io.BytesIO()
    exif = Image.Exif()
    if gps:
        exif[0x010F] = "Appareil espion"  # Make
    img.save(b, "JPEG", exif=exif.tobytes())
    return b.getvalue()


def publier(n, donnees, photos=None):
    """Envoi du formulaire de publication (multipart)."""
    d = dict(donnees)
    d.setdefault("csrf", n.csrf)
    files = [("photos", (nom, contenu, "image/jpeg")) for nom, contenu in (photos or [])]
    r = n.c.post("/nouvelles-publier", data=d, files=files or None, follow_redirects=True)
    return r


def test_parent_voit_l_ecole_et_ses_classes_seulement(nav):
    claire = nav()  # Lina en GS-CP, Tom en PS-MS
    claire.connexion("claire.martin@exemple.fr")
    page = claire.get("/nouvelles").text
    assert "Assemblée générale" in page and "Atelier castanhas" in page
    sofia = nav()  # Matèu en CE1-CE2
    sofia.connexion("sofia.roux@exemple.fr")
    page = sofia.get("/nouvelles").text  # espace parent par défaut
    assert "Assemblée générale" in page and "Atelier castanhas" not in page
    assert sofia.get("/nouvelles/3").status_code == 404 or "Atelier" in sofia.get("/nouvelles/3").text  # bureau voit tout
    ana = nav()
    ana.connexion("ana.garcia@exemple.fr")  # Iris en GS-CP
    assert ana.get("/nouvelles/3").status_code == 200
    lucia = nav()
    lucia.connexion("lucia.lopez@exemple.fr")  # Inès sans classe
    assert lucia.get("/nouvelles/3").status_code == 404
    assert "Atelier castanhas" not in lucia.get("/nouvelles").text


def test_enseignant_publie_seulement_pour_sa_classe(nav):
    joan = nav()
    joan.connexion("joan@exemple.fr")
    joan.get("/nouvelles-publier")
    r = publier(joan, {"type": "annonce", "titre": "Pour toute l'école", "destinataires": "", "reponse": "aucune"})
    assert r.status_code == 400 and "ces destinataires" in r.text
    r = publier(joan, {"type": "annonce", "titre": "Pour les CE", "destinataires": "3", "reponse": "aucune"})
    assert r.status_code == 400
    r = publier(joan, {"type": "classe", "titre": "Peinture", "destinataires": "2", "reponse": "aucune", "prevenir": "1"})
    assert "Publié" in r.text
    # les parents de la GS-CP sont prévenus, pas les autres
    with session_db() as db:
        dest = {n.utilisateur_id for n in db.scalars(select(Notification).where(Notification.titre.like("%Peinture%")))}
        emails = {db.get(Utilisateur, i).email for i in dest}
    assert emails == {"claire.martin@exemple.fr", "ana.garcia@exemple.fr"}


def test_parent_ne_publie_pas(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert claire.get("/nouvelles-publier").status_code == 403
    r = publier(claire, {"type": "annonce", "titre": "Pirate", "destinataires": "", "reponse": "aucune"})
    assert r.status_code == 400 and "ne pouvez pas publier" in r.text


def test_evenement_sans_date_refuse_et_agenda(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    b.get("/nouvelles-publier")
    r = publier(b, {"type": "evenement", "titre": "Kermesse", "destinataires": "", "reponse": "participe"})
    assert r.status_code == 400 and "besoin d&#39;une date" in r.text
    jour = (date.today() + timedelta(days=5)).isoformat()
    r = publier(b, {"type": "evenement", "titre": "Kermesse", "destinataires": "", "reponse": "participe",
                    "date_evenement": jour, "heure": "15 h", "lieu": "Cour"})
    assert "Publié" in r.text
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    agenda = claire.get("/agenda").text
    assert agenda.index("Kermesse") < agenda.index("Assemblée générale")  # dans l'ordre des dates


def test_reponses_et_bilan(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.get("/nouvelles/1")
    claire.post("/nouvelles/1/repondre", {"reponse": "oui"})
    with session_db() as db:
        assert db.get(Reponse, (1, 1)) is not None
    assert "Vous participez" in claire.get("/nouvelles/1").text
    claire.post("/nouvelles/1/repondre", {"reponse": "non"})
    with session_db() as db:
        assert db.get(Reponse, (1, 1)) is None
    # une famille ne répond pas à une publication d'une autre classe (Sofia : CE1-CE2 ; publication 4 : GS-CP)
    sofia = nav()
    sofia.connexion("sofia.roux@exemple.fr")
    sofia.post("/nouvelles/4/repondre", {"reponse": "oui"})
    with session_db() as db:
        assert db.get(Reponse, (4, 2)) is None
    # bilan visible de l'auteur et du bureau, pas des parents
    assert "Pas encore répondu" in sofia.get("/nouvelles/1").text
    assert "Pas encore répondu" not in claire.get("/nouvelles/1").text


def test_auteur_modifie_mais_pas_un_autre_enseignant(nav):
    marie = nav()
    marie.connexion("marie@exemple.fr")
    assert marie.get("/nouvelles/3/modifier").status_code == 404  # elle ne voit même pas la publication de la GS-CP
    joan = nav()
    joan.connexion("joan@exemple.fr")
    joan.get("/nouvelles/3/modifier")
    r = joan.c.post("/nouvelles/3/modifier", data={"csrf": joan.csrf, "type": "classe", "titre": "Atelier castanhas (suite)",
                                                    "texte": "x", "reponse": "aucune", "destinataires": ""}, follow_redirects=True)
    assert "Modifications enregistrées" in r.text
    with session_db() as db:
        p = db.get(Publication, 3)
        assert p.titre == "Atelier castanhas (suite)" and p.classe_id == 2  # destinataires inchangés


def test_photos_reduites_sans_metadonnees_et_protegees(nav):
    joan = nav()
    joan.connexion("joan@exemple.fr")
    joan.get("/nouvelles-publier")
    r = publier(joan, {"type": "classe", "titre": "Photos", "destinataires": "2", "reponse": "aucune"},
                [("a.jpg", photo_jpeg()), ("b.jpg", photo_jpeg())])
    assert "Publié" in r.text
    with session_db() as db:
        ph = db.scalars(select(Photo).order_by(Photo.id)).first()
        assert max(ph.largeur, ph.hauteur) == 1600
    img = joan.get(f"/photos/{ph.id}")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert not Image.open(io.BytesIO(img.content)).getexif()  # plus de métadonnées
    # visible des familles de la classe, pas des autres, ni sans connexion
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert claire.get(f"/photos/{ph.id}").status_code == 200
    marie = nav()
    marie.connexion("marie@exemple.fr")
    assert marie.get(f"/photos/{ph.id}").status_code == 404
    assert nav().get(f"/photos/{ph.id}", follow_redirects=False).status_code == 303
    # rappel du droit à l'image pour l'auteur (Garcia n'a pas… : exemple « autorise » partout → on vérifie qu'un refus apparaît)
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/familles/4", {"nom": "Garcia", "contact_urgence": "", "droit_image": "refuse"})
    pid = ph.publication_id
    assert "Iris Garcia (refus)" in joan.get(f"/nouvelles/{pid}").text


def test_fichier_qui_n_est_pas_une_photo(nav):
    joan = nav()
    joan.connexion("joan@exemple.fr")
    joan.get("/nouvelles-publier")
    r = publier(joan, {"type": "classe", "titre": "Piège", "destinataires": "2", "reponse": "aucune"},
                [("piege.jpg", b"<script>alert(1)</script>")])
    assert r.status_code == 400 and "pas une photo lisible" in r.text
    with session_db() as db:
        assert not db.scalar(select(Publication).where(Publication.titre == "Piège"))


def test_supprimer_efface_les_photos(nav, tmp_path):
    joan = nav()
    joan.connexion("joan@exemple.fr")
    joan.get("/nouvelles-publier")
    publier(joan, {"type": "classe", "titre": "À effacer", "destinataires": "2", "reponse": "aucune"}, [("a.jpg", photo_jpeg(False))])
    with session_db() as db:
        p = db.scalar(select(Publication).where(Publication.titre == "À effacer"))
        fichier = p.photos[0].fichier
    chemin = tmp_path / "fichiers" / "photos" / fichier
    assert chemin.is_file()
    joan.post(f"/nouvelles/{p.id}/supprimer")
    assert not chemin.is_file()


def test_cloche(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    b.get("/nouvelles-publier")
    publier(b, {"type": "annonce", "titre": "Info cloche", "destinataires": "", "reponse": "aucune", "prevenir": "1"})
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    assert 'class="compteur"' in claire.get("/parent").text
    page = claire.get("/notifications").text
    assert "Nouvelle annonce : Info cloche" in page
    assert 'class="compteur"' not in claire.get("/parent").text  # lues


def test_compte_en_attente_ne_voit_rien(nav):
    from conftest import dernier_lien

    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/familles/1/inviter", {"email": "attente@exemple.fr"})
    lien = dernier_lien("/invitation/")
    x = nav()
    x.post(lien, {"nom": "En Attente", "mot_de_passe": "une phrase solide", "mot_de_passe2": "une phrase solide", "rgpd": "1", "telephone": "06 12 34 56 78"})
    assert x.get("/nouvelles").status_code == 403
    assert x.get("/nouvelles/1").status_code == 403


def test_reponse_ok_disponible(nav):
    """Demande 1 de l'issue #3 : l'option « Je suis ok/disponible » ajoutée par Antoine (commit 3c48251)."""
    from chivalet.models import REPONSES

    assert REPONSES["dispo"] == "« Je suis ok/disponible »"
    karim = nav()
    karim.connexion("karim.benali@exemple.fr")
    assert "Je suis ok/disponible" in karim.get("/nouvelles-publier").text  # proposée dans le formulaire
    publier(karim, {"type": "annonce", "titre": "Qui peut tenir la buvette samedi ?", "texte": "Deux personnes suffisent.",
                    "destinataires": "ecole", "reponse": "dispo"})
    with session_db() as db:
        pub = db.scalar(select(Publication).where(Publication.titre == "Qui peut tenir la buvette samedi ?"))
        assert pub.reponse == "dispo"
        pid = pub.id
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    # dans « À faire » de l'accueil, avec le bon libellé
    accueil = claire.get("/parent").text
    assert "Merci de confirmer si vous êtes ok/disponible" in accueil and "Je suis ok/disponible" in accueil
    claire.post(f"/nouvelles/{pid}/repondre", {"reponse": "oui"})
    page = claire.get(f"/nouvelles/{pid}").text
    assert "Ok/Disponible" in page and "Annuler" in page
    assert "Merci de confirmer si vous êtes ok/disponible" not in claire.get("/parent").text
    # l'auteur voit qui est disponible, avec le bon titre de colonne
    bilan = karim.get(f"/nouvelles/{pid}").text
    assert "Sont Ok/Disponibles" in bilan and "Martin" in bilan
    # on peut annuler sa disponibilité, comme « Je participe »
    claire.post(f"/nouvelles/{pid}/repondre", {"reponse": "non"})
    with session_db() as db:
        assert db.get(Reponse, (pid, 1)) is None
    assert "Je suis ok/disponible" in claire.get(f"/nouvelles/{pid}").text


def test_reponses_existantes_inchangees(nav):
    """Régression : « J'ai lu » n'a pas de bouton « Annuler » ; « Je participe » garde ses libellés."""
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.post("/nouvelles/2/repondre", {"reponse": "oui"})
    page = claire.get("/nouvelles/2").text
    assert "Lu" in page and "Annuler" not in page and "Ok/Disponible" not in page
    claire.post("/nouvelles/1/repondre", {"reponse": "oui"})
    page = claire.get("/nouvelles/1").text
    assert "Vous participez" in page and "Ok/Disponible" not in page
    karim = nav()
    karim.connexion("karim.benali@exemple.fr")
    assert "Participent" in karim.get("/nouvelles/1").text


def test_liens_cliquables_dans_les_notifications(nav):
    """Demande 5 de l'issue #3 : les adresses web des notifications sont cliquables (nouvel onglet), sans ouvrir la porte
    au HTML : le reste du texte est échappé."""
    from chivalet.web import liens

    html = str(liens("Voir https://exemple.fr/doc?a=1&b=2. Et <script>alert(1)</script> javascript:alert(2)"))
    assert '<a href="https://exemple.fr/doc?a=1&amp;b=2" target="_blank" rel="noopener noreferrer">' in html
    assert "</a>. Et" in html  # le point final reste hors du lien
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert 'href="javascript' not in html
    with session_db() as db:
        claire = db.scalar(select(Utilisateur).where(Utilisateur.email == "claire.martin@exemple.fr"))
        db.add(Notification(utilisateur_id=claire.id, type="info", titre="Lien", texte="Formulaire : https://www.helloasso.com/x"))
        db.commit()
    c = nav()
    c.connexion("claire.martin@exemple.fr")
    page = c.get("/notifications").text
    assert '<a href="https://www.helloasso.com/x" target="_blank" rel="noopener noreferrer">' in page


def test_mise_en_forme_nettoyee():
    """Demande 3 de l'issue #3 : sous-ensemble de HTML permis, tout le reste retiré (XSS)."""
    from chivalet.mise_en_forme import depuis_texte, nettoyer, texte_brut

    propre = nettoyer('<p>Venez <b>nombreux</b>, <em>vraiment</em> !</p><ul><li>pain</li></ul>'
                      '<a href="https://exemple.fr">le site</a>')
    assert "<b>nombreux</b>" in propre and "<em>vraiment</em>" in propre and "<li>pain</li>" in propre
    assert '<a href="https://exemple.fr" target="_blank" rel="noopener noreferrer nofollow">le site</a>' in propre
    for attaque in ('<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '<a href="javascript:alert(1)">x</a>',
                    '<p onclick="alert(1)">x</p>', '<iframe src="https://mal.example"></iframe>',
                    '<p style="background:url(javascript:alert(1))">x</p>', '<svg onload=alert(1)>', '<a href="data:text/html,x">x</a>'):
        sortie = nettoyer(attaque)
        for interdit in ("<script", "onerror", "javascript:", "onclick", "<iframe", "style=", "<svg", "<img", "data:"):
            assert interdit not in sortie, (attaque, sortie)
    assert depuis_texte("Bonjour,\nà demain.\n\nVoir https://exemple.fr.") == \
        '<p>Bonjour,<br>à demain.</p><p>Voir <a href="https://exemple.fr" target="_blank" rel="noopener noreferrer nofollow">https://exemple.fr</a>.</p>'
    assert depuis_texte("a <b> c") == "<p>a &lt;b&gt; c</p>"  # un texte brut n'est jamais du HTML
    assert texte_brut('<p>Un <b>gras</b></p><ul><li>pain</li></ul><p><a href="https://x.fr">site</a></p>') == \
        "Un gras\n\n• pain\n\nsite (https://x.fr)"


def test_publication_mise_en_forme(nav):
    karim = nav()
    karim.connexion("karim.benali@exemple.fr")
    page = karim.get("/nouvelles-publier").text
    assert "data-editeur" in page and 'aria-label="Gras"' in page
    r = publier(karim, {"type": "annonce", "titre": "Kermesse", "destinataires": "ecole", "reponse": "aucune", "format": "html",
                        "prevenir": "1",
                        "texte": '<p>Apportez <strong>un gâteau</strong> :</p><ul><li>sucré</li></ul>'
                                 '<p><a href="https://exemple.fr/k">inscription</a><script>alert(1)</script></p>'})
    assert r.status_code == 200
    with session_db() as db:
        pub = db.scalar(select(Publication).where(Publication.titre == "Kermesse"))
        assert "<strong>un gâteau</strong>" in pub.texte and "<script" not in pub.texte
        pid = pub.id
        # le mail et la cloche reçoivent du texte brut
        n = db.scalar(select(Notification).where(Notification.titre.contains("Kermesse")))
        assert "<" not in n.texte and "un gâteau" in n.texte and "inscription (https://exemple.fr/k)" in n.texte
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    detail = claire.get(f"/nouvelles/{pid}").text
    assert "<strong>un gâteau</strong>" in detail and 'target="_blank"' in detail and "alert(1)" not in detail
    # dans la liste, un aperçu sans balises
    liste = claire.get("/nouvelles").text
    assert "Apportez un gâteau" in liste
    # sans JavaScript (pas de format=html) : le texte est pris tel quel, jamais comme du HTML
    publier(karim, {"type": "annonce", "titre": "Sans JS", "destinataires": "ecole", "reponse": "aucune",
                    "texte": "Ligne 1\n<b>pas gras</b>"})
    with session_db() as db:
        assert db.scalar(select(Publication).where(Publication.titre == "Sans JS")).texte == "<p>Ligne 1<br>&lt;b&gt;pas gras&lt;/b&gt;</p>"


def test_migration_des_anciens_textes():
    """Les publications enregistrées avant la mise en forme (texte brut) deviennent du HTML équivalent."""
    import importlib.util
    import pathlib

    chemin = pathlib.Path(__file__).parents[1] / "chivalet/migrations/versions/0003a_publications_html.py"
    spec = importlib.util.spec_from_file_location("m0003a", chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.revision == "0003a" and m.down_revision == "0003"
    from sqlalchemy import create_engine, text
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    moteur = create_engine("sqlite://")
    with moteur.begin() as conn:
        conn.execute(text("CREATE TABLE publications (id INTEGER PRIMARY KEY, texte TEXT)"))
        conn.execute(text("INSERT INTO publications VALUES (1, 'Bonjour\nà tous'), (2, '<p>déjà</p>'), (3, '')"))
        ops = Operations(MigrationContext.configure(conn))
        m.op._proxy = ops
        m.upgrade()
        lignes = dict(conn.execute(text("SELECT id, texte FROM publications")).all())
    assert lignes == {1: "<p>Bonjour<br>à tous</p>", 2: "<p>déjà</p>", 3: ""}


def test_modifier_garde_la_mise_en_forme(nav):
    """L'éditeur de « Modifier » reçoit le HTML de la publication (pas du HTML échappé), et le champ de secours le texte."""
    karim = nav()
    karim.connexion("karim.benali@exemple.fr")
    page = karim.get("/nouvelles/1/modifier").text
    zone = page.split('class="form-control texte-riche editeur-zone"')[1].split("</div>")[0]
    assert "<p>Au programme" in zone and "<br>Un goûter" in zone and "&lt;p&gt;" not in zone
    secours = page.split('name="texte"')[1].split("</textarea>")[0]
    assert "Au programme" in secours and "&lt;p&gt;" not in secours and "<p>" not in secours
    karim.post("/nouvelles/1/modifier", {"titre": "AG", "type": "evenement", "date_evenement": "2030-01-01",
                                        "reponse": "participe", "format": "html",
                                        "texte": "<div>Première ligne</div><div>Deuxième <i>ligne</i></div>"})
    with session_db() as db:
        assert db.get(Publication, 1).texte == "<p>Première ligne</p><p>Deuxième <i>ligne</i></p>"


def test_couleurs_tableaux_titres():
    """Suite de la demande 3 (issue #3, commentaire d'Antoine) : couleurs, tableaux et titres, pour faire des bannières."""
    from chivalet.mise_en_forme import nettoyer, texte_brut

    banniere = ('<table style="background-color: #ffaa33; width: 100%; border-radius: 10px;"><caption>&nbsp;</caption>'
                '<thead><tr><th style="text-align: center;"><h4><strong>Attention. Beaucoup d\'infos importantes !</strong>'
                '</h4></th></tr></thead></table>')
    propre = nettoyer(banniere)
    assert '<table style="background-color:#ffaa33;width:100%;border-radius:10px">' in propre
    assert '<th style="text-align:center"><h4><strong>Attention.' in propre
    assert nettoyer('<h2>Titre</h2><p><span style="color: #c0392b">rouge</span> <span style="background-color: #ffe08a">'
                    'surligné</span></p><td colspan="2">x</td>') == \
        '<h2>Titre</h2><p><span style="color:#c0392b">rouge</span> <span style="background-color:#ffe08a">surligné</span></p>x'
    # seuls les styles de la liste passent ; une déclaration qui chargerait quelque chose est retirée
    assert nettoyer('<p style="color:red; position:fixed; top:0; background-image:url(x)">a</p>') == '<p style="color:red">a</p>'
    for attaque in ('<p style="background-color: url(javascript:alert(1))">a</p>', '<p style="width: expression(alert(1))">a</p>',
                    '<p style="color: red; } body { display:none">a</p>', '<style>body{display:none}</style><p>a</p>',
                    '<table style="behavior: url(x.htc)"><tr><td>a</td></tr></table>', '<td colspan="9999">a</td>'):
        sortie = nettoyer(attaque)
        for interdit in ("url(", "expression", "<style", "display", "behavior", "9999", "javascript"):
            assert interdit not in sortie, (attaque, sortie)
    assert texte_brut(propre) == "Attention. Beaucoup d'infos importantes !"
    assert texte_brut("<h2>Kermesse</h2><table><tr><td>Samedi</td><td>10 h</td></tr></table>") == "Kermesse\nSamedi 10 h"


def test_csp_autorise_les_styles_des_publications_seulement(nav):
    """Les attributs style (filtrés) sont permis ; les feuilles de style et scripts restent limités au site."""
    r = nav().get("/connexion")
    csp = r.headers["content-security-policy"]
    assert "style-src-attr 'unsafe-inline'" in csp and "style-src 'self';" in csp and "script-src 'self';" in csp
