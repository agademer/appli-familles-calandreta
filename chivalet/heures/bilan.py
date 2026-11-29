"""Bilan d'un parent (heures dues, validées, en attente, catégories) et bilan anonyme pour l'AG."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..annees import annee_courante
from ..models import Declaration, EvenementHeures, ReglageHeures, SituationHeures, Tache, Utilisateur
from .roles import reglage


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
