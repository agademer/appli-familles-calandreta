"""Espace bureau : familles, inscriptions, invitations, classes, mails."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from .. import services
from ..models import NIVEAUX, Classe, Demande, Depot, Enfant, Famille, Invitation, Mail, Paiement, Utilisateur, maintenant
from ..securite import normaliser_email
from ..services import Refus
from ..web import Contexte, entier, exige, formulaire, liste, page, rediriger, texte

routeur = APIRouter(prefix="/bureau")
bureau = exige("bureau")


def _classes(ctx: Contexte) -> list[Classe]:
    return list(ctx.db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)))


def _famille(ctx: Contexte, fid: int) -> Famille:
    f = ctx.db.get(Famille, fid)
    if not f:
        raise HTTPException(404, "Famille introuvable.")
    return f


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
    from ..annees import annee_courante

    chiffres["annee"] = annee_courante(db)
    return page(request, ctx, "bureau/tableau.html", chiffres=chiffres, retards=services.accueils_en_retard(db),
                classes=_classes(ctx))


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
    try:
        prenom, niveau, d, classe = _lire_enfant(f, ctx)
    except Refus as e:
        return rediriger(f"/bureau/familles/{fid}", str(e), "erreur")
    ctx.db.add(Enfant(prenom=prenom, niveau=niveau, date_naissance=d, classe_id=classe.id if classe else None, famille_id=fam.id))
    services.journaliser(ctx.db, ctx.utilisateur, "enfant ajouté", f"{prenom} · famille {fam.nom}")
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{fid}", f"{prenom} ajouté.")


@routeur.post("/enfants/{eid}")
async def modifier_enfant(eid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    e = ctx.db.get(Enfant, eid)
    if not e:
        raise HTTPException(404)
    if texte(f, "action", 12) == "supprimer":
        services.journaliser(ctx.db, ctx.utilisateur, "enfant supprimé", f"{e.prenom} · famille {e.famille.nom}")
        fid = e.famille_id
        ctx.db.delete(e)
        ctx.db.commit()
        return rediriger(f"/bureau/familles/{fid}", "Enfant supprimé.")
    try:
        e.prenom, e.niveau, e.date_naissance, classe = _lire_enfant(f, ctx)
    except Refus as err:
        return rediriger(f"/bureau/familles/{e.famille_id}", str(err), "erreur")
    e.classe_id = classe.id if classe else None
    e.ancien_eleve = bool(f.get("ancien_eleve"))
    services.journaliser(ctx.db, ctx.utilisateur, "enfant modifié", f"{e.prenom} · famille {e.famille.nom}")
    ctx.db.commit()
    return rediriger(f"/bureau/familles/{e.famille_id}", "Enregistré.")


@routeur.post("/familles/{fid}/inviter")
async def inviter_parent(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    fam = _famille(ctx, fid)
    try:
        res = services.creer_invitation(ctx.db, ctx.utilisateur, texte(f, "email", 254), "parent", texte(f, "nom", 120), famille=fam)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/bureau/familles/{fid}", str(e), "erreur")
    return rediriger(f"/bureau/familles/{fid}", f"Invitation envoyée à {res.invitation.email}. Lien à transmettre si besoin :",
                     lien=res.lien)


@routeur.post("/familles/{fid}/retirer/{uid}")
async def retirer_parent(fid: int, uid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    await formulaire(request, ctx)
    u = ctx.db.get(Utilisateur, uid)
    if not u or u.famille_id != fid:
        raise HTTPException(404)
    try:
        services.retirer_de_la_famille(ctx.db, ctx.utilisateur, u)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/bureau/familles/{fid}", str(e), "erreur")
    return rediriger(f"/bureau/familles/{fid}", f"{u.nom} ne voit plus les informations de la famille.")


@routeur.post("/familles/{fid}/supprimer")
async def supprimer_famille(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    fam = _famille(ctx, fid)
    try:
        sup, gardes = services.supprimer_famille(ctx.db, ctx.utilisateur, fam, texte(f, "confirmation", 120))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/bureau/familles/{fid}", str(e), "erreur")
    return rediriger("/bureau/familles", f"Famille supprimée ({sup} compte(s) supprimé(s), {gardes} compte(s) de l'équipe gardé(s)).")


@routeur.post("/familles/{fid}/fusionner")
async def fusionner(fid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    """Doublon : la fiche ouverte (fid) est gardée, l'autre y est réunie puis supprimée."""
    f = await formulaire(request, ctx)
    garder = _famille(ctx, fid)
    autre = ctx.db.get(Famille, entier(f, "autre") or 0)
    if autre is None:
        return rediriger(f"/bureau/familles/{fid}", "Choisissez la famille en double.", "erreur")
    try:
        nom = services.fusionner_familles(ctx.db, ctx.utilisateur, garder, autre, texte(f, "confirmation", 120))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/bureau/familles/{fid}", str(e), "erreur")
    return rediriger(f"/bureau/familles/{fid}", f"Fiches réunies : « {nom} » fait maintenant partie de cette famille.")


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
    inv = db.get(Invitation, iid)
    if not inv:
        raise HTTPException(404)
    if texte(f, "action", 10) == "renvoyer":
        try:
            res = services.creer_invitation(db, ctx.utilisateur, inv.email, inv.type, inv.nom, famille=inv.famille, classe=inv.classe)
            db.commit()
        except Refus as e:
            db.rollback()
            return rediriger("/bureau/invitations", str(e), "erreur")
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
