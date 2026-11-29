"""L'équipe (bureau et direction) : comptes, rôles, enseignants, journal."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import func, or_, select

from .. import services
from ..models import Classe, DemandeEnseignant, EnseignantClasse, Journal, RoleUtilisateur, Utilisateur
from ..web import Contexte, entier, exige, formulaire, liste, page, rediriger, retour_si_refus, texte, trouver

routeur = APIRouter(prefix="/equipe")
equipe = exige("bureau", "direction")
bureau = exige("bureau")


def _classes(ctx: Contexte) -> list[Classe]:
    return list(ctx.db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)))


@routeur.get("")
def liste_equipe(request: Request, ctx: Contexte = Depends(equipe)) -> Response:
    db = ctx.db
    q = (request.query_params.get("q") or "").strip()[:80]
    ids = set(db.scalars(select(RoleUtilisateur.utilisateur_id)))
    ids |= set(db.scalars(select(DemandeEnseignant.utilisateur_id)))
    ids |= set(db.scalars(select(EnseignantClasse.utilisateur_id)))
    membres = db.scalars(select(Utilisateur).where(Utilisateur.id.in_(ids)).order_by(Utilisateur.nom)).all()
    trouves = []
    if q:
        motif = f"%{q.lower()}%"
        trouves = db.scalars(select(Utilisateur).where(or_(func.lower(Utilisateur.nom).like(motif),
                                                           Utilisateur.email.like(motif)))
                             .order_by(Utilisateur.nom).limit(50)).all()
    sans_rien = db.scalars(select(Utilisateur).where(
        Utilisateur.famille_id.is_(None), Utilisateur.famille_attente_id.is_(None), Utilisateur.id.not_in(ids))
        .order_by(Utilisateur.nom)).all()
    return page(request, ctx, "equipe/equipe.html", membres=membres, trouves=trouves, q=q, sans_rien=sans_rien,
                classes=_classes(ctx), demandes={d.utilisateur_id for d in db.scalars(select(DemandeEnseignant))})


@routeur.post("/enseignant")
async def inviter_enseignant(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    cid = entier(f, "classe")
    classe = db.get(Classe, cid) if cid else None
    retour_si_refus(request, "/equipe")
    res = services.creer_invitation(db, ctx.utilisateur, texte(f, "email", 254), "enseignant", texte(f, "nom", 120),
                                    classe=classe)
    db.commit()
    return rediriger("/equipe", f"Invitation envoyée à {res.invitation.email}. La direction validera son accès après "
                     "l'inscription. Lien à transmettre si besoin :", lien=res.lien)


@routeur.get("/comptes/{uid}")
def compte(uid: int, request: Request, ctx: Contexte = Depends(equipe)) -> Response:
    u = trouver(ctx, Utilisateur, uid)
    journal = ctx.db.scalars(select(Journal).where(or_(Journal.utilisateur_id == u.id, Journal.detail.contains(u.email, autoescape=True)))
                             .order_by(Journal.id.desc()).limit(30)).all()
    return page(request, ctx, "equipe/compte.html", cible=u, classes=_classes(ctx), journal=journal,
                demande=ctx.db.get(DemandeEnseignant, u.id), **_roles_heures(ctx, u))


def _roles_heures(ctx: Contexte, u: Utilisateur) -> dict:
    """Pour la fiche : commissions (membre, responsable) et événements de l'année dont la personne est porteuse."""
    from ..annees import annee_courante
    from ..models import Commission, EvenementHeures, MembreCommission

    if not u.famille_id:
        return {"commissions": [], "membres": {}, "porte": []}
    db = ctx.db
    membres = {m.commission_id: m for m in db.scalars(select(MembreCommission).where(MembreCommission.utilisateur_id == u.id))}
    porte = db.scalars(select(EvenementHeures).where(EvenementHeures.annee == annee_courante(db),
                                                     EvenementHeures.porteurs.any(Utilisateur.id == u.id))
                       .order_by(EvenementHeures.date)).all()
    commissions = db.scalars(select(Commission).where(Commission.active.is_(True)).order_by(Commission.nom)).all()
    return {"commissions": commissions, "membres": membres, "porte": porte}


