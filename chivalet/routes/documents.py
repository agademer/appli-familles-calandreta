"""Documents (livrable 3) : pages des familles et de l'équipe."""
from __future__ import annotations

from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from sqlalchemy import select

from .. import documents as doc
from .. import exports, fichiers, paiements
from ..annees import annee_courante
from ..models import STATUTS, Classe, Demande, Depot, Famille, FichierDepot
from ..services import Refus, journaliser
from ..web import Contexte, connecte, entier, fichiers as fichiers_envoyes, formulaire, liste, page, rediriger, texte

routeur = APIRouter(prefix="/documents")


def _ctx(ctx: Contexte = Depends(connecte)) -> Contexte:
    if not ctx.espace:
        raise HTTPException(403, "Votre compte est en attente.")
    return ctx


def _equipe(ctx: Contexte) -> bool:
    return ctx.espace in ("bureau", "direction", "enseignant")


def _demande(ctx: Contexte, did: int) -> Demande:
    d = ctx.db.get(Demande, did)
    if not d:
        raise HTTPException(404, "Cette demande n'existe pas.")
    return d


def _famille_concernee(ctx: Contexte, d: Demande) -> Famille | None:
    f = ctx.utilisateur.famille
    if f and f in doc.familles_concernees(ctx.db, d):
        return f
    return None


def _disposition(nom: str, telecharger: bool) -> str:
    ascii_ = nom.encode("ascii", "replace").decode().replace('"', "")
    return f"{'attachment' if telecharger else 'inline'}; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nom)}"


# ---------------------------------------------------------------- liste

