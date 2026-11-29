"""Réglages de l'année et rôles : parent, membre et responsable de commission, porteur de projet."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..annees import annee_courante
from ..models import CATEGORIES_DEFAUT, Commission, Declaration, EvenementHeures, MembreCommission, ReglageHeures, Utilisateur
from ..services import Refus

HEURES_MAX = 24.0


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


def _heures(v: float | str, nom: str, negatif: bool = False) -> float:
    try:
        x = float(str(v).replace(",", ".")) if str(v).strip() else 0.0
    except ValueError as e:
        raise Refus(f"{nom} : nombre d'heures incorrect.") from e
    if (x < 0 and not negatif) or abs(x) > HEURES_MAX:
        raise Refus(f"{nom} : entre 0 et {HEURES_MAX:g} heures.")
    return round(x * 2) / 2


def espaces_heures(db: Session, u: Utilisateur) -> list[str]:
    """Espaces en plus pour les heures : « commission » (responsable d'une commission), « porteur » (d'un événement
    de l'année). Comme dans la première version, ils apparaissent dans le choix d'espace."""
    from ..annees import annee_courante

    e = []
    if db.scalar(select(MembreCommission.commission_id).where(MembreCommission.utilisateur_id == u.id,
                                                               MembreCommission.responsable.is_(True)).limit(1)):
        e.append("commission")
    if db.scalar(select(EvenementHeures.id).where(EvenementHeures.annee == annee_courante(db),
                                                  EvenementHeures.porteurs.any(Utilisateur.id == u.id)).limit(1)):
        e.append("porteur")
    return e


def dans_perimetre(db: Session, u: Utilisateur, espace: str):
    """Ce que montre chaque espace : « porteur » = mes projets, « commission » = ce qui touche mes commissions,
    sinon (bureau…) tout ce que la personne peut gérer. Renvoie deux tests : (événement → bool, déclaration → bool)."""
    if espace == "porteur":
        def ev_ok(e: EvenementHeures) -> bool:
            return est_porteur(u, e)

        def decl_ok(d: Declaration) -> bool:
            return d.evenement is not None and est_porteur(u, d.evenement)
    elif espace == "commission":
        miennes = {c.id for c in commissions_responsable(db, u)}

        def ev_ok(e: EvenementHeures) -> bool:
            return e.commission_id in miennes

        def decl_ok(d: Declaration) -> bool:
            return (d.evenement is not None and d.evenement.commission_id in miennes) or d.commission_id in miennes
    else:
        def ev_ok(e: EvenementHeures) -> bool:
            return peut_gerer_evenement(u, e)

        def decl_ok(d: Declaration) -> bool:
            return True
    return ev_ok, decl_ok
