"""Espace parent : accueil et « Ma famille »."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, select

from .. import mail, services
from ..models import Invitation, Journal, Utilisateur, maintenant
from ..services import Refus
from ..web import Contexte, exige, formulaire, liste, page, rediriger, texte

routeur = APIRouter(prefix="/parent")
parent = exige("parent")


def _demandes_accueil(ctx: Contexte) -> list[Utilisateur]:
    return list(ctx.db.scalars(select(Utilisateur).where(Utilisateur.famille_attente_id == ctx.utilisateur.famille_id)))


@routeur.get("")
def accueil(request: Request, ctx: Contexte = Depends(parent)) -> Response:
    """Accueil d'une famille : d'abord l'important, puis une partie par enfant, puis ce qui concerne toute la famille."""
    from datetime import date

    from .. import documents as doc
    from .. import informations as info
    from ..models import Publication, annee_scolaire

    db, u = ctx.db, ctx.utilisateur
    aujourdhui = date.today()
    visibles = info.filtre_visibles(db, u, "parent")
    pubs = db.scalars(select(Publication).where(visibles).order_by(Publication.cree_le.desc()).limit(5)).all()
    recentes = db.scalars(select(Publication).where(visibles, Publication.cree_le >= maintenant() - timedelta(days=60))
                          .order_by(Publication.cree_le.desc())).all()
    a_venir = db.scalars(select(Publication).where(visibles, Publication.type == "evenement",
                                                   Publication.date_evenement >= aujourdhui)
                         .order_by(Publication.date_evenement).limit(30)).all()
    tous = {p.id: p for p in [*pubs, *recentes, *a_venir]}.values()
    reponses = {p.id: info.reponse_famille(db, p, u.famille_id) for p in tous}

    def passee(p: Publication) -> bool:
        return bool(p.date_evenement and p.date_evenement < aujourdhui)

    # infos très importantes : visibles tant qu'une réponse est attendue, sinon 30 jours
    importantes = [p for p in recentes if p.important and not passee(p)
                   and (not reponses[p.id] if p.reponse != "aucune" else p.cree_le >= maintenant() - timedelta(days=30))]
    ids_importants = {p.id for p in importantes}
    a_repondre = [p for p in recentes if p.reponse != "aucune" and not reponses[p.id] and not passee(p)
                  and p.id not in ids_importants]

    docs = []  # (demande, ligne) : documents obligatoires restant à rendre
    for d in doc.demandes_de_la_famille(db, u.famille, annee_scolaire()):
        for lg in doc.lignes(db, d, [u.famille]):
            if lg.statut in ("attente", "retard", "refaire"):
                docs.append((d, lg))
    docs.sort(key=lambda x: ({"refaire": 0, "retard": 1}.get(x[1].statut, 2), x[0].date_limite))

    enfants = [e for e in u.famille.enfants if not e.ancien_eleve]
    par_enfant = []
    for e in enfants:
        par_enfant.append({
            "enfant": e,
            "docs": [(d, lg) for d, lg in docs if lg.enfant and lg.enfant.id == e.id],
            "a_repondre": [p for p in a_repondre if p.classe_id and p.classe_id == e.classe_id],
            "a_venir": [p for p in a_venir if p.classe_id and p.classe_id == e.classe_id and p.id not in ids_importants][:3],
        })
    famille_bloc = {
        "docs": [(d, lg) for d, lg in docs if not lg.enfant],
        "a_repondre": [p for p in a_repondre if not p.classe_id],
        "a_venir": [p for p in a_venir if not p.classe_id and p.id not in ids_importants][:3],
    }
    nb_urgents = sum(1 for _, lg in docs if lg.statut in ("retard", "refaire"))
    return page(request, ctx, "parent/accueil.html", famille=u.famille, demandes=_demandes_accueil(ctx), pubs=pubs,
                reponses=reponses, importantes=importantes, par_enfant=par_enfant, famille_bloc=famille_bloc,
                nb_urgents=nb_urgents)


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
    try:
        lignes = services.lire_contacts(liste(f, "contact_nom[]"), liste(f, "contact_lien[]"), liste(f, "contact_tel[]"))
    except Refus as e:
        return rediriger("/parent/famille", str(e), "erreur")
    services.enregistrer_contacts(ctx.db, fam, lignes)
    di = texte(f, "droit_image", 10)
    fam.droit_image = di if di in ("autorise", "refuse") else None
    services.journaliser(ctx.db, ctx.utilisateur, "famille modifiée par un parent", f"{fam.nom} : contacts d'urgence, droit à l'image")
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
