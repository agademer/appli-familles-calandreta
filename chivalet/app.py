"""L'application web (FastAPI) : assemblage des pages, en-têtes de sécurité, pages d'erreur."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Reglages, reglages
from .db import nouvelle_session
from .mail import TravailMails
from .routes import (
    bureau,
    bureau_familles,
    compte,
    direction,
    documents,
    documents_exports,
    equipe,
    gestion,
    heures_bureau,
    heures_gestion,
    heures_parents,
    informations,
    parent,
    public,
    sortie,
)
from .securite import nouveau_jeton
from .services import Refus
from .web import COOKIE_CSRF, DOSSIER, PasConnecte, contexte, gabarits, jeton_csrf, rediriger

log = logging.getLogger("chivalet")

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'"
)
TAILLE_MAX = 150 * 1024 * 1024  # 10 photos de téléphone au plus
PAGES = (public, compte, parent, bureau, bureau_familles, equipe, direction, informations, gestion,
         documents, documents_exports, heures_parents, heures_gestion, heures_bureau, sortie)


def creer_app(travail_mails: bool = True) -> FastAPI:
    r = reglages()
    travail = TravailMails() if travail_mails else None

    @asynccontextmanager
    async def cycle(_: FastAPI):
        if travail:
            travail.demarrer()  # mails, notifications et rappels, en arrière-plan
        yield
        if travail:
            travail.arreter()

    app = FastAPI(title=r.nom_appli, docs_url=None, redoc_url=None, openapi_url=None, lifespan=cycle)
    _securite(app, r)
    _fichiers(app)
    for module in PAGES:
        app.include_router(module.routeur)
    app.include_router(compte.aide)
    _erreurs(app, r)
    return app


def _securite(app: FastAPI, r: Reglages) -> None:
    """Pour chaque réponse : jeton anti-falsification des visiteurs, en-têtes de sécurité, pas de cache."""

    @app.middleware("http")
    async def entetes(request: Request, appel_suivant):
        if int(request.headers.get("content-length") or 0) > TAILLE_MAX:
            return Response("Envoi trop lourd.", status_code=413)  # refusé avant d'être lu
        jeton = request.cookies.get(COOKIE_CSRF)
        nouveau = not jeton or len(jeton) < 20
        request.state.csrf_anonyme = nouveau_jeton(24) if nouveau else jeton
        reponse: Response = await appel_suivant(request)
        # posé seulement avec une page : les autres fichiers (manifeste, images) peuvent arriver sans cookie
        if nouveau and reponse.headers.get("content-type", "").startswith("text/html"):
            reponse.set_cookie(COOKIE_CSRF, request.state.csrf_anonyme, httponly=True, samesite="lax",
                               secure=r.cookies_securises, path="/")
        h = reponse.headers
        h["Content-Security-Policy"] = CSP
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "same-origin"  # rien n'est transmis aux autres sites
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        if r.cookies_securises:
            h["Strict-Transport-Security"] = "max-age=31536000"
        if not request.url.path.startswith("/static/") and "cache-control" not in h:
            h["Cache-Control"] = "no-store"
        return reponse


def _fichiers(app: FastAPI) -> None:
    """Fichiers fixes (styles, scripts, icônes), manifeste de l'appli et adresse de supervision."""
    app.mount("/static", StaticFiles(directory=str(DOSSIER / "static")), name="static")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        return FileResponse(DOSSIER / "static" / "icones" / "favicon-32.png")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifeste() -> Response:
        return FileResponse(DOSSIER / "static" / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/sante", include_in_schema=False)
    def sante() -> dict[str, str]:
        """Pour vérifier que l'appli répond (supervision de l'hébergeur)."""
        return {"etat": "ok"}


def _page_precedente(request: Request) -> str:
    """Adresse de la page d'où vient la personne, si elle est dans l'appli (sinon l'accueil)."""
    ref = urlsplit(request.headers.get("referer", ""))
    if ref.netloc and ref.netloc != request.url.netloc:
        return "/"
    return (ref.path or "/") + (f"?{ref.query}" if ref.query else "")


def _erreurs(app: FastAPI, r: Reglages) -> None:
    """Ce que voit la personne quand quelque chose ne va pas : jamais de message technique."""

    def page_erreur(request: Request, statut: int, texte: str) -> Response:
        with nouvelle_session() as db:
            ctx = contexte(request, db)
            return gabarits.TemplateResponse(
                request, "erreur.html",
                {"request": request, "statut": statut, "texte": texte, "moi": ctx.utilisateur, "espace": ctx.espace,
                 "csrf": jeton_csrf(request, ctx), "message": None, "nom_appli": r.nom_appli},
                status_code=statut)

    @app.exception_handler(PasConnecte)
    async def pas_connecte(request: Request, _: PasConnecte) -> Response:
        return rediriger("/connexion", "Connectez-vous pour continuer.", "info")

    @app.exception_handler(Refus)
    async def refus(request: Request, exc: Refus) -> Response:
        """Action refusée par une règle de l'appli : rien n'est enregistré (la session de base de données est
        annulée en sortant de la page), retour à la page prévue (retour_si_refus) avec l'explication."""
        return rediriger(getattr(request.state, "retour", "") or _page_precedente(request), str(exc), "erreur")

    @app.exception_handler(StarletteHTTPException)  # (celle de FastAPI en hérite)
    async def http(request: Request, exc: StarletteHTTPException) -> Response:
        textes = {404: "Cette page n'existe pas.", 403: "Cette page ne vous est pas ouverte.", 405: "Action impossible."}
        techniques = ("Not Found", "Forbidden", "Method Not Allowed")
        texte = exc.detail if isinstance(exc.detail, str) and exc.detail not in techniques else ""
        return page_erreur(request, exc.status_code, texte or textes.get(exc.status_code, "Erreur."))

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, _: RequestValidationError) -> Response:
        return page_erreur(request, 400, "Adresse ou formulaire incorrect.")

    @app.exception_handler(Exception)
    async def inattendue(request: Request, exc: Exception) -> Response:
        log.exception("Erreur inattendue sur %s", request.url.path)
        return page_erreur(request, 500, "Une erreur inattendue s'est produite. Réessayez ; si elle revient, prévenez le bureau.")
