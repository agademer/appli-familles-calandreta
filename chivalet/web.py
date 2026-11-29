"""Outils communs aux pages : connexion, protection des formulaires, messages, gabarits."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import __version__
from .config import reglages
from .db import get_db
from .models import NIVEAUX, NOMS_ROLES, SessionConnexion, Utilisateur, maintenant
from .securite import egal, empreinte, nouveau_jeton

COOKIE_SESSION = "chivalet_session"
COOKIE_CSRF = "chivalet_csrf"
COOKIE_FLASH = "chivalet_message"
DUREE_SESSION = timedelta(days=30)
FUSEAU = ZoneInfo("Europe/Paris")

DOSSIER = Path(__file__).parent
gabarits = Jinja2Templates(directory=str(DOSSIER / "templates"))


# ---------------------------------------------------------------- affichage des dates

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


gabarits.env.filters["date_fr"] = date_fr
gabarits.env.filters["date_long"] = date_long
gabarits.env.filters["mois_annee"] = mois_annee
gabarits.env.filters["date_heure_fr"] = date_heure_fr
gabarits.env.globals["NIVEAUX"] = NIVEAUX
gabarits.env.globals["STATUTS"] = __import__("chivalet.models", fromlist=["STATUTS"]).STATUTS
gabarits.env.globals["NOMS_ROLES"] = NOMS_ROLES
gabarits.env.globals["version"] = __version__
from .langues import langue_courante, t  # noqa: E402

gabarits.env.globals["t"] = t


# ---------------------------------------------------------------- messages après redirection

def _signer(valeur: str) -> str:
    sig = hmac.new(reglages().cle_secrete.encode(), valeur.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{valeur}.{sig}"


def _verifier(signe: str) -> str | None:
    valeur, _, sig = signe.rpartition(".")
    if valeur and egal(_signer(valeur), signe):
        return valeur
    return None


def message(reponse: Response, texte: str, genre: str = "succes", lien: str = "") -> Response:
    """Message affiché sur la page suivante (genre : succes, erreur, info), avec éventuellement un lien à copier."""
    donnees = base64.urlsafe_b64encode(json.dumps([genre, texte, lien]).encode()).decode()
    reponse.set_cookie(COOKIE_FLASH, _signer(donnees), max_age=120, httponly=True, samesite="lax",
                       secure=reglages().cookies_securises, path="/")
    return reponse


def _lire_message(request: Request) -> tuple[str, str, str] | None:
    brut = request.cookies.get(COOKIE_FLASH)
    if not brut:
        return None
    valeur = _verifier(brut)
    if not valeur:
        return None
    try:
        genre, texte, lien = json.loads(base64.urlsafe_b64decode(valeur.encode()))
        return str(genre), str(texte), str(lien)
    except (ValueError, TypeError):
        return None


def rediriger(url: str, texte: str | None = None, genre: str = "succes", lien: str = "") -> RedirectResponse:
    r = RedirectResponse(url, status_code=303)
    if texte:
        message(r, texte, genre, lien)
    return r


# ---------------------------------------------------------------- connexion

@dataclass
class Contexte:
    utilisateur: Utilisateur | None
    session: SessionConnexion | None
    db: Session

    @property
    def espace(self) -> str:
        u = self.utilisateur
        if not u:
            return ""
        espaces = u.espaces
        if self.session and self.session.espace in espaces:
            return self.session.espace
        return espaces[0] if espaces else ""


def adresse_ip(request: Request) -> str:
    # Derrière Alwaysdata, uvicorn est lancé avec --proxy-headers : request.client est la vraie adresse.
    return (request.client.host if request.client else "")[:64]


def ouvrir_session(db: Session, request: Request, reponse: Response, u: Utilisateur) -> None:
    jeton = nouveau_jeton()
    s = SessionConnexion(
        jeton_empreinte=empreinte(jeton),
        utilisateur_id=u.id,
        csrf=nouveau_jeton(24),
        expire_le=maintenant() + DUREE_SESSION,
        ip=adresse_ip(request),
        espace=u.espaces[0] if u.espaces else "",
    )
    u.derniere_connexion = maintenant()
    db.add(s)
    db.commit()
    reponse.set_cookie(COOKIE_SESSION, jeton, max_age=int(DUREE_SESSION.total_seconds()), httponly=True,
                       samesite="lax", secure=reglages().cookies_securises, path="/")


def fermer_session(db: Session, request: Request, reponse: Response) -> None:
    jeton = request.cookies.get(COOKIE_SESSION)
    if jeton:
        s = db.scalar(select(SessionConnexion).where(SessionConnexion.jeton_empreinte == empreinte(jeton)))
        if s:
            db.delete(s)
            db.commit()
    reponse.delete_cookie(COOKIE_SESSION, path="/")


def fermer_toutes_sessions(db: Session, u: Utilisateur, sauf: SessionConnexion | None = None) -> None:
    for s in db.scalars(select(SessionConnexion).where(SessionConnexion.utilisateur_id == u.id)):
        if sauf is None or s.id != sauf.id:
            db.delete(s)


def contexte(request: Request, db: Session = Depends(get_db)) -> Contexte:
    jeton = request.cookies.get(COOKIE_SESSION)
    if not jeton:
        return Contexte(None, None, db)
    s = db.scalar(select(SessionConnexion).where(SessionConnexion.jeton_empreinte == empreinte(jeton)))
    if not s:
        return Contexte(None, None, db)
    if s.expire_le < maintenant() or not s.utilisateur.actif:
        db.delete(s)
        db.commit()
        return Contexte(None, None, db)
    if maintenant() - s.vu_le > timedelta(minutes=10):
        s.vu_le = maintenant()
        s.expire_le = maintenant() + DUREE_SESSION
        db.commit()
    return Contexte(s.utilisateur, s, db)


class PasConnecte(Exception):
    pass


def connecte(ctx: Contexte = Depends(contexte)) -> Contexte:
    if not ctx.utilisateur:
        raise PasConnecte()
    return ctx


def exige(*roles: str):
    """Dépendance : la page n'est ouverte qu'aux comptes qui ont l'un des rôles (« parent » = a une famille)."""

    def _dep(ctx: Contexte = Depends(connecte)) -> Contexte:
        u = ctx.utilisateur
        assert u is not None
        ok = any((r == "parent" and u.famille_id) or (r != "parent" and u.a_role(r)) for r in roles)
        if not ok:
            raise HTTPException(status_code=403, detail="Cette page ne vous est pas ouverte.")
        return ctx

    return _dep


