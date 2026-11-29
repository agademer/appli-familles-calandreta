"""Heures associatives (livrable 5) : onglet Oras des parents, gestion (porteurs, responsables), bureau."""
from __future__ import annotations

import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select

from .. import heures as h
from ..annees import annee_courante
from ..models import (
    ETATS_CAUTION,
    STATUTS_HEURES,
    Caution,
    Commission,
    Declaration,
    Envoi,
    EvenementHeures,
    Famille,
    Inscription,
    MembreCommission,
    SituationHeures,
    Tache,
    Utilisateur,
)
from ..services import Refus
from ..web import Contexte, connecte, entier, exige, formulaire, liste, page, rediriger, texte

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
    ev = ctx.db.get(EvenementHeures, eid)
    if not ev:
        raise HTTPException(404, "Événement introuvable.")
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
    t = ctx.db.get(Tache, tid)
    if not t:
        raise HTTPException(404)
    oui = texte(f, "action", 12) == "inscrire"
    try:
        h.inscrire(ctx.db, ctx.utilisateur, t, oui)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/heures/evenements/{t.evenement_id}#t{tid}", str(e), "erreur")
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
    d = ctx.db.get(Declaration, did)
    if not d:
        raise HTTPException(404)
    try:
        h.supprimer_declaration(ctx.db, ctx.utilisateur, d)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger("/heures#mes-heures", str(e), "erreur")
    return rediriger("/heures#mes-heures", "Déclaration supprimée.")


