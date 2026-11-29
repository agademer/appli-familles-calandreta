"""Espace bureau : tableau de bord, inscriptions à valider, invitations, classes, mails envoyés.

Les familles sont dans bureau_familles.py.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, select

from .. import services
from ..models import NIVEAUX, Classe, Demande, Depot, Enfant, Famille, Invitation, Mail, Paiement, Utilisateur, maintenant
from ..securite import normaliser_email
from ..services import Refus
from ..web import Contexte, entier, exige, formulaire, liste, page, rediriger, retour_si_refus, texte, trouver

routeur = APIRouter(prefix="/bureau")
bureau = exige("bureau")


def _classes(ctx: Contexte) -> list[Classe]:
    return list(ctx.db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)))


def _famille(ctx: Contexte, fid: int) -> Famille:
    return trouver(ctx, Famille, fid, "Famille introuvable.")


def _classe_ou_rien(ctx: Contexte, cid: int | None) -> Classe | None:
    return ctx.db.get(Classe, cid) if cid else None


# ---------------------------------------------------------------- tableau de bord

@routeur.get("")
def tableau(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    db = ctx.db
    compte = lambda q: db.scalar(select(func.count()).select_from(q.subquery())) or 0  # noqa: E731
    chiffres = {
        "familles": compte(select(Famille.id)),
        "enfants": compte(select(Enfant.id).where(Enfant.ancien_eleve.is_(False))),
        "a_placer": compte(select(Enfant.id).where(Enfant.classe_id.is_(None), Enfant.ancien_eleve.is_(False))),
        "invitations": compte(select(Invitation.id).where(Invitation.utilisee_le.is_(None), Invitation.annulee.is_(False),
                                                          Invitation.expire_le > maintenant())),
        "enseignants": len(services.demandes_enseignant(db)),
        "mails_echec": compte(select(Mail.id).where(Mail.statut == "echec")),
        "a_verifier": compte(select(Depot.id).join(Demande).where(Depot.statut == "recu", Demande.sante.is_(False))),
        "a_rattacher": compte(select(Paiement.id).where(Paiement.rattache.is_(False))),
    }
    from .. import heures
    from ..annees import annee_courante

    chiffres["annee"] = annee_courante(db)
    chiffres["heures"] = len(heures.a_valider(db, ctx.utilisateur, chiffres["annee"]))
    return page(request, ctx, "bureau/tableau.html", chiffres=chiffres, retards=services.accueils_en_retard(db),
                classes=_classes(ctx))


# ---------------------------------------------------------------- inscriptions à valider

@routeur.get("/inscriptions")
def inscriptions(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    db = ctx.db
    enfants = db.scalars(select(Enfant).where(Enfant.classe_id.is_(None), Enfant.ancien_eleve.is_(False))
                         .order_by(Enfant.cree_le)).all()
    doublons = {e.id: services.doublons_possibles(db, e) for e in enfants}
    classes = _classes(ctx)
    suggestions = {}
    for e in enfants:
        possibles = [c.id for c in classes if e.niveau in c.liste_niveaux]
        if len(possibles) == 1:
            suggestions[e.id] = possibles[0]
    return page(request, ctx, "bureau/inscriptions.html", enfants=enfants, doublons=doublons, classes=classes,
                suggestions=suggestions)


@routeur.post("/inscriptions")
async def valider_inscriptions(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    classes = {c.id: c for c in _classes(ctx)}
    n = 0
    familles: dict[int, list[str]] = {}
    for cle, val in f.items():
        if not cle.startswith("classe_") or not isinstance(val, str) or not val.isdigit():
            continue
        e = db.get(Enfant, int(cle[7:]) if cle[7:].isdigit() else 0)
        c = classes.get(int(val))
        if e and c and e.classe_id is None:
            e.classe_id = c.id
            n += 1
            familles.setdefault(e.famille_id, []).append(f"{e.prenom} en {c.nom}")
    for fid, lignes in familles.items():
        fam = db.get(Famille, fid)
        if fam:
            services.prevenir_famille(db, fam, "Inscription validée",
                                      "Le bureau a validé l'inscription : " + ", ".join(lignes) + f".\n{services.lien('/')}")
    if n:
        services.journaliser(db, ctx.utilisateur, "inscriptions validées", f"{n} enfant(s)")
    db.commit()
    return rediriger("/bureau/inscriptions", f"{n} enfant(s) placé(s) dans une classe." if n else "Aucune classe choisie.",
                     "succes" if n else "info")


# ---------------------------------------------------------------- invitations

@routeur.get("/invitations")
def invitations(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    en_cours = ctx.db.scalars(select(Invitation).where(
        Invitation.utilisee_le.is_(None), Invitation.annulee.is_(False)).order_by(Invitation.cree_le.desc()).limit(300)).all()
    return page(request, ctx, "bureau/invitations.html", invitations=en_cours, classes=_classes(ctx), maintenant=maintenant())


@routeur.post("/invitations")
async def creer_invitations(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    """Une ou plusieurs nouvelles familles : une ligne par famille, « mail ; nom » (le nom est facultatif)."""
    f = await formulaire(request, ctx)
    db = ctx.db
    lignes = [l.strip() for l in texte(f, "liste", 20000).replace(",", ";").splitlines() if l.strip()]
    if not lignes:
        return rediriger("/bureau/invitations", "Indiquez au moins une adresse mail.", "erreur")
    if len(lignes) > 300:
        return rediriger("/bureau/invitations", "300 invitations au plus à la fois.", "erreur")
    ok, erreurs, liens = 0, [], []
    for ligne in lignes:
        email, _, nom = (p.strip() for p in ligne.partition(";"))
        try:
            # les contrôles de creer_invitation ont lieu avant toute écriture : un refus ne laisse rien en base
            res = services.creer_invitation(db, ctx.utilisateur, email, "famille", nom)
            ok += 1
            liens.append(res.lien)
        except Refus as e:
            erreurs.append(f"{email} : {e}")
    db.commit()
    texte_ = f"{ok} invitation(s) envoyée(s) par mail."
    if erreurs:
        texte_ += " Non envoyées : " + " · ".join(erreurs[:10]) + (" …" if len(erreurs) > 10 else "")
    return rediriger("/bureau/invitations", texte_, "succes" if not erreurs else "erreur",
                     lien=liens[0] if len(liens) == 1 else "")


@routeur.post("/invitations/{iid}")
async def gerer_invitation(iid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    inv = trouver(ctx, Invitation, iid)
    if texte(f, "action", 10) == "renvoyer":
        retour_si_refus(request, "/bureau/invitations")
        res = services.creer_invitation(db, ctx.utilisateur, inv.email, inv.type, inv.nom, famille=inv.famille, classe=inv.classe)
        db.commit()
        return rediriger("/bureau/invitations", f"Nouvelle invitation envoyée à {inv.email} (l'ancien lien ne marche plus).",
                         lien=res.lien)
    inv.annulee = True
    services.journaliser(db, ctx.utilisateur, "invitation annulée", inv.email)
    db.commit()
    return rediriger("/bureau/invitations", "Invitation annulée.")


@routeur.post("/accueils/{uid}/relancer")
async def relancer_accueil(uid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    """Demande d'arrivée dans une famille restée sans réponse : le bureau relance les parents (il ne peut pas accepter à leur place)."""
    await formulaire(request, ctx)
    u = ctx.db.get(Utilisateur, uid)
    if not u or not u.famille_attente:
        raise HTTPException(404)
    fam = u.famille_attente
    services.prevenir_famille(ctx.db, fam, f"Rappel : {u.nom} attend votre réponse",
                              f"{u.nom} ({u.email}) demande à rejoindre la famille {fam.nom} depuis plus d'une semaine.\n"
                              f"Acceptez ou refusez : {services.lien('/parent/famille')}")
    u.attente_depuis = maintenant()
    services.journaliser(ctx.db, ctx.utilisateur, "relance accueil", f"{u.email} · famille {fam.nom}")
    ctx.db.commit()
    return rediriger("/bureau", "Rappel envoyé aux parents de la famille.")


