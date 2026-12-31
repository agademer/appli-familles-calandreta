"""Informations (livrable 2) : nouvelles, publier, agenda, photos, réponses, cloche des notifications."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy import select, update

from .. import informations as info
from .. import mise_en_forme, photos
from ..models import REPONSES, TYPES_PUBLICATION, Notification, Photo, Publication
from ..services import Refus
from ..web import Contexte, chemin_interne, connecte, fichiers, formulaire, liste, page, rediriger, texte

routeur = APIRouter()
PAR_PAGE = 20


def _avec_espace(ctx: Contexte = Depends(connecte)) -> Contexte:
    if not ctx.espace:
        raise HTTPException(403, "Votre compte est en attente.")
    return ctx


def _publication(ctx: Contexte, pid: int) -> Publication:
    pub = ctx.db.get(Publication, pid)
    if not pub or not info.peut_voir(ctx.db, ctx.utilisateur, pub):
        raise HTTPException(404, "Cette publication n'existe pas ou ne vous est pas destinée.")
    return pub


def _texte_publication(f: dict) -> str:
    """Le texte arrive en HTML depuis l'éditeur (format=html), ou en texte brut si le navigateur n'a pas JavaScript."""
    brut = str(f.get("texte", ""))[:mise_en_forme.TAILLE_MAX]
    return mise_en_forme.nettoyer(brut) if f.get("format") == "html" else mise_en_forme.depuis_texte(brut)


def _lire_saisie(f: dict) -> info.Saisie:
    brut = texte(f, "date_evenement", 10)
    try:
        d = date.fromisoformat(brut) if brut else None
    except ValueError as e:
        raise Refus("Date incorrecte.") from e
    dest = texte(f, "destinataires", 12)
    return info.Saisie(
        type=texte(f, "type", 12),
        titre=texte(f, "titre", 160),
        texte=_texte_publication(f),
        classe_id=int(dest) if dest.isdigit() else None,
        date_evenement=d,
        heure=texte(f, "heure", 20),
        lieu=texte(f, "lieu", 120),
        reponse=texte(f, "reponse", 10) or "aucune",
        important=bool(f.get("important")),
    )


# ---------------------------------------------------------------- liste et détail

@routeur.get("/nouvelles")
def nouvelles(request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    type_ = request.query_params.get("type", "")
    num = max(1, int(request.query_params.get("page", "1")) if request.query_params.get("page", "1").isdigit() else 1)
    q = select(Publication).where(info.filtre_visibles(db, u, ctx.espace))
    if type_ in TYPES_PUBLICATION:
        q = q.where(Publication.type == type_)
    pubs = db.scalars(q.order_by(Publication.cree_le.desc()).offset((num - 1) * PAR_PAGE).limit(PAR_PAGE + 1)).all()
    reponses = {p.id: info.reponse_famille(db, p, u.famille_id) for p in pubs} if ctx.espace == "parent" else {}
    return page(request, ctx, "informations/nouvelles.html", pubs=pubs[:PAR_PAGE], suite=len(pubs) > PAR_PAGE,
                num=num, type_=type_, reponses=reponses, peut_publier=info.peut_publier(u) and ctx.espace != "parent")


@routeur.get("/nouvelles/{pid}")
def detail(pid: int, request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    pub = _publication(ctx, pid)
    u = ctx.utilisateur
    gerer = info.peut_gerer(u, pub)
    concerne = u.famille_id and (pub.classe_id is None or pub.classe_id in info.classes_de_la_famille(ctx.db, u.famille_id))
    return page(request, ctx, "informations/detail.html", pub=pub, gerer=gerer,
                bilan=info.bilan(ctx.db, pub) if gerer and pub.reponse != "aucune" else None,
                ma_reponse=info.reponse_famille(ctx.db, pub, u.famille_id), concerne=concerne,
                sans_image=info.sans_droit_image(ctx.db, pub.classe_id) if gerer and pub.photos else [])


@routeur.post("/nouvelles/{pid}/repondre")
async def repondre(pid: int, request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    f = await formulaire(request, ctx)
    pub = _publication(ctx, pid)
    try:
        info.repondre(ctx.db, ctx.utilisateur, pub, texte(f, "reponse", 5))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/nouvelles/{pid}", str(e), "erreur")
    return rediriger(chemin_interne(texte(f, "retour", 60), f"/nouvelles/{pid}"), "Réponse enregistrée.")


# ---------------------------------------------------------------- publier

def _formulaire_publier(request: Request, ctx: Contexte, pub: Publication | None = None, statut: int = 200, **v) -> Response:
    u = ctx.utilisateur
    dest = info.destinations_permises(ctx.db, u)
    # rappel du droit à l'image : quand on sait déjà pour quelle classe on publie
    if pub and pub.classe_id:
        sans_image = info.sans_droit_image(ctx.db, pub.classe_id)
    elif not pub and len(dest) == 1 and dest[0] is not None:
        sans_image = info.sans_droit_image(ctx.db, dest[0].id)
    else:
        sans_image = []
    return page(request, ctx, "informations/publier.html", statut=statut, pub=pub, destinations=dest,
                TYPES=TYPES_PUBLICATION, REPONSES=REPONSES, PHOTOS_MAX=photos.PHOTOS_MAX, sans_image=sans_image, **v)


@routeur.get("/nouvelles-publier")
def publier_formulaire(request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    if not info.peut_publier(ctx.utilisateur):
        raise HTTPException(403)
    return _formulaire_publier(request, ctx, valeurs={"type": request.query_params.get("type", "annonce")})


@routeur.post("/nouvelles-publier")
async def publier(request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    crees: list[str] = []
    try:
        s = _lire_saisie(f)
        pub, crees = info.publier(db, ctx.utilisateur, s, await fichiers(f, "photos"), prevenir=bool(f.get("prevenir")))
        db.commit()
    except Refus as e:
        db.rollback()
        for n in crees:
            photos.supprimer(n)
        return _formulaire_publier(request, ctx, statut=400, erreur=str(e), valeurs=f)
    return rediriger(f"/nouvelles/{pub.id}", "Publié." + (" Les familles concernées sont prévenues." if f.get("prevenir") else ""))


@routeur.get("/nouvelles/{pid}/modifier")
def modifier_formulaire(pid: int, request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    pub = _publication(ctx, pid)
    if not info.peut_gerer(ctx.utilisateur, pub):
        raise HTTPException(403)
    v = {"type": pub.type, "titre": pub.titre, "texte": pub.texte, "date_evenement": pub.date_evenement.isoformat() if pub.date_evenement else "",
         "heure": pub.heure, "lieu": pub.lieu, "reponse": pub.reponse, "important": "1" if pub.important else ""}
    return _formulaire_publier(request, ctx, pub=pub, valeurs=v)


@routeur.post("/nouvelles/{pid}/modifier")
async def modifier(pid: int, request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    pub = _publication(ctx, pid)
    crees: list[str] = []
    try:
        s = _lire_saisie(f)
        retirer = {int(x) for x in liste(f, "retirer") if x.isdigit()}
        crees, a_effacer = info.modifier(db, ctx.utilisateur, pub, s, await fichiers(f, "photos"), retirer)
        db.commit()
    except Refus as e:
        db.rollback()
        for n in crees:
            photos.supprimer(n)
        return _formulaire_publier(request, ctx, pub=pub, statut=400, erreur=str(e), valeurs=f)
    for n in a_effacer:
        photos.supprimer(n)
    return rediriger(f"/nouvelles/{pid}", "Modifications enregistrées.")


@routeur.post("/nouvelles/{pid}/supprimer")
async def supprimer(pid: int, request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    await formulaire(request, ctx)
    pub = _publication(ctx, pid)
    try:
        a_effacer = info.supprimer(ctx.db, ctx.utilisateur, pub)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/nouvelles/{pid}", str(e), "erreur")
    for n in a_effacer:
        photos.supprimer(n)
    return rediriger("/nouvelles", "Publication supprimée.")


# ---------------------------------------------------------------- photos protégées

@routeur.get("/photos/{phid}")
def photo(phid: int, ctx: Contexte = Depends(_avec_espace)) -> Response:
    ph = ctx.db.get(Photo, phid)
    if not ph or not info.peut_voir(ctx.db, ctx.utilisateur, ph.publication):
        raise HTTPException(404)
    try:
        chemin = photos.chemin(ph.fichier)
    except photos.PhotoRefusee as e:
        raise HTTPException(404) from e
    if not chemin.is_file():
        raise HTTPException(404)
    return FileResponse(chemin, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# ---------------------------------------------------------------- agenda

@routeur.get("/agenda")
def agenda(request: Request, ctx: Contexte = Depends(_avec_espace)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    passes = request.query_params.get("passes") == "1"
    aujourdhui = date.today()
    q = select(Publication).where(info.filtre_visibles(db, u, ctx.espace), Publication.type == "evenement")
    if passes:
        q = q.where(Publication.date_evenement < aujourdhui, Publication.date_evenement >= aujourdhui - timedelta(days=365))
        evts = db.scalars(q.order_by(Publication.date_evenement.desc())).all()
    else:
        q = q.where(Publication.date_evenement >= aujourdhui)
        evts = db.scalars(q.order_by(Publication.date_evenement)).all()
    reponses = {p.id: info.reponse_famille(db, p, u.famille_id) for p in evts} if ctx.espace == "parent" else {}
    return page(request, ctx, "informations/agenda.html", evts=evts, passes=passes, reponses=reponses)


# ---------------------------------------------------------------- cloche

@routeur.get("/notifications")
def notifications(request: Request, ctx: Contexte = Depends(connecte)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    lignes = db.scalars(select(Notification).where(Notification.utilisateur_id == u.id)
                        .order_by(Notification.id.desc()).limit(100)).all()
    nouvelles_ids = {n.id for n in lignes if not n.lu}
    r = page(request, ctx, "informations/notifications.html", lignes=lignes, nouvelles_ids=nouvelles_ids)
    if nouvelles_ids:
        db.execute(update(Notification).where(Notification.utilisateur_id == u.id, Notification.lu.is_(False)).values(lu=True))
        db.commit()
    return r

