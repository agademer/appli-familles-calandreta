"""« Se repérer » : les guides d'accueil."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response

from .. import fichiers, reperes
from .. import informations as info
from ..models import Guide
from ..services import Refus
from ..web import Contexte, connecte, fichiers as fichiers_envoyes, formulaire, page, rediriger, texte

routeur = APIRouter(prefix="/reperes")


def _ctx(ctx: Contexte = Depends(connecte)) -> Contexte:
    if not ctx.espace:
        raise HTTPException(403, "Votre compte est en attente.")
    return ctx


def _guide(ctx: Contexte, gid: int) -> Guide:
    g = ctx.db.get(Guide, gid)
    if not g or not reperes.peut_voir(ctx.db, ctx.utilisateur, g):
        raise HTTPException(404, "Ce guide n'existe pas ou ne vous est pas destiné.")
    return g


def _liste(request: Request, ctx: Contexte, statut: int = 200, **v) -> Response:
    u = ctx.utilisateur
    guides = reperes.visibles(ctx.db, u, ctx.espace)
    groupes: dict[str, list[Guide]] = {}
    for g in guides:
        groupes.setdefault(g.rubrique, []).append(g)
    peut = reperes.peut_gerer(u) and ctx.espace != "parent"
    return page(request, ctx, "reperes/liste.html", statut=statut, groupes=groupes, peut_ajouter=peut,
                destinations=info.destinations_permises(ctx.db, u) if peut else [], RUBRIQUES=reperes.RUBRIQUES,
                gerer_tout=u.a_role("bureau") or u.a_role("direction"), **v)


@routeur.get("")
def liste_guides(request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    return _liste(request, ctx)


@routeur.post("")
async def ajouter(request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    f = await formulaire(request, ctx)
    cree = ""
    try:
        dest = texte(f, "destinataires", 12)
        envoi = await fichiers_envoyes(f, "fichier")
        g, cree = reperes.ajouter(ctx.db, ctx.utilisateur, texte(f, "titre", 160), texte(f, "description", 500),
                                  texte(f, "rubrique", 60), int(dest) if dest.isdigit() else None, envoi[0] if envoi else None)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        fichiers.supprimer("guides", cree)
        return _liste(request, ctx, statut=400, erreur=str(e), valeurs=f)
    return rediriger("/reperes", f"« {g.titre} » est ajouté.")


@routeur.get("/{gid}/fichier")
def fichier(gid: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    g = _guide(ctx, gid)
    try:
        chemin = fichiers.chemin("guides", g.fichier)
    except fichiers.FichierRefuse as e:
        raise HTTPException(404) from e
    if not chemin.is_file():
        raise HTTPException(404)
    ouvrable = g.type == "application/pdf" or g.type.startswith("image/")
    ascii_ = g.nom.encode("ascii", "replace").decode().replace('"', "")
    return FileResponse(chemin, media_type=g.type, headers={
        "Content-Disposition": f"{'inline' if ouvrable else 'attachment'}; filename=\"{ascii_}\"; filename*=UTF-8\'\'{quote(g.nom)}",
        "Cache-Control": "private, no-store"})


@routeur.post("/{gid}/supprimer")
async def supprimer(gid: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    await formulaire(request, ctx)
    g = _guide(ctx, gid)
    try:
        nom = reperes.supprimer(ctx.db, ctx.utilisateur, g)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger("/reperes", str(e), "erreur")
    fichiers.supprimer("guides", nom)
    return rediriger("/reperes", "Guide retiré.")
