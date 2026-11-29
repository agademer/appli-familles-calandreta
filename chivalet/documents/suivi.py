"""Suivi : familles et enfants concernés par une demande, une ligne par famille (ou enfant) avec son statut."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import STATUTS, STATUTS_OK, Demande, Depot, Enfant, Famille


def familles_concernees(db: Session, d: Demande) -> list[Famille]:
    if d.destinataires == "familles":
        return list(d.familles_choisies)
    q = select(Enfant.famille_id).where(Enfant.ancien_eleve.is_(False), Enfant.classe_id.is_not(None))
    if d.destinataires == "classe":
        q = q.where(Enfant.classe_id == d.classe_id)
    return list(db.scalars(select(Famille).where(Famille.id.in_(q)).order_by(Famille.nom)))


def enfants_concernes(d: Demande, f: Famille) -> list[Enfant]:
    enfants = [e for e in f.enfants if not e.ancien_eleve]
    if d.destinataires == "classe":
        return [e for e in enfants if e.classe_id == d.classe_id]
    if d.destinataires == "ecole":
        return [e for e in enfants if e.classe_id is not None]
    return enfants


@dataclass
class Ligne:
    """Une case du suivi : une famille (et un enfant si la demande est par enfant)."""

    famille: Famille
    enfant: Enfant | None
    depot: Depot | None
    statut: str

    @property
    def nom(self) -> str:
        return (f"{self.enfant.prenom} " if self.enfant else "") + self.famille.nom

    @property
    def cle(self) -> str:
        return f"{self.famille.id}-{self.enfant.id if self.enfant else 0}"


def statut(d: Demande, depot: Depot | None, aujourdhui: date | None = None) -> str:
    if depot:
        return depot.statut
    return "retard" if d.date_limite < (aujourdhui or date.today()) else "attente"


def lignes(db: Session, d: Demande, familles: list[Famille] | None = None) -> list[Ligne]:
    depots = {(x.famille_id, x.enfant_id): x for x in d.depots}
    sortie = []
    for f in familles if familles is not None else familles_concernees(db, d):
        cibles = enfants_concernes(d, f) if d.par_enfant else [None]
        for e in cibles:
            dep = depots.get((f.id, e.id if e else None))
            sortie.append(Ligne(f, e, dep, statut(d, dep)))
    return sortie


@dataclass
class Compte:
    total: int = 0
    par_statut: dict[str, int] = field(default_factory=dict)

    @property
    def complets(self) -> int:
        return sum(n for s, n in self.par_statut.items() if s in STATUTS_OK)

    @property
    def a_verifier(self) -> int:
        return self.par_statut.get("recu", 0)

    @property
    def manquants(self) -> int:
        return sum(self.par_statut.get(s, 0) for s in ("attente", "retard", "refaire"))


def compter(ls: list[Ligne]) -> Compte:
    c = Compte(total=len(ls))
    for ligne in ls:
        c.par_statut[ligne.statut] = c.par_statut.get(ligne.statut, 0) + 1
    return c


STATUTS_TEXTE = STATUTS
