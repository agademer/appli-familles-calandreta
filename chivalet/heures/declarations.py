"""Déclarations d'heures, validation, présents notés en une fois, ajustements du bureau, forfaits et cautions."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..annees import annee_courante
from ..models import (
    Caution,
    Commission,
    Declaration,
    EvenementHeures,
    Famille,
    Inscription,
    SituationHeures,
    Tache,
    Utilisateur,
    maintenant,
)
from ..securite import normaliser_email
from ..services import Refus, journaliser, notifier
from .roles import _heures, commissions_membre, est_parent, peut_gerer_evenement, peut_valider


def beneficiaire(db: Session, u: Utilisateur, email: str) -> Utilisateur:
    if not email.strip() or normaliser_email(email) == u.email:
        return u
    b = db.scalar(select(Utilisateur).where(Utilisateur.email == normaliser_email(email), Utilisateur.actif.is_(True),
                                            Utilisateur.famille_id.is_not(None)))
    if not b:
        raise Refus("Aucun parent de l'école avec ce mail : vérifiez l'adresse de la personne à qui vous cédez vos heures.")
    return b


def _validateurs(db: Session, d: Declaration) -> list[Utilisateur]:
    if d.evenement is not None:
        gens = list(d.evenement.porteurs)
        if d.evenement.commission:
            gens += d.evenement.commission.responsables
    elif d.commission:
        gens = list(d.commission.responsables)
    else:
        gens = []
    return [g for g in {g.id: g for g in gens}.values() if g.id not in (d.utilisateur_id, d.declare_par_id)]


def declarer(db: Session, u: Utilisateur, existante: Declaration | None, *, pour: str, evenement_id: int | None,
             tache_id: int | None, commission_id: int | None, libelle: str, jour: date | None, preparation: str,
             participation: str, commentaire: str) -> Declaration:
    """Un parent déclare des heures (pour lui ou pour un autre parent), sur un événement passé ou en commission.
    La déclaration attend la validation ; les validateurs sont prévenus (cloche)."""
    if not est_parent(u):
        raise Refus("Réservé aux parents.")
    b = beneficiaire(db, u, pour)
    ev = db.get(EvenementHeures, evenement_id) if evenement_id else None
    c = db.get(Commission, commission_id) if commission_id else None
    if ev is not None:
        c, t, jour = None, _verifier_evenement(db, u, ev, db.get(Tache, tache_id) if tache_id else None), ev.date
    elif c is not None:
        t = None
        _verifier_commission(db, u, c, libelle, jour)
    else:
        raise Refus("Choisissez un événement ou une commission.")
    prep, part = _heures(preparation, "Préparation"), _heures(participation, "Participation")
    if ev is not None and not ev.compte_heures:
        prep = part = 0.0
    elif prep + part <= 0:
        raise Refus("Indiquez au moins une heure de préparation ou de participation.")
    if ev is not None:
        _pas_deux_fois(db, b, ev, t, existante)
    if existante is not None and (existante.declare_par_id != u.id or existante.statut == "valide"):
        raise Refus("Vous ne pouvez pas modifier cette déclaration.")
    d = existante or Declaration(declare_par_id=u.id, annee=annee_courante(db), source="parent")
    db.add(d)
    d.utilisateur_id = b.id
    d.evenement_id, d.tache_id, d.commission_id = (ev.id if ev else None), (t.id if t else None), (c.id if c else None)
    d.libelle = (t.nom if t else libelle.strip())[:200] if (t or libelle.strip()) else (ev.nom if ev else "")
    d.date, d.preparation, d.participation = jour, prep, part
    d.commentaire = commentaire.strip()[:500]
    d.statut, d.motif, d.valide_par, d.valide_le = "attente", "", "", None
    db.flush()
    db.refresh(d)
    quoi = ev.nom if ev else f"commission {c.nom}"
    for v in _validateurs(db, d):
        notifier(db, v, "heures", f"Heures à valider : {quoi}",
                 f"{u.nom} déclare {d.total:g} h{(' pour ' + b.nom) if b.id != u.id else ''} ({d.libelle}).",
                 "/heures/gestion#a-valider", par_mail=False)
    return d


def _verifier_evenement(db: Session, u: Utilisateur, ev: EvenementHeures, t: Tache | None) -> Tache | None:
    """Événement passé, de cette année ; s'il a des tâches, celle choisie, où la personne était inscrite."""
    if ev.date > date.today():
        raise Refus("On déclare ses heures après l'événement.")
    if ev.annee != annee_courante(db):
        raise Refus("Cet événement n'est pas de cette année.")
    if not ev.taches:
        return None
    if t is None or t.evenement_id != ev.id:
        raise Refus("Choisissez la tâche que vous avez faite.")
    if not db.get(Inscription, (t.id, u.id)) and not peut_gerer_evenement(u, ev):
        raise Refus("Vous n'étiez pas inscrit à cette tâche : demandez au porteur de l'événement de noter votre présence.")
    return t


