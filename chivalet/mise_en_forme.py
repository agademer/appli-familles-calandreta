"""Texte mis en forme des publications : un petit sous-ensemble de HTML, nettoyé côté serveur.

Permis : paragraphes, titres, retours à la ligne, gras, italique, souligné, listes, tableaux, filets, liens http(s) et
mailto (ouverts dans un nouvel onglet), et quelques styles (couleurs, alignement, largeur, bordures, coins arrondis)
pour les bannières. Tout le reste (scripts, feuilles de style, images, iframes, attributs on…) est retiré par nh3 (le nettoyeur
« ammonia », écrit en Rust), qui travaille sur une liste blanche : on ne cherche pas ce qui est dangereux, on ne
garde que ce qui est permis. Le HTML est nettoyé à l'enregistrement ET à l'affichage.
"""
from __future__ import annotations

import html
import re

import nh3
from markupsafe import Markup

BALISES = {"p", "br", "strong", "b", "em", "i", "u", "ul", "ol", "li", "a", "span",
           "h1", "h2", "h3", "h4", "h5", "h6", "table", "caption", "thead", "tbody", "tfoot", "tr", "th", "td", "hr"}
ATTRIBUTS = {"a": {"href"}, "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}, "*": {"style"}}
PROTOCOLES = {"http", "https", "mailto"}
# Styles permis dans l'attribut style (couleurs, bannières, tableaux). Les autres propriétés sont retirées par nh3 ;
# une déclaration dont la valeur pourrait charger quelque chose (url(), expression(), @import…) est retirée.
STYLES = {"color", "background-color", "text-align", "vertical-align", "width", "border-radius", "padding",
          "border", "border-color", "border-width", "border-style", "border-collapse", "font-weight", "font-style",
          "text-decoration"}
_STYLE_SUSPECT = re.compile(r"url\s*\(|expression|javascript|@|\\|<|>|/\*", re.I)
TAILLE_MAX = 40000


def _filtre_attribut(balise: str, attribut: str, valeur: str) -> str | None:
    if attribut == "style":
        sures = [d.strip() for d in valeur.split(";") if d.strip() and not _STYLE_SUSPECT.search(d)]
        return "; ".join(sures) or None
    if attribut in ("colspan", "rowspan") and not (valeur.isdigit() and 1 <= int(valeur) <= 20):
        return None
    return valeur


def nettoyer(texte_html: str) -> str:
    """HTML reçu de l'éditeur (ou collé depuis un traitement de texte) → HTML sûr, réduit à la liste blanche.

    Les <div> (lignes de certains navigateurs ou textes collés) deviennent des paragraphes avant le nettoyage."""
    brut = re.sub(r"<div\b[^>]*>", "<p>", (texte_html or "")[:TAILLE_MAX], flags=re.I)
    brut = re.sub(r"</div\s*>", "</p>", brut, flags=re.I)
    return nh3.clean(
        brut,
        tags=BALISES,
        attributes=ATTRIBUTS,
        url_schemes=PROTOCOLES,
        link_rel="noopener noreferrer nofollow",
        set_tag_attribute_values={"a": {"target": "_blank"}},
        filter_style_properties=STYLES,
        attribute_filter=_filtre_attribut,
        strip_comments=True,
    ).strip()


_URL = re.compile(r"https?://[^\s<>\"']+")


def depuis_texte(texte: str) -> str:
    """Texte brut (ancienne publication, ou navigateur sans JavaScript) → HTML : paragraphes, retours à la ligne,
    adresses web cliquables."""
    def lien(m: re.Match[str]) -> str:
        url, fin = m.group(0), ""
        while url and url[-1] in ".,;:!?)»":
            fin, url = url[-1] + fin, url[:-1]
        return f'<a href="{url}">{url}</a>{fin}'

    paragraphes = [p for p in re.split(r"\n\s*\n", (texte or "").strip()) if p.strip()]
    corps = "".join("<p>" + _URL.sub(lien, html.escape(p, quote=False)).replace("\n", "<br>") + "</p>" for p in paragraphes)
    return nettoyer(corps)


def texte_brut(texte_html: str) -> str:
    """HTML nettoyé → texte lisible (mails, notifications, aperçus tronqués). Les liens gardent leur adresse."""
    t = texte_html or ""
    t = re.sub(r'<a [^>]*href="([^"]*)"[^>]*>(.*?)</a>', lambda m: m.group(2) if m.group(2) == m.group(1)
               else f"{m.group(2)} ({m.group(1)})", t, flags=re.S)
    t = re.sub(r"<br\s*/?>", "\n", t)
    t = re.sub(r"</(h[1-6]|caption|tr)>\s*", "\n", t)
    t = re.sub(r"</t[hd]>\s*", " ", t)
    t = re.sub(r"<hr[^>]*>", "\n———\n", t)
    t = re.sub(r"<li[^>]*>", "\n• ", t)
    t = re.sub(r"</(p|ul|ol)>\s*", "\n\n", t)
    t = nh3.clean(t, tags=set())  # retire toutes les balises restantes
    t = html.unescape(t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def html_sur(texte_html: str) -> Markup:
    """Filtre Jinja : affiche le HTML d'une publication, renettoyé (défense en profondeur)."""
    return Markup(nettoyer(texte_html))
