"""Documents : « Tous les fichiers » (ZIP), « Tout imprimer » (PDF), archive papier, tableau familles × demandes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select

from .. import documents as doc
from .. import exports
from ..annees import annee_courante
from ..models import Classe, Famille
from ..services import journaliser
from ..web import Contexte, formulaire, page, rediriger, retour_si_refus
from .documents import _ctx, _demande, _disposition, _equipe

routeur = APIRouter(prefix="/documents")


# ---------------------------------------------------------------- exports et archive

@routeur.get("/{did}/zip")
def zip_(did: int, ctx: Contexte = Depends(_ctx)) -> Response:
    d = _demande(ctx, did)
    if not _equipe(ctx) or not doc.peut_suivre(ctx.utilisateur, d):
        raise HTTPException(404)
    tmp, n = exports.zip_demande(ctx.db, ctx.utilisateur, d)
    journaliser(ctx.db, ctx.utilisateur, "tous les fichiers (ZIP)", f"« {d.titre} » · {n} fichier(s)")
    ctx.db.commit()
    nom = exports._nom_fichier(d.titre) + ".zip"
    return StreamingResponse(tmp, media_type="application/zip",
                             headers={"Content-Disposition": _disposition(nom, True), "Cache-Control": "private, no-store"})


@routeur.get("/{did}/pdf")
def pdf(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    d = _demande(ctx, did)
    if not _equipe(ctx) or not doc.peut_suivre(ctx.utilisateur, d):
        raise HTTPException(404)
    dep = request.query_params.get("depot", "")
    contenu, n, _ = exports.pdf_demande(ctx.db, ctx.utilisateur, d, int(dep) if dep.isdigit() else None)
    journaliser(ctx.db, ctx.utilisateur, "impression", f"« {d.titre} » · {n} document(s)")
    ctx.db.commit()
    return Response(contenu, media_type="application/pdf",
                    headers={"Content-Disposition": _disposition(exports._nom_fichier(d.titre) + ".pdf", False),
                             "Cache-Control": "private, no-store"})


@routeur.post("/{did}/archiver")
async def archiver(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    await formulaire(request, ctx)
    d = _demande(ctx, did)
    retour_si_refus(request, f"/documents/{did}")
    doc.archiver(ctx.db, ctx.utilisateur, d)
    ctx.db.commit()
    return rediriger(f"/documents/{did}", "Noté : archivé sur papier aujourd'hui. L'appli signalera les documents arrivés après.")


# ---------------------------------------------------------------- tableau familles × demandes

@routeur.get("-tableau")
def tableau(request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    if not _equipe(ctx):
        raise HTTPException(403)
    annee = request.query_params.get("annee") or annee_courante(db)
    cid = request.query_params.get("classe", "")
    demandes = sorted(doc.demandes_visibles(db, u, annee), key=lambda d: d.date_limite)
    cases: dict[tuple[int, int], list[doc.Ligne]] = {}
    familles: dict[int, Famille] = {}
    for d in demandes:
        for lg in doc.filtrer(u, d, doc.lignes(db, d)):
            if cid.isdigit() and int(cid) not in {e.classe_id for e in lg.famille.enfants if not e.ancien_eleve}:
                continue
            cases.setdefault((lg.famille.id, d.id), []).append(lg)
            familles[lg.famille.id] = lg.famille
    classes = db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)).all()
    return page(request, ctx, "documents/tableau.html", demandes=demandes, familles=sorted(familles.values(), key=lambda f: f.nom.lower()),
                cases=cases, classes=classes, cid=cid, annee=annee)
