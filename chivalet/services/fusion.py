"""Doublons : réunir deux fiches famille en une (bureau).

Tout ce qui appartient à la fiche qui disparaît passe sur celle qu'on garde : parents, enfants, documents déposés,
réponses aux annonces, paiements, cautions, demandes adressées à « quelques familles ». Un enfant présent sur les deux
fiches (même prénom, même date de naissance) est réuni. En cas de désaccord sur le droit à l'image, le refus l'emporte.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Caution, Depot, Enfant, Famille, Paiement, Reponse, Utilisateur, demandes_familles
from .base import Refus, journaliser, prevenir_famille


def fusionner_familles(db: Session, auteur: Utilisateur, garder: Famille, absorber: Famille, confirmation: str) -> str:
    """Réunit « absorber » dans « garder », puis supprime « absorber ». Renvoie le nom de la fiche supprimée."""
    if not auteur.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if garder.id == absorber.id:
        raise Refus("Choisissez deux familles différentes.")
    if confirmation.strip().lower() != absorber.nom.strip().lower():
        raise Refus(f"Pour confirmer, tapez le nom de la famille qui disparaît : « {absorber.nom} ».")
    nom_absorbee = absorber.nom
    jumeaux = _reunir_enfants(db, garder, absorber)
    _deplacer_depots(db, garder, absorber, jumeaux)
    _deplacer_reponses_paiements_cautions(db, garder, absorber)
    _deplacer_demandes(db, garder, absorber)
    for u in list(absorber.parents):
        u.famille_id = garder.id
    for u in db.scalars(select(Utilisateur).where(Utilisateur.famille_attente_id == absorber.id)):
        u.famille_attente_id = garder.id
    _reunir_fiches(garder, absorber)
    db.flush()
    db.expire(absorber)  # ses listes (enfants, parents) sont vides maintenant : rien n'est supprimé avec elle
    db.delete(absorber)
    journaliser(db, auteur, "familles fusionnées", f"{nom_absorbee} → {garder.nom} ({len(jumeaux)} enfant(s) en double)")
    prevenir_famille(db, garder, "Votre fiche famille a été réunie",
                     f"Le bureau a réuni les fiches « {nom_absorbee} » et « {garder.nom} » qui étaient en double. "
                     "Vos documents et vos enfants sont tous sur la fiche restante.")
    db.flush()
    return nom_absorbee


def _reunir_enfants(db: Session, garder: Famille, absorber: Famille) -> dict[int, int]:
    """Les enfants changent de fiche ; ceux qui sont en double sont réunis. Renvoie {enfant en double: enfant gardé}."""
    par_cle = {(e.prenom.lower(), e.date_naissance): e for e in garder.enfants}
    jumeaux: dict[int, int] = {}
    for e in list(absorber.enfants):
        jumeau = par_cle.get((e.prenom.lower(), e.date_naissance)) if e.date_naissance else None
        if jumeau is None:
            e.famille_id = garder.id
            continue
        jumeaux[e.id] = jumeau.id
        if jumeau.classe_id is None:
            jumeau.classe_id = e.classe_id
    db.flush()
    return jumeaux


def _deplacer_depots(db: Session, garder: Famille, absorber: Famille, jumeaux: dict[int, int]) -> None:
    for dep in db.scalars(select(Depot).where(Depot.famille_id == absorber.id)):
        dep.famille_id = garder.id
        dep.enfant_id = jumeaux.get(dep.enfant_id, dep.enfant_id)
    db.flush()
    for e_id in jumeaux:
        db.delete(db.get(Enfant, e_id))


def _deplacer_reponses_paiements_cautions(db: Session, garder: Famille, absorber: Famille) -> None:
    """Une seule réponse par annonce et une seule caution par année : en cas de double, on garde celle de « garder »."""
    deja = {r.publication_id for r in db.scalars(select(Reponse).where(Reponse.famille_id == garder.id))}
    for r in db.scalars(select(Reponse).where(Reponse.famille_id == absorber.id)):
        if r.publication_id in deja:
            db.delete(r)
        else:
            r.famille_id = garder.id
    for p in db.scalars(select(Paiement).where(Paiement.famille_id == absorber.id)):
        p.famille_id = garder.id
    for c in db.scalars(select(Caution).where(Caution.famille_id == absorber.id)):
        if db.get(Caution, (garder.id, c.annee)):
            db.delete(c)
        else:
            c.famille_id = garder.id


def _deplacer_demandes(db: Session, garder: Famille, absorber: Famille) -> None:
    """Demandes adressées à « quelques familles » : la fiche gardée les reçoit aussi."""
    lien = demandes_familles.c
    siennes = set(db.execute(select(lien.demande_id).where(lien.famille_id == absorber.id)).scalars())
    deja = set(db.execute(select(lien.demande_id).where(lien.famille_id == garder.id)).scalars())
    db.execute(demandes_familles.delete().where(lien.famille_id == absorber.id))
    for did in siennes - deja:
        db.execute(demandes_familles.insert().values(demande_id=did, famille_id=garder.id))


def _reunir_fiches(garder: Famille, absorber: Famille) -> None:
    if not garder.contact_urgence and absorber.contact_urgence:
        garder.contact_urgence = absorber.contact_urgence
    if garder.droit_image is None:
        garder.droit_image = absorber.droit_image
    elif absorber.droit_image == "refuse":
        garder.droit_image = "refuse"  # en cas de désaccord, le refus l'emporte
