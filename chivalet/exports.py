"""« Tous les fichiers » (ZIP) et « Tout imprimer » (un seul PDF) pour une demande.

Le ZIP est rangé par classe puis par famille. Le PDF commence par une page de garde (ce qui est dans le paquet,
ce qui manque), puis chaque document avec un bandeau « enfant, famille, classe, demande, reçu le » ; les photos
sont mises au format A4. Seuls les documents que la personne a le droit d'ouvrir y figurent.
"""
from __future__ import annotations

import io
import tempfile
import zipfile
from datetime import datetime

from fpdf import FPDF
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from . import documents as doc
from . import fichiers
from .models import Demande, Utilisateur
from .web import date_fr

A4 = (595.28, 841.89)  # points


def _propre(t: str) -> str:
    """Les polices de base des PDF ne connaissent que le latin-1 : on remplace le reste."""
    t = (t or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = t.replace("–", "-").replace("—", "-").replace("…", "...").replace("œ", "oe").replace("Œ", "OE")
    return t.encode("latin-1", "replace").decode("latin-1")


def _nom_fichier(t: str) -> str:
    return "".join(c for c in t if c not in '\\/:*?"<>|\r\n\t').strip()[:80] or "document"


def _classe(ligne: doc.Ligne):
    if ligne.enfant and ligne.enfant.classe:
        return ligne.enfant.classe
    classes = sorted({e.classe for e in ligne.famille.enfants if e.classe and not e.ancien_eleve}, key=lambda c: (c.ordre, c.nom))
    return classes[0] if classes else None


def _classe_de(ligne: doc.Ligne) -> str:
    c = _classe(ligne)
    return c.nom if c else "Sans classe"


def a_exporter(db, u: Utilisateur, d: Demande, depot_id: int | None = None) -> tuple[list[doc.Ligne], list[doc.Ligne]]:
    """(lignes avec fichiers que la personne peut ouvrir, lignes manquantes), triées par classe puis nom."""
    ls = doc.filtrer(u, d, doc.lignes(db, d))
    avec = [lg for lg in ls if lg.depot and lg.depot.fichiers and doc.peut_ouvrir(u, lg.depot)
            and (depot_id is None or lg.depot.id == depot_id)]
    manquants = [lg for lg in ls if lg.statut in ("attente", "retard", "refaire")]
    def cle(lg: doc.Ligne) -> tuple:
        c = _classe(lg)
        return (c.ordre if c else 99, _classe_de(lg), lg.famille.nom.lower(), lg.enfant.prenom.lower() if lg.enfant else "")
    return sorted(avec, key=cle), sorted(manquants, key=cle)


def zip_demande(db, u: Utilisateur, d: Demande) -> tuple[tempfile.SpooledTemporaryFile, int]:
    avec, _ = a_exporter(db, u, d)
    tmp = tempfile.SpooledTemporaryFile(max_size=50 * 1024 * 1024)
    n = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        noms: set[str] = set()
        for lg in avec:
            for i, f in enumerate(lg.depot.fichiers):
                ext = ".pdf" if f.type == "application/pdf" else ".jpg"
                base = f"{_nom_fichier(_classe_de(lg))}/{_nom_fichier(lg.nom)}" + (f" ({i + 1})" if len(lg.depot.fichiers) > 1 else "")
                nom, k = base + ext, 2
                while nom in noms:
                    nom, k = f"{base} {k}{ext}", k + 1
                noms.add(nom)
                try:
                    z.write(fichiers.chemin("depots", f.fichier), nom)
                    n += 1
                except (OSError, fichiers.FichierRefuse):
                    continue
    tmp.seek(0)
    return tmp, n


def _bandeau(texte: str, largeur: float, hauteur: float) -> PdfReader:
    """Une page transparente de même taille, avec le bandeau en haut, à superposer à la première page d'un PDF."""
    p = FPDF(unit="pt", format=(largeur, hauteur))
    p.set_auto_page_break(False)
    p.add_page()
    p.set_fill_color(255, 255, 255)
    p.rect(0, 0, largeur, 20, style="F")
    p.set_font("Helvetica", "B", 9)
    p.set_text_color(38, 35, 43)
    p.set_xy(14, 5)
    p.cell(largeur - 28, 10, _propre(texte))
    return PdfReader(io.BytesIO(bytes(p.output())))


def pdf_demande(db, u: Utilisateur, d: Demande, depot_id: int | None = None) -> tuple[bytes, int, list[str]]:
    """« Tout imprimer » : un seul PDF avec la page de garde, puis chaque document reçu (bandeau en haut).
    Renvoie (PDF, nombre de documents, documents à imprimer à la main)."""
    avec, manquants = a_exporter(db, u, d, depot_id)
    writer = PdfWriter()
    echecs: list[str] = []
    if depot_id is None:
        _ajouter(writer, _page_de_garde(u, d, len(avec), manquants))
    for lg in avec:
        titre = f"{lg.nom} - {_classe_de(lg)} - {d.titre} - reçu le {date_fr(lg.depot.depose_le)}"
        for f in lg.depot.fichiers:
            try:
                _ajouter_fichier(writer, fichiers.chemin("depots", f.fichier), f.type, titre)
            except (OSError, PdfReadError, ValueError, KeyError, TypeError, fichiers.FichierRefuse):
                echecs.append(f"{titre} (fichier {f.nom})")
    if echecs:
        p = _page()
        p.set_font("Helvetica", "B", 14)
        p.cell(0, 20, _propre("À imprimer à la main (fichier illisible)"), new_x="LMARGIN", new_y="NEXT")
        p.set_font("Helvetica", "", 10)
        for t in echecs:
            p.multi_cell(0, 14, _propre("- " + t), new_x="LMARGIN", new_y="NEXT")
        _ajouter(writer, p)
    sortie = io.BytesIO()
    writer.write(sortie)
    return sortie.getvalue(), len(avec), echecs


def _page() -> FPDF:
    """Une page A4 vide, prête pour du texte."""
    p = FPDF(unit="pt", format="A4")
    p.set_auto_page_break(True, margin=50)
    p.add_page()
    p.set_text_color(38, 35, 43)
    return p


def _ajouter(writer: PdfWriter, p: FPDF) -> None:
    writer.append(PdfReader(io.BytesIO(bytes(p.output()))))


def _page_de_garde(u: Utilisateur, d: Demande, nb: int, manquants: list) -> FPDF:
    """Titre, qui a imprimé et quand, liste des manquants ; rappel pour les données de santé."""
    p = _page()
    p.set_font("Helvetica", "", 11)
    p.cell(0, 16, _propre("Calandreta Dau Chivalet - archive papier"), new_x="LMARGIN", new_y="NEXT")
    p.ln(10)
    p.set_font("Helvetica", "B", 20)
    p.multi_cell(0, 24, _propre(d.titre), new_x="LMARGIN", new_y="NEXT")
    p.ln(6)
    p.set_font("Helvetica", "", 11)
    p.multi_cell(0, 15, _propre(f"Imprimé le {date_fr(datetime.now())} par {u.nom} · {doc.destinataires_texte(d)} · "
                                f"à rendre avant le {date_fr(d.date_limite)} · {nb} document(s), rangés par classe puis par nom."),
                 new_x="LMARGIN", new_y="NEXT")
    p.ln(10)
    p.set_font("Helvetica", "B", 12)
    p.cell(0, 16, _propre(f"Manquants ({len(manquants)})" if manquants else "Aucun document manquant."), new_x="LMARGIN", new_y="NEXT")
    p.set_font("Helvetica", "", 10)
    for lg in manquants:
        p.cell(0, 14, _propre(f"- {lg.nom} ({_classe_de(lg)}) : {doc.STATUTS_TEXTE[lg.statut].lower()}"), new_x="LMARGIN", new_y="NEXT")
    if d.sante:
        p.ln(14)
        p.set_font("Helvetica", "B", 10)
        p.multi_cell(0, 14, _propre("Données de santé : à ranger dans un classeur fermé. Elles seront effacées de l'appli au passage d'année."))
    return p


def _ajouter_fichier(writer: PdfWriter, chemin, type_: str, titre: str) -> None:
    """Un PDF reçoit un bandeau sur sa première page ; une photo est posée sur une page A4 avec le titre."""
    if type_ == "application/pdf":
        debut = len(writer.pages)
        writer.append(PdfReader(str(chemin), strict=False))
        premiere = writer.pages[debut]
        premiere.merge_page(_bandeau(titre, float(premiere.mediabox.width), float(premiere.mediabox.height)).pages[0])
        return
    from PIL import Image

    p = _page()
    p.set_font("Helvetica", "B", 11)
    p.set_xy(36, 30)
    p.cell(A4[0] - 72, 14, _propre(titre))
    with Image.open(chemin) as img:
        w, h = img.size
    echelle = min((A4[0] - 72) / w, (A4[1] - 100) / h)
    p.image(str(chemin), x=(A4[0] - w * echelle) / 2, y=60, w=w * echelle, h=h * echelle)
    _ajouter(writer, p)
