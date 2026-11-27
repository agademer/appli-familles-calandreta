"""Espaces direction et enseignant."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from .. import services
from ..models import Classe, Enfant, Famille, Utilisateur
from ..services import Refus
from ..web import Contexte, exige, formulaire, page, rediriger, texte

routeur = APIRouter()
direction = exige("direction")
enseignant = exige("enseignant")


@routeur.get("/direction")
def accueil_direction(request: Request, ctx: Contexte = Depends(direction)) -> Response:
    db = ctx.db
    classes = db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)).all()
    effectifs = dict(db.execute(select(Enfant.classe_id, func.count()).where(Enfant.ancien_eleve.is_(False))
                                .group_by(Enfant.classe_id)).all())
    return page(request, ctx, "direction/accueil.html", demandes=services.demandes_enseignant(db), classes=classes,
                effectifs=effectifs)


@routeur.get("/direction/validations")
def validations(request: Request, ctx: Contexte = Depends(direction)) -> Response:
    return rediriger("/direction#validations")


@routeur.post("/direction/validations/{uid}")
async def valider(uid: int, request: Request, ctx: Contexte = Depends(direction)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    u = db.get(Utilisateur, uid)
    if not u:
        raise HTTPException(404)
    accepter = texte(f, "reponse", 5) == "oui"
    try:
        services.valider_enseignant(db, ctx.utilisateur, u, accepter)
        db.commit()
    except Refus as e:
        db.rollback()
        return rediriger("/direction", str(e), "erreur")
    return rediriger("/direction", f"{u.nom} : accès validé." if accepter else f"{u.nom} : demande refusée.")


@routeur.get("/enseignant")
def ma_classe(request: Request, ctx: Contexte = Depends(enseignant)) -> Response:
    """Les élèves des classes de l'enseignant (classes validées par la direction seulement)."""
    db = ctx.db
    ids = ctx.utilisateur.classes_ids
    classes = db.scalars(select(Classe).where(Classe.id.in_(ids)).order_by(Classe.ordre, Classe.nom)).all()
    eleves = db.scalars(
        select(Enfant).where(Enfant.classe_id.in_(ids), Enfant.ancien_eleve.is_(False))
        .options(selectinload(Enfant.famille).selectinload(Famille.parents))
        .order_by(Enfant.prenom)
    ).all()
    par_classe = {c.id: [e for e in eleves if e.classe_id == c.id] for c in classes}
    return page(request, ctx, "enseignant/classe.html", classes=classes, par_classe=par_classe)
