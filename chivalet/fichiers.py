"""Fichiers déposés par les familles et modèles joints aux demandes.

- Photos de document (téléphone) : relues, redressées, réduites à 2000 pixels, sans métadonnées, en JPEG.
- PDF : vérifiés (vrai PDF, lisible), gardés tels quels, 15 Mo au plus.
- Modèles à remplir : PDF, Word, LibreOffice, Excel ou image, 10 Mo au plus.
Tout est rangé dans donnees/fichiers/<depots|modeles>/ sous un nom aléatoire ; rien n'est servi directement :
chaque téléchargement passe par une page qui vérifie les droits.
"""
from __future__ import annotations

import io
import secrets
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .config import reglages

TAILLE_IMAGE_MAX = 20 * 1024 * 1024
TAILLE_PDF_MAX = 15 * 1024 * 1024
TAILLE_MODELE_MAX = 10 * 1024 * 1024
FICHIERS_PAR_DEPOT = 5
COTE_DOCUMENT = 2000

MODELES = {  # extension : type envoyé au navigateur
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


class FichierRefuse(Exception):
    pass


@dataclass
class Enregistre:
    fichier: str
    nom: str
    type: str
    taille: int


def dossier(sous: str) -> Path:
    d = reglages().dossier_fichiers / sous
    d.mkdir(parents=True, exist_ok=True)
    return d


def chemin(sous: str, nom: str) -> Path:
    base = dossier(sous).resolve()
    p = (base / nom).resolve()
    if p.parent != base:
        raise FichierRefuse("Nom de fichier incorrect.")
    return p


def supprimer(sous: str, nom: str) -> None:
    if not nom:
        return
    try:
        chemin(sous, nom).unlink(missing_ok=True)
    except (FichierRefuse, OSError):
        pass


def _propre(nom: str) -> str:
    nom = "".join(c for c in (nom or "document") if c not in '\\/:*?"<>|\r\n\t').strip() or "document"
    return nom[:150]


def _est_pdf(contenu: bytes) -> bool:
    return contenu[:1024].lstrip().startswith(b"%PDF")


def _verifier_pdf(contenu: bytes, nom: str, maxi: int) -> None:
    if len(contenu) > maxi:
        raise FichierRefuse(f"{nom} est trop lourd ({maxi // (1024 * 1024)} Mo au plus).")
    try:
        lecteur = PdfReader(io.BytesIO(contenu), strict=False)
        if lecteur.is_encrypted:
            raise FichierRefuse(f"{nom} est protégé par un mot de passe : enregistrez-le sans protection.")
        if len(lecteur.pages) == 0:
            raise FichierRefuse(f"{nom} est vide.")
    except FichierRefuse:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as e:
        raise FichierRefuse(f"{nom} n'est pas un PDF lisible.") from e


def _image_en_jpeg(contenu: bytes, nom: str, cote: int) -> bytes:
    if len(contenu) > TAILLE_IMAGE_MAX:
        raise FichierRefuse(f"{nom} est trop lourd (20 Mo au plus).")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(contenu))
            if img.format not in ("JPEG", "PNG", "WEBP", "MPO", "GIF"):
                raise FichierRefuse(f"{nom} : format non accepté (PDF, JPEG ou PNG).")
            img.load()
            img = ImageOps.exif_transpose(img)
    except FichierRefuse:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
        raise FichierRefuse(f"{nom} n'est ni un PDF ni une photo lisible (sur iPhone, réglez l'appareil photo sur « Le plus compatible »).") from e
    if img.mode not in ("RGB", "L"):
        fond = Image.new("RGB", img.size, (255, 255, 255))
        img = img.convert("RGBA")
        fond.paste(img, mask=img.split()[-1])
        img = fond
    img.thumbnail((cote, cote))
    sortie = io.BytesIO()
    img.save(sortie, "JPEG", quality=85, optimize=True)  # sans métadonnées
    return sortie.getvalue()


def enregistrer_depot(nom_envoye: str, contenu: bytes) -> Enregistre:
    nom = _propre(nom_envoye)
    if _est_pdf(contenu):
        _verifier_pdf(contenu, nom, TAILLE_PDF_MAX)
        donnees, type_, ext = contenu, "application/pdf", ".pdf"
    else:
        donnees, type_, ext = _image_en_jpeg(contenu, nom, COTE_DOCUMENT), "image/jpeg", ".jpg"
        if not nom.lower().endswith((".jpg", ".jpeg")):
            nom = nom.rsplit(".", 1)[0] + ".jpg"
    fichier = secrets.token_hex(16) + ext
    (dossier("depots") / fichier).write_bytes(donnees)
    return Enregistre(fichier, nom, type_, len(donnees))


def enregistrer_modele(nom_envoye: str, contenu: bytes, sous: str = "modeles") -> Enregistre:
    nom = _propre(nom_envoye)
    ext = ("." + nom.rsplit(".", 1)[-1].lower()) if "." in nom else ""
    if ext not in MODELES:
        raise FichierRefuse("Modèle : PDF, Word (.docx), LibreOffice (.odt, .ods), Excel (.xlsx) ou image.")
    if len(contenu) > TAILLE_MODELE_MAX:
        raise FichierRefuse("Le modèle est trop lourd (10 Mo au plus).")
    if ext == ".pdf":
        if not _est_pdf(contenu):
            raise FichierRefuse("Ce fichier n'est pas un vrai PDF.")
        _verifier_pdf(contenu, nom, TAILLE_MODELE_MAX)
    elif ext in (".docx", ".odt", ".xlsx", ".ods"):
        if not contenu.startswith(b"PK\x03\x04"):
            raise FichierRefuse("Ce fichier n'est pas un document Word, LibreOffice ou Excel valide.")
    else:
        contenu = _image_en_jpeg(contenu, nom, 3000)
        ext = ".jpg"
        nom = nom.rsplit(".", 1)[0] + ".jpg"
    fichier = secrets.token_hex(16) + ext
    (dossier(sous) / fichier).write_bytes(contenu)
    return Enregistre(fichier, nom, MODELES[ext], len(contenu))
