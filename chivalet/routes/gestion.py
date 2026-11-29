"""Livrable 4 : paiements HelloAsso, année scolaire et passage d'année, exports Excel."""
from __future__ import annotations

import io

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

from .. import annees, paiements
from .. import documents as doc
from ..db import get_db
from ..models import NIVEAUX, Demande, Famille, Paiement
from ..services import Refus
from ..web import Contexte, date_fr, date_heure_fr, entier, exige, formulaire, page, rediriger, texte

routeur = APIRouter()
bureau = exige("bureau")
equipe = exige("bureau", "direction", "enseignant")


# ---------------------------------------------------------------- notification HelloAsso (sans connexion)

@routeur.post("/helloasso/notification", include_in_schema=False)
async def notification_helloasso(request: Request, db=Depends(get_db)) -> Response:
    """Adresse à coller dans HelloAsso (« Mon URL de callback »). Protégée par une clé secrète dans l'adresse."""
    if not paiements.cle_valide(db, request.query_params.get("cle", "")):
        db.commit()  # la clé a pu être créée à la première demande
        return Response('{"message": "clé invalide"}', status_code=403, media_type="application/json")
    corps = await request.body()
    if len(corps) > 200_000:
        return Response('{"message": "trop gros"}', status_code=413, media_type="application/json")
    p = paiements.recevoir(db, corps)
    db.commit()
    return Response('{"ok": true, "rattache": %s}' % ("true" if p and p.rattache else "false"), media_type="application/json")


# ---------------------------------------------------------------- paiements reçus

