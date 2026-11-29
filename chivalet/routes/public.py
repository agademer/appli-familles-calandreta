"""Pages ouvertes sans être connecté : connexion, invitation, mot de passe oublié."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import func, select

from .. import services
from ..models import TentativeConnexion, Utilisateur, maintenant
from ..securite import EMPREINTE_FACTICE, normaliser_email, verifier_mot_de_passe
from ..services import Refus
from ..web import (
    Contexte,
    adresse_ip,
    connecte,
    contexte,
    fermer_session,
    formulaire,
    liste,
    ouvrir_session,
    page,
    rediriger,
    texte,
)

routeur = APIRouter()

FENETRE = timedelta(minutes=15)
ESSAIS_PAR_COMPTE = 5
ESSAIS_PAR_ADRESSE = 30


def _trop_d_essais(ctx: Contexte, ip: str, email: str) -> bool:
    depuis = maintenant() - FENETRE
    db = ctx.db
    par_compte = db.scalar(select(func.count()).select_from(TentativeConnexion).where(
        TentativeConnexion.email == email, TentativeConnexion.reussie.is_(False), TentativeConnexion.le > depuis))
    par_ip = db.scalar(select(func.count()).select_from(TentativeConnexion).where(
        TentativeConnexion.ip == ip, TentativeConnexion.reussie.is_(False), TentativeConnexion.le > depuis))
    return (par_compte or 0) >= ESSAIS_PAR_COMPTE or (par_ip or 0) >= ESSAIS_PAR_ADRESSE


@routeur.get("/")
def accueil(ctx: Contexte = Depends(contexte)) -> Response:
    if not ctx.utilisateur:
        return rediriger("/connexion")
    return rediriger(f"/{ctx.espace}" if ctx.espace else "/attente")


@routeur.get("/connexion")
def connexion(request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    if ctx.utilisateur:
        return rediriger("/")
    return page(request, ctx, "public/connexion.html")


@routeur.post("/connexion")
async def connexion_envoi(request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    f = await formulaire(request, ctx)
    email = normaliser_email(texte(f, "email", 254))
    mdp = str(f.get("mot_de_passe", ""))[:200]
    ip = adresse_ip(request)
    db = ctx.db
    if _trop_d_essais(ctx, ip, email):
        return page(request, ctx, "public/connexion.html", statut=429, email=email,
                    erreur="Trop d'essais : attendez un quart d'heure, ou choisissez « Mot de passe oublié ».")
    u = db.scalar(select(Utilisateur).where(Utilisateur.email == email))
    ok = verifier_mot_de_passe(mdp, u.mot_de_passe if u else EMPREINTE_FACTICE) and u is not None and u.actif
    db.add(TentativeConnexion(ip=ip, email=email, reussie=ok))
    # on ne garde pas les tentatives plus d'un jour
    for t in db.scalars(select(TentativeConnexion).where(TentativeConnexion.le < maintenant() - timedelta(days=1)).limit(500)):
        db.delete(t)
    db.commit()
    if not ok:
        return page(request, ctx, "public/connexion.html", statut=400, email=email,
                    erreur="Mail ou mot de passe incorrect.")
    assert u is not None
    r = rediriger("/")
    ouvrir_session(db, request, r, u)
    return r


@routeur.post("/deconnexion")
async def deconnexion(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    await formulaire(request, ctx)
    r = rediriger("/connexion", "Vous êtes déconnecté.", "info")
    fermer_session(ctx.db, request, r)
    # efface aussi ce que le navigateur garde (copie du mode sortie, travailleur hors connexion)
    r.headers["Clear-Site-Data"] = '"storage"'
    return r


@routeur.get("/attente")
def attente(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    if ctx.espace:
        return rediriger("/")
    db = ctx.db
    u = ctx.utilisateur
    enseignant = db.get(services.DemandeEnseignant, u.id) is not None if u else False
    return page(request, ctx, "public/attente.html", enseignant=enseignant)


@routeur.get("/langue/{code}")
def changer_langue(code: str, request: Request) -> Response:
    """Lien « Français · Occitan » des pages sans connexion (cookie, rien n'est enregistré sur le serveur)."""
    retour = request.query_params.get("retour", "/connexion")
    if not retour.startswith("/") or retour.startswith(("//", "/\\")):
        retour = "/connexion"
    r = rediriger(retour)
    if code in ("fr", "oc"):
        r.set_cookie("langue", code, max_age=365 * 86400, samesite="lax", httponly=True)
    return r


def _date_ou_rien(v: str):
    from datetime import date

    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


@routeur.post("/attente/rattachement")
async def rattachement(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    """Compte sans famille : rejoindre la famille de son enfant (un parent de la famille confirme)."""
    f = await formulaire(request, ctx)
    try:
        services.demander_rattachement(ctx.db, ctx.utilisateur, texte(f, "prenom", 80), _date_ou_rien(texte(f, "naissance", 10)))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger("/attente", str(e), "erreur")
    return rediriger("/attente", "Demande transmise : un parent de la famille ou le bureau va la confirmer.")


# ---------------------------------------------------------------- invitation et inscription

@routeur.get("/invitation/{code}")
def invitation(code: str, request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    try:
        inv = services.invitation_par_code(ctx.db, code)
    except Refus as e:
        return page(request, ctx, "public/invitation_invalide.html", statut=410, raison=str(e))
    if ctx.utilisateur:
        return page(request, ctx, "public/invitation_invalide.html", statut=409,
                    raison="Vous êtes déjà connecté avec un autre compte : déconnectez-vous pour utiliser cette invitation.")
    return page(request, ctx, "public/inscription.html", inv=inv, code=code,
                declarer=services.doit_declarer_enfants(ctx.db, inv), valeurs={})


@routeur.post("/invitation/{code}")
async def inscription(code: str, request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    try:
        inv = services.invitation_par_code(db, code)
    except Refus as e:
        return page(request, ctx, "public/invitation_invalide.html", statut=410, raison=str(e))
    declarer = services.doit_declarer_enfants(db, inv)
    mdp = str(f.get("mot_de_passe", ""))[:200]
    try:
        if mdp != str(f.get("mot_de_passe2", ""))[:200]:
            raise Refus("Les deux mots de passe ne sont pas identiques.")
        if not f.get("rgpd"):
            raise Refus("Cochez la case pour indiquer que vous avez lu l'information sur vos données.")
        rattachement = None
        if inv.type == "famille" and texte(f, "deja_inscrit", 3) == "oui":
            rattachement = (texte(f, "rattache_prenom", 80), _date_ou_rien(texte(f, "rattache_naissance", 10)))
        enfants = services.lire_enfants(liste(f, "enfant_prenom[]"), liste(f, "enfant_niveau[]"),
                                        liste(f, "enfant_naissance[]")) if declarer and rattachement is None else []
        u, etat = services.inscrire(db, inv, texte(f, "nom", 120), mdp, texte(f, "telephone", 30),
                                    texte(f, "nom_famille", 120), enfants, rattachement)
        db.commit()
    except Refus as e:
        db.rollback()
        saisis = [{"prenom": p, "naissance": d, "niveau": n} for p, d, n in
                  zip(liste(f, "enfant_prenom[]"), liste(f, "enfant_naissance[]"), liste(f, "enfant_niveau[]"))]
        return page(request, ctx, "public/inscription.html", statut=400, inv=inv, code=code, declarer=declarer,
                    erreur=str(e), valeurs=f, enfants_saisis=saisis)
    textes = {
        "": "Bienvenue ! Votre compte est créé.",
        "famille": "Votre compte est créé. Un parent de la famille doit maintenant accepter votre arrivée.",
        "direction": "Votre compte est créé. La direction doit maintenant valider votre accès.",
        "rattachement": "Votre compte est créé. Votre demande est transmise : un parent de la famille ou le bureau va la confirmer.",
    }
    if etat == "famille" and inv.type == "famille":
        etat = "rattachement"  # même message, que l'enfant ait été trouvé ou non
    r = rediriger("/", textes[etat])
    ouvrir_session(db, request, r, u)
    return r


# ---------------------------------------------------------------- mot de passe oublié

@routeur.get("/mot-de-passe-oublie")
def oubli(request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    return page(request, ctx, "public/oubli.html")


@routeur.post("/mot-de-passe-oublie")
async def oubli_envoi(request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    f = await formulaire(request, ctx)
    email = normaliser_email(texte(f, "email", 254))
    ip = adresse_ip(request)
    if not _trop_d_essais(ctx, ip, email):
        services.demander_nouveau_mot_de_passe(ctx.db, email)
        # compte comme un essai pour limiter les envois en rafale
        ctx.db.add(TentativeConnexion(ip=ip, email=email, reussie=False))
        ctx.db.commit()
    return page(request, ctx, "public/oubli.html", envoye=True)


@routeur.get("/mot-de-passe/{jeton}")
def nouveau_mdp(jeton: str, request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    try:
        services.jeton_mot_de_passe(ctx.db, jeton)
    except Refus as e:
        return page(request, ctx, "public/invitation_invalide.html", statut=410, raison=str(e))
    return page(request, ctx, "public/nouveau_mdp.html", jeton=jeton)


@routeur.post("/mot-de-passe/{jeton}")
async def nouveau_mdp_envoi(jeton: str, request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    try:
        j = services.jeton_mot_de_passe(db, jeton)
        mdp = str(f.get("mot_de_passe", ""))[:200]
        if mdp != str(f.get("mot_de_passe2", ""))[:200]:
            raise Refus("Les deux mots de passe ne sont pas identiques.")
        u = j.utilisateur
        services.changer_mot_de_passe(db, u, mdp)
        services.fermer_sessions(db, u)
        db.commit()
    except Refus as e:
        db.rollback()
        return page(request, ctx, "public/nouveau_mdp.html", statut=400, jeton=jeton, erreur=str(e))
    r = rediriger("/", "Mot de passe changé.")
    ouvrir_session(db, request, r, u)
    return r


@routeur.get("/confidentialite")
def confidentialite(request: Request, ctx: Contexte = Depends(contexte)) -> Response:
    return page(request, ctx, "public/confidentialite.html")
