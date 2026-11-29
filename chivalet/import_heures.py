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

from .models import (
    Commission,
    Declaration,
    EvenementHeures,
    MembreCommission,
    ReglageHeures,
    Utilisateur,
)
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
    d = lire(Path(source))
    rapport = Rapport()
    comptes = {u.email: u for u in db.scalars(select(Utilisateur))}

    def compte(mail: str | None) -> Utilisateur | None:
        if not mail:
            return None
        m = normaliser_email(str(mail))
        u = comptes.get(m)
        if u is None or not u.famille_id:
            rapport.inconnus.add(m)
            return None
        return u

    # années
    periodes: dict[int, str] = {}
    for a in d["school_years"]:
        periode = str(a.get("period") or "").strip()
        if len(periode) != 9:
            continue
        periodes[a["id"]] = periode
        r = db.get(ReglageHeures, periode)
        if r is None:
            r = ReglageHeures(annee=periode)
            db.add(r)
            rapport.annees += 1
        r.heures_dues = _nombre(a.get("hours_to_reach")) or 15
        r.categories = "|".join(c.strip() for c in str(a.get("categories_to_validate") or "").split("|") if c.strip())

    # commissions (même nom → la même)
    actives = {x["commission_id"] for x in d["is_activated"]}
    commissions: dict[int, Commission] = {}
    par_nom = {c.nom.lower(): c for c in db.scalars(select(Commission))}
    for c in d["commissions"]:
        nom = " ".join(str(c.get("name") or "").split())[:120]
        if not nom:
            continue
        x = par_nom.get(nom.lower())
        if x is None:
            x = Commission(nom=nom, active=(c["id"] in actives) if actives else True)
            db.add(x)
            par_nom[nom.lower()] = x
            rapport.commissions += 1
        x.categorie = (str(c.get("category") or "").strip() or x.categorie or "Vie de l'école")[:60]
        commissions[c["id"]] = x
    db.flush()

    # responsables : animateurs reconnus par leur mail
    mails = {u["id"]: u.get("email") for u in d["users"]}
    for a in d["is_animator"]:
        u = compte(mails.get(a["user_id"]))
        c = commissions.get(a["commission_id"])
        if not u or not c:
            continue
        m = db.get(MembreCommission, (c.id, u.id))
        if m is None:
            m = MembreCommission(commission_id=c.id, utilisateur_id=u.id)
            db.add(m)
        if not m.responsable:
            m.responsable = True
            rapport.responsables += 1

    # événements : une séance datée de heures-asso = un événement ici
    evs = {e["id"]: e for e in d["events"]}
    seances: dict[int, EvenementHeures] = {}
    for s in d["event_sessions"]:
        e, jour, periode = evs.get(s.get("event_id")), _jour(s.get("when")), periodes.get(s.get("school_year_id"))
        if not e or not jour or not periode:
            continue
        nom = " ".join(str(e.get("name") or "").split())[:160] or "Événement"
        x = db.scalar(select(EvenementHeures).where(EvenementHeures.nom == nom, EvenementHeures.date == jour))
        if x is None:
            c = commissions.get(e.get("commission_id"))
            x = EvenementHeures(nom=nom, description=str(e.get("description") or "")[:3000], date=jour, annee=periode,
                                commission_id=c.id if c else None, compte_heures=bool(e.get("count_hours", 1)),
                                cree_par="import heures-asso")
            db.add(x)
            rapport.evenements += 1
        seances[s["id"]] = x
    db.flush()

    # heures déclarées
    statuts = {"OK": "valide", "KO": "refuse"}
    for hd in d["submitted_hours"]:
        x = seances.get(hd.get("session_id"))
        u = compte(hd.get("user_email"))
        if not x or not u:
            continue
        prep, part = _nombre(hd.get("preparation_hours")), _nombre(hd.get("participation_hours"))
        deja = db.scalar(select(Declaration.id).where(Declaration.utilisateur_id == u.id, Declaration.evenement_id == x.id,
                                                      Declaration.preparation == prep, Declaration.participation == part).limit(1))
        if deja:
            continue
        par = comptes.get(normaliser_email(str(hd.get("submitted_by") or ""))) if hd.get("submitted_by") else None
        statut = statuts.get(str(hd.get("status") or ""), "attente")
        db.add(Declaration(utilisateur_id=u.id, declare_par_id=par.id if par else u.id, annee=x.annee, evenement_id=x.id,
                           libelle=x.nom, date=x.date, preparation=prep, participation=part,
                           commentaire=str(hd.get("comment") or "")[:500], statut=statut,
                           motif=str(hd.get("status_comment") or "")[:300],
                           valide_par=str(hd.get("validated_by") or "")[:160] if statut != "attente" else "", source="parent"))
        rapport.heures += 1
    db.flush()
    return rapport
