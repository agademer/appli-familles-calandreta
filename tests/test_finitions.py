"""Tests du livrable 6 : finitions (mode sortie, rattachement par l'enfant, doublons, notifications, langue, mémo)."""
from __future__ import annotations

import json
import re

from sqlalchemy import select

from conftest import session_db


def connecte(nav, email):
    n = nav()
    n.connexion(email)
    return n


def donnees_sortie(html):
    m = re.search(r'<script type="application/json" id="donnees-sortie">(.*?)</script>', html, re.S)
    return json.loads(m.group(1))


# ---------------------------------------------------------------- mode sortie

def test_mode_sortie_enseignant(nav):
    j = connecte(nav, "joan@exemple.fr")
    r = j.get("/sortie")  # une seule classe : choisie d'office
    assert r.status_code == 200
    s = donnees_sortie(r.text)
    assert s["classe"] == "GS-CP" and {e["nom"] for e in s["eleves"]} == {"Lina Martin", "Iris Garcia"}
    r = j.get("/sortie?classe=2&demande=3")  # autorisation de sortie au Pont du Gard
    s = donnees_sortie(r.text)
    assert s["demande"].startswith("Autorisation de sortie")
    lina = next(e for e in s["eleves"] if e["nom"] == "Lina Martin")
    assert lina["parents"][0]["tel"] and lina["urgence"] and lina["photos"] == "oui"
    assert all(e["ok"] is not None for e in s["eleves"])
    # pas de données de santé, même par le choix de la demande
    assert j.get("/sortie?classe=2&demande=2").status_code == 404
    assert j.get("/sortie?classe=3").status_code == 403  # pas sa classe
    p = connecte(nav, "claire.martin@exemple.fr")
    assert p.get("/sortie").status_code == 403
    d = connecte(nav, "mirelha@exemple.fr")
    assert d.get("/sortie?classe=3").status_code == 200


def test_mode_sortie_sans_donnees_sur_le_serveur(nav):
    v = nav()
    r = v.get("/hors-ligne")
    assert r.status_code == 200 and "Martin" not in r.text  # coquille vide, lue dans le téléphone
    r = v.get("/sw.js")
    assert r.headers["content-type"].startswith("text/javascript") and "/hors-ligne" in r.text
    cache = r.text.split("FICHIERS = [")[1].split("]")[0]
    assert all(x.strip().strip('"').startswith(("/static/", "/hors-ligne")) for x in cache.replace("\n", "").split(","))


def test_echappement_des_donnees_de_sortie(nav):
    from chivalet.models import Famille

    with session_db() as db:
        db.get(Famille, 1).contact_urgence = "</script><script>alert(1)</script>"
        db.commit()
    j = connecte(nav, "joan@exemple.fr")
    r = j.get("/sortie")
    assert "</script><script>alert(1)" not in r.text
    assert donnees_sortie(r.text)["eleves"]  # toujours lisible


def test_deconnexion_efface_le_telephone(nav):
    j = connecte(nav, "joan@exemple.fr")
    r = j.post("/deconnexion", suivre=False)
    assert r.headers.get("clear-site-data") == '"storage"'


# ---------------------------------------------------------------- rattachement par l'enfant

def _inviter_famille(nav, email):
    from conftest import dernier_lien

    b = connecte(nav, "sofia.roux@exemple.fr")
    b.post("/bureau/invitations", {"liste": email})
    return dernier_lien("/invitation/")


MDP = {"mot_de_passe": "une phrase solide", "mot_de_passe2": "une phrase solide", "rgpd": "1"}


def test_rattachement_par_l_enfant_a_l_inscription(nav):
    from chivalet.models import Famille, Notification, Utilisateur

    lien = _inviter_famille(nav, "pierre.martin@exemple.fr")
    p = nav()
    assert "je rejoins sa famille" in p.get(lien).text
    # Lina Martin, née le 14/03/2020
    r = p.post(lien, {"nom": "Pierre Martin", "deja_inscrit": "oui", "rattache_prenom": "lina",
                      "rattache_naissance": "2020-03-14", **MDP})
    assert "un parent de la famille ou le bureau va la confirmer" in r.text
    with session_db() as db:
        u = db.scalar(select(Utilisateur).where(Utilisateur.email == "pierre.martin@exemple.fr"))
        assert u.famille_id is None and u.famille_attente_id == 1
        assert db.scalar(select(Famille).where(Famille.nom == "")) is None  # aucune famille créée
        n = db.scalars(select(Notification).where(Notification.utilisateur_id == 1).order_by(Notification.id.desc())).first()
        assert "Lina" in n.texte
    # Claire accepte
    c = connecte(nav, "claire.martin@exemple.fr")
    with session_db() as db:
        uid = db.scalar(select(Utilisateur.id).where(Utilisateur.email == "pierre.martin@exemple.fr"))
    c.post(f"/parent/accueil/{uid}", {"reponse": "oui"})
    with session_db() as db:
        assert db.get(Utilisateur, uid).famille_id == 1


