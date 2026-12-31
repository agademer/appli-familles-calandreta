"""L'application web (FastAPI)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import reglages
from .db import nouvelle_session
from .mail import TravailMails
from .routes import bureau, compte, direction, documents, equipe, informations, parent, public, reperes
from .securite import nouveau_jeton
from .web import COOKIE_CSRF, DOSSIER, Contexte, PasConnecte, gabarits, jeton_csrf, rediriger

log = logging.getLogger("chivalet")

CSP = (
    # style-src-attr : les attributs style des publications (couleurs, bannières), filtrés par mise_en_forme.nettoyer ;
    # les feuilles de style et balises <style> restent limitées au site (style-src 'self').
    "default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'"
)


def creer_app(travail_mails: bool = True) -> FastAPI:
    r = reglages()
    travail = TravailMails() if travail_mails else None

    @asynccontextmanager
    async def cycle(_: FastAPI):
        if travail:
            travail.demarrer()
        yield
        if travail:
            travail.arreter()

    app = FastAPI(title=r.nom_appli, docs_url=None, redoc_url=None, openapi_url=None, lifespan=cycle)

    @app.middleware("http")
    async def entetes(request: Request, appel_suivant):
        # envoi trop gros (10 photos de téléphone au plus) : refusé avant d'être lu
        if int(request.headers.get("content-length") or 0) > 150 * 1024 * 1024:
            return Response("Envoi trop lourd.", status_code=413)
        # jeton anti-falsification des formulaires pour les visiteurs non connectés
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
        if request.url.path.startswith("/documents/fichier/"):
            # seuls les fichiers déposés peuvent être affichés dans une page de l'appli (aperçu du suivi), jamais ailleurs
            h["X-Frame-Options"] = "SAMEORIGIN"
            h["Content-Security-Policy"] = CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        if not request.url.path.startswith("/static/") and "cache-control" not in h:
            h["Cache-Control"] = "no-store"
        return reponse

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

    for module in (public, compte, parent, bureau, equipe, direction, informations, documents, reperes):
        app.include_router(module.routeur)

    def _page_erreur(request: Request, statut: int, texte: str) -> Response:
        db = nouvelle_session()
        try:
            from .web import contexte as lire_contexte

            ctx: Contexte = lire_contexte(request, db)
            return gabarits.TemplateResponse(
                request,
                "erreur.html",
                {"request": request, "statut": statut, "texte": texte, "moi": ctx.utilisateur, "espace": ctx.espace,
                 "csrf": jeton_csrf(request, ctx), "message": None, "nom_appli": r.nom_appli},
                status_code=statut,
            )
        finally:
            db.close()

    @app.exception_handler(PasConnecte)
    async def _pas_connecte(request: Request, _: PasConnecte) -> Response:
        return rediriger("/connexion", "Connectez-vous pour continuer.", "info")

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> Response:
        textes = {404: "Cette page n'existe pas.", 403: "Cette page ne vous est pas ouverte.", 405: "Action impossible."}
        texte = exc.detail if isinstance(exc.detail, str) and exc.status_code != 404 else textes.get(exc.status_code, "Erreur.")
        if exc.status_code == 404:
            texte = exc.detail if isinstance(exc.detail, str) and exc.detail not in ("Not Found",) else textes[404]
        if texte in ("Forbidden", "Method Not Allowed"):
            texte = textes.get(exc.status_code, "Erreur.")
        return _page_erreur(request, exc.status_code, texte)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, _: RequestValidationError) -> Response:
        return _page_erreur(request, 400, "Adresse ou formulaire incorrect.")

    @app.exception_handler(Exception)
    async def _inattendue(request: Request, exc: Exception) -> Response:
        log.exception("Erreur inattendue sur %s", request.url.path)
        return _page_erreur(request, 500, "Une erreur inattendue s'est produite. Réessayez ; si elle revient, prévenez le bureau.")

    _ = HTTPException  # (FastAPI.HTTPException hérite de celle de Starlette)
    return app
