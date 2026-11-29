"""Reprise des données de l'outil heures-asso (Antoine).

Source acceptée : le dossier ``seeds`` (fichiers JSON) ou la base SQLite de heures-asso.
On reprend les commissions et leur catégorie, les années (heures à faire, catégories à couvrir),
les événements datés, les animateurs (devenus responsables) et les heures déclarées.
Les personnes sont reconnues par leur mail : celles qui n'ont pas de compte ici sont comptées
dans le rapport mais rien n'est créé pour elles (pas de compte sans invitation).
L'import peut être relancé : ce qui existe déjà (même nom, même date, même déclaration) n'est pas doublé.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Commission, Declaration, EvenementHeures, MembreCommission, ReglageHeures, Utilisateur
from .securite import normaliser_email

TABLES = ["commissions", "school_years", "events", "event_sessions", "is_animator", "is_activated", "users", "submitted_hours"]


@dataclass
class Rapport:
    commissions: int = 0
    annees: int = 0
    evenements: int = 0
    responsables: int = 0
    heures: int = 0
    inconnus: set[str] = field(default_factory=set)

    def texte(self) -> str:
        t = (f"{self.commissions} commission(s), {self.annees} année(s), {self.evenements} événement(s), "
             f"{self.responsables} responsable(s), {self.heures} déclaration(s) d'heures reprises.")
        if self.inconnus:
            t += (f"\n{len(self.inconnus)} mail(s) sans compte dans l'appli (invitez ces parents puis relancez l'import) : "
                  + ", ".join(sorted(self.inconnus)))
        return t


def lire(source: Path) -> dict[str, list[dict]]:
    if source.is_dir():
        return {t: json.loads((source / f"{t}.json").read_text("utf-8")) if (source / f"{t}.json").exists() else []
                for t in TABLES}
    if not source.is_file():
        raise FileNotFoundError(source)
    con = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        existantes = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        return {t: [dict(r) for r in con.execute(f'select * from "{t}"')] if t in existantes else [] for t in TABLES}
    finally:
        con.close()


def _jour(v) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _nombre(v) -> float:
    try:
        return max(0.0, round(float(str(v).replace(",", ".")), 2))
    except (TypeError, ValueError):
        return 0.0


def importer(db: Session, source: Path) -> Rapport:
    """Reprend tout, dans l'ordre (années, commissions, responsables, événements, heures). Renvoie le rapport."""
    x = _Import(db, lire(Path(source)))
    periodes = x.annees()
    commissions = x.commissions()
    x.responsables(commissions)
    seances = x.evenements(commissions, periodes)
    x.heures(seances)
    db.flush()
    return x.rapport


