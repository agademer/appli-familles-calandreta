"""Heures associatives, côté porteurs de projet et responsables de commission (et bureau) :
événements, tâches, présents, validation des heures, messages aux inscrits.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select

from .. import heures as h
from ..annees import annee_courante
from ..models import Commission, Declaration, Envoi, EvenementHeures, Tache
from ..services import Refus
from ..web import Contexte, entier, formulaire, liste, page, rediriger, retour_si_refus, texte, trouver
from .heures_parents import _date, _ev, _gestion

routeur = APIRouter(prefix="/heures")


# ---------------------------------------------------------------- gestion : porteurs, responsables, bureau

@routeur.get("/gestion")
def gestion(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    annee = annee_courante(db)
    vue = ctx.espace if ctx.espace in ("commission", "porteur") else "bureau"
    ev_ok, decl_ok = h.dans_perimetre(db, u, vue)
    tous = db.scalars(select(EvenementHeures).where(EvenementHeures.annee == annee).order_by(EvenementHeures.date)).all()
    evenements = [e for e in tous if h.peut_gerer_evenement(u, e) and ev_ok(e)]
    aujourdhui = date.today()
    envois = db.scalars(select(Envoi).where(Envoi.auteur_id == u.id).order_by(Envoi.le.desc()).limit(10)).all()
    return page(request, ctx, "heures/gestion.html", annee=annee, vue=vue, aujourdhui=aujourdhui, envois=envois,
                a_venir=[e for e in evenements if e.date >= aujourdhui], passes=[e for e in evenements if e.date < aujourdhui][::-1],
                a_valider=[d for d in h.a_valider(db, u, annee) if decl_ok(d)],
                commissions=h.commissions_responsable(db, u) if vue == "commission" else [],
                peut_creer=vue != "porteur" and (u.a_role("bureau") or bool(h.commissions_responsable(db, u))))


@routeur.get("/a-valider")
def a_valider(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    """Les heures déclarées que je peux valider (jamais les miennes)."""
    annee = annee_courante(ctx.db)
    vue = ctx.espace if ctx.espace in ("commission", "porteur") else "bureau"
    _, decl_ok = h.dans_perimetre(ctx.db, ctx.utilisateur, vue)
    return page(request, ctx, "heures/a_valider.html", vue=vue,
                a_valider=[d for d in h.a_valider(ctx.db, ctx.utilisateur, annee) if decl_ok(d)])


@routeur.get("/mes-commissions")
def mes_commissions(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    """Responsable de commission : ses commissions, leurs membres, écrire aux membres."""
    db, u = ctx.db, ctx.utilisateur
    cs = db.scalars(select(Commission).where(Commission.active.is_(True)).order_by(Commission.nom)).all() \
        if u.a_role("bureau") else h.commissions_responsable(db, u)
    return page(request, ctx, "heures/mes_commissions.html", commissions=cs)


def _form_evenement(request: Request, ctx: Contexte, ev: EvenementHeures | None = None, statut: int = 200, **v) -> Response:
    db, u = ctx.db, ctx.utilisateur
    commissions = db.scalars(select(Commission).where(Commission.active.is_(True)).order_by(Commission.nom)).all() \
        if u.a_role("bureau") else h.commissions_responsable(db, u)
    return page(request, ctx, "heures/evenement_form.html", statut=statut, ev=ev, commissions=commissions,
                parents=h.parents(db), organiser=h.peut_organiser_evenement(u, ev, ev.commission_id if ev else None), **v)


@routeur.get("/evenements-nouveau")
def evenement_nouveau(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    if not (ctx.utilisateur.a_role("bureau") or h.commissions_responsable(ctx.db, ctx.utilisateur)):
        raise HTTPException(403, "Seuls le bureau et les responsables de commission créent des événements.")
    return _form_evenement(request, ctx, valeurs={"compte_heures": "1"})


@routeur.post("/evenements-nouveau")
async def evenement_creer(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    try:
        ev = h.enregistrer_evenement(ctx.db, ctx.utilisateur, None, texte(f, "nom", 160), texte(f, "description", 3000),
                                     _date(f, "date"), entier(f, "commission"), bool(f.get("grand")), bool(f.get("compte_heures")),
                                     [int(x) for x in liste(f, "porteurs") if x.isdigit()])
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return _form_evenement(request, ctx, statut=400, erreur=str(e), valeurs=f)
    return rediriger(f"/heures/evenements/{ev.id}", "Événement créé : ajoutez maintenant ses tâches.")


@routeur.get("/evenements/{eid}/modifier")
def evenement_modifier_form(eid: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    ev = _ev(ctx, eid)
    if not h.peut_gerer_evenement(ctx.utilisateur, ev):
        raise HTTPException(403)
    return _form_evenement(request, ctx, ev, valeurs={"nom": ev.nom, "description": ev.description, "date": ev.date.isoformat(),
                                                      "commission": str(ev.commission_id or ""), "grand": "1" if ev.grand_evenement else "",
                                                      "compte_heures": "1" if ev.compte_heures else "",
                                                      "porteurs": [str(p.id) for p in ev.porteurs]})


@routeur.post("/evenements/{eid}/modifier")
async def evenement_modifier(eid: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    ev = _ev(ctx, eid)
    try:
        if texte(f, "action", 12) == "supprimer":
            h.supprimer_evenement(ctx.db, ctx.utilisateur, ev)
            ctx.db.commit()
            return rediriger("/heures/gestion", "Événement supprimé.")
        porteurs = [int(x) for x in liste(f, "porteurs") if x.isdigit()] if "porteurs_envoyes" in f else [p.id for p in ev.porteurs]
        h.enregistrer_evenement(ctx.db, ctx.utilisateur, ev, texte(f, "nom", 160), texte(f, "description", 3000), _date(f, "date"),
                                entier(f, "commission") if "commission" in f else ev.commission_id, bool(f.get("grand")),
                                bool(f.get("compte_heures")), porteurs)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return _form_evenement(request, ctx, ev, statut=400, erreur=str(e), valeurs=f)
    return rediriger(f"/heures/evenements/{eid}", "Enregistré.")


@routeur.post("/evenements/{eid}/taches")
async def tache_ajouter(eid: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    ev = _ev(ctx, eid)
    retour_si_refus(request, f"/heures/evenements/{eid}#taches")
    h.enregistrer_tache(ctx.db, ctx.utilisateur, ev, None, texte(f, "nom", 120), texte(f, "debut", 5), texte(f, "fin", 5),
                        texte(f, "heures", 6), texte(f, "places", 4))
    ctx.db.commit()
    return rediriger(f"/heures/evenements/{eid}#taches", "Tâche ajoutée.")


@routeur.post("/taches/{tid}")
async def tache_modifier(tid: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    t = trouver(ctx, Tache, tid)
    eid = t.evenement_id
    retour_si_refus(request, f"/heures/evenements/{eid}#t{tid}")
    if texte(f, "action", 12) == "supprimer":
        h.supprimer_tache(ctx.db, ctx.utilisateur, t)
    else:
        h.enregistrer_tache(ctx.db, ctx.utilisateur, t.evenement, t, texte(f, "nom", 120), texte(f, "debut", 5),
                            texte(f, "fin", 5), texte(f, "heures", 6), texte(f, "places", 4))
    ctx.db.commit()
    return rediriger(f"/heures/evenements/{eid}#taches", "Enregistré.")


@routeur.post("/taches/{tid}/presents")
async def presents(tid: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    t = trouver(ctx, Tache, tid)
    retour_si_refus(request, f"/heures/evenements/{t.evenement_id}#t{tid}")
    n = h.noter_presents(ctx.db, ctx.utilisateur, t, {int(x) for x in liste(f, "presents") if x.isdigit()})
    ctx.db.commit()
    return rediriger(f"/heures/evenements/{t.evenement_id}#t{tid}", f"{n} présence(s) notée(s) : heures validées.")


@routeur.post("/declarations/{did}/traiter")
async def traiter(did: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    d = trouver(ctx, Declaration, did)
    retour = texte(f, "retour", 80)
    retour = retour if retour.startswith("/heures") else "/heures/a-valider"
    retour_si_refus(request, retour)
    h.traiter(ctx.db, ctx.utilisateur, d, texte(f, "action", 10) == "valider", texte(f, "motif", 300))
    ctx.db.commit()
    return rediriger(retour, "Heures validées." if d.statut == "valide" else "Heures refusées : la personne est prévenue.")


@routeur.post("/valider-tout")
async def valider_tout(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    n = 0
    for x in liste(f, "ids"):
        d = ctx.db.get(Declaration, int(x)) if x.isdigit() else None
        if d and d.statut == "attente" and h.peut_valider(ctx.utilisateur, d):
            h.traiter(ctx.db, ctx.utilisateur, d, True)
            n += 1
    ctx.db.commit()
    return rediriger("/heures/a-valider", f"{n} déclaration(s) validée(s).")


@routeur.get("/ecrire")
def ecrire_form(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    cible, ident = request.query_params.get("cible", ""), request.query_params.get("id", "")
    tache = request.query_params.get("tache", "")
    tache_id = int(tache) if tache.isdigit() else None
    retour_si_refus(request, "/heures/gestion")
    gens, quoi = h.destinataires_ecrire(ctx.db, ctx.utilisateur, cible, int(ident) if ident.isdigit() else 0, tache_id)
    ev = ctx.db.get(EvenementHeures, int(ident)) if cible == "evenement" and ident.isdigit() else None
    return page(request, ctx, "heures/ecrire.html", cible=cible, ident=ident, quoi=quoi, nombre=len([g for g in gens if g.id != ctx.utilisateur.id]),
                ev=ev, tache_id=tache_id, valeurs={})


@routeur.post("/ecrire")
async def ecrire(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    cible, ident = texte(f, "cible", 12), entier(f, "id") or 0
    retour_si_refus(request, f"/heures/ecrire?cible={cible}&id={ident}")
    n = h.ecrire(ctx.db, ctx.utilisateur, cible, ident, entier(f, "tache") or None, texte(f, "sujet", 200), texte(f, "texte", 2100))
    ctx.db.commit()
    return rediriger("/heures/gestion#envois", f"Message envoyé à {n} personne(s).")