@routeur.get("/bureau/paiements")
def liste_paiements(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    db = ctx.db
    adresse = paiements.adresse_notification(db)
    db.commit()
    a_rattacher = db.scalars(select(Paiement).where(Paiement.rattache.is_(False)).order_by(Paiement.recu_le.desc())).all()
    recus = db.scalars(select(Paiement).where(Paiement.rattache.is_(True)).order_by(Paiement.recu_le.desc()).limit(200)).all()
    demandes = db.scalars(select(Demande).where(Demande.type == "paiement").order_by(Demande.date_limite.desc())).all()
    familles = db.scalars(select(Famille).order_by(Famille.nom)).all()
    return page(request, ctx, "gestion/paiements.html", adresse=adresse, a_rattacher=a_rattacher, recus=recus,
                demandes=demandes, familles=familles)


@routeur.post("/bureau/paiements/{pid}/rattacher")
async def rattacher(pid: int, request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    p = db.get(Paiement, pid)
    d = db.get(Demande, entier(f, "demande") or 0)
    fam = db.get(Famille, entier(f, "famille") or 0)
    if not p or not d or not fam:
        return rediriger("/bureau/paiements", "Choisissez la demande et la famille.", "erreur")
    try:
        paiements.rattacher(db, ctx.utilisateur, p, d, fam)
        db.commit()
    except Refus as e:
        db.rollback()
        return rediriger("/bureau/paiements", str(e), "erreur")
    return rediriger("/bureau/paiements", f"Paiement rattaché à la famille {fam.nom}.")


# ---------------------------------------------------------------- année et passage d'année

@routeur.get("/bureau/annee")
def annee(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    db = ctx.db
    courante = annees.annee_courante(db)
    sante, non_archives = annees.documents_sante(db, courante)
    return page(request, ctx, "gestion/annee.html", courante=courante, suivante=annees.suivante(courante),
                propositions=annees.propositions(db), sante=sante, non_archives=non_archives)


@routeur.post("/bureau/annee")
async def passer(request: Request, ctx: Contexte = Depends(bureau)) -> Response:
    f = await formulaire(request, ctx)
    db = ctx.db
    choix = {}
    for cle, v in f.items():
        if cle.startswith("e_") and cle[2:].isdigit() and isinstance(v, str) and (v in NIVEAUX or v == "out"):
            choix[int(cle[2:])] = v
    try:
        bilan, a_effacer = annees.passer(db, ctx.utilisateur, choix, texte(f, "confirmation", 9))
        db.commit()
    except Refus as e:
        db.rollback()
        return rediriger("/bureau/annee", str(e), "erreur")
    annees.effacer(a_effacer)
    return rediriger("/bureau/inscriptions" if bilan.a_placer else "/bureau",
                     f"Bienvenue en {bilan.annee} ! {bilan.montent} enfant(s) passent au niveau suivant, {bilan.redoublent} restent, "
                     f"{bilan.partent} partent, {bilan.sante_supprimes} document(s) de santé supprimé(s)."
                     + (f" {bilan.a_placer} enfant(s) attendent leur classe ci-dessous." if bilan.a_placer else ""))


# ---------------------------------------------------------------- exports Excel

def _classeur(titre: str, entetes: list[str], lignes: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = titre[:31]
    ws.append(entetes)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="D2352A")
    for ligne in lignes:
        ws.append(ligne)
        for c in ws[ws.max_row]:
            if c.data_type == "f":  # un texte qui commence par « = » reste du texte : pas de formule piégée
                c.data_type = "s"
    for i, _ in enumerate(entetes, 1):
        largeur = max((len(str(ws.cell(r, i).value or "")) for r in range(1, ws.max_row + 1)), default=10)
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, largeur + 2), 60)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    sortie = io.BytesIO()
    wb.save(sortie)
    return sortie.getvalue()


def _xlsx(contenu: bytes, nom: str) -> Response:
    return Response(contenu, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nom}"', "Cache-Control": "private, no-store"})


@routeur.get("/bureau/export/familles.xlsx")
def export_familles(ctx: Contexte = Depends(bureau)) -> Response:
    lignes = []
    for f in ctx.db.scalars(select(Famille).order_by(Famille.nom)):
        enfants = [e for e in f.enfants if not e.ancien_eleve] or [None]
        for e in enfants:
            parents = [p for p in f.parents if p.actif]
            lignes.append([
                f.nom, e.prenom if e else "", e.niveau if e else "", e.classe.nom if e and e.classe else "",
                date_fr(e.date_naissance) if e and e.date_naissance else "",
                " / ".join(p.nom for p in parents), " / ".join(p.email for p in parents),
                " / ".join(p.telephone for p in parents if p.telephone), f.contact_urgence,
                {"autorise": "oui", "refuse": "non"}.get(f.droit_image or "", "pas de réponse"),
            ])
    return _xlsx(_classeur("Familles", ["Famille", "Enfant", "Niveau", "Classe", "Naissance", "Parents", "Mails",
                                        "Téléphones", "Contact d'urgence", "Droit à l'image"], lignes), "familles.xlsx")


@routeur.get("/documents/{did}/export.xlsx")
def export_demande(did: int, ctx: Contexte = Depends(equipe)) -> Response:
    d = ctx.db.get(Demande, did)
    if not d or not doc.peut_suivre(ctx.utilisateur, d):
        raise HTTPException(404)
    lignes = []
    for lg in doc.filtrer(ctx.utilisateur, d, doc.lignes(ctx.db, d)):
        dep = lg.depot
        lignes.append([lg.famille.nom, lg.enfant.prenom if lg.enfant else "",
                       (lg.enfant.classe.nom if lg.enfant and lg.enfant.classe else ""), doc.STATUTS_TEXTE[lg.statut],
                       date_heure_fr(dep.depose_le) if dep else "", dep.depose_par if dep else "",
                       dep.moyen_paiement if dep else "", dep.motif if dep else ""])
    entetes = ["Famille", "Enfant", "Classe", "Statut", "Déposé le" if d.type != "paiement" else "Payé le", "Par",
               "Moyen de paiement", "Motif (à refaire)"]
    nom = "".join(c for c in d.titre if c.isalnum() or c in " -_")[:60].strip() or "demande"
    return _xlsx(_classeur(nom, entetes, lignes), f"{nom}.xlsx")


@routeur.get("/bureau/paiements.xlsx")
def export_paiements(ctx: Contexte = Depends(bureau)) -> Response:
    lignes = [[date_heure_fr(p.date_paiement or p.recu_le), p.nom, p.email, p.montant, p.formulaire,
               p.demande.titre if p.demande else "", p.famille.nom if p.famille else "", "oui" if p.rattache else "à rattacher",
               p.reference] for p in ctx.db.scalars(select(Paiement).order_by(Paiement.recu_le.desc()))]
    return _xlsx(_classeur("Paiements", ["Date", "Payeur", "Mail", "Montant", "Formulaire", "Demande", "Famille", "Rattaché",
                                         "Référence HelloAsso"], lignes), "paiements-helloasso.xlsx")
