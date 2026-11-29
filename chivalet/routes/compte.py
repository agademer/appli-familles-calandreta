"""Mon compte (pour tout le monde) et changement d'espace."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from .. import services
from ..securite import verifier_mot_de_passe
from ..services import Refus
from ..web import Contexte, connecte, fermer_toutes_sessions, formulaire, page, rediriger, texte

routeur = APIRouter(prefix="/compte")


@routeur.get("")
def mon_compte(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    from sqlalchemy import func, select

    from .. import push
    from ..models import AbonnementPush

    n = ctx.db.scalar(select(func.count()).select_from(AbonnementPush).where(AbonnementPush.utilisateur_id == ctx.utilisateur.id))
    return page(request, ctx, "compte/compte.html", cle_push=push.cle_publique(), appareils=n or 0)


@routeur.post("/push")
async def push_abonner(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    """Appelé par push.js : le navigateur donne son abonnement (adresse et clés)."""
    from .. import push

    f = await formulaire(request, ctx)
    try:
        push.abonner(ctx.db, ctx.utilisateur, texte(f, "endpoint", 1000), texte(f, "p256dh", 120), texte(f, "auth", 40),
                     (request.headers.get("user-agent") or "")[:120])
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return JSONResponse({"ok": False, "message": str(e)}, status_code=400)
    return JSONResponse({"ok": True})


@routeur.post("/push/supprimer")
async def push_desabonner(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    from .. import push

    f = await formulaire(request, ctx)
    push.desabonner(ctx.db, ctx.utilisateur, texte(f, "endpoint", 1000))
    ctx.db.commit()
    return JSONResponse({"ok": True})


@routeur.post("/push/essai")
async def push_essai(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    from .. import push

    await formulaire(request, ctx)
    if not push.a_un_appareil(ctx.db, ctx.utilisateur):
        return JSONResponse({"ok": False, "message": "Aucun téléphone activé."}, status_code=400)
    push.mettre_en_file(ctx.db, ctx.utilisateur, "Essai réussi", "Les notifications de l'appli arrivent bien sur ce téléphone.", "/compte")
    ctx.db.commit()
    return JSONResponse({"ok": True})


@routeur.post("")
async def enregistrer(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    f = await formulaire(request, ctx)
    u = ctx.utilisateur
    u.telephone = texte(f, "telephone", 30)
    notif = texte(f, "notifications", 12)
    if notif in ("mail", "telephone", "les_deux", "appli"):
        u.notifications = notif
    langue = texte(f, "langue", 2)
    if langue in ("fr", "oc"):
        u.langue = langue
    ctx.db.commit()
    return rediriger("/compte", "Enregistré.")


@routeur.post("/mot-de-passe")
async def mot_de_passe(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    f = await formulaire(request, ctx)
    u = ctx.utilisateur
    db = ctx.db
    try:
        if not verifier_mot_de_passe(str(f.get("actuel", ""))[:200], u.mot_de_passe):
            raise Refus("Le mot de passe actuel n'est pas le bon.")
        nouveau = str(f.get("nouveau", ""))[:200]
        if nouveau != str(f.get("nouveau2", ""))[:200]:
            raise Refus("Les deux nouveaux mots de passe ne sont pas identiques.")
        services.changer_mot_de_passe(db, u, nouveau)
        fermer_toutes_sessions(db, u, sauf=ctx.session)
        db.commit()
    except Refus as e:
        db.rollback()
        return rediriger("/compte", str(e), "erreur")
    return rediriger("/compte", "Mot de passe changé. Vos autres appareils sont déconnectés.")


@routeur.post("/espace")
async def changer_espace(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    f = await formulaire(request, ctx)
    e = texte(f, "espace", 20)
    if e in ctx.utilisateur.espaces and ctx.session:
        ctx.session.espace = e
        ctx.db.commit()
        return rediriger(f"/{e}")
    return rediriger("/")


aide = APIRouter()


@aide.get("/aide")
def page_aide(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    """Mémo par rôle : celui de l'espace en cours d'abord, puis les autres rôles de la personne."""
    from .. import heures

    u = ctx.utilisateur
    roles = [r for r in u.espaces]
    if ctx.espace in roles:
        roles.remove(ctx.espace)
        roles.insert(0, ctx.espace)
    return page(request, ctx, "aide/aide.html", roles=roles, gestion_heures=heures.a_un_role_heures(ctx.db, u))
