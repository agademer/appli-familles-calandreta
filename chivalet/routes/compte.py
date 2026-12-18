"""Mon compte (pour tout le monde) et changement d'espace."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from .. import services
from ..securite import verifier_mot_de_passe
from ..services import Refus
from ..web import Contexte, chemin_interne, connecte, fermer_toutes_sessions, formulaire, page, rediriger, texte

routeur = APIRouter(prefix="/compte")


@routeur.get("")
def mon_compte(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    return page(request, ctx, "compte/compte.html")


@routeur.post("")
async def enregistrer(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    f = await formulaire(request, ctx)
    u = ctx.utilisateur
    try:
        u.telephone = services.verifier_telephone(texte(f, "telephone", 30))
    except services.Refus as e:
        return rediriger("/compte", str(e), "erreur")
    notif = texte(f, "notifications", 12)
    if notif in ("mail", "telephone", "les_deux"):
        u.notifications = notif
    u.legende_statuts = bool(f.get("legende_statuts"))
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
        return rediriger(chemin_interne(texte(f, "retour", 60), f"/{e}"))
    return rediriger("/")