def _verifier_commission(db: Session, u: Utilisateur, c: Commission, libelle: str, jour: date | None) -> None:
    if c.id not in commissions_membre(db, u):
        raise Refus("Rejoignez d'abord la commission (en bas de la page Oras).")
    if len(libelle.strip()) < 2:
        raise Refus("Décrivez ce que vous avez fait (« Préparation des affiches »…).")
    if not jour or jour > date.today():
        raise Refus("Indiquez la date (pas dans le futur).")


def _pas_deux_fois(db: Session, b: Utilisateur, ev: EvenementHeures, t: Tache | None, existante: Declaration | None) -> None:
    """Pas deux fois la même tâche (ou le même événement sans tâche) pour la même personne."""
    q = select(Declaration.id).where(Declaration.utilisateur_id == b.id, Declaration.evenement_id == ev.id,
                                     Declaration.statut != "refuse")
    q = q.where(Declaration.tache_id == t.id) if t else q
    if existante is not None:
        q = q.where(Declaration.id != existante.id)
    if db.scalar(q.limit(1)):
        raise Refus("Ces heures sont déjà déclarées pour cette personne.")


def supprimer_declaration(db: Session, u: Utilisateur, d: Declaration) -> None:
    if d.declare_par_id != u.id or d.statut == "valide":
        raise Refus("Vous ne pouvez pas supprimer cette déclaration.")
    db.delete(d)


def traiter(db: Session, u: Utilisateur, d: Declaration, valider: bool, motif: str = "") -> None:
    if u.id in (d.utilisateur_id, d.declare_par_id):
        raise Refus("Personne ne valide ses propres heures : un autre responsable ou le bureau s'en charge.")
    if not peut_valider(u, d):
        raise Refus("Vous ne pouvez pas valider ces heures.")
    if valider:
        d.statut, d.motif = "valide", ""
    else:
        if len(motif.strip()) < 3:
            raise Refus("Expliquez pourquoi ces heures sont refusées.")
        d.statut, d.motif = "refuse", motif.strip()[:300]
    d.valide_par, d.valide_le = u.nom, maintenant()
    titre = ("Heures validées : " if valider else "Heures refusées : ") + d.libelle
    texte_ = f"{d.total:g} h le {d.date:%d/%m/%Y}" + ("" if valider else f".\nMotif : {d.motif}\nVous pouvez corriger et renvoyer la déclaration.")
    gens = {d.utilisateur_id: d.utilisateur}
    if d.declare_par:
        gens[d.declare_par.id] = d.declare_par
    for g in gens.values():
        notifier(db, g, "heures", titre, texte_, "/heures#mes-heures", par_mail=not valider)


def a_valider(db: Session, u: Utilisateur, annee: str) -> list[Declaration]:
    toutes = db.scalars(select(Declaration).where(Declaration.annee == annee, Declaration.statut == "attente")
                        .order_by(Declaration.date, Declaration.id)).all()
    return [d for d in toutes if peut_valider(u, d)]


