"""Photos des publications : vérifiées, redressées, réduites, sans métadonnées (position GPS, appareil…).

Elles sont rangées dans donnees/fichiers/photos/ sous un nom aléatoire et ne s'ouvrent que par
l'adresse /photos/<n°>, qui vérifie que la personne a le droit de voir la publication.
"""
from __future__ import annotations

import io
import secrets
import warnings
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import reglages

TAILLE_MAX_ENVOI = 20 * 1024 * 1024  # 20 Mo par photo envoyée (photos de téléphone)
COTE_MAX = 1600  # pixels, après réduction
PHOTOS_MAX = 10
Image.MAX_IMAGE_PIXELS = 60_000_000


class PhotoRefusee(Exception):
    pass


def dossier() -> Path:
    d = reglages().dossier_fichiers / "photos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def enregistrer(contenu: bytes, nom_envoye: str = "") -> tuple[str, int, int]:
    """Enregistre une photo. Renvoie (nom du fichier, largeur, hauteur)."""
    if len(contenu) > TAILLE_MAX_ENVOI:
        raise PhotoRefusee(f"{nom_envoye or 'Une photo'} est trop lourde (20 Mo au plus).")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(contenu))
            if img.format not in ("JPEG", "PNG", "WEBP", "GIF", "MPO"):
                raise PhotoRefusee(f"{nom_envoye or 'Ce fichier'} n'est pas une photo JPEG, PNG ou WebP.")
            img.load()
            img = ImageOps.exif_transpose(img)  # remet droites les photos de téléphone
    except PhotoRefusee:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
        raise PhotoRefusee(f"{nom_envoye or 'Ce fichier'} n'est pas une photo lisible (sur iPhone, choisissez le format « Le plus compatible »).") from e
    if img.mode not in ("RGB", "L"):
        fond = Image.new("RGB", img.size, (255, 255, 255))
        img = img.convert("RGBA")
        fond.paste(img, mask=img.split()[-1])
        img = fond
    img.thumbnail((COTE_MAX, COTE_MAX))
    nom = secrets.token_hex(16) + ".jpg"
    # enregistré sans aucune métadonnée (EXIF, position GPS)
    img.save(dossier() / nom, "JPEG", quality=82, optimize=True)
    return nom, img.width, img.height


def chemin(nom: str) -> Path:
    p = (dossier() / nom).resolve()
    if p.parent != dossier().resolve():
        raise PhotoRefusee("Nom de fichier incorrect.")
    return p


def supprimer(nom: str) -> None:
    try:
        chemin(nom).unlink(missing_ok=True)
    except (PhotoRefusee, OSError):
        pass
