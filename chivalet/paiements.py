"""Paiements HelloAsso (livrable 4).

L'appli ne gère aucun argent ni aucune donnée bancaire : le parent paie sur HelloAsso (lien du formulaire de
l'association). HelloAsso prévient ensuite l'appli à une adresse secrète (« Mon URL de callback » dans l'espace
HelloAsso) ; l'appli rattache le paiement à la famille (par le mail du payeur) et à la demande (par le formulaire).
Ce qui ne peut pas être rattaché tout seul apparaît dans « Paiements à rattacher ». Chèques et espèces : le bureau
coche « Payée » à la main.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .annees import annee_courante, cle_helloasso
from .models import Demande, Depot, Famille, Paiement, Utilisateur, maintenant
from .securite import egal, normaliser_email
from .services import Refus, journaliser, lien, notifier

MOYENS = ["Chèque", "Espèces", "Virement", "HelloAsso", "Autre"]


def adresse_notification(db: Session) -> str:
    return lien(f"/helloasso/notification?cle={cle_helloasso(db)}")


def cle_valide(db: Session, cle: str) -> bool:
    return bool(cle) and egal(cle, cle_helloasso(db))


def slug_du_lien(lien_paiement: str) -> str:
    """https://www.helloasso.com/associations/<asso>/adhesions/<slug> → <slug>"""
    morceaux = [m for m in lien_paiement.split("?")[0].split("/") if m]
    return morceaux[-1].lower() if morceaux else ""


def _montant(data: dict) -> str:
    try:
        centimes = int((data.get("amount") or {}).get("total") or 0)
    except (TypeError, ValueError):
        return ""
    return f"{centimes // 100},{centimes % 100:02d} €".replace(",00 €", " €")


def _date(texte: str) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(texte).replace("Z", "+00:00"))
        return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d
    except ValueError:
        return None


def marquer_paye(db: Session, d: Demande, famille: Famille, moyen: str, par: str) -> Depot:
    dep = db.scalar(select(Depot).where(Depot.demande_id == d.id, Depot.famille_id == famille.id, Depot.enfant_id.is_(None)))
    if dep is None:
        dep = Depot(demande_id=d.id, famille_id=famille.id, statut="paye")
        db.add(dep)
    dep.statut, dep.moyen_paiement, dep.motif = "paye", moyen[:40], ""
    dep.depose_par, dep.depose_le = par, maintenant()
    dep.traite_par, dep.traite_le = par, maintenant()
    return dep


def recevoir(db: Session, corps: bytes) -> Paiement | None:
    """Traite une notification HelloAsso. Ne renvoie rien pour ce qui n'est pas une commande."""
    try:
        b = json.loads(corps.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(b, dict) or b.get("eventType") != "Order" or not isinstance(b.get("data"), dict):
        return None
    data = b["data"]
    payer = data.get("payer") if isinstance(data.get("payer"), dict) else {}
    reference = str(data.get("id") or "")[:60]
    if reference and db.scalar(select(Paiement).where(Paiement.reference == reference)):
        return None  # déjà reçue (HelloAsso peut renvoyer une notification)
    email = normaliser_email(str(payer.get("email") or ""))[:254]
    slug = str(data.get("formSlug") or "").lower()[:200]
    p = Paiement(email=email, nom=f"{payer.get('firstName') or ''} {payer.get('lastName') or ''}".strip()[:200],
                 montant=_montant(data), formulaire=slug, reference=reference, date_paiement=_date(data.get("date") or ""),
                 donnees=json.dumps(b, ensure_ascii=False)[:20000])
    db.add(p)
    annee = annee_courante(db)
    demande = None
    if slug:
        for d in db.scalars(select(Demande).where(Demande.type == "paiement", Demande.annee == annee).order_by(Demande.id.desc())):
            if slug_du_lien(d.lien_paiement) == slug:
                demande = d
                break
    u = db.scalar(select(Utilisateur).where(Utilisateur.email == email)) if email else None
    famille = u.famille if u and u.famille_id else None
    p.demande_id = demande.id if demande else None
    if demande and famille:
        marquer_paye(db, demande, famille, "HelloAsso", "HelloAsso")
        p.famille_id, p.rattache = famille.id, True
        for parent in famille.parents:
            notifier(db, parent, "paiement", f"Paiement reçu : {demande.titre}", f"HelloAsso a confirmé votre paiement ({p.montant}). Merci !",
                     f"/documents/{demande.id}", par_mail=False)
    return p


def rattacher(db: Session, u: Utilisateur, p: Paiement, d: Demande, famille: Famille) -> None:
    if not u.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if d.type != "paiement":
        raise Refus("Choisissez une demande de paiement.")
    marquer_paye(db, d, famille, "HelloAsso", f"{u.nom} (rattaché)")
    p.demande_id, p.famille_id, p.rattache = d.id, famille.id, True
    journaliser(db, u, "paiement rattaché", f"{p.montant} de {p.nom or p.email} → famille {famille.nom}, « {d.titre} »")


def payer_a_la_main(db: Session, u: Utilisateur, d: Demande, famille: Famille, moyen: str) -> None:
    if not u.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if d.type != "paiement":
        raise Refus("Ce n'est pas une demande de paiement.")
    if moyen not in MOYENS:
        raise Refus("Choisissez le moyen de paiement.")
    marquer_paye(db, d, famille, moyen, u.nom)
    journaliser(db, u, "paiement noté", f"« {d.titre} » · famille {famille.nom} · {moyen}")


def annuler_paiement(db: Session, u: Utilisateur, dep: Depot) -> None:
    if not u.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    journaliser(db, u, "paiement annulé", f"« {dep.demande.titre} » · famille {dep.famille.nom} · {dep.moyen_paiement}")
    db.delete(dep)