# ---------------------------------------------------------------- classes

@routeur.get("/classes")
def classes(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    db = ctx.db
    effectifs = dict(db.execute(select(Enfant.classe_id, func.count()).where(Enfant.ancien_eleve.is_(False))
                                .group_by(Enfant.classe_id)).all())
    return page(request, ctx, "bureau/classes.html", classes=_classes(ctx), effectifs=effectifs)


@routeur.post("/classes")
async def enregistrer_classe(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    cid = entier(f, "id")
    c = db.get(Classe, cid) if cid else None
    if texte(f, "action", 12) == "supprimer" and c:
        if db.scalar(select(func.count()).select_from(Enfant).where(Enfant.classe_id == c.id)):
            return rediriger("/bureau/classes", "Cette classe a encore des élèves : changez-les de classe d'abord.", "erreur")
        services.journaliser(db, ctx.utilisateur, "classe supprimée", c.nom)
        db.delete(c)
        db.commit()
        return rediriger("/bureau/classes", "Classe supprimée.")
    nom = " ".join(texte(f, "nom", 80).split())
    niveaux = [n for n in NIVEAUX if n in liste(f, "niveaux")]
    if not nom:
        return rediriger("/bureau/classes", "Indiquez le nom de la classe.", "erreur")
    if c is None:
        c = Classe(nom=nom)
        db.add(c)
    c.nom = nom
    c.niveaux = ",".join(niveaux)
    c.ordre = entier(f, "ordre") or 0
    services.journaliser(db, ctx.utilisateur, "classe enregistrée", nom)
    db.commit()
    return rediriger("/bureau/classes", f"Classe {nom} enregistrée.")


# ---------------------------------------------------------------- mails

@routeur.get("/mails")
def mails(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    q = normaliser_email(request.query_params.get("q") or "")[:80]
    requete = select(Mail).order_by(Mail.id.desc()).limit(200)
    if q:
        requete = requete.where(Mail.destinataire.like(f"%{q}%"))
    return page(request, ctx, "bureau/mails.html", mails=ctx.db.scalars(requete).all(), q=q)