@routeur.get("")
def liste_documents(request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    annee = request.query_params.get("annee") or annee_courante(db)
    if not _equipe(ctx):
        f = u.famille
        demandes = doc.demandes_de_la_famille(db, f, annee)
        etats = {d.id: doc.lignes(db, d, [f]) for d in demandes}
        return page(request, ctx, "documents/parent_liste.html", demandes=demandes, etats=etats, annee=annee)
    demandes = doc.demandes_visibles(db, u, annee)
    comptes = {d.id: doc.compter(doc.filtrer(u, d, doc.lignes(db, d))) for d in demandes}
    annees = sorted(set(db.scalars(select(Demande.annee))) | {annee_courante(db)}, reverse=True)
    return page(request, ctx, "documents/equipe_liste.html", demandes=demandes, comptes=comptes, annee=annee,
                annees=annees, peut_creer=doc.peut_creer(u), aujourdhui=date.today())


# ---------------------------------------------------------------- nouvelle demande

def _form_demande(request: Request, ctx: Contexte, d: Demande | None = None, statut: int = 200, **v) -> Response:
    familles = ctx.db.scalars(select(Famille).order_by(Famille.nom)).all() if not d else []
    return page(request, ctx, "documents/demande_form.html", statut=statut, d=d, destinations=doc.destinations(ctx.db, ctx.utilisateur),
                familles=familles, RAPPELS=doc.RAPPELS, **v)


@routeur.get("/nouvelle")
def nouvelle(request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    if not doc.peut_creer(ctx.utilisateur) or not _equipe(ctx):
        raise HTTPException(403)
    return _form_demande(request, ctx, valeurs={"validation": "1", "rappel_jours": "3", "prevenir": "1",
                                                "type": "paiement" if request.query_params.get("type") == "paiement" else "document"})


def _date(f: dict, cle: str) -> date | None:
    try:
        return date.fromisoformat(texte(f, cle, 10)) if texte(f, cle, 10) else None
    except ValueError as e:
        raise Refus("Date incorrecte.") from e


@routeur.post("/nouvelle")
async def creer(request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    cree = ""
    try:
        dest = texte(f, "destinataires", 20)  # « ecole », « familles » ou « classe-<n°> »
        classe_id = int(dest.split("-")[1]) if dest.startswith("classe-") and dest.split("-")[1].isdigit() else None
        s = doc.SaisieDemande(
            titre=texte(f, "titre", 160), explication=texte(f, "explication", 2000), date_limite=_date(f, "date_limite"),
            destinataires="classe" if classe_id else dest, classe_id=classe_id,
            familles_ids=[int(x) for x in liste(f, "familles") if x.isdigit()],
            par_enfant=texte(f, "par", 10) == "enfant", validation=bool(f.get("validation")), sante=bool(f.get("sante")),
            rappel_jours=entier(f, "rappel_jours") or 0, type=texte(f, "type", 10) or "document",
            montant=texte(f, "montant", 20), lien_paiement=texte(f, "lien_paiement", 300))
        envoi = await fichiers_envoyes(f, "modele")
        d, cree = doc.creer(db, ctx.utilisateur, s, envoi[0] if envoi else None, bool(f.get("prevenir")))
        db.commit()
    except Refus as e:
        db.rollback()
        fichiers.supprimer("modeles", cree)
        return _form_demande(request, ctx, statut=400, erreur=str(e), valeurs=f)
    return rediriger(f"/documents/{d.id}", "Demande créée." + (" Les familles concernées sont prévenues." if f.get("prevenir") else ""))


# ---------------------------------------------------------------- une demande

@routeur.get("/{did}")
def demande(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    d = _demande(ctx, did)
    if not _equipe(ctx):
        f = _famille_concernee(ctx, d)
        if not f:
            raise HTTPException(404, "Cette demande ne concerne pas votre famille.")
        return page(request, ctx, "documents/parent_demande.html", d=d, lignes=doc.lignes(db, d, [f]),
                    FICHIERS_MAX=fichiers.FICHIERS_PAR_DEPOT)
    if not doc.peut_suivre(u, d):
        raise HTTPException(404, "Cette demande n'existe pas ou ne vous est pas ouverte.")
    toutes = doc.filtrer(u, d, doc.lignes(db, d))
    filtre = request.query_params.get("statut", "")
    if filtre == "manquants":
        ls = [lg for lg in toutes if lg.statut in ("attente", "retard", "refaire")]
    elif filtre in STATUTS:
        ls = [lg for lg in toutes if lg.statut == filtre]
    else:
        ls = toutes
    return page(request, ctx, "documents/suivi.html", d=d, lignes=ls, compte=doc.compter(toutes), filtre=filtre,
                gerer=doc.peut_gerer(u, d), nouveaux=doc.nouveaux_depuis_archive(d),
                ouvrir={lg.cle: (lg.depot is not None and doc.peut_ouvrir(u, lg.depot)) for lg in ls},
                traiter={lg.cle: (lg.depot is not None and doc.peut_traiter(u, lg.depot)) for lg in ls},
                FICHIERS_MAX=fichiers.FICHIERS_PAR_DEPOT, MOYENS=paiements.MOYENS)


@routeur.post("/{did}/deposer")
async def deposer(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    f = await formulaire(request, ctx)
    db, u = ctx.db, ctx.utilisateur
    d = _demande(ctx, did)
    fid = entier(f, "famille")
    famille = db.get(Famille, fid) if fid and fid != u.famille_id else u.famille
    if famille is None:
        raise HTTPException(404)
    retour = f"/documents/{did}" + (f"#f{famille.id}" if famille.id != u.famille_id else "")
    crees: list[str] = []
    try:
        enfant_id = entier(f, "enfant") or None
        dep, crees, anciens = doc.deposer(db, u, d, famille, enfant_id, await fichiers_envoyes(f, "fichiers"))
        db.commit()
    except Refus as e:
        db.rollback()
        for n in crees:
            fichiers.supprimer("depots", n)
        return rediriger(retour, str(e), "erreur")
    for n in anciens:
        fichiers.supprimer("depots", n)
    return rediriger(retour, "Document envoyé." + (" Il sera vérifié." if dep.statut == "recu" else " Merci !"))


@routeur.get("/fichier/{fid}")
def ouvrir_fichier(fid: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    fd = db.get(FichierDepot, fid)
    dep = db.get(Depot, fd.depot_id) if fd else None
    if not fd or not dep or not doc.peut_ouvrir(u, dep):
        raise HTTPException(404, "Ce fichier n'existe pas ou ne vous est pas ouvert.")
    try:
        chemin = fichiers.chemin("depots", fd.fichier)
    except fichiers.FichierRefuse as e:
        raise HTTPException(404) from e
    if not chemin.is_file():
        raise HTTPException(404, "Fichier introuvable sur le serveur.")
    if dep.demande.sante and u.famille_id != dep.famille_id:
        journaliser(db, u, "document de santé ouvert", f"« {dep.demande.titre} » · famille {dep.famille.nom}")
        db.commit()
    telecharger = request.query_params.get("telecharger") == "1"
    return FileResponse(chemin, media_type=fd.type, headers={
        "Content-Disposition": _disposition(fd.nom, telecharger), "Cache-Control": "private, no-store"})


@routeur.get("/{did}/modele")
def modele(did: int, ctx: Contexte = Depends(_ctx)) -> Response:
    d = _demande(ctx, did)
    if not d.modele_fichier or not (_famille_concernee(ctx, d) or doc.peut_suivre(ctx.utilisateur, d)):
        raise HTTPException(404)
    chemin = fichiers.chemin("modeles", d.modele_fichier)
    if not chemin.is_file():
        raise HTTPException(404)
    type_ = fichiers.MODELES.get("." + d.modele_nom.rsplit(".", 1)[-1].lower(), "application/octet-stream")
    return FileResponse(chemin, media_type=type_, headers={"Content-Disposition": _disposition(d.modele_nom, True)})


# ---------------------------------------------------------------- valider, relancer

@routeur.post("/depot/{depid}/traiter")
async def traiter(depid: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    f = await formulaire(request, ctx)
    dep = ctx.db.get(Depot, depid)
    if not dep:
        raise HTTPException(404)
    retour = f"/documents/{dep.demande_id}" + (f"?statut={texte(f, 'filtre', 12)}" if texte(f, "filtre", 12) else "")
    try:
        doc.traiter(ctx.db, ctx.utilisateur, dep, texte(f, "action", 10) == "valider", texte(f, "motif", 300))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(retour, str(e), "erreur")
    return rediriger(retour + f"#f{dep.famille_id}", "Validé." if dep.statut == "valide" else "La famille est prévenue qu'il faut refaire le document.")


@routeur.post("/{did}/payee")
async def payee(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    """Paiement par chèque, espèces… noté par le bureau ; ou annulation d'un paiement noté par erreur."""
    f = await formulaire(request, ctx)
    d = _demande(ctx, did)
    famille = ctx.db.get(Famille, entier(f, "famille") or 0)
    if not famille:
        raise HTTPException(404)
    try:
        if texte(f, "action", 10) == "annuler":
            dep = ctx.db.scalar(select(Depot).where(Depot.demande_id == d.id, Depot.famille_id == famille.id))
            if not dep:
                raise Refus("Aucun paiement noté pour cette famille.")
            paiements.annuler_paiement(ctx.db, ctx.utilisateur, dep)
            texte_ = "Paiement retiré."
        else:
            paiements.payer_a_la_main(ctx.db, ctx.utilisateur, d, famille, texte(f, "moyen", 40))
            texte_ = f"Famille {famille.nom} : payé."
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/documents/{did}", str(e), "erreur")
    return rediriger(f"/documents/{did}#f{famille.id}", texte_)


@routeur.post("/{did}/relancer")
async def relancer(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    f = await formulaire(request, ctx)
    d = _demande(ctx, did)
    fid = entier(f, "famille")
    famille = ctx.db.get(Famille, fid) if fid else None
    try:
        n = doc.relancer(ctx.db, ctx.utilisateur, d, famille)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/documents/{did}", str(e), "erreur")
    return rediriger(f"/documents/{did}", f"Relance envoyée à {n} famille(s)." if n else "Rien ne manque : personne à relancer.",
                     "succes" if n else "info")


# ---------------------------------------------------------------- exports et archive

@routeur.get("/{did}/zip")
def zip_(did: int, ctx: Contexte = Depends(_ctx)) -> Response:
    d = _demande(ctx, did)
    if not _equipe(ctx) or not doc.peut_suivre(ctx.utilisateur, d):
        raise HTTPException(404)
    tmp, n = exports.zip_demande(ctx.db, ctx.utilisateur, d)
    journaliser(ctx.db, ctx.utilisateur, "tous les fichiers (ZIP)", f"« {d.titre} » · {n} fichier(s)")
    ctx.db.commit()
    nom = exports._nom_fichier(d.titre) + ".zip"
    return StreamingResponse(tmp, media_type="application/zip",
                             headers={"Content-Disposition": _disposition(nom, True), "Cache-Control": "private, no-store"})


@routeur.get("/{did}/pdf")
def pdf(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    d = _demande(ctx, did)
    if not _equipe(ctx) or not doc.peut_suivre(ctx.utilisateur, d):
        raise HTTPException(404)
    dep = request.query_params.get("depot", "")
    contenu, n, _ = exports.pdf_demande(ctx.db, ctx.utilisateur, d, int(dep) if dep.isdigit() else None)
    journaliser(ctx.db, ctx.utilisateur, "impression", f"« {d.titre} » · {n} document(s)")
    ctx.db.commit()
    return Response(contenu, media_type="application/pdf",
                    headers={"Content-Disposition": _disposition(exports._nom_fichier(d.titre) + ".pdf", False),
                             "Cache-Control": "private, no-store"})


@routeur.post("/{did}/archiver")
async def archiver(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    await formulaire(request, ctx)
    d = _demande(ctx, did)
    try:
        doc.archiver(ctx.db, ctx.utilisateur, d)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/documents/{did}", str(e), "erreur")
    return rediriger(f"/documents/{did}", "Noté : archivé sur papier aujourd'hui. L'appli signalera les documents arrivés après.")


# ---------------------------------------------------------------- modifier, supprimer

@routeur.get("/{did}/modifier")
def modifier_form(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    d = _demande(ctx, did)
    if not doc.peut_gerer(ctx.utilisateur, d):
        raise HTTPException(403)
    return _form_demande(request, ctx, d=d, valeurs={"titre": d.titre, "explication": d.explication, "montant": d.montant,
                                                     "lien_paiement": d.lien_paiement,
                                                     "date_limite": d.date_limite.isoformat(), "rappel_jours": str(d.rappel_jours)})


@routeur.post("/{did}/modifier")
async def modifier(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    f = await formulaire(request, ctx)
    d = _demande(ctx, did)
    try:
        envoi = await fichiers_envoyes(f, "modele")
        a_effacer = doc.modifier(ctx.db, ctx.utilisateur, d, texte(f, "titre", 160), texte(f, "explication", 2000),
                                 _date(f, "date_limite"), entier(f, "rappel_jours") or 0, envoi[0] if envoi else None,
                                 bool(f.get("retirer_modele")), texte(f, "montant", 20), texte(f, "lien_paiement", 300))
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return _form_demande(request, ctx, d=d, statut=400, erreur=str(e), valeurs=f)
    for n in a_effacer:
        fichiers.supprimer("modeles", n)
    return rediriger(f"/documents/{did}", "Modifications enregistrées.")


@routeur.post("/{did}/supprimer")
async def supprimer(did: int, request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    f = await formulaire(request, ctx)
    d = _demande(ctx, did)
    if texte(f, "confirmation", 20).lower() != "supprimer":
        return rediriger(f"/documents/{did}", "Tapez SUPPRIMER pour confirmer.", "erreur")
    try:
        a_effacer = doc.supprimer(ctx.db, ctx.utilisateur, d)
        ctx.db.commit()
    except Refus as e:
        ctx.db.rollback()
        return rediriger(f"/documents/{did}", str(e), "erreur")
    for sous, n in a_effacer:
        fichiers.supprimer(sous, n)
    return rediriger("/documents", "Demande et documents déposés supprimés.")


# ---------------------------------------------------------------- tableau familles × demandes

@routeur.get("-tableau")
def tableau(request: Request, ctx: Contexte = Depends(_ctx)) -> Response:
    db, u = ctx.db, ctx.utilisateur
    if not _equipe(ctx):
        raise HTTPException(403)
    annee = request.query_params.get("annee") or annee_courante(db)
    cid = request.query_params.get("classe", "")
    demandes = sorted(doc.demandes_visibles(db, u, annee), key=lambda d: d.date_limite)
    cases: dict[tuple[int, int], list[doc.Ligne]] = {}
    familles: dict[int, Famille] = {}
    for d in demandes:
        for lg in doc.filtrer(u, d, doc.lignes(db, d)):
            if cid.isdigit() and int(cid) not in {e.classe_id for e in lg.famille.enfants if not e.ancien_eleve}:
                continue
            cases.setdefault((lg.famille.id, d.id), []).append(lg)
            familles[lg.famille.id] = lg.famille
    classes = db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)).all()
    return page(request, ctx, "documents/tableau.html", demandes=demandes, familles=sorted(familles.values(), key=lambda f: f.nom.lower()),
                cases=cases, classes=classes, cid=cid, annee=annee)