class _Import:
    def __init__(self, db: Session, donnees: dict[str, list[dict]]) -> None:
        self.db, self.d, self.rapport = db, donnees, Rapport()
        self.comptes = {u.email: u for u in db.scalars(select(Utilisateur))}

    def compte(self, mail: str | None) -> Utilisateur | None:
        """Le parent qui a ce mail ici (les inconnus sont notés dans le rapport, rien n'est créé pour eux)."""
        if not mail:
            return None
        m = normaliser_email(str(mail))
        u = self.comptes.get(m)
        if u is None or not u.famille_id:
            self.rapport.inconnus.add(m)
            return None
        return u

    def annees(self) -> dict[int, str]:
        """Années scolaires → réglages des heures (heures à faire, catégories à couvrir)."""
        periodes: dict[int, str] = {}
        for a in self.d["school_years"]:
            periode = str(a.get("period") or "").strip()
            if len(periode) != 9:
                continue
            periodes[a["id"]] = periode
            r = self.db.get(ReglageHeures, periode)
            if r is None:
                r = ReglageHeures(annee=periode)
                self.db.add(r)
                self.rapport.annees += 1
            r.heures_dues = _nombre(a.get("hours_to_reach")) or 15
            r.categories = "|".join(c.strip() for c in str(a.get("categories_to_validate") or "").split("|") if c.strip())
        return periodes

    def commissions(self) -> dict[int, Commission]:
        """Commissions et leur catégorie (même nom → la même commission)."""
        actives = {x["commission_id"] for x in self.d["is_activated"]}
        par_nom = {c.nom.lower(): c for c in self.db.scalars(select(Commission))}
        resultat: dict[int, Commission] = {}
        for c in self.d["commissions"]:
            nom = " ".join(str(c.get("name") or "").split())[:120]
            if not nom:
                continue
            x = par_nom.get(nom.lower())
            if x is None:
                x = Commission(nom=nom, active=(c["id"] in actives) if actives else True)
                self.db.add(x)
                par_nom[nom.lower()] = x
                self.rapport.commissions += 1
            x.categorie = (str(c.get("category") or "").strip() or x.categorie or "Vie de l'école")[:60]
            resultat[c["id"]] = x
        self.db.flush()
        return resultat

    def responsables(self, commissions: dict[int, Commission]) -> None:
        """Les animateurs de heures-asso deviennent responsables de leur commission."""
        mails = {u["id"]: u.get("email") for u in self.d["users"]}
        for a in self.d["is_animator"]:
            u, c = self.compte(mails.get(a["user_id"])), commissions.get(a["commission_id"])
            if not u or not c:
                continue
            m = self.db.get(MembreCommission, (c.id, u.id))
            if m is None:
                m = MembreCommission(commission_id=c.id, utilisateur_id=u.id)
                self.db.add(m)
            if not m.responsable:
                m.responsable = True
                self.rapport.responsables += 1

    def evenements(self, commissions: dict[int, Commission], periodes: dict[int, str]) -> dict[int, EvenementHeures]:
        """Une séance datée de heures-asso = un événement ici (même nom et même date → le même)."""
        evs = {e["id"]: e for e in self.d["events"]}
        seances: dict[int, EvenementHeures] = {}
        for s in self.d["event_sessions"]:
            e, jour, periode = evs.get(s.get("event_id")), _jour(s.get("when")), periodes.get(s.get("school_year_id"))
            if not e or not jour or not periode:
                continue
            nom = " ".join(str(e.get("name") or "").split())[:160] or "Événement"
            x = self.db.scalar(select(EvenementHeures).where(EvenementHeures.nom == nom, EvenementHeures.date == jour))
            if x is None:
                c = commissions.get(e.get("commission_id"))
                x = EvenementHeures(nom=nom, description=str(e.get("description") or "")[:3000], date=jour, annee=periode,
                                    commission_id=c.id if c else None, compte_heures=bool(e.get("count_hours", 1)),
                                    cree_par="import heures-asso")
                self.db.add(x)
                self.rapport.evenements += 1
            seances[s["id"]] = x
        self.db.flush()
        return seances

    def heures(self, seances: dict[int, EvenementHeures]) -> None:
        """Heures déclarées (statut OK → validée, KO → refusée, sinon en attente) ; pas de doublon."""
        statuts = {"OK": "valide", "KO": "refuse"}
        for hd in self.d["submitted_hours"]:
            x, u = seances.get(hd.get("session_id")), self.compte(hd.get("user_email"))
            if not x or not u:
                continue
            prep, part = _nombre(hd.get("preparation_hours")), _nombre(hd.get("participation_hours"))
            deja = self.db.scalar(select(Declaration.id).where(
                Declaration.utilisateur_id == u.id, Declaration.evenement_id == x.id,
                Declaration.preparation == prep, Declaration.participation == part).limit(1))
            if deja:
                continue
            par = self.comptes.get(normaliser_email(str(hd.get("submitted_by") or ""))) if hd.get("submitted_by") else None
            statut = statuts.get(str(hd.get("status") or ""), "attente")
            self.db.add(Declaration(
                utilisateur_id=u.id, declare_par_id=par.id if par else u.id, annee=x.annee, evenement_id=x.id,
                libelle=x.nom, date=x.date, preparation=prep, participation=part,
                commentaire=str(hd.get("comment") or "")[:500], statut=statut, motif=str(hd.get("status_comment") or "")[:300],
                valide_par=str(hd.get("validated_by") or "")[:160] if statut != "attente" else "", source="parent"))
            self.rapport.heures += 1
