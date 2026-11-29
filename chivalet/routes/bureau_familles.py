"""Bureau : les familles (liste, fiche, enfants, parents, invitation dans une famille, doublons, suppression)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from .. import services
from ..models import NIVEAUX, Classe, Enfant, Famille, Invitation, Utilisateur, maintenant
from ..services import Refus
from ..web import Contexte, entier, formulaire, page, rediriger, retour_si_refus, texte, trouver
from .bureau import _classe_ou_rien, _classes, _famille, bureau

routeur = APIRouter(prefix="/bureau")


# ---------------------------------------------------------------- familles

@routeur.get("/familles")
def familles(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    q = (request.query_params.get("q") or "").strip()[:80]
    classe_id = request.query_params.get("classe") or ""
    requete = select(Famille).options(selectinload(Famille.enfants), selectinload(Famille.parents)).order_by(Famille.nom)
    if q:
        motif = f"%{q.lower()}%"
        requete = requete.where(or_(
            func.lower(Famille.nom).like(motif),
            Famille.id.in_(select(Enfant.famille_id).where(func.lower(Enfant.prenom).like(motif))),
            Famille.id.in_(select(Utilisateur.famille_id).where(or_(func.lower(Utilisateur.nom).like(motif),
                                                                    Utilisateur.email.like(motif)))),
        ))
    if classe_id == "aucune":
        requete = requete.where(Famille.id.in_(select(Enfant.famille_id).where(Enfant.classe_id.is_(None))))
    elif classe_id.isdigit():
        requete = requete.where(Famille.id.in_(select(Enfant.famille_id).where(Enfant.classe_id == int(classe_id))))
    return page(request, ctx, "bureau/familles.html", familles=ctx.db.scalars(requete).all(), q=q,
                classe_id=classe_id, classes=_classes(ctx))


@routeur.get("/familles/nouvelle")
def nouvelle_famille(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    return page(request, ctx, "bureau/famille_nouvelle.html")


@routeur.post("/familles/nouvelle")
async def creer_famille(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    """Famille créée par le bureau (sans compte) : on invite ensuite les parents depuis sa fiche."""
    f = await formulaire(request, ctx)
    nom = " ".join(texte(f, "nom", 120).split())
    if len(nom) < 2:
        return rediriger("/bureau/familles/nouvelle", "Indiquez le nom de la famille.", "erreur")
    fam = Famille(nom=nom)
    ctx.db.add(fam)
    services.journaliser(ctx.db, ctx.utilisateur, "famille créée", nom)
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{fam.id}", "Famille créée. Ajoutez ses enfants et invitez ses parents.")


@routeur.get("/familles/{fid}")
def fiche_famille(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = _famille(ctx, fid)
    db = ctx.db
    attente = db.scalars(select(Utilisateur).where(Utilisateur.famille_attente_id == f.id)).all()
    invitations = db.scalars(select(Invitation).where(
        Invitation.famille_id == f.id, Invitation.utilisee_le.is_(None), Invitation.annulee.is_(False),
        Invitation.expire_le > maintenant())).all()
    doublons = {e.id: services.doublons_possibles(db, e) for e in f.enfants}
    from .. import documents as doc
    from ..annees import annee_courante

    docs = [(d, doc.lignes(db, d, [f])) for d in doc.demandes_de_la_famille(db, f, annee_courante(db))]
    autres = db.scalars(select(Famille).where(Famille.id != f.id).order_by(Famille.nom)).all()
    suggerees = {d.famille_id for ds in doublons.values() for d in ds}
    return page(request, ctx, "bureau/famille.html", famille=f, attente=attente, invitations=invitations,
                doublons=doublons, classes=_classes(ctx), docs=docs, autres=autres, suggerees=suggerees)


@routeur.post("/familles/{fid}")
async def modifier_famille(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    fam = _famille(ctx, fid)
    nom = " ".join(texte(f, "nom", 120).split())
    if len(nom) < 2:
        return rediriger(f"/bureau/familles/{fid}", "Indiquez le nom de la famille.", "erreur")
    changements = []
    if nom != fam.nom:
        changements.append(f"nom : {fam.nom} → {nom}")
        fam.nom = nom
    cu = texte(f, "contact_urgence", 200)
    if cu != fam.contact_urgence:
        changements.append("contact d'urgence")
        fam.contact_urgence = cu
    di = texte(f, "droit_image", 10) or None
    if di in (None, "autorise", "refuse") and di != fam.droit_image:
        changements.append("droit à l'image")
        fam.droit_image = di
    if changements:
        services.journaliser(ctx.db, ctx.utilisateur, "famille modifiée", f"{fam.nom} : " + ", ".join(changements))
        services.prevenir_famille(ctx.db, fam, "Votre famille a été mise à jour",
                                  f"{ctx.utilisateur.nom} (bureau) a modifié les informations de votre famille : "
                                  + ", ".join(changements) + ".\nSi quelque chose ne va pas, utilisez « Demander une "
                                  f"modification » : {services.lien('/parent/famille')}")
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{fid}", "Enregistré.")


def _lire_enfant(f: dict, ctx: Contexte) -> tuple[str, str, date | None, Classe | None]:
    prenom = " ".join(texte(f, "prenom", 80).split())
    niveau = texte(f, "niveau", 4)
    if not prenom or niveau not in NIVEAUX:
        raise Refus("Indiquez le prénom et le niveau.")
    brut = texte(f, "date_naissance", 10)
    d = None
    if brut:
        try:
            d = date.fromisoformat(brut)
        except ValueError as e:
            raise Refus("Date de naissance incorrecte.") from e
    return prenom, niveau, d, _classe_ou_rien(ctx, entier(f, "classe"))


@routeur.post("/familles/{fid}/enfants")
async def ajouter_enfant(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    fam = _famille(ctx, fid)
    retour_si_refus(request, f"/bureau/familles/{fid}")
    prenom, niveau, d, classe = _lire_enfant(f, ctx)
    ctx.db.add(Enfant(prenom=prenom, niveau=niveau, date_naissance=d, classe_id=classe.id if classe else None, famille_id=fam.id))
    services.journaliser(ctx.db, ctx.utilisateur, "enfant ajouté", f"{prenom} · famille {fam.nom}")
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{fid}", f"{prenom} ajouté.")


@routeur.post("/enfants/{eid}")
async def modifier_enfant(eid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    e = trouver(ctx, Enfant, eid)
    if texte(f, "action", 12) == "supprimer":
        services.journaliser(ctx.db, ctx.utilisateur, "enfant supprimé", f"{e.prenom} · famille {e.famille.nom}")
        fid = e.famille_id
        ctx.db.delete(e)
        ctx.db.commit()
        return rediriger(f"/bureau/familles/{fid}", "Enfant supprimé.")
    retour_si_refus(request, f"/bureau/familles/{e.famille_id}")
    e.prenom, e.niveau, e.date_naissance, classe = _lire_enfant(f, ctx)
    e.classe_id = classe.id if classe else None
    e.ancien_eleve = bool(f.get("ancien_eleve"))
    services.journaliser(ctx.db, ctx.utilisateur, "enfant modifié", f"{e.prenom} · famille {e.famille.nom}")
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{e.famille_id}", "Enregistré.")


@routeur.post("/familles/{fid}/inviter")
async def inviter_parent(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    fam = _famille(ctx, fid)
    retour_si_refus(request, f"/bureau/familles/{fid}")
    res = services.creer_invitation(ctx.db, ctx.utilisateur, texte(f, "email", 254), "parent", texte(f, "nom", 120), famille=fam)
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{fid}", f"Invitation envoyée à {res.invitation.email}. Lien à transmettre si besoin :",
                     lien=res.lien)


@routeur.post("/familles/{fid}/retirer/{uid}")
async def retirer_parent(fid: int, uid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    await formulaire(request, ctx)
    u = ctx.db.get(Utilisateur, uid)
    if not u or u.famille_id != fid:
        raise HTTPException(404)
    retour_si_refus(request, f"/bureau/familles/{fid}")
    services.retirer_de_la_famille(ctx.db, ctx.utilisateur, u)
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{fid}", f"{u.nom} ne voit plus les informations de la famille.")


@routeur.post("/familles/{fid}/supprimer")
async def supprimer_famille(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    fam = _famille(ctx, fid)
    retour_si_refus(request, f"/bureau/familles/{fid}")
    sup, gardes = services.supprimer_famille(ctx.db, ctx.utilisateur, fam, texte(f, "confirmation", 120))
    ctx.db.commit()
    return rediriger("/bureau/familles", f"Famille supprimée ({sup} compte(s) supprimé(s), {gardes} compte(s) de l'équipe gardé(s)).")


@routeur.post("/familles/{fid}/fusionner")
async def fusionner(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    """Doublon : la fiche ouverte (fid) est gardée, l'autre y est réunie puis supprimée."""
    f = await formulaire(request, ctx)
    garder = _famille(ctx, fid)
    autre = ctx.db.get(Famille, entier(f, "autre") or 0)
    if autre is None:
        return rediriger(f"/bureau/familles/{fid}", "Choisissez la famille en double.", "erreur")
    retour_si_refus(request, f"/bureau/familles/{fid}")
    nom = services.fusionner_familles(ctx.db, ctx.utilisateur, garder, autre, texte(f, "confirmation", 120))
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{fid}", f"Fiches réunies : « {nom} » fait maintenant partie de cette famille.")
