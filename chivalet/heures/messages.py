"""Écrire aux inscrits ou aux membres, contacter un porteur ; rappels et relances automatiques."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..annees import annee_courante, parametre, regler
from ..models import Commission, Envoi, EvenementHeures, Journal, Utilisateur, maintenant
from ..services import Refus, journaliser, notifier
from .bilan import bilans_de_tous
from .roles import est_parent, peut_gerer_evenement, reglage, responsable_de

ENVOIS_PAR_JOUR = 5


QUESTIONS_PAR_HEURE = 5


def destinataires_ecrire(db: Session, u: Utilisateur, cible: str, ident: int, tache_id: int | None = None) -> tuple[list[Utilisateur], str]:
    if cible == "evenement":
        ev = db.get(EvenementHeures, ident)
        if not ev or not peut_gerer_evenement(u, ev):
            raise Refus("Vous ne pouvez écrire qu'aux inscrits de vos événements.")
        taches = [t for t in ev.taches if tache_id is None or t.id == tache_id]
        gens = {i.utilisateur_id: i.utilisateur for t in taches for i in t.inscriptions}
        quoi = f"inscrits de « {ev.nom} »" + (f" ({taches[0].nom})" if tache_id and taches else "")
        return list(gens.values()), quoi
    if cible == "commission":
        c = db.get(Commission, ident)
        if not c or not (u.a_role("bureau") or responsable_de(u, c.id)):
            raise Refus("Vous ne pouvez écrire qu'aux membres de vos commissions.")
        return [m.utilisateur for m in c.membres], f"membres de la commission {c.nom}"
    raise Refus("Destinataires inconnus.")


def ecrire(db: Session, u: Utilisateur, cible: str, ident: int, tache_id: int | None, sujet: str, texte: str) -> int:
    gens, quoi = destinataires_ecrire(db, u, cible, ident, tache_id)
    gens = [g for g in gens if g.id != u.id and g.actif]
    if not gens:
        raise Refus("Personne à qui écrire pour l'instant.")
    if len(texte.strip()) < 3:
        raise Refus("Écrivez votre message.")
    if len(texte) > 2000:
        raise Refus("Message trop long (2 000 caractères au plus).")
    hier = maintenant() - timedelta(days=1)
    if (db.scalar(select(func.count()).select_from(Envoi).where(Envoi.auteur_id == u.id, Envoi.le > hier)) or 0) >= ENVOIS_PAR_JOUR:
        raise Refus(f"{ENVOIS_PAR_JOUR} messages groupés par jour au plus : réessayez demain.")
    sujet = (sujet.strip() or f"Message de {u.nom}")[:200]
    lien = f"/heures/evenements/{ident}" if cible == "evenement" else "/heures"
    corps = texte.strip() + f"\n\n— {u.nom}. Pour répondre, utilisez « Contacter » dans l'appli (son adresse n'est pas transmise)."
    for g in gens:
        notifier(db, g, "groupe", sujet, corps, lien)
    db.add(Envoi(auteur_id=u.id, destinataires=quoi[:200], nombre=len(gens), sujet=sujet, texte=texte.strip()))
    return len(gens)


def contacter(db: Session, u: Utilisateur, cible: str, ident: int, texte: str) -> int:
    """Une question au porteur d'un événement ou au responsable d'une commission. Son adresse n'est jamais montrée ;
    il reçoit celle du parent pour répondre par mail."""
    if not est_parent(u):
        raise Refus("Réservé aux parents.")
    if len(texte.strip()) < 3:
        raise Refus("Écrivez votre question.")
    if len(texte) > 1000:
        raise Refus("Question trop longue (1 000 caractères au plus).")
    if cible == "porteur":
        ev = db.get(EvenementHeures, ident)
        if not ev:
            raise Refus("Événement inconnu.")
        gens = list(ev.porteurs) or (ev.commission.responsables if ev.commission else [])
        sujet = f"Question sur « {ev.nom} »"
    else:
        c = db.get(Commission, ident)
        if not c:
            raise Refus("Commission inconnue.")
        gens = c.responsables
        sujet = f"Question pour la commission {c.nom}"
    gens = [g for g in gens if g.id != u.id]
    if not gens:
        raise Refus("Personne n'est encore désigné pour répondre : écrivez au bureau.")
    heure = maintenant() - timedelta(hours=1)
    if (db.scalar(select(func.count()).select_from(Journal).where(Journal.utilisateur_id == u.id, Journal.action == "question",
                                                                  Journal.le > heure)) or 0) >= QUESTIONS_PAR_HEURE:
        raise Refus("Vous avez déjà posé plusieurs questions : réessayez dans une heure.")
    for g in gens:
        notifier(db, g, "question", f"{sujet} ({u.nom})", f"{u.nom} demande :\n\n{texte.strip()}\n\nPour lui répondre : {u.email}")
    journaliser(db, u, "question", sujet)
    return len(gens)


def rappels_veille(db: Session, jour: date) -> int:
    """La veille d'un événement : rappel aux inscrits (une fois)."""
    cle = f"rappel_veille_{jour.isoformat()}"
    if parametre(db, cle):
        return 0
    n = 0
    for ev in db.scalars(select(EvenementHeures).where(EvenementHeures.date == jour + timedelta(days=1))):
        for t in ev.taches:
            for i in t.inscriptions:
                notifier(db, i.utilisateur, "heures", f"Demain : {ev.nom}",
                         f"Vous êtes inscrit à « {t.nom} »" + (f" de {t.debut} à {t.fin}" if t.debut else "") + ". Merci !",
                         f"/heures/evenements/{ev.id}")
                n += 1
    regler(db, cle, "fait")
    return n


def relances(db: Session, jour: date) -> int:
    """Le 1er février et le 1er mai : les parents pas à jour sont prévenus (le bureau peut couper ces relances)."""
    if (jour.month, jour.day) not in ((2, 1), (5, 1)):
        return 0
    cle = f"relance_heures_{jour.isoformat()}"
    annee = annee_courante(db)
    if parametre(db, cle) or not reglage(db, annee).relances:
        return 0
    n = 0
    for u, b in bilans_de_tous(db, annee):
        if b.a_jour:
            continue
        manque = [c for c, v in b.categories.items() if v != "ok"]
        notifier(db, u, "heures", "Où en sont vos heures associatives ?",
                 f"Vous avez {b.validees:g} h validées sur {b.dues:g} h" + (f" ; il manque encore : {', '.join(manque)}" if manque else "")
                 + ". Les événements à venir sont dans l'onglet Oras.", "/heures")
        n += 1
    regler(db, cle, "fait")
    return n
