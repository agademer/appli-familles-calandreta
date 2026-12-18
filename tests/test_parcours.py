"""Tests des parcours et des droits (python -m pytest).

Données d'exemple : classes 1 PS-MS, 2 GS-CP, 3 CE1-CE2, 4 CM1-CM2 ; familles 1 Martin, 2 Roux,
3 Benali, 4 Garcia, 5 Lopez ; comptes 1 Claire (parent Martin), 2 Sofia (parent Roux + bureau),
3 Karim (parent Benali + bureau), 4 Ana (parent Garcia), 5 Lucia (parent Lopez), 6 Mirelha (direction),
7 Joan (enseignant GS-CP), 8 Marie (enseignante CE1-CE2).
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from conftest import dernier_lien, session_db

from chivalet.models import Enfant, Invitation, Mail, Utilisateur, maintenant


def utilisateur(email):
    with session_db() as db:
        return db.scalar(select(Utilisateur).where(Utilisateur.email == email))


# ---------------------------------------------------------------- connexion et protections générales

def test_connexion_et_mauvais_mot_de_passe(nav):
    n = nav()
    r = n.post("/connexion", {"email": "claire.martin@exemple.fr", "mot_de_passe": "faux-mot-de-passe"})
    assert r.status_code == 400 and "incorrect" in r.text
    n.connexion("claire.martin@exemple.fr")
    assert "Bonjorn Claire" in n.get("/").text


def test_trop_d_essais_bloque(nav):
    n = nav()
    for _ in range(5):
        n.post("/connexion", {"email": "claire.martin@exemple.fr", "mot_de_passe": "mauvais-mdp-123"})
    r = n.post("/connexion", {"email": "claire.martin@exemple.fr", "mot_de_passe": "essai-chivalet"})
    assert r.status_code == 429


def test_formulaire_sans_jeton_refuse(nav):
    n = nav()
    n.connexion("claire.martin@exemple.fr")
    r = n.post("/parent/famille", {"contact_urgence": "pirate", "csrf": "faux"})
    assert r.status_code == 400
    r = n.post("/parent/famille", {"contact_urgence": "pirate"}, avec_csrf=False)
    assert r.status_code == 400


def test_origine_etrangere_refusee(nav):
    n = nav()
    n.connexion("claire.martin@exemple.fr")
    r = n.post("/parent/famille", {"contact_urgence": "x"}, headers={"origin": "https://pirate.example"})
    assert r.status_code == 400


def test_entetes_de_securite(nav):
    r = nav().get("/connexion")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "same-origin"
    assert "httponly" in r.headers["set-cookie"].lower()


def test_pages_fermees_sans_connexion(nav):
    n = nav()
    for url in ["/parent", "/bureau", "/equipe", "/direction", "/enseignant", "/compte"]:
        r = n.get(url, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/connexion", url


def test_cloisonnement_des_espaces(nav):
    parent = nav()
    parent.connexion("claire.martin@exemple.fr")
    for url in ["/bureau", "/bureau/familles/2", "/equipe", "/direction", "/enseignant", "/bureau/mails"]:
        assert parent.get(url).status_code == 403, url
    ens = nav()
    ens.connexion("joan@exemple.fr")
    assert ens.get("/parent").status_code == 403
    assert ens.get("/bureau").status_code == 403
    page = ens.get("/enseignant").text
    assert "Lina" in page and "Iris" in page  # GS-CP
    assert "Matèu" not in page and "Tom" not in page  # autres classes


def test_deconnexion_ferme_la_session(nav):
    n = nav()
    n.connexion("claire.martin@exemple.fr")
    n.post("/deconnexion")
    assert n.get("/parent", follow_redirects=False).status_code == 303


def test_selecteur_d_espace(nav):
    n = nav()
    n.connexion("sofia.roux@exemple.fr")
    r = n.post("/compte/espace", {"espace": "bureau"})
    assert "Tableau de bord" in r.text
    r = n.post("/compte/espace", {"espace": "direction"})  # pas son rôle : ignoré
    assert "Direction" not in r.text.split("<main")[1][:300]


# ---------------------------------------------------------------- nouvelle famille

def test_invitation_famille_inscription_et_validation(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    r = b.post("/bureau/invitations", {"liste": "paul.nouveau@exemple.fr ; Paul Nouveau\nmauvaise-adresse"})
    assert "1 invitation(s) envoyée(s)" in r.text and "mauvaise-adresse" in r.text
    lien = dernier_lien("/invitation/")

    p = nav()
    page = p.get(lien).text
    assert "paul.nouveau@exemple.fr" in page and "Vos enfants" in page
    # erreurs : mot de passe court, pas d'enfant
    r = p.post(lien, {"nom": "Paul Nouveau", "mot_de_passe": "court", "mot_de_passe2": "court", "rgpd": "1", "telephone": "06 12 34 56 78",
                      "nom_famille": "Nouveau"})
    assert r.status_code == 400 and "10 caractères" in r.text
    r = p.post(lien, {"nom": "Paul Nouveau", "mot_de_passe": "une phrase solide", "mot_de_passe2": "une phrase solide",
                      "rgpd": "1", "telephone": "06 12 34 56 78", "nom_famille": "Nouveau", "enfant_prenom[]": ["Lou", "Max"],
                      "enfant_niveau[]": ["CP", "PS"], "enfant_naissance[]": ["2020-05-01", ""]})
    assert "Bienvenue" in r.text and "Bonjorn Paul" in r.text
    # l'invitation ne resert pas
    assert nav().get(lien).status_code == 410
    # le bureau place les enfants
    page = b.get("/bureau/inscriptions").text
    assert "Lou" in page and "Max" in page
    with session_db() as db:
        lou = db.scalar(select(Enfant).where(Enfant.prenom == "Lou"))
        max_ = db.scalar(select(Enfant).where(Enfant.prenom == "Max"))
        assert lou.classe_id is None
    r = b.post("/bureau/inscriptions", {f"classe_{lou.id}": "2", f"classe_{max_.id}": ""})
    assert "1 enfant(s) placé(s)" in r.text
    assert "Lou en GS-CP" in p.get("/parent").text
    with session_db() as db:
        assert db.scalar(select(Mail).where(Mail.destinataire == "paul.nouveau@exemple.fr", Mail.sujet == "Inscription validée"))


def test_parent_ne_peut_pas_s_inscrire_deux_fois(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    r = b.post("/bureau/invitations", {"liste": "claire.martin@exemple.fr"})
    assert "Un compte existe déjà" in r.text


def test_invitation_expiree(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/invitations", {"liste": "tard@exemple.fr"})
    lien = dernier_lien("/invitation/")
    with session_db() as db:
        inv = db.scalar(select(Invitation).where(Invitation.email == "tard@exemple.fr"))
        inv.expire_le = maintenant() - timedelta(minutes=1)
        db.commit()
    r = nav().get(lien)
    assert r.status_code == 410 and "expiré" in r.text


def test_renvoyer_annule_l_ancien_lien(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/invitations", {"liste": "re@exemple.fr"})
    ancien = dernier_lien("/invitation/")
    with session_db() as db:
        iid = db.scalar(select(Invitation.id).where(Invitation.email == "re@exemple.fr"))
    b.post(f"/bureau/invitations/{iid}", {"action": "renvoyer"})
    nouveau = dernier_lien("/invitation/")
    assert ancien != nouveau
    assert nav().get(ancien).status_code == 410
    assert nav().get(nouveau).status_code == 200


# ---------------------------------------------------------------- deuxième parent

def test_parent_invite_l_autre_parent(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    r = claire.post("/parent/inviter", {"email": "thomas.martin@exemple.fr", "nom": "Thomas Martin"})
    assert "Invitation envoyée" in r.text and "/invitation/" in r.text  # lien affiché une fois
    lien = dernier_lien("/invitation/")
    t = nav()
    page = t.get(lien).text
    assert "Vos enfants" not in page  # la famille a déjà ses enfants
    r = t.post(lien, {"nom": "Thomas Martin", "mot_de_passe": "une phrase solide", "mot_de_passe2": "une phrase solide", "rgpd": "1", "telephone": "06 12 34 56 78"})
    assert "Bonjorn Thomas" in r.text and "Lina" in r.text


def test_parent_ne_peut_pas_inviter_dans_une_autre_famille(nav):
    # la route n'accepte que sa propre famille : il n'y a pas de champ famille ; on vérifie le service
    from chivalet import services
    from chivalet.models import Famille

    with session_db() as db:
        claire = db.get(Utilisateur, 1)
        roux = db.get(Famille, 2)
        try:
            services.creer_invitation(db, claire, "x@exemple.fr", "parent", famille=roux)
            raise AssertionError("aurait dû être refusé")
        except services.Refus:
            pass
        for t in ("famille", "enseignant"):
            try:
                services.creer_invitation(db, claire, "x@exemple.fr", t)
                raise AssertionError("aurait dû être refusé")
            except services.Refus:
                pass


def test_bureau_invite_dans_une_famille_inscrite_attend_l_accord(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/familles/1/inviter", {"email": "intrus@exemple.fr", "nom": "Inconnu"})
    lien = dernier_lien("/invitation/")
    intrus = nav()
    r = intrus.post(lien, {"nom": "Inconnu Total", "mot_de_passe": "une phrase solide", "mot_de_passe2": "une phrase solide", "rgpd": "1", "telephone": "06 12 34 56 78"})
    assert "doit maintenant accepter" in r.text and "en attente" in r.text
    assert intrus.get("/parent").status_code == 403
    # Claire refuse
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    page = claire.get("/parent/famille").text
    assert "Inconnu Total" in page
    u = utilisateur("intrus@exemple.fr")
    claire.post(f"/parent/accueil/{u.id}", {"reponse": "non"})
    assert utilisateur("intrus@exemple.fr").famille_id is None
    assert intrus.get("/parent").status_code == 403
    with session_db() as db:
        assert db.scalar(select(Mail).where(Mail.sujet.like("Arrivée refusée%"), Mail.destinataire == "mirelha@exemple.fr"))


def test_accord_du_parent_ouvre_la_famille(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/familles/1/inviter", {"email": "papa@exemple.fr"})
    lien = dernier_lien("/invitation/")
    papa = nav()
    papa.post(lien, {"nom": "Papa Martin", "mot_de_passe": "une phrase solide", "mot_de_passe2": "une phrase solide", "rgpd": "1", "telephone": "06 12 34 56 78"})
    u = utilisateur("papa@exemple.fr")
    # un autre parent (d'une autre famille) ne peut pas accepter à la place
    ana = nav()
    ana.connexion("ana.garcia@exemple.fr")
    r = ana.post(f"/parent/accueil/{u.id}", {"reponse": "oui"})
    assert "ne concerne pas votre famille" in r.text
    # le bureau non plus (pas de route pour lui), Claire oui
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.post(f"/parent/accueil/{u.id}", {"reponse": "oui"})
    assert utilisateur("papa@exemple.fr").famille_id == 1
    assert "Lina" in papa.get("/parent").text


# ---------------------------------------------------------------- enseignants, rôles, direction

def test_enseignant_invite_puis_valide_par_la_direction(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    r = b.post("/equipe/enseignant", {"email": "nouvel.ens@exemple.fr", "nom": "Nouvel Enseignant", "classe": "3"})
    assert "Invitation envoyée" in r.text
    lien = dernier_lien("/invitation/")
    e = nav()
    r = e.post(lien, {"nom": "Nouvel Enseignant", "mot_de_passe": "une phrase solide", "mot_de_passe2": "une phrase solide", "rgpd": "1", "telephone": "06 12 34 56 78"})
    assert "La direction doit" in r.text
    assert e.get("/enseignant").status_code == 403
    u = utilisateur("nouvel.ens@exemple.fr")
    # le bureau ne peut pas valider
    assert b.post(f"/direction/validations/{u.id}", {"reponse": "oui"}).status_code == 403
    d = nav()
    d.connexion("mirelha@exemple.fr")
    assert "Nouvel Enseignant" in d.get("/direction").text
    d.post(f"/direction/validations/{u.id}", {"reponse": "oui"})
    page = e.get("/enseignant").text
    assert "Matèu" in page and "Lina" not in page


def test_role_enseignant_donne_par_le_bureau_attend_la_direction(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    r = b.post("/equipe/comptes/4/roles", {"roles": "enseignant", "classes": "1"})
    assert "en attente de la direction" in r.text
    ana = utilisateur("ana.garcia@exemple.fr")
    assert not ana.a_role("enseignant") and ana.classes_ids == set()
    # retirer une classe à Joan est immédiat
    b.post("/equipe/comptes/7/roles", {"roles": "enseignant"})
    assert utilisateur("joan@exemple.fr").classes_ids == set()


def test_personne_ne_change_ses_propres_roles(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    r = b.post("/equipe/comptes/2/roles", {"roles": ["bureau", "direction", "enseignant"]})
    assert "propres rôles" in r.text
    assert utilisateur("sofia.roux@exemple.fr").roles == {"bureau"}


def test_seule_la_direction_donne_la_direction(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    r = b.post("/equipe/comptes/1/roles", {"roles": "direction"})
    assert "Seule la direction" in r.text
    assert not utilisateur("claire.martin@exemple.fr").a_role("direction")
    # la direction peut donner l'accès enseignant directement, sans toucher au rôle bureau de Karim
    d = nav()
    d.connexion("mirelha@exemple.fr")
    d.post("/equipe/comptes/3/roles", {"roles": "enseignant", "classes": "4"})
    karim = utilisateur("karim.benali@exemple.fr")
    assert karim.roles == {"bureau", "enseignant"} and karim.classes_ids == {4}


def test_bureau_donne_le_role_bureau(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/equipe/comptes/1/roles", {"roles": "bureau", "fonction": "secrétaire"})
    claire = utilisateur("claire.martin@exemple.fr")
    assert claire.roles == {"bureau"} and claire.fonction == "secrétaire"
    with session_db() as db:
        assert db.scalar(select(Mail).where(Mail.sujet.like("Rôles modifiés%"), Mail.destinataire == "mirelha@exemple.fr"))


def test_desactiver_un_compte_le_deconnecte(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/equipe/comptes/1/actif", {"actif": "non"})
    assert claire.get("/parent", follow_redirects=False).status_code == 303
    r = nav().post("/connexion", {"email": "claire.martin@exemple.fr", "mot_de_passe": "essai-chivalet"})
    assert r.status_code == 400


# ---------------------------------------------------------------- familles

def test_fiche_famille_et_suppression(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    r = b.post("/bureau/familles/4/supprimer", {"confirmation": "pas le bon nom"})
    assert "ne correspond pas" in r.text
    r = b.post("/bureau/familles/4/supprimer", {"confirmation": "garcia"})
    assert "Famille supprimée (1 compte(s) supprimé(s)" in r.text
    assert utilisateur("ana.garcia@exemple.fr") is None
    # famille d'un membre du bureau : son compte est gardé
    r = b.post("/bureau/familles/3/supprimer", {"confirmation": "Benali"})
    assert "compte(s) supprimé(s), 1 compte(s) de l&#39;équipe gardé(s)" in r.text
    assert utilisateur("karim.benali@exemple.fr").famille_id is None


def test_parent_ne_modifie_que_contact_et_droit_image(nav):
    claire = nav()
    claire.connexion("claire.martin@exemple.fr")
    claire.post("/parent/famille", {"contact_nom[]": ["Papi", "Voisine"], "contact_lien[]": ["Grand-père", ""],
                                    "contact_tel[]": ["06 22 22 22 22", "06 33 33 33 33"], "droit_image": "refuse", "nom": "Pirate"})
    from chivalet.models import Famille

    with session_db() as db:
        f = db.get(Famille, 1)
        assert [(c.nom, c.telephone) for c in f.contacts] == [("Papi", "06 22 22 22 22"), ("Voisine", "06 33 33 33 33")]
        assert f.droit_image == "refuse" and f.nom == "Martin"


def test_doublon_signale(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/familles/5/enfants", {"prenom": "lina", "niveau": "CP", "date_naissance": "2020-03-14"})
    page = b.get("/bureau/inscriptions").text
    assert "doublon possible" in page


# ---------------------------------------------------------------- mot de passe

def test_mot_de_passe_oublie(nav):
    n = nav()
    r = n.post("/mot-de-passe-oublie", {"email": "claire.martin@exemple.fr"})
    assert "Si un compte existe" in r.text
    r = n.post("/mot-de-passe-oublie", {"email": "inconnu@exemple.fr"})
    assert "Si un compte existe" in r.text  # même réponse : on ne révèle rien
    lien = dernier_lien("/mot-de-passe/")
    r = n.post(lien, {"mot_de_passe": "nouvelle phrase sure", "mot_de_passe2": "nouvelle phrase sure"})
    assert "Mot de passe changé" in r.text
    assert nav().get(lien).status_code == 410  # lien à usage unique
    nav().connexion("claire.martin@exemple.fr", "nouvelle phrase sure")


def test_changer_mot_de_passe_deconnecte_les_autres_appareils(nav):
    tel = nav()
    tel.connexion("claire.martin@exemple.fr")
    pc = nav()
    pc.connexion("claire.martin@exemple.fr")
    r = pc.post("/compte/mot-de-passe", {"actuel": "essai-chivalet", "nouveau": "autre phrase sure", "nouveau2": "autre phrase sure"})
    assert "Mot de passe changé" in r.text
    assert pc.get("/parent").status_code == 200
    assert tel.get("/parent", follow_redirects=False).status_code == 303


def test_mails_masquent_les_liens_en_production(nav, monkeypatch):
    from chivalet import config, mail

    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/invitations", {"liste": "secret@exemple.fr"})
    monkeypatch.setenv("CHIVALET_PRODUCTION", "oui")
    config.reglages.cache_clear()
    mail.traiter_file()
    with session_db() as db:
        m = db.scalar(select(Mail).where(Mail.destinataire == "secret@exemple.fr"))
        assert m.statut == "non_configure" and "/invitation/" not in m.corps and "masqué" in m.corps


def test_code_pirate_dans_un_nom_n_est_pas_execute(nav):
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/familles/1", {"nom": '<script>alert(1)</script>', "contact_urgence": "", "droit_image": ""})
    page = b.get("/bureau/familles").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page


def test_enseignant_et_parent_hors_de_l_equipe(nav):
    for email in ("joan@exemple.fr", "claire.martin@exemple.fr"):
        n = nav()
        n.connexion(email)
        assert n.get("/equipe").status_code == 403
        assert n.get("/equipe/comptes/1").status_code == 403
        assert n.post("/equipe/comptes/1/roles", {"roles": "bureau"}).status_code == 403


def test_telephone_obligatoire_a_l_inscription(nav):
    """Demande 2 de l'issue #3 : téléphone obligatoire, vérifié côté formulaire (required, pattern) et côté serveur."""
    from chivalet.services import Refus, verifier_telephone

    assert verifier_telephone(" 06 12  34 56 78 ") == "06 12 34 56 78"
    assert verifier_telephone("+33 6 12 34 56 78") == "+33 6 12 34 56 78"
    for mauvais in ("", "0612", "pas de numéro", "06 12 34 56 78 90 12 34 56"):
        try:
            verifier_telephone(mauvais)
        except Refus:
            continue
        raise AssertionError(mauvais)

    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    b.post("/bureau/invitations", {"liste": "sans.tel@exemple.fr"})
    lien = dernier_lien("/invitation/")
    p = nav()
    formulaire = p.get(lien).text
    assert 'name="telephone"' in formulaire and "required" in formulaire.split('name="telephone"')[1][:200]
    champs = {"nom": "Sans Tel", "nom_famille": "Tel", "enfant_prenom[]": "Lou", "enfant_niveau[]": "CP",
              "enfant_naissance[]": "2019-05-01", "mot_de_passe": "une phrase solide",
              "mot_de_passe2": "une phrase solide", "rgpd": "1"}
    r = p.post(lien, champs)
    assert r.status_code == 400 and "numéro de téléphone valide" in r.text
    r = p.post(lien, {**champs, "telephone": "06 98 76 54 32"})
    assert "Bienvenue" in r.text
    assert utilisateur("sans.tel@exemple.fr").telephone == "06 98 76 54 32"
    # et on ne peut pas l'effacer ensuite depuis « Mon compte »
    r = p.post("/compte", {"telephone": "", "notifications": "mail"})
    assert "numéro de téléphone valide" in r.text
    assert utilisateur("sans.tel@exemple.fr").telephone == "06 98 76 54 32"


