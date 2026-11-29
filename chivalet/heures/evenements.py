"""Commissions, événements, tâches et inscriptions."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..annees import annee_courante
from ..models import Commission, Declaration, EvenementHeures, Inscription, MembreCommission, Tache, Utilisateur
from ..services import Refus, journaliser, notifier
from .roles import _heures, est_parent, peut_gerer_evenement, peut_organiser_evenement


def rejoindre(db: Session, u: Utilisateur, c: Commission, oui: bool) -> None:
    if not est_parent(u) and not u.a_role("bureau"):
        raise Refus("Réservé aux parents.")
    m = db.get(MembreCommission, (c.id, u.id))
    if oui and not m:
        if not c.active:
            raise Refus("Cette commission est archivée.")
        db.add(MembreCommission(commission_id=c.id, utilisateur_id=u.id))
    elif not oui and m:
        if m.responsable:
            raise Refus("Vous êtes responsable de cette commission : demandez au bureau de vous retirer.")
        db.delete(m)


def nommer_responsable(db: Session, bureau: Utilisateur, c: Commission, u: Utilisateur, oui: bool) -> None:
    if not bureau.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if bureau.id == u.id and oui:
        raise Refus("Vous ne pouvez pas vous nommer vous-même : demandez à un autre membre du bureau.")
    m = db.get(MembreCommission, (c.id, u.id))
    if m is None:
        m = MembreCommission(commission_id=c.id, utilisateur_id=u.id)
        db.add(m)
    m.responsable = oui
    journaliser(db, bureau, "responsable de commission", f"{u.nom} {'nommé' if oui else 'retiré'} · {c.nom}")


def _heure(t: str) -> str:
    t = (t or "").strip().replace("h", ":").replace("H", ":")
    if not t:
        return ""
    try:
        h, _, m = t.partition(":")
        h, m = int(h), int(m or 0)
    except ValueError as e:
        raise Refus(f"Heure incorrecte : {t}.") from e
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise Refus(f"Heure incorrecte : {t}.")
    return f"{h:02d}:{m:02d}"


def duree(debut: str, fin: str) -> float:
    if not debut or not fin:
        return 0.0
    h1, m1 = (int(x) for x in debut.split(":"))
    h2, m2 = (int(x) for x in fin.split(":"))
    minutes = (h2 * 60 + m2) - (h1 * 60 + m1)
    return round(max(0, minutes) / 60 * 2) / 2  # à la demi-heure


def enregistrer_evenement(db: Session, u: Utilisateur, ev: EvenementHeures | None, nom: str, description: str, jour: date | None,
                          commission_id: int | None, grand: bool, compte_heures: bool, porteurs_ids: list[int]) -> EvenementHeures:
    if len(nom.strip()) < 2:
        raise Refus("Indiquez le nom de l'événement.")
    if not jour:
        raise Refus("Indiquez la date.")
    commission = db.get(Commission, commission_id) if commission_id else None
    if commission_id and not commission:
        raise Refus("Commission inconnue.")
    nouveau = ev is None
    if nouveau:
        if not peut_organiser_evenement(u, None, commission_id):
            raise Refus("Seuls le bureau et les responsables de la commission créent des événements.")
        ev = EvenementHeures(annee=annee_courante(db), cree_par=u.nom, date=jour, nom=nom)
        db.add(ev)
    else:
        if not peut_gerer_evenement(u, ev):
            raise Refus("Vous ne pouvez pas modifier cet événement.")
        organisateur = peut_organiser_evenement(u, ev, ev.commission_id)
        if not organisateur and (commission_id != ev.commission_id or set(porteurs_ids) != {p.id for p in ev.porteurs}):
            raise Refus("Seuls le bureau et les responsables de la commission changent la commission ou les porteurs.")
        if commission_id != ev.commission_id and not peut_organiser_evenement(u, ev, commission_id):
            raise Refus("Vous ne pouvez pas rattacher l'événement à cette commission.")
    ev.nom, ev.description, ev.date = nom.strip()[:160], description.strip()[:3000], jour
    ev.commission_id, ev.grand_evenement, ev.compte_heures = commission_id, grand, compte_heures
    if nouveau or peut_organiser_evenement(u, ev, commission_id):
        ev.porteurs = list(db.scalars(select(Utilisateur).where(Utilisateur.id.in_(porteurs_ids), Utilisateur.famille_id.is_not(None))))
    journaliser(db, u, "événement associatif " + ("créé" if nouveau else "modifié"), f"« {ev.nom} » le {jour:%d/%m/%Y}")
    db.flush()
    return ev


def supprimer_evenement(db: Session, u: Utilisateur, ev: EvenementHeures) -> None:
    if not peut_organiser_evenement(u, ev, ev.commission_id):
        raise Refus("Seuls le bureau et les responsables de la commission suppriment un événement.")
    if db.scalar(select(Declaration.id).where(Declaration.evenement_id == ev.id, Declaration.statut == "valide").limit(1)):
        raise Refus("Des heures ont déjà été validées pour cet événement : il ne peut plus être supprimé.")
    journaliser(db, u, "événement associatif supprimé", f"« {ev.nom} »")
    for d in db.scalars(select(Declaration).where(Declaration.evenement_id == ev.id)):
        db.delete(d)
    db.delete(ev)


def enregistrer_tache(db: Session, u: Utilisateur, ev: EvenementHeures, t: Tache | None, nom: str, debut: str, fin: str,
                      heures: str, places: str) -> Tache:
    if not peut_gerer_evenement(u, ev):
        raise Refus("Vous ne pouvez pas gérer les tâches de cet événement.")
    if len(nom.strip()) < 2:
        raise Refus("Indiquez le nom de la tâche.")
    debut, fin = _heure(debut), _heure(fin)
    h = _heures(heures, "Heures") if str(heures).strip() else duree(debut, fin)
    try:
        p = int(places or 0)
    except ValueError as e:
        raise Refus("Nombre de places incorrect.") from e
    if p < 0 or p > 500:
        raise Refus("Nombre de places incorrect.")
    if t is None:
        t = Tache(evenement_id=ev.id, nom=nom)
        db.add(t)
    elif p and p < len(t.inscriptions):
        raise Refus(f"{len(t.inscriptions)} personnes sont déjà inscrites : gardez au moins {len(t.inscriptions)} places.")
    t.nom, t.debut, t.fin, t.heures, t.places = nom.strip()[:120], debut, fin, h, p
    db.flush()
    return t


def supprimer_tache(db: Session, u: Utilisateur, t: Tache) -> None:
    if not peut_gerer_evenement(u, t.evenement):
        raise Refus("Vous ne pouvez pas gérer les tâches de cet événement.")
    for i in t.inscriptions:
        notifier(db, i.utilisateur, "heures", f"Tâche supprimée : {t.nom}",
                 f"La tâche « {t.nom} » de « {t.evenement.nom} » a été supprimée : vous n'y êtes plus inscrit.", f"/heures/evenements/{t.evenement_id}")
    db.delete(t)


def inscrire(db: Session, u: Utilisateur, t: Tache, oui: bool) -> None:
    if not est_parent(u):
        raise Refus("Réservé aux parents.")
    ev = t.evenement
    deja = db.get(Inscription, (t.id, u.id))
    if oui:
        if deja:
            return
        if ev.date < date.today():
            raise Refus("Cet événement est passé.")
        if t.places and len(t.inscriptions) >= t.places:
            raise Refus("Cette tâche est complète.")
        db.add(Inscription(tache_id=t.id, utilisateur_id=u.id))
    else:
        if not deja:
            return
        if ev.date <= date.today():
            raise Refus("On ne se désinscrit plus le jour même : prévenez le porteur de l'événement.")
        db.delete(deja)
