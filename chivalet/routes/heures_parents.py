"""Heures associatives, côté parents (onglet « Oras ») : bilan, inscriptions, déclarations, commissions.

Aussi les outils communs aux pages des heures (accès, événement introuvable, lecture d'une date).
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select

from .. import heures as h
from ..annees import annee_courante
from ..models import STATUTS_HEURES, Commission, Declaration, EvenementHeures, Inscription, Tache
from ..services import Refus
from ..web import Contexte, connecte, entier, exige, formulaire, page, rediriger, retour_si_refus, texte, trouver

routeur = APIRouter(prefix="/heures")
bureau = exige("bureau")


def _acces(ctx: Contexte = Depends(connecte)) -> Contexte:
    """Parents et bureau (la direction et les enseignants n'ont rien ici, sauf s'ils sont aussi parents)."""
    u = ctx.utilisateur
    if not (h.est_parent(u) or u.a_role("bureau")):
        raise HTTPException(403, "Les heures associatives concernent les parents adhérents.")
    return ctx


def _gestion(ctx: Contexte = Depends(_acces)) -> Contexte:
    if not h.a_un_role_heures(ctx.db, ctx.utilisateur):
        raise HTTPException(403, "Réservé aux porteurs de projet, aux responsables de commission et au bureau.")
    return ctx


def _ev(ctx: Contexte, eid: int) -> EvenementHeures:
    ev = trouver(ctx, EvenementHeures, eid, "Événement introuvable.")
    return ev


def _date(f: dict, cle: str) -> date | None:
    try:
        return date.fromisoformat(texte(f, cle, 10)) if texte(f, cle, 10) else None
    except ValueError as e:
        raise Refus("Date incorrecte.") from e



# ---------------------------------------------------------------- Oras (parents)

@routeur.get("")
def oras(request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    annee = annee_courante(db)
    r = h.reglage(db, annee)
    db.commit()
    a_venir = db.scalars(select(EvenementHeures).where(EvenementHeures.annee == annee, EvenementHeures.date >= date.today())
                         .order_by(EvenementHeures.date)).all()
    mes_inscriptions = set(db.scalars(select(Inscription.tache_id).where(Inscription.utilisateur_id == u.id)))
    autres = [p for p in (u.famille.parents if u.famille else []) if p.id != u.id and p.actif]
    commissions = db.scalars(select(Commission).where(Commission.active.is_(True)).order_by(Commission.categorie, Commission.nom)).all()
    return page(request, ctx, "heures/oras.html", annee=annee, r=r, b=h.bilan(db, u, annee) if h.est_parent(u) else None,
                autres=[(p, h.bilan(db, p, annee)) for p in autres], a_venir=a_venir, mes_inscriptions=mes_inscriptions,
                commissions=commissions, membre=h.commissions_membre(db, u), gestion=h.a_un_role_heures(db, u),
                STATUTS=STATUTS_HEURES)


@routeur.get("/evenements/{eid}")
def evenement(eid: int, request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    ev = _ev(ctx, eid)
    mes = set(db.scalars(select(Inscription.tache_id).where(Inscription.utilisateur_id == u.id)))
    return page(request, ctx, "heures/evenement.html", ev=ev, mes=mes, gerer=h.peut_gerer_evenement(u, ev),
                organiser=h.peut_organiser_evenement(u, ev, ev.commission_id), aujourdhui=date.today(), parent=h.est_parent(u))


@routeur.post("/taches/{tid}/inscription")
async def inscription(tid: int, request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    f = await formulaire(request, ctx)
    t = trouver(ctx, Tache, tid)
    oui = texte(f, "action", 12) == "inscrire"
    retour_si_refus(request, f"/heures/evenements/{t.evenement_id}#t{tid}")
    h.inscrire(ctx.db, ctx.utilisateur, t, oui)
    ctx.db.commit()
    return rediriger(f"/heures/evenements/{t.evenement_id}#t{tid}", "Vous êtes inscrit. Merci !" if oui else "Désinscription enregistrée.")


def _form_declarer(request: Request, ctx: Contexte, d: Declaration | None = None, statut: int = 200, **v) -> Response:
    db, u = ctx.db, ctx.utilisateur
    annee = annee_courante(db)
    passes = db.scalars(select(EvenementHeures).where(EvenementHeures.annee == annee, EvenementHeures.date <= date.today())
                        .order_by(EvenementHeures.date.desc())).all()
    mes = set(db.scalars(select(Inscription.tache_id).where(Inscription.utilisateur_id == u.id)))
    commissions = db.scalars(select(Commission).where(Commission.id.in_(h.commissions_membre(db, u))).order_by(Commission.nom)).all()
    return page(request, ctx, "heures/declarer.html", statut=statut, d=d, passes=passes, mes=mes, commissions=commissions,
                r=h.reglage(db, annee), **v)


@routeur.get("/declarer")
def declarer_form(request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    d = None
    v: dict = {"quoi": "evenement", "evenement": request.query_params.get("evenement", "")}
    if request.query_params.get("modifier", "").isdigit():
        d = ctx.db.get(Declaration, int(request.query_params["modifier"]))
        if not d or d.declare_par_id != ctx.utilisateur.id or d.statut == "valide":
            raise HTTPException(404)
        v = {"quoi": "evenement" if d.evenement_id else "commission", "evenement": str(d.evenement_id or ""),
             "tache": str(d.tache_id or ""), "commission": str(d.commission_id or ""), "libelle": d.libelle,
             "date": d.date.isoformat(), "preparation": f"{d.preparation:g}", "participation": f"{d.participation:g}",
             "commentaire": d.commentaire, "pour": d.utilisateur.email if d.utilisateur_id != ctx.utilisateur.id else ""}
    return _form_declarer(request, ctx, d, valeurs=v)


@routeur.post("/declarer")
async def declarer(request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    f = await formulaire(request, ctx)
    db, u = ctx.db, ctx.utilisateur
    existante = db.get(Declaration, entier(f, "modifier") or 0) if entier(f, "modifier") else None
    try:
        quoi = texte(f, "quoi", 12)
        # le choix de la tâche porte aussi l'événement : « <événement>-<tâche> » ou « <événement>-0 »
        ev_id = t_id = None
        if quoi == "evenement":
            choix = texte(f, "tache", 20)
            if "-" in choix:
                a, _, b = choix.partition("-")
                ev_id, t_id = (int(a) if a.isdigit() else None), (int(b) if b.isdigit() and b != "0" else None)
        d = h.declarer(db, u, existante, pour=texte(f, "pour", 254), evenement_id=ev_id, tache_id=t_id,
                       commission_id=entier(f, "commission") if quoi == "commission" else None, libelle=texte(f, "libelle", 200),
                       jour=_date(f, "date"), preparation=texte(f, "preparation", 6), participation=texte(f, "participation", 6),
                       commentaire=texte(f, "commentaire", 500))
        db.commit()
    except Refus as e:
        db.rollback()
        return _form_declarer(request, ctx, existante, statut=400, erreur=str(e), valeurs=f)
    return rediriger("/heures#mes-heures", f"Déclaration de {d.total:g} h envoyée pour validation." if d.total else "Présence déclarée, en attente de validation.")


@routeur.post("/declarations/{did}/supprimer")
async def supprimer_declaration(did: int, request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    await formulaire(request, ctx)
    d = trouver(ctx, Declaration, did)
    retour_si_refus(request, "/heures#mes-heures")
    h.supprimer_declaration(ctx.db, ctx.utilisateur, d)
    ctx.db.commit()
    return rediriger("/heures#mes-heures", "Déclaration supprimée.")


@routeur.post("/commissions/{cid}/rejoindre")
async def rejoindre(cid: int, request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    f = await formulaire(request, ctx)
    c = trouver(ctx, Commission, cid)
    oui = texte(f, "action", 10) == "rejoindre"
    retour_si_refus(request, "/heures#commissions")
    h.rejoindre(ctx.db, ctx.utilisateur, c, oui)
    ctx.db.commit()
    return rediriger("/heures#commissions", f"Vous avez rejoint « {c.nom} »." if oui else f"Vous avez quitté « {c.nom} ».")


@routeur.post("/contacter")
async def contacter(request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    f = await formulaire(request, ctx)
    cible, ident = texte(f, "cible", 12), entier(f, "id") or 0
    retour = f"/heures/evenements/{ident}" if cible == "porteur" else "/heures#commissions"
    retour_si_refus(request, retour)
    h.contacter(ctx.db, ctx.utilisateur, cible, ident, texte(f, "texte", 1200))
    ctx.db.commit()
    return rediriger(retour, "Question envoyée. La réponse arrivera par mail.")