def test_rattachement_inconnu_meme_message_et_bureau_prevenu(nav):
    from chivalet.models import Notification, Utilisateur

    lien = _inviter_famille(nav, "x@exemple.fr")
    p = nav()
    r = p.post(lien, {"nom": "Xavier Inconnu", "deja_inscrit": "oui", "rattache_prenom": "Lina",
                      "rattache_naissance": "2019-01-01", **MDP})
    assert "un parent de la famille ou le bureau va la confirmer" in r.text  # rien ne trahit l'absence d'enfant
    with session_db() as db:
        u = db.scalar(select(Utilisateur).where(Utilisateur.email == "x@exemple.fr"))
        assert u.famille_attente_id is None
        assert db.scalar(select(Notification).where(Notification.utilisateur_id == 2, Notification.titre.like("%rattachement%")))
    # depuis la page d'attente : 3 essais par jour
    for _ in range(2):
        p.post("/attente/rattachement", {"prenom": "Tom", "naissance": "2010-01-01"})
    r = p.post("/attente/rattachement", {"prenom": "Tom", "naissance": "2010-01-01"})
    assert "Trop de demandes" in r.text


# ---------------------------------------------------------------- doublons

def test_fusion_de_deux_familles(nav):
    from datetime import date

    from chivalet.models import Depot, Enfant, Famille, Reponse, Utilisateur

    b = connecte(nav, "sofia.roux@exemple.fr")
    b.post("/compte/espace", {"espace": "bureau"})
    with session_db() as db:
        f = Famille(nom="Martin bis", droit_image="refuse")
        db.add(f)
        db.flush()
        db.add(Enfant(prenom="LINA", niveau="CP", famille_id=f.id, date_naissance=date(2020, 3, 14)))
        db.add(Enfant(prenom="Zoé", niveau="PS", famille_id=f.id, date_naissance=date(2023, 1, 1)))
        db.add(Utilisateur(email="papa.martin@exemple.fr", nom="Papa Martin", mot_de_passe="x", famille_id=f.id))
        db.add(Reponse(publication_id=1, famille_id=f.id))
        db.commit()
        fid = f.id
    assert "doublon possible" in b.get("/bureau/familles/1").text
    r = b.post("/bureau/familles/1/fusionner", {"autre": str(fid), "confirmation": "mauvais"})
    assert "tapez le nom" in r.text.lower()
    r = b.post("/bureau/familles/1/fusionner", {"autre": str(fid), "confirmation": "martin BIS"})
    assert "Fiches réunies" in r.text
    with session_db() as db:
        assert db.get(Famille, fid) is None
        f = db.get(Famille, 1)
        assert sorted(e.prenom for e in f.enfants) == ["Lina", "Tom", "Zoé"]
        assert {p.email for p in f.parents} == {"claire.martin@exemple.fr", "papa.martin@exemple.fr"}
        assert f.droit_image == "refuse"
        assert db.scalar(select(Reponse).where(Reponse.famille_id == 1, Reponse.publication_id == 1))
        assert all(d.famille_id == 1 for d in db.scalars(select(Depot).where(Depot.famille_id.in_([1, fid]))))
    c = connecte(nav, "claire.martin@exemple.fr")
    assert c.post("/bureau/familles/1/fusionner", {"autre": "2", "confirmation": "Roux"}).status_code == 403


# ---------------------------------------------------------------- notifications sur le téléphone

def _faux_abonnement():
    """Un « téléphone » simulé : sa clé privée permet de vérifier que le message est bien chiffré pour lui."""
    import base64
    import os

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    cle = ec.generate_private_key(ec.SECP256R1())
    pub = cle.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = os.urandom(16)
    b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()  # noqa: E731
    return cle, auth, {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "p256dh": b(pub), "auth": b(auth)}


