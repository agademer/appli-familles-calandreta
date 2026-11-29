"""Mode sortie (livrable 6) : la liste d'une classe pour une sortie, gardée sur le téléphone pour la journée.

Contenu : élèves, niveau, droit à l'image, autorisation de sortie, parents et téléphones, contact d'urgence.
Jamais de données de santé. La copie sur le téléphone s'efface le lendemain et à la déconnexion.
"""
from __future__ import annotations

import json
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from .. import documents as docs
from ..annees import annee_courante
from ..models import STATUTS, STATUTS_OK, Classe, Demande, Enfant, Famille
from ..web import DOSSIER, Contexte, exige, gabarits, page

routeur = APIRouter()
equipe = exige("enseignant", "direction")


def classes_permises(ctx: Contexte) -> list[Classe]:
    u = ctx.utilisateur
    q = select(Classe).order_by(Classe.ordre, Classe.nom)
    if not u.a_role("direction"):
        q = q.where(Classe.id.in_(u.classes_ids))
    return list(ctx.db.scalars(q))


def autorisations_possibles(ctx: Contexte, c: Classe) -> list[Demande]:
    """Demandes de documents (hors santé et paiements) qui concernent la classe : en général l'autorisation de sortie."""
    annee = annee_courante(ctx.db)
    q = select(Demande).where(Demande.type == "document", Demande.sante.is_(False), Demande.annee == annee)
    ds = ctx.db.scalars(q.order_by(Demande.date_limite.desc())).all()
    return [d for d in ds if d.classe_id == c.id or (d.classe_id is None and ctx.utilisateur.a_role("direction"))]


def fiche(ctx: Contexte, c: Classe, d: Demande | None) -> dict:
    eleves = ctx.db.scalars(select(Enfant).where(Enfant.classe_id == c.id, Enfant.ancien_eleve.is_(False))
                            .options(selectinload(Enfant.famille).selectinload(Famille.parents))).all()
    statuts: dict[tuple[int, int | None], str] = {}
    if d is not None:
        for lg in docs.lignes(ctx.db, d, list({e.famille for e in eleves})):
            statuts[(lg.famille.id, lg.enfant.id if lg.enfant else None)] = lg.statut
    lignes = []
    for e in eleves:
        f = e.famille
        st = statuts.get((f.id, e.id), statuts.get((f.id, None))) if d else None
        lignes.append({
            "nom": f"{e.prenom} {f.nom}", "niveau": e.niveau,
            "photos": {"autorise": "oui", "refuse": "non"}.get(f.droit_image or "", "?"),
            "autorisation": STATUTS.get(st, "") if st else "", "ok": st in STATUTS_OK if st else None,
            "urgence": f.contact_urgence or "",
            "parents": [{"nom": p.nom, "tel": p.telephone or ""} for p in f.parents if p.actif],
        })
    lignes.sort(key=lambda x: (x["ok"] is not False, x["nom"]))
    return {"jour": date.today().isoformat(), "heure": datetime.now().strftime("%H:%M"), "classe": c.nom, "classe_id": c.id,
            "demande": d.titre if d else "", "eleves": lignes}


@routeur.get("/sortie")
def sortie(request: Request, ctx: Contexte = Depends(equipe)) -> Response:
    classes = classes_permises(ctx)
    cid = request.query_params.get("classe", "")
    if cid:
        c = next((x for x in classes if str(x.id) == cid), None)
        if c is None:
            raise HTTPException(403, "Cette classe n'est pas la vôtre.")
    else:
        c = classes[0] if len(classes) == 1 else None
    demandes = autorisations_possibles(ctx, c) if c else []
    did = request.query_params.get("demande", "")
    d = next((x for x in demandes if str(x.id) == did), None)
    if did and d is None:
        raise HTTPException(404, "Demande introuvable pour cette classe.")
    donnees = fiche(ctx, c, d) if c else None
    return page(request, ctx, "sortie/sortie.html", classes=classes, c=c, demandes=demandes, d=d, donnees=donnees,
                # « < » échappé : le texte ne peut pas fermer la balise <script> qui le contient
                donnees_json=json.dumps(donnees, ensure_ascii=False).replace("<", "\\u003c") if donnees else "")


@routeur.get("/hors-ligne")
def hors_ligne(request: Request) -> Response:
    """Coquille sans aucune donnée : la liste est lue dans le téléphone (copie du jour)."""
    r = gabarits.TemplateResponse(request, "sortie/hors_ligne.html", {"request": request})
    r.headers["Cache-Control"] = "no-cache"
    return r


@routeur.get("/sw.js")
def travailleur() -> Response:
    r = FileResponse(DOSSIER / "static" / "js" / "sw.js", media_type="text/javascript")
    r.headers["Cache-Control"] = "no-cache"
    r.headers["Service-Worker-Allowed"] = "/"
    return r