def test_compte_existant_sans_telephone_est_invite_a_l_ajouter(nav):
    """Données existantes : un compte créé avant la règle voit un rappel tant que le numéro manque."""
    with session_db() as db:
        u = db.scalar(select(Utilisateur).where(Utilisateur.email == "claire.martin@exemple.fr"))
        u.telephone = ""
        db.commit()
    c = nav()
    c.connexion("claire.martin@exemple.fr")
    assert "Il manque votre numéro de téléphone" in c.get("/parent").text
    c.post("/compte", {"telephone": "06 11 22 33 44", "notifications": "mail"})
    assert "Il manque votre numéro de téléphone" not in c.get("/parent").text


def test_validation_d_un_seul_enfant(nav):
    """Demande 4 de l'issue #3 : valider un enfant à la fois, en gardant la validation de tous d'un coup."""
    b = nav()
    b.connexion("sofia.roux@exemple.fr")
    with session_db() as db:
        fam = db.scalar(select(Utilisateur).where(Utilisateur.email == "claire.martin@exemple.fr")).famille_id
        a, c = Enfant(prenom="Aure", niveau="CP", famille_id=fam), Enfant(prenom="Cesar", niveau="PS", famille_id=fam)
        db.add_all([a, c])
        db.commit()
        ia, ic = a.id, c.id
    page = b.get("/bureau/inscriptions").text
    assert f'name="seul" value="{ia}"' in page and "Valider toutes les classes choisies" in page
    # bouton de la ligne d'Aure : seule Aure est placée, même si une classe est choisie pour César
    r = b.post("/bureau/inscriptions", {f"classe_{ia}": "2", f"classe_{ic}": "1", "seul": str(ia)})
    assert "1 enfant(s) placé(s)" in r.text
    with session_db() as db:
        assert db.get(Enfant, ia).classe_id == 2 and db.get(Enfant, ic).classe_id is None
    # ligne sans classe choisie
    assert "Choisissez d" in b.post("/bureau/inscriptions", {f"classe_{ic}": "", "seul": str(ic)}).text
    # bouton général : comme avant
    assert "1 enfant(s) placé(s)" in b.post("/bureau/inscriptions", {f"classe_{ic}": "1"}).text