def noter_presents(db: Session, u: Utilisateur, t: Tache, presents_ids: set[int]) -> int:
    """Le porteur, un responsable ou le bureau coche les présents : heures de la tâche validées d'un coup."""
    ev = t.evenement
    if not peut_gerer_evenement(u, ev):
        raise Refus("Vous ne pouvez pas noter les présents de cet événement.")
    if ev.date > date.today():
        raise Refus("Les présents se notent le jour de l'événement ou après.")
    n = 0
    inscrits = {i.utilisateur_id: i.utilisateur for i in t.inscriptions}
    for uid in presents_ids:
        p = inscrits.get(uid)
        if p is None:
            continue
        if db.scalar(select(Declaration.id).where(Declaration.utilisateur_id == uid, Declaration.tache_id == t.id,
                                                  Declaration.statut != "refuse").limit(1)):
            continue
        db.add(Declaration(utilisateur_id=uid, declare_par_id=u.id if uid != u.id else None, annee=ev.annee, evenement_id=ev.id,
                           tache_id=t.id, libelle=t.nom, date=ev.date, participation=t.heures if ev.compte_heures else 0,
                           statut="valide" if uid != u.id else "attente",  # jamais ses propres heures
                           valide_par=u.nom if uid != u.id else "", valide_le=maintenant() if uid != u.id else None,
                           source="presence"))
        notifier(db, p, "heures", f"Heures validées : {t.nom}", f"Présence notée à « {ev.nom} » ({t.heures:g} h). Merci !",
                 "/heures#mes-heures", par_mail=False)
        n += 1
    journaliser(db, u, "présents notés", f"« {ev.nom} » / {t.nom} : {n} personne(s)")
    return n


def ajuster(db: Session, bureau: Utilisateur, parent: Utilisateur, heures: str, motif: str, categorie_commission: int | None) -> None:
    """Le bureau ajoute ou retire des heures à la main (motif obligatoire)."""
    if not bureau.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    h = _heures(heures, "Heures", negatif=True)
    if h == 0:
        raise Refus("Indiquez un nombre d'heures (négatif pour en retirer).")
    if len(motif.strip()) < 3:
        raise Refus("Indiquez le motif.")
    db.add(Declaration(utilisateur_id=parent.id, declare_par_id=bureau.id, annee=annee_courante(db),
                       commission_id=categorie_commission, libelle=f"Ajustement du bureau : {motif.strip()[:150]}",
                       date=date.today(), participation=h, statut="valide", valide_par=bureau.nom, valide_le=maintenant(),
                       source="bureau"))
    journaliser(db, bureau, "heures ajustées", f"{parent.nom} : {h:+g} h ({motif.strip()[:150]})")


def regler_situation(db: Session, bureau: Utilisateur, parent: Utilisateur, heures_dues: str, forfait: bool, motif: str) -> None:
    if not bureau.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    annee = annee_courante(db)
    s = db.get(SituationHeures, (parent.id, annee))
    if s is None:
        s = SituationHeures(utilisateur_id=parent.id, annee=annee)
        db.add(s)
    s.heures_dues = _heures(heures_dues, "Heures dues") if str(heures_dues).strip() else None
    if s.heures_dues is not None and s.heures_dues > 100:
        raise Refus("Heures dues incorrectes.")
    s.forfait, s.motif = forfait, motif.strip()[:200]
    journaliser(db, bureau, "situation heures", f"{parent.nom} : dues {s.heures_dues if s.heures_dues is not None else 'par défaut'}"
                f"{', forfait' if forfait else ''} ({s.motif})")


def regler_caution(db: Session, bureau: Utilisateur, f: Famille, etat: str, note: str) -> None:
    from ..models import ETATS_CAUTION

    if not bureau.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if etat not in ETATS_CAUTION:
        raise Refus("État inconnu.")
    annee = annee_courante(db)
    c = db.get(Caution, (f.id, annee))
    if c is None:
        c = Caution(famille_id=f.id, annee=annee)
        db.add(c)
    c.etat, c.note, c.modifie_par, c.modifie_le = etat, note.strip()[:200], bureau.nom, maintenant()
    journaliser(db, bureau, "caution", f"famille {f.nom} : {ETATS_CAUTION[etat]}")
