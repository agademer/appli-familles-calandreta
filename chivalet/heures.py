"""Heures associatives (livrable 5) : règles de l'année, commissions, événements et tâches, déclarations, validation.

Convergence entre le cahier des charges de l'appli (version PocketBase, décisions de Paul des 12-15 nov. 2026) et
l'outil heures-asso d'Antoine (commissions par catégorie, heures de préparation et de participation, validation par
les référents et l'organisateur, saisie groupée des présents, « corriger et renvoyer »).

Qui valide : le bureau, les responsables (référents) de la commission, les porteurs de l'événement. Jamais ses propres heures.
Une catégorie (Culturel, Lucratif, Vie de l'école…) est couverte par une participation validée le jour J
(ou une présence à un événement « sans heures », comme le CA).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .annees import annee_courante, parametre, regler
from .models import (
    CATEGORIES_DEFAUT,
    Caution,
    Commission,
    Declaration,
    Envoi,
    EvenementHeures,
    Famille,
    Inscription,
    Journal,
    MembreCommission,
    ReglageHeures,
    SituationHeures,
    Tache,
    Utilisateur,
    maintenant,
)
from .securite import normaliser_email
from .services import Refus, journaliser, notifier

HEURES_MAX = 24.0
ENVOIS_PAR_JOUR = 5
QUESTIONS_PAR_HEURE = 5


# ---------------------------------------------------------------- réglages de l'année

def reglage(db: Session, annee: str | None = None) -> ReglageHeures:
    annee = annee or annee_courante(db)
    r = db.get(ReglageHeures, annee)
    if r is None:
        precedent = db.scalars(select(ReglageHeures).where(ReglageHeures.annee < annee).order_by(ReglageHeures.annee.desc())).first()
        r = ReglageHeures(annee=annee, heures_dues=precedent.heures_dues if precedent else 15,
                          categories=precedent.categories if precedent else "|".join(CATEGORIES_DEFAUT),
                          compter_commissions=precedent.compter_commissions if precedent else True,
                          relances=precedent.relances if precedent else True,
                          montant_caution=precedent.montant_caution if precedent else "150 €")
        db.add(r)
        db.flush()
    return r


def categories_connues(db: Session) -> list[str]:
    cats = set(CATEGORIES_DEFAUT) | set(db.scalars(select(Commission.categorie)))
    return sorted(c for c in cats if c)


# ---------------------------------------------------------------- rôles

def est_parent(u: Utilisateur) -> bool:
    return bool(u.famille_id) and u.actif


def responsable_de(u: Utilisateur, commission_id: int | None) -> bool:
    if not commission_id:
        return False
    return any(m.commission_id == commission_id and m.responsable for m in _membres(u))


def _membres(u: Utilisateur) -> list[MembreCommission]:
    from sqlalchemy.orm import object_session

    db = object_session(u)
    return list(db.scalars(select(MembreCommission).where(MembreCommission.utilisateur_id == u.id))) if db else []


def commissions_responsable(db: Session, u: Utilisateur) -> list[Commission]:
    return list(db.scalars(select(Commission).join(MembreCommission).where(
        MembreCommission.utilisateur_id == u.id, MembreCommission.responsable.is_(True)).order_by(Commission.nom)))


def commissions_membre(db: Session, u: Utilisateur) -> set[int]:
    return set(db.scalars(select(MembreCommission.commission_id).where(MembreCommission.utilisateur_id == u.id)))


def est_porteur(u: Utilisateur, ev: EvenementHeures) -> bool:
    return any(p.id == u.id for p in ev.porteurs)


def peut_gerer_evenement(u: Utilisateur, ev: EvenementHeures) -> bool:
    """Tâches, inscrits, présents, validation, écrire aux inscrits."""
    return u.a_role("bureau") or est_porteur(u, ev) or responsable_de(u, ev.commission_id)


def peut_organiser_evenement(u: Utilisateur, ev: EvenementHeures | None, commission_id: int | None) -> bool:
    """Créer un événement, changer sa commission ou ses porteurs : bureau, ou responsable de la commission."""
    return u.a_role("bureau") or responsable_de(u, commission_id)


def a_un_role_heures(db: Session, u: Utilisateur) -> bool:
    if u.a_role("bureau"):
        return True
    if db.scalar(select(MembreCommission).where(MembreCommission.utilisateur_id == u.id, MembreCommission.responsable.is_(True)).limit(1)):
        return True
    return bool(db.scalar(select(EvenementHeures.id).where(EvenementHeures.porteurs.any(Utilisateur.id == u.id)).limit(1)))


def peut_valider(u: Utilisateur, d: Declaration) -> bool:
    if d.utilisateur_id == u.id or d.declare_par_id == u.id:
        return False  # jamais ses propres heures
    if u.a_role("bureau"):
        return True
    if d.evenement is not None:
        return peut_gerer_evenement(u, d.evenement)
    return responsable_de(u, d.commission_id)


# ---------------------------------------------------------------- bilan d'un parent

@dataclass
class Bilan:
    dues: float
    validees: float
    attente: float
    forfait: bool
    motif: str
    categories: dict[str, str]  # catégorie → ok / attente / manque
    declarations: list[Declaration] = field(default_factory=list)

    @property
    def reste(self) -> float:
        return 0.0 if self.forfait else max(0.0, self.dues - self.validees)

    @property
    def a_jour(self) -> bool:
        return self.forfait or (self.validees >= self.dues and all(v == "ok" for v in self.categories.values()))

    @property
    def pct_valide(self) -> int:
        return 100 if self.forfait else (min(100, round(100 * self.validees / self.dues)) if self.dues else 100)

    @property
    def pct_attente(self) -> int:
        if self.forfait or not self.dues:
            return 0
        return max(0, min(100 - self.pct_valide, round(100 * self.attente / self.dues)))


def _categorie(d: Declaration) -> str:
    if d.evenement is not None:
        return d.evenement.categorie
    return d.commission.categorie if d.commission else ""


def _compte(d: Declaration, r: ReglageHeures) -> float:
    if d.evenement is None and d.commission_id and d.source == "parent" and not r.compter_commissions:
        return 0.0
    return d.total


def bilan(db: Session, u: Utilisateur, annee: str | None = None, declarations: list[Declaration] | None = None) -> Bilan:
    annee = annee or annee_courante(db)
    r = reglage(db, annee)
    s = db.get(SituationHeures, (u.id, annee))
    dues = s.heures_dues if s and s.heures_dues is not None else r.heures_dues
    if declarations is None:
        declarations = list(db.scalars(select(Declaration).where(Declaration.utilisateur_id == u.id, Declaration.annee == annee)
                                       .order_by(Declaration.date.desc(), Declaration.id.desc())))
    cats = {c: "manque" for c in r.liste_categories}
    validees = attente = 0.0
    for d in declarations:
        couvre = (d.participation or 0) > 0 or (d.evenement is not None and not d.evenement.compte_heures)
        cat = _categorie(d)
        if d.statut == "valide":
            validees += _compte(d, r)
            if cat in cats and couvre:
                cats[cat] = "ok"
        elif d.statut == "attente":
            attente += _compte(d, r)
            if cat in cats and couvre and cats[cat] != "ok":
                cats[cat] = "attente"
    forfait = bool(s and s.forfait)
    if forfait:
        cats = {c: "ok" for c in cats}
    return Bilan(dues=dues, validees=round(validees, 2), attente=round(attente, 2), forfait=forfait,
                 motif=s.motif if s else "", categories=cats, declarations=declarations)


def parents(db: Session) -> list[Utilisateur]:
    return list(db.scalars(select(Utilisateur).where(Utilisateur.famille_id.is_not(None), Utilisateur.actif.is_(True))
                           .order_by(Utilisateur.nom)))


def bilans_de_tous(db: Session, annee: str) -> list[tuple[Utilisateur, Bilan]]:
    toutes = defaultdict(list)
    for d in db.scalars(select(Declaration).where(Declaration.annee == annee)):
        toutes[d.utilisateur_id].append(d)
    return [(u, bilan(db, u, annee, toutes.get(u.id, []))) for u in parents(db)]


# ---------------------------------------------------------------- commissions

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
    m = db.get(MembreCommission, (c.id, u.id))
    if m is None:
        m = MembreCommission(commission_id=c.id, utilisateur_id=u.id)
        db.add(m)
    m.responsable = oui
    journaliser(db, bureau, "responsable de commission", f"{u.nom} {'nommé' if oui else 'retiré'} · {c.nom}")


# ---------------------------------------------------------------- événements et tâches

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


def _heures(v: float | str, nom: str, negatif: bool = False) -> float:
    try:
        x = float(str(v).replace(",", ".")) if str(v).strip() else 0.0
    except ValueError as e:
        raise Refus(f"{nom} : nombre d'heures incorrect.") from e
    if (x < 0 and not negatif) or abs(x) > HEURES_MAX:
        raise Refus(f"{nom} : entre 0 et {HEURES_MAX:g} heures.")
    return round(x * 2) / 2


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


# ---------------------------------------------------------------- déclarations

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
    if not est_parent(u):
        raise Refus("Réservé aux parents.")
    annee = annee_courante(db)
    b = beneficiaire(db, u, pour)
    ev = db.get(EvenementHeures, evenement_id) if evenement_id else None
    t = db.get(Tache, tache_id) if tache_id else None
    c = db.get(Commission, commission_id) if commission_id else None
    if ev is None and c is None:
        raise Refus("Choisissez un événement ou une commission.")
    if ev is not None:
        c = None
        if ev.date > date.today():
            raise Refus("On déclare ses heures après l'événement.")
        if ev.annee != annee:
            raise Refus("Cet événement n'est pas de cette année.")
        if ev.taches:
            if t is None or t.evenement_id != ev.id:
                raise Refus("Choisissez la tâche que vous avez faite.")
            if not db.get(Inscription, (t.id, u.id)) and not peut_gerer_evenement(u, ev):
                raise Refus("Vous n'étiez pas inscrit à cette tâche : demandez au porteur de l'événement de noter votre présence.")
        jour = ev.date
    else:
        t = None
        if c.id not in commissions_membre(db, u):
            raise Refus("Rejoignez d'abord la commission (en bas de la page Oras).")
        if len(libelle.strip()) < 2:
            raise Refus("Décrivez ce que vous avez fait (« Préparation des affiches »…).")
        if not jour or jour > date.today():
            raise Refus("Indiquez la date (pas dans le futur).")
    prep, part = _heures(preparation, "Préparation"), _heures(participation, "Participation")
    if ev is not None and not ev.compte_heures:
        prep = part = 0.0
    elif prep + part <= 0:
        raise Refus("Indiquez au moins une heure de préparation ou de participation.")
    # pas deux fois la même tâche (ou le même événement sans tâche) pour la même personne
    if ev is not None:
        q = select(Declaration.id).where(Declaration.utilisateur_id == b.id, Declaration.evenement_id == ev.id,
                                         Declaration.statut != "refuse")
        q = q.where(Declaration.tache_id == t.id) if t else q
        if existante is not None:
            q = q.where(Declaration.id != existante.id)
        if db.scalar(q.limit(1)):
            raise Refus("Ces heures sont déjà déclarées pour cette personne.")
    if existante is not None:
        if existante.declare_par_id != u.id or existante.statut == "valide":
            raise Refus("Vous ne pouvez pas modifier cette déclaration.")
        d = existante
    else:
        d = Declaration(declare_par_id=u.id, annee=annee, source="parent")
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
    from .models import ETATS_CAUTION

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


# ---------------------------------------------------------------- écrire aux inscrits / aux membres, contacter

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


# ---------------------------------------------------------------- automatismes (travail de fond, chaque matin)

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


# ---------------------------------------------------------------- bilan pour l'AG (sans aucun nom)

@dataclass
class BilanAG:
    annee: str
    parents: int
    a_jour: int
    forfait: int
    pas_a_jour: int
    heures_validees: float
    par_categorie: dict[str, float]
    par_commission: dict[str, float]
    par_evenement: list[tuple[str, date, float, int]]
    taches_en_manque: list[tuple[str, str, int, int]]


def bilan_ag(db: Session, annee: str) -> BilanAG:
    tous = bilans_de_tous(db, annee)
    cat: dict[str, float] = defaultdict(float)
    com: dict[str, float] = defaultdict(float)
    evs: dict[int, list] = {}
    total = 0.0
    for d in db.scalars(select(Declaration).where(Declaration.annee == annee, Declaration.statut == "valide")):
        total += d.total
        cat[_categorie(d) or "Sans catégorie"] += d.total
        c = d.evenement.commission if d.evenement and d.evenement.commission else d.commission
        com[c.nom if c else "Sans commission"] += d.total
        if d.evenement:
            e = evs.setdefault(d.evenement.id, [d.evenement.nom, d.evenement.date, 0.0, set()])
            e[2] += d.total
            e[3].add(d.utilisateur_id)
    manque = []
    for t in db.scalars(select(Tache).join(EvenementHeures).where(EvenementHeures.annee == annee,
                                                                  EvenementHeures.date < date.today())):
        if t.places and len(t.inscriptions) < t.places:
            manque.append((t.evenement.nom, t.nom, len(t.inscriptions), t.places))
    return BilanAG(
        annee=annee, parents=len(tous), a_jour=sum(1 for _, b in tous if b.a_jour and not b.forfait),
        forfait=sum(1 for _, b in tous if b.forfait), pas_a_jour=sum(1 for _, b in tous if not b.a_jour),
        heures_validees=round(total, 1), par_categorie=dict(sorted(cat.items())), par_commission=dict(sorted(com.items())),
        par_evenement=sorted([(e[0], e[1], round(e[2], 1), len(e[3])) for e in evs.values()], key=lambda x: x[1]),
        taches_en_manque=sorted(manque, key=lambda x: x[2] / x[3]),
    )
