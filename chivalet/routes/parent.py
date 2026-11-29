"""Espace parent : accueil et « Ma famille »."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, select

from .. import mail, services
from ..models import Invitation, Journal, Utilisateur, maintenant
from ..services import Refus
from ..web import Contexte, exige, formulaire, page, rediriger, texte

routeur = APIRouter(prefix="/parent")
parent = exige("parent")


def _demandes_accueil(ctx: Contexte) -> list[Utilisateur]:
    return list(ctx.db.scalars(select(Utilisateur).where(Utilisateur.famille_attente_id == ctx.utilisateur.famille_id)))


@routeur.get("")
def accueil(request: Request, ctx: Contexte = Depends(parent)) -> Response:
    from datetime import date

    from .. import informations as info
    from ..models import Publication

    db, u = ctx.db, ctx.utilisateur
    visibles = info.filtre_visibles(db, u, "parent")
    pubs = db.scalars(select(Publication).where(visibles).order_by(Publication.cree_le.desc()).limit(5)).all()
    a_venir = db.scalars(select(Publication).where(visibles, Publication.type == "evenement",
                                                   Publication.date_evenement >= date.today())
                         .order_by(Publication.date_evenement).limit(3)).all()
    reponses = {p.id: info.reponse_famille(db, p, u.famille_id) for p in [*pubs, *a_venir]}
    # à répondre : publications récentes qui demandent une réponse et n'en ont pas encore
    a_repondre = db.scalars(select(Publication).where(visibles, Publication.reponse != "aucune",
                                                      Publication.cree_le >= maintenant() - timedelta(days=60))
                            .order_by(Publication.cree_le.desc())).all()
    a_repondre = [p for p in a_repondre if not info.reponse_famille(db, p, u.famille_id)
                  and not (p.date_evenement and p.date_evenement < date.today())]
    from .. import documents as doc
    from ..annees import annee_courante

    docs_a_faire = []
    for d in doc.demandes_de_la_famille(db, u.famille, annee_courante(db)):
        for lg in doc.lignes(db, d, [u.famille]):
            if lg.statut in ("attente", "retard", "refaire"):
                docs_a_faire.append((d, lg))
    docs_a_faire.sort(key=lambda x: ({"refaire": 0, "retard": 1}.get(x[1].statut, 2), x[0].date_limite))
    return page(request, ctx, "parent/accueil.html", famille=u.famille, demandes=_demandes_accueil(ctx),
                pubs=pubs, a_venir=a_venir, reponses=reponses, a_repondre=a_repondre, docs_a_faire=docs_a_faire)


@routeur.get("/famille")
def ma_famille(request: Request, ctx: Contexte = Depends(parent)) -> Response:
    f = ctx.utilisateur.famille
    invitations = ctx.db.scalars(
        select(Invitation).where(Invitation.famille_id == f.id, Invitation.utilisee_le.is_(None),
                                 Invitation.annulee.is_(False), Invitation.expire_le > maintenant())
    ).all()
    return page(request, ctx, "parent/famille.html", famille=f, demandes=_demandes_accueil(ctx), invitations=invitations)


@routeur.post("/famille")
async def enregistrer_famille(request: Request, ctx: Contexte = Depends(parent)) -> Response:
    f = await formulaire(request, ctx)
    fam = ctx.utilisateur.famille
    fam.contact_urgence = texte(f, "contact_urgence", 200)
    di = texte(f, "droit_image", 10)
    fam.droit_image = di if di in ("autorise", "refuse") else None
    services.journaliser(ctx.db, ctx.utilisateur, "famille modifiée par un parent", f"{fam.nom} : contact d'urgence, droit à l'image")
    ctx.db.commit()
    return rediriger("/parent/famille", "Enregistré.")


@routeur.post("/inviter")
async def inviter(request: Request, ctx: Contexte = Depends(parent)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    u = ctx.utilisateur
    # au plus 5 invitations par jour et par famille, pour éviter les envois en rafale
    recentes = db.scalar(select(func.count()).select_from(Invitation).where(
        Invitation.famille_id == u.famille_id, Invitation.cree_le > maintenant() - timedelta(days=1)))
    if (recentes or 0) >= 5:
        return rediriger("/parent/famille", "Vous avez déjà envoyé plusieurs invitations aujourd'hui : réessayez demain.", "erreur")
    try:
        res = services.creer_invitation(db, u, texte(f, "email", 254), "parent", texte(f, "nom", 120), famille=u.famille)
        db.commit()
    except Refus as e:
        db.rollback()
        return rediriger("/parent/famille", str(e), "erreur")
    return rediriger("/parent/famille#invitations",
                     f"Invitation envoyée par mail à {res.invitation.email}. Vous pouvez aussi lui transmettre ce lien :",
                     lien=res.lien)


@routeur.post("/invitation/{inv_id}/annuler")
async def annuler_invitation(inv_id: int, request: Request, ctx: Contexte = Depends(parent)) -> Response:
    await formulaire(request, ctx)
    inv = ctx.db.get(Invitation, inv_id)
    if not inv or inv.famille_id != ctx.utilisateur.famille_id:
        raise HTTPException(404)
    inv.annulee = True
    ctx.db.commit()
    return rediriger("/parent/famille", "Invitation annulée.")


@routeur.post("/accueil/{user_id}")
async def accueil_reponse(user_id: int, request: Request, ctx: Contexte = Depends(parent)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    demandeur = db.get(Utilisateur, user_id)
    if not demandeur:
        raise HTTPException(404)
    accepter = texte(f, "reponse", 10) == "oui"
    try:
        services.repondre_accueil(db, ctx.utilisateur, demandeur, accepter)
        db.commit()
    except Refus as e:
        db.rollback()
        return rediriger("/parent/famille", str(e), "erreur")
    return rediriger("/parent/famille", f"{demandeur.nom} fait maintenant partie de la famille." if accepter
                     else "Refus enregistré : le bureau et la direction sont prévenus.")


@routeur.post("/demande-modification")
async def demande_modification(request: Request, ctx: Contexte = Depends(parent)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    u = ctx.utilisateur
    contenu = texte(f, "message", 1000)
    if len(contenu) < 3:
        return rediriger("/parent/famille", "Écrivez ce qu'il faut changer.", "erreur")
    recentes = db.scalar(select(func.count()).select_from(Journal).where(
        Journal.utilisateur_id == u.id, Journal.action == "demande de modification",
        Journal.le > maintenant() - timedelta(hours=1)))
    if (recentes or 0) >= 3:
        return rediriger("/parent/famille", "Vous avez déjà envoyé plusieurs demandes : réessayez dans une heure.", "erreur")
    bureau = services.comptes_avec_role(db, "bureau")
    if not bureau:
        return rediriger("/parent/famille", "Aucun membre du bureau n'est inscrit dans l'appli.", "erreur")
    fam = u.famille
    for b in bureau:
        mail.mettre_en_file(
            db, b.email, f"Modification demandée : famille {fam.nom} ({u.nom})",
            f"{u.nom} (famille {fam.nom}) demande une modification :\n\n{contenu}\n\n"
            f"À faire dans l'appli : {services.lien(f'/bureau/familles/{fam.id}')}\nPour lui répondre : {u.email}")
    services.journaliser(db, u, "demande de modification", f"famille {fam.nom}")
    db.commit()
    return rediriger("/parent/famille", "Demande envoyée au bureau.")