@routeur.post("/comptes/{uid}/commissions")
async def responsabilites(uid: int, request: Request, ctx: Contexte = Depends(equipe)) -> Response:
    """Le bureau coche les commissions dont la personne est responsable."""
    from .. import heures
    from ..models import Commission, MembreCommission

    f = await formulaire(request, ctx)
    u = trouver(ctx, Utilisateur, uid)
    voulues = {int(x) for x in liste(f, "responsable") if x.isdigit()}
    retour_si_refus(request, f"/equipe/comptes/{uid}#heures")
    actuelles = {m.commission_id for m in ctx.db.scalars(select(MembreCommission).where(
        MembreCommission.utilisateur_id == u.id, MembreCommission.responsable.is_(True)))}
    for cid in voulues ^ actuelles:
        c = trouver(ctx, Commission, cid)
        heures.nommer_responsable(ctx.db, ctx.utilisateur, c, u, cid in voulues)
    ctx.db.commit()
    return rediriger(f"/equipe/comptes/{uid}#heures", "Responsabilités enregistrées.")


@routeur.post("/comptes/{uid}/roles")
async def roles(uid: int, request: Request, ctx: Contexte = Depends(equipe)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    u = trouver(ctx, Utilisateur, uid)
    voulus = set(liste(f, "roles"))
    classes = {int(c) for c in liste(f, "classes") if c.isdigit()}
    # la direction ne voit pas forcément la case « bureau » : on garde ce qui n'est pas de son ressort
    if not ctx.utilisateur.a_role("bureau") and u.a_role("bureau"):
        voulus.add("bureau")
    if not ctx.utilisateur.a_role("direction") and u.a_role("direction"):
        voulus.add("direction")
    retour_si_refus(request, f"/equipe/comptes/{uid}")
    changements = services.changer_roles(db, ctx.utilisateur, u, voulus, classes, texte(f, "fonction", 80))
    db.commit()
    return rediriger(f"/equipe/comptes/{uid}", ("Changements : " + " ; ".join(changements) + ".") if changements
                     else "Rien n'a changé.", "succes" if changements else "info")


@routeur.post("/comptes/{uid}/actif")
async def activer(uid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    u = trouver(ctx, Utilisateur, uid)
    actif = texte(f, "actif", 3) == "oui"
    retour_si_refus(request, f"/equipe/comptes/{uid}")
    services.activer_compte(ctx.db, ctx.utilisateur, u, actif)
    ctx.db.commit()
    return rediriger(f"/equipe/comptes/{uid}", "Compte réactivé." if actif else "Compte désactivé : il ne peut plus se connecter.")


@routeur.post("/comptes/{uid}/nom")
async def renommer(uid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    """Le nom affiché se change par le bureau (il signe les messages envoyés aux autres parents)."""
    f = await formulaire(request, ctx)
    u = trouver(ctx, Utilisateur, uid)
    nom = " ".join(texte(f, "nom", 120).split())
    if len(nom) < 2:
        return rediriger(f"/equipe/comptes/{uid}", "Nom trop court.", "erreur")
    services.journaliser(ctx.db, ctx.utilisateur, "nom modifié", f"{u.email} : {u.nom} → {nom}")
    u.nom = nom
    ctx.db.commit()
    return rediriger(f"/equipe/comptes/{uid}", "Nom modifié.")


@routeur.get("/journal")
def journal(request: Request, ctx: Contexte = Depends(equipe)) -> Response:
    lignes = ctx.db.scalars(select(Journal).order_by(Journal.id.desc()).limit(300)).all()
    return page(request, ctx, "equipe/journal.html", lignes=lignes)