# ---------------------------------------------------------------- protection des formulaires (CSRF)

def jeton_csrf(request: Request, ctx: Contexte) -> str:
    if ctx.session:
        return ctx.session.csrf
    return request.state.csrf_anonyme


def _meme_origine(request: Request) -> bool:
    origine = request.headers.get("origin") or request.headers.get("referer")
    if not origine or origine == "null":
        return True  # certains navigateurs n'envoient rien ; le jeton suffit alors
    attendu = urlsplit(reglages().url_publique).netloc
    recu = urlsplit(origine).netloc
    return recu in (attendu, request.headers.get("host", ""))


async def formulaire(request: Request, ctx: Contexte) -> dict[str, Any]:
    """Lit un formulaire envoyé après avoir vérifié qu'il vient bien d'une page de l'appli."""
    donnees = await request.form(max_files=20, max_fields=500)
    recu = str(donnees.get("csrf", ""))
    attendu = ctx.session.csrf if ctx.session else request.cookies.get(COOKIE_CSRF, "")
    if not attendu or not egal(recu, attendu) or not _meme_origine(request):
        raise HTTPException(status_code=400, detail="Formulaire expiré : rechargez la page et recommencez.")
    sortie: dict[str, Any] = {}
    for cle in donnees.keys():
        valeurs = donnees.getlist(cle)
        sortie[cle] = valeurs if len(valeurs) > 1 or cle.endswith("[]") else valeurs[0]
    return sortie


def texte(f: dict[str, Any], cle: str, maxi: int = 200) -> str:
    v = f.get(cle, "")
    if isinstance(v, list):
        v = v[0] if v else ""
    if not isinstance(v, str):
        return ""
    return v.strip()[:maxi]


def liste(f: dict[str, Any], cle: str) -> list[str]:
    v = f.get(cle, [])
    if isinstance(v, str):
        return [v]
    return [x for x in v if isinstance(x, str)]


def entier(f: dict[str, Any], cle: str) -> int | None:
    try:
        return int(texte(f, cle, 12))
    except ValueError:
        return None


# ---------------------------------------------------------------- rendu des pages

def page(request: Request, ctx: Contexte, gabarit: str, statut: int = 200, **valeurs: Any) -> Response:
    nb_notifs = 0
    if ctx.utilisateur:
        from sqlalchemy import func as _f

        from .models import Notification

        nb_notifs = ctx.db.scalar(select(_f.count()).select_from(Notification).where(
            Notification.utilisateur_id == ctx.utilisateur.id, Notification.lu.is_(False))) or 0
    langue = ctx.utilisateur.langue if ctx.utilisateur else request.cookies.get("langue", "fr")
    langue_courante.set(langue if langue in ("fr", "oc") else "fr")
    valeurs.update(
        langue=langue_courante.get(),
        nb_notifs=nb_notifs,
        request=request,
        moi=ctx.utilisateur,
        espace=ctx.espace,
        csrf=jeton_csrf(request, ctx),
        message=_lire_message(request),
        nom_appli=reglages().nom_appli,
        contact=reglages().contact,
    )
    r = gabarits.TemplateResponse(request, gabarit, valeurs, status_code=statut)
    if valeurs["message"]:
        r.delete_cookie(COOKIE_FLASH, path="/")
    return r


async def fichiers(f: dict[str, Any], cle: str) -> list[tuple[str, bytes]]:
    """Fichiers envoyés dans un champ <input type=file multiple> : [(nom, contenu)]."""
    v = f.get(cle, [])
    v = v if isinstance(v, list) else [v]
    sortie = []
    for x in v:
        if hasattr(x, "read") and getattr(x, "filename", ""):
            contenu = await x.read()
            if contenu:
                sortie.append((str(x.filename)[:120], contenu))
    return sortie