def test_abonnement_et_envoi_sur_le_telephone(nav):
    import http_ece

    from chivalet import push
    from chivalet.models import AbonnementPush, EnvoiPush, Mail, Utilisateur

    c = connecte(nav, "claire.martin@exemple.fr")
    page = c.get("/compte").text
    assert 'data-cle-push="B' in page  # clé publique de l'appli (point non compressé, commence par 0x04)
    cle, auth, abo = _faux_abonnement()
    for faux in ["http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://fcm.googleapis.com.pirate.fr/x",
                 "https://intranet.local/x", "https://fcm.googleapis.com:8443/x"]:
        assert c.post("/compte/push", {**abo, "endpoint": faux}).status_code == 400, faux
    assert c.post("/compte/push", abo).json() == {"ok": True}
    with session_db() as db:
        u = db.get(Utilisateur, 1)
        assert u.notifications == "les_deux" and db.scalar(select(AbonnementPush.utilisateur_id)) == 1
        from chivalet.services import notifier

        nb_mails = len(db.scalars(select(Mail)).all())
        notifier(db, u, "annonce", "Nouvelle annonce", "École fermée lundi", "/nouvelles")
        db.commit()
        assert len(db.scalars(select(Mail)).all()) == nb_mails + 1  # « les deux »
        assert db.scalar(select(EnvoiPush.titre).where(EnvoiPush.statut == "a_envoyer")) == "Nouvelle annonce"
    recus = []

    def faux_envoi(a, contenu):
        clair = http_ece.decrypt(push.chiffrer(a, json.dumps(contenu).encode()), private_key=cle,
                                 auth_secret=auth, version="aes128gcm")
        recus.append(json.loads(clair))
        return 201

    assert push.traiter_file(faux_envoi) == 1
    assert recus == [{"titre": "Nouvelle annonce", "texte": "École fermée lundi", "lien": "/nouvelles"}]
    # téléphone perdu ou désabonné : l'abonnement est supprimé
    c.post("/compte/push/essai")
    push.traiter_file(lambda a, contenu: 410)
    with session_db() as db:
        assert db.scalar(select(AbonnementPush.id)) is None


def test_telephone_sans_appareil_le_mail_part(nav):
    from chivalet.models import EnvoiPush, Mail, Utilisateur
    from chivalet.services import notifier

    with session_db() as db:
        u = db.get(Utilisateur, 1)
        u.notifications = "telephone"
        n = len(db.scalars(select(Mail)).all())
        notifier(db, u, "annonce", "Sans téléphone", "")
        db.commit()
        assert len(db.scalars(select(Mail)).all()) == n + 1 and db.scalar(select(EnvoiPush.id)) is None
        u.notifications = "appli"
        notifier(db, u, "annonce", "Cloche seule", "")
        db.commit()
        assert len(db.scalars(select(Mail)).all()) == n + 1


def test_vapid_cle_gardee(appli):
    from chivalet import config, push

    k = push.cle_publique()
    assert (config.reglages().dossier_donnees / "vapid-prive.pem").exists()
    push._vapid_de.cache_clear()
    assert push.cle_publique() == k


# ---------------------------------------------------------------- occitan et mémo

def test_interface_en_occitan(nav):
    v = nav()
    assert "Se connecter" in v.get("/connexion").text
    r = v.get("/langue/oc")
    assert 'lang="oc"' in r.text and "Se connectar" in r.text and "Senhal" in r.text
    for ailleurs in ["https://ailleurs.exemple", "//ailleurs.exemple", "/\\ailleurs.exemple"]:
        r = v.get("/langue/fr", params={"retour": ailleurs}, follow_redirects=False)
        assert r.headers["location"] == "/connexion", ailleurs  # pas de redirection extérieure
    c = connecte(nav, "claire.martin@exemple.fr")
    c.post("/compte", {"telephone": "", "notifications": "mail", "langue": "oc"})
    r = c.get("/parent")
    assert "De far" in r.text and "Ma familha" in r.text and "Se desconnectar" in r.text
    assert "Mas oras" in c.get("/heures").text
    c.post("/compte", {"telephone": "", "notifications": "mail", "langue": "fr"})
    assert "À faire" in c.get("/parent").text


def test_memo_par_role(nav):
    c = connecte(nav, "claire.martin@exemple.fr")
    r = c.get("/aide")
    assert 'id="parent"' in r.text and 'id="bureau"' not in r.text
    s = connecte(nav, "sofia.roux@exemple.fr")
    s.post("/compte/espace", {"espace": "bureau"})
    r = s.get("/aide").text
    assert r.index('id="bureau"') < r.index('id="parent"')  # l'espace en cours d'abord
    a = connecte(nav, "ana.garcia@exemple.fr")
    assert 'id="heures"' in a.get("/aide").text
    j = connecte(nav, "joan@exemple.fr")
    assert "Garder sur le téléphone" in j.get("/aide").text
