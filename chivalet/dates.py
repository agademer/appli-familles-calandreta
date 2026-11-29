"""Affichage des dates en français ou en occitan (selon la langue de la personne), à l'heure de Paris."""
from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

FUSEAU = ZoneInfo("Europe/Paris")


MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def _local(d: datetime) -> datetime:
    return d.replace(tzinfo=timezone.utc).astimezone(FUSEAU)


MOIS_OC = ["gen.", "febr.", "març", "abril", "mai", "junh", "julh.", "ag.", "set.", "oct.", "nov.", "dec."]
JOURS_OC = ["diluns", "dimars", "dimècres", "dijòus", "divendres", "dissabte", "dimenge"]
MOIS_LONGS_OC = ["genièr", "febrièr", "març", "abril", "mai", "junh", "julhet", "agost", "setembre", "octòbre",
                 "novembre", "decembre"]


def _oc() -> bool:
    from .langues import langue_courante

    return langue_courante.get() == "oc"


def date_fr(d: date | datetime | None) -> str:
    if d is None:
        return ""
    if isinstance(d, datetime):
        d = _local(d)
    return f"{d.day} {(MOIS_OC if _oc() else MOIS)[d.month - 1]} {d.year}"


def date_heure_fr(d: datetime | None) -> str:
    if d is None:
        return ""
    loc = _local(d)
    return f"{date_fr(loc)} {'a' if _oc() else 'à'} {loc.hour:02d} h {loc.minute:02d}"


JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS_LONGS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre"]


def date_long(d: date | None) -> str:
    """« jeudi 4 décembre 2026 »"""
    if d is None:
        return ""
    if _oc():
        m = MOIS_LONGS_OC[d.month - 1]
        return f"{JOURS_OC[d.weekday()]} {d.day} {'d' + chr(39) if m[0] in 'aeiouò' else 'de '}{m} {d.year}"
    return f"{JOURS[d.weekday()]} {d.day} {MOIS_LONGS[d.month - 1]} {d.year}"


def mois_annee(d: date) -> str:
    return f"{(MOIS_LONGS_OC if _oc() else MOIS_LONGS)[d.month - 1]} {d.year}"
