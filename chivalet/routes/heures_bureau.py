"""Heures associatives, côté bureau : tableau des parents, fiche d'un parent, réglages, commissions,
cautions, bilan pour l'AG, export Excel.
"""
from __future__ import annotations

import io

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select

from .. import heures as h
from .. import services
from ..annees import annee_courante
from ..models import ETATS_CAUTION, STATUTS_HEURES, Caution, Commission, Declaration, Famille, SituationHeures, Utilisateur
from ..web import Contexte, entier, exige, formulaire, liste, page, rediriger, retour_si_refus, texte, trouver

routeur = APIRouter(prefix="/heures")
bureau = exige("bureau")


# ---------------------------------------------------------------- bureau

@routeur.get("/bureau")
def tableau(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    db = ctx.db
    annee = annee_courante(db)
    tous = h.bilans_de_tous(db, annee)
    filtre = request.query_params.get("filtre", "")
    if filtre == "retard":
        tous = [(u, b) for u, b in tous if not b.a_jour]
    elif filtre == "a_jour":
        tous = [(u, b) for u, b in tous if b.a_jour]
    elif filtre == "forfait":
        tous = [(u, b) for u, b in tous if b.forfait]
    r = h.reglage(db, annee)
    db.commit()
    return page(request, ctx, "heures/bureau.html", annee=annee, lignes=tous, filtre=filtre, r=r,
                a_valider=len(h.a_valider(db, ctx.utilisateur, annee)))


@routeur.get("/parents/{uid}")
def fiche_parent(uid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    db = ctx.db
    p = db.get(Utilisateur, uid)
    if not p or not p.famille_id:
        raise HTTPException(404)
    annee = annee_courante(db)
    return page(request, ctx, "heures/fiche_parent.html", p=p, b=h.bilan(db, p, annee), s=db.get(SituationHeures, (p.id, annee)),
                STATUTS=STATUTS_HEURES, annee=annee)


@routeur.post("/parents/{uid}")
async def fiche_parent_envoi(uid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    p = ctx.db.get(Utilisateur, uid)
    if not p or not p.famille_id:
        raise HTTPException(404)
    retour_si_refus(request, f"/heures/parents/{uid}")
    if texte(f, "action", 12) == "ajuster":
        h.ajuster(ctx.db, ctx.utilisateur, p, texte(f, "heures", 6), texte(f, "motif", 200), None)
    else:
        h.regler_situation(ctx.db, ctx.utilisateur, p, texte(f, "heures_dues", 6), bool(f.get("forfait")), texte(f, "motif", 200))
    ctx.db.commit()
    return rediriger(f"/heures/parents/{uid}", "Enregistré.")


@routeur.get("/reglages")
def reglages_form(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    r = h.reglage(ctx.db)
    ctx.db.commit()
    return page(request, ctx, "heures/reglages.html", r=r, categories=h.categories_connues(ctx.db))


@routeur.post("/reglages")
async def reglages(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    r = h.reglage(ctx.db)
    retour_si_refus(request, "/heures/reglages")
    r.heures_dues = h._heures(texte(f, "heures_dues", 6), "Heures dues")
    cats = [c.strip()[:60] for c in liste(f, "categories") + texte(f, "autre", 60).split("|") if c.strip()]
    r.categories = "|".join(dict.fromkeys(cats))
    r.compter_commissions, r.relances = bool(f.get("compter_commissions")), bool(f.get("relances"))
    r.montant_caution = texte(f, "montant_caution", 20)
    services.journaliser(ctx.db, ctx.utilisateur, "réglages des heures", f"{r.annee} : {r.heures_dues:g} h, {r.categories}")
    ctx.db.commit()
    return rediriger("/heures/reglages", "Réglages enregistrés.")


@routeur.get("/commissions")
def commissions(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    cs = ctx.db.scalars(select(Commission).order_by(Commission.active.desc(), Commission.categorie, Commission.nom)).all()
    return page(request, ctx, "heures/commissions.html", commissions=cs, categories=h.categories_connues(ctx.db))


@routeur.post("/commissions")
async def commission_enregistrer(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    cid = entier(f, "id")
    c = db.get(Commission, cid) if cid else None
    nom = " ".join(texte(f, "nom", 120).split())
    if len(nom) < 2:
        return rediriger("/heures/commissions", "Indiquez le nom de la commission.", "erreur")
    if c is None:
        c = Commission(nom=nom)
        db.add(c)
    c.nom, c.categorie = nom, texte(f, "categorie", 60) or "Vie de l'école"
    c.description = texte(f, "description", 1000)
    c.active = texte(f, "active", 3) != "non"
    services.journaliser(db, ctx.utilisateur, "commission enregistrée", nom)
    db.commit()
    return rediriger(f"/heures/commissions/{c.id}", "Commission enregistrée.")


@routeur.get("/commissions/{cid}")
def commission(cid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    c = trouver(ctx, Commission, cid)
    return page(request, ctx, "heures/commission.html", c=c, parents=h.parents(ctx.db), categories=h.categories_connues(ctx.db))


@routeur.post("/commissions/{cid}/responsable")
async def commission_responsable(cid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    c = ctx.db.get(Commission, cid)
    p = ctx.db.get(Utilisateur, entier(f, "utilisateur") or 0)
    if not c or not p:
        return rediriger(f"/heures/commissions/{cid}", "Choisissez un parent.", "erreur")
    h.nommer_responsable(ctx.db, ctx.utilisateur, c, p, texte(f, "action", 10) != "retirer")
    ctx.db.commit()
    return rediriger(f"/heures/commissions/{cid}", "Enregistré.")


@routeur.get("/cautions")
def cautions(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    db = ctx.db
    annee = annee_courante(db)
    familles = db.scalars(select(Famille).where(Famille.id.in_(select(Utilisateur.famille_id))).order_by(Famille.nom)).all()
    etats = {c.famille_id: c for c in db.scalars(select(Caution).where(Caution.annee == annee))}
    return page(request, ctx, "heures/cautions.html", familles=familles, etats=etats, annee=annee, ETATS=ETATS_CAUTION,
                montant=h.reglage(db, annee).montant_caution)


@routeur.post("/cautions/{fid}")
async def caution(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    fam = trouver(ctx, Famille, fid)
    retour_si_refus(request, "/heures/cautions")
    h.regler_caution(ctx.db, ctx.utilisateur, fam, texte(f, "etat", 10), texte(f, "note", 200))
    ctx.db.commit()
    return rediriger(f"/heures/cautions#c{fid}", "Enregistré.")


@routeur.get("/bilan")
def bilan_ag(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    annee = request.query_params.get("annee") or annee_courante(ctx.db)
    return page(request, ctx, "heures/bilan.html", bilan=h.bilan_ag(ctx.db, annee))


@routeur.get("/export.xlsx")
def export(ctx: Contexte = Depends(bureau)) -> Response:
    from openpyxl import Workbook

    from .gestion import _xlsx

    db = ctx.db
    annee = annee_courante(db)
    wb = Workbook()
    ws = wb.active
    ws.title = "Parents"
    r = h.reglage(db, annee)
    ws.append(["Parent", "Famille", "Mail", "Heures dues", "Validées", "En attente", "Reste", "Forfait", "À jour", *r.liste_categories])
    for u, b in h.bilans_de_tous(db, annee):
        ws.append([u.nom, u.famille.nom if u.famille else "", u.email, b.dues, b.validees, b.attente, b.reste,
                   "oui" if b.forfait else "", "oui" if b.a_jour else "non", *[{"ok": "fait", "attente": "en attente"}.get(v, "manque")
                                                                                for v in b.categories.values()]])
    ws2 = wb.create_sheet("Déclarations")
    ws2.append(["Date", "Parent", "Événement / commission", "Tâche ou travail", "Catégorie", "Préparation", "Participation",
                "Statut", "Validé par", "Déclaré par", "Motif"])
    for d in db.scalars(select(Declaration).where(Declaration.annee == annee).order_by(Declaration.date)):
        ws2.append([d.date, d.utilisateur.nom, d.evenement.nom if d.evenement else (d.commission.nom if d.commission else ""),
                    d.libelle, h._categorie(d), d.preparation, d.participation, STATUTS_HEURES[d.statut], d.valide_par,
                    d.declare_par.nom if d.declare_par else "", d.motif])
    for w in (ws, ws2):
        for ligne in w.iter_rows():
            for c in ligne:
                if c.data_type == "f":
                    c.data_type = "s"
    sortie = io.BytesIO()
    wb.save(sortie)
    return _xlsx(sortie.getvalue(), f"heures-{annee}.xlsx")


# helpers pour les gabarits