@routeur.post("/commissions/{cid}/rejoindre")
async def rejoindre(cid: int, request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    f = await formulaire(request, ctx)
    c = ctx.db.get(Commission, cid)
    if not c:
        raise HTTPException(404)
    oui = texte(f, "action", 10) == "rejoindre"
    try:
        h.rejoindre(ctx.db, ctx.utilisateur, c, oui)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger("/heures#commissions", str(e), "erreur")
    return rediriger("/heures#commissions", f"Vous avez rejoint « {c.nom} »." if oui else f"Vous avez quitté « {c.nom} ».")


@routeur.post("/contacter")
async def contacter(request: Request, ctx: Contexte = Depends(_acces)) -> Response:
    f = await formulaire(request, ctx)
    cible, ident = texte(f, "cible", 12), entier(f, "id") or 0
    retour = f"/heures/evenements/{ident}" if cible == "porteur" else "/heures#commissions"
    try:
        h.contacter(ctx.db, ctx.utilisateur, cible, ident, texte(f, "texte", 1200))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(retour, str(e), "erreur")
    return rediriger(retour, "Question envoyée. La réponse arrivera par mail.")


# ---------------------------------------------------------------- gestion : porteurs, responsables, bureau

@routeur.get("/gestion")
def gestion(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    annee = annee_courante(db)
    tous = db.scalars(select(EvenementHeures).where(EvenementHeures.annee == annee).order_by(EvenementHeures.date)).all()
    evenements = [e for e in tous if h.peut_gerer_evenement(u, e)]
    envois = db.scalars(select(Envoi).where(Envoi.auteur_id == u.id).order_by(Envoi.le.desc()).limit(20)).all()
    return page(request, ctx, "heures/gestion.html", annee=annee, evenements=evenements, a_valider=h.a_valider(db, u, annee),
                commissions=db.scalars(select(Commission).where(Commission.active.is_(True)).order_by(Commission.nom)).all()
                if u.a_role("bureau") else h.commissions_responsable(db, u), envois=envois, aujourdhui=date.today())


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
    try:
        h.enregistrer_tache(ctx.db, ctx.utilisateur, ev, None, texte(f, "nom", 120), texte(f, "debut", 5), texte(f, "fin", 5),
                            texte(f, "heures", 6), texte(f, "places", 4))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/heures/evenements/{eid}#taches", str(e), "erreur")
    return rediriger(f"/heures/evenements/{eid}#taches", "Tâche ajoutée.")


@routeur.post("/taches/{tid}")
async def tache_modifier(tid: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    t = ctx.db.get(Tache, tid)
    if not t:
        raise HTTPException(404)
    eid = t.evenement_id
    try:
        if texte(f, "action", 12) == "supprimer":
            h.supprimer_tache(ctx.db, ctx.utilisateur, t)
        else:
            h.enregistrer_tache(ctx.db, ctx.utilisateur, t.evenement, t, texte(f, "nom", 120), texte(f, "debut", 5),
                                texte(f, "fin", 5), texte(f, "heures", 6), texte(f, "places", 4))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/heures/evenements/{eid}#t{tid}", str(e), "erreur")
    return rediriger(f"/heures/evenements/{eid}#taches", "Enregistré.")


@routeur.post("/taches/{tid}/presents")
async def presents(tid: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    t = ctx.db.get(Tache, tid)
    if not t:
        raise HTTPException(404)
    try:
        n = h.noter_presents(ctx.db, ctx.utilisateur, t, {int(x) for x in liste(f, "presents") if x.isdigit()})
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/heures/evenements/{t.evenement_id}#t{tid}", str(e), "erreur")
    return rediriger(f"/heures/evenements/{t.evenement_id}#t{tid}", f"{n} présence(s) notée(s) : heures validées.")


@routeur.post("/declarations/{did}/traiter")
async def traiter(did: int, request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    d = ctx.db.get(Declaration, did)
    if not d:
        raise HTTPException(404)
    retour = texte(f, "retour", 80)
    retour = retour if retour.startswith("/heures") else "/heures/gestion#a-valider"
    try:
        h.traiter(ctx.db, ctx.utilisateur, d, texte(f, "action", 10) == "valider", texte(f, "motif", 300))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(retour, str(e), "erreur")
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
    return rediriger("/heures/gestion#a-valider", f"{n} déclaration(s) validée(s).")


@routeur.get("/ecrire")
def ecrire_form(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    cible, ident = request.query_params.get("cible", ""), request.query_params.get("id", "")
    tache = request.query_params.get("tache", "")
    tache_id = int(tache) if tache.isdigit() else None
    try:
        gens, quoi = h.destinataires_ecrire(ctx.db, ctx.utilisateur, cible, int(ident) if ident.isdigit() else 0, tache_id)
    except Refus as e:
        return rediriger("/heures/gestion", str(e), "erreur")
    ev = ctx.db.get(EvenementHeures, int(ident)) if cible == "evenement" and ident.isdigit() else None
    return page(request, ctx, "heures/ecrire.html", cible=cible, ident=ident, quoi=quoi, nombre=len([g for g in gens if g.id != ctx.utilisateur.id]),
                ev=ev, tache_id=tache_id, valeurs={})


@routeur.post("/ecrire")
async def ecrire(request: Request, ctx: Contexte = Depends(_gestion)) -> Response:
    f = await formulaire(request, ctx)
    cible, ident = texte(f, "cible", 12), entier(f, "id") or 0
    try:
        n = h.ecrire(ctx.db, ctx.utilisateur, cible, ident, entier(f, "tache") or None, texte(f, "sujet", 200), texte(f, "texte", 2100))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/heures/ecrire?cible={cible}&id={ident}", str(e), "erreur")
    return rediriger("/heures/gestion#envois", f"Message envoyé à {n} personne(s).")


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
    try:
        if texte(f, "action", 12) == "ajuster":
            h.ajuster(ctx.db, ctx.utilisateur, p, texte(f, "heures", 6), texte(f, "motif", 200), None)
        else:
            h.regler_situation(ctx.db, ctx.utilisateur, p, texte(f, "heures_dues", 6), bool(f.get("forfait")), texte(f, "motif", 200))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/heures/parents/{uid}", str(e), "erreur")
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
    try:
        r.heures_dues = h._heures(texte(f, "heures_dues", 6), "Heures dues")
    except Refus as e:
        return rediriger("/heures/reglages", str(e), "erreur")
    cats = [c.strip()[:60] for c in liste(f, "categories") + texte(f, "autre", 60).split("|") if c.strip()]
    r.categories = "|".join(dict.fromkeys(cats))
    r.compter_commissions, r.relances = bool(f.get("compter_commissions")), bool(f.get("relances"))
    r.montant_caution = texte(f, "montant_caution", 20)
    h.journaliser(ctx.db, ctx.utilisateur, "réglages des heures", f"{r.annee} : {r.heures_dues:g} h, {r.categories}")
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
    h.journaliser(db, ctx.utilisateur, "commission enregistrée", nom)
    db.commit()
    return rediriger(f"/heures/commissions/{c.id}", "Commission enregistrée.")


@routeur.get("/commissions/{cid}")
def commission(cid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    c = ctx.db.get(Commission, cid)
    if not c:
        raise HTTPException(404)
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
    fam = ctx.db.get(Famille, fid)
    if not fam:
        raise HTTPException(404)
    try:
        h.regler_caution(ctx.db, ctx.utilisateur, fam, texte(f, "etat", 10), texte(f, "note", 200))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger("/heures/cautions", str(e), "erreur")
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
__all__ = ["routeur", "MembreCommission"]
