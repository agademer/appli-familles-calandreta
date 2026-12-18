"""Règles des informations (livrable 2) : qui publie, qui voit, réponses des familles, droit à l'image.

Comme services.py : les pages appellent ces fonctions, qui lèvent `Refus` quand l'action n'est pas permise.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import mise_en_forme, photos
from .models import (
    REPONSES,
    TYPES_PUBLICATION,
    Classe,
    Enfant,
    Famille,
    Photo,
    Publication,
    Reponse,
    Utilisateur,
    maintenant,
)
from .services import Refus, journaliser, notifier


# ---------------------------------------------------------------- qui voit quoi

def classes_de_la_famille(db: Session, famille_id: int | None) -> set[int]:
    if not famille_id:
        return set()
    return set(db.scalars(select(Enfant.classe_id).where(
        Enfant.famille_id == famille_id, Enfant.ancien_eleve.is_(False), Enfant.classe_id.is_not(None))))


def peut_voir(db: Session, u: Utilisateur, pub: Publication) -> bool:
    """Toutes espaces confondus : ce que la personne a le droit de voir."""
    if u.a_role("bureau") or u.a_role("direction"):
        return True
    if not u.espaces:  # compte en attente : rien
        return False
    if pub.classe_id is None:
        return True
    return pub.classe_id in u.classes_ids or pub.classe_id in classes_de_la_famille(db, u.famille_id)


def filtre_visibles(db: Session, u: Utilisateur, espace: str):
    """Condition SQL : publications à montrer dans l'espace donné."""
    if espace in ("bureau", "direction"):
        return Publication.id.is_not(None)
    if espace == "enseignant":
        classes = u.classes_ids
    else:
        classes = classes_de_la_famille(db, u.famille_id)
    return or_(Publication.classe_id.is_(None), Publication.classe_id.in_(classes))


def peut_gerer(u: Utilisateur, pub: Publication) -> bool:
    """Modifier, supprimer, voir qui a répondu."""
    return u.a_role("bureau") or u.a_role("direction") or (pub.auteur_id is not None and pub.auteur_id == u.id)


def peut_publier(u: Utilisateur) -> bool:
    return u.a_role("bureau") or u.a_role("direction") or bool(u.a_role("enseignant") and u.classes_ids)


def destinations_permises(db: Session, u: Utilisateur) -> list[Classe | None]:
    """None = toute l'école. Bureau et direction : partout ; enseignant : ses classes seulement."""
    toutes = list(db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)))
    if u.a_role("bureau") or u.a_role("direction"):
        return [None, *toutes]
    return [c for c in toutes if c.id in u.classes_ids]


# ---------------------------------------------------------------- familles concernées, droit à l'image

def familles_destinataires(db: Session, pub: Publication) -> list[Famille]:
    q = select(Famille).where(Famille.id.in_(
        select(Enfant.famille_id).where(Enfant.ancien_eleve.is_(False), Enfant.classe_id.is_not(None),
                                        *([Enfant.classe_id == pub.classe_id] if pub.classe_id else []))))
    return list(db.scalars(q.order_by(Famille.nom)))


def sans_droit_image(db: Session, classe_id: int | None) -> list[Enfant]:
    """Élèves (de la classe, ou de l'école) dont la famille a refusé les photos ou n'a pas répondu."""
    q = select(Enfant).join(Famille).where(Enfant.ancien_eleve.is_(False), Enfant.classe_id.is_not(None),
                                           or_(Famille.droit_image.is_(None), Famille.droit_image != "autorise"))
    if classe_id:
        q = q.where(Enfant.classe_id == classe_id)
    return list(db.scalars(q.order_by(Enfant.prenom)))


# ---------------------------------------------------------------- publier, modifier, supprimer

@dataclass
class Saisie:
    type: str
    titre: str
    texte: str
    classe_id: int | None
    date_evenement: date | None
    heure: str
    lieu: str
    reponse: str
    important: bool = False


def verifier_saisie(s: Saisie) -> None:
    if s.type not in TYPES_PUBLICATION:
        raise Refus("Choisissez le type de publication.")
    if len(s.titre.strip()) < 2:
        raise Refus("Indiquez un titre.")
    if s.reponse not in REPONSES:
        raise Refus("Réponse demandée inconnue.")
    if s.type == "evenement" and not s.date_evenement:
        raise Refus("Un événement a besoin d'une date.")
    if s.type == "classe" and not s.classe_id:
        raise Refus("Une nouvelle de classe est publiée pour une classe : choisissez-la.")
    if s.date_evenement and not (date(2020, 1, 1) <= s.date_evenement <= date(2100, 1, 1)):
        raise Refus("Date incorrecte.")


def _ajouter_photos(db: Session, pub: Publication, fichiers: list[tuple[str, bytes]]) -> list[str]:
    """Enregistre les photos ; renvoie les noms de fichiers créés (pour les effacer si la suite échoue)."""
    crees: list[str] = []
    deja = len(pub.photos)
    if deja + len(fichiers) > photos.PHOTOS_MAX:
        raise Refus(f"{photos.PHOTOS_MAX} photos au plus par publication.")
    try:
        for i, (nom_envoye, contenu) in enumerate(fichiers):
            nom, l, h = photos.enregistrer(contenu, nom_envoye)
            crees.append(nom)
            pub.photos.append(Photo(fichier=nom, largeur=l, hauteur=h, ordre=deja + i))
    except photos.PhotoRefusee as e:
        for n in crees:
            photos.supprimer(n)
        raise Refus(str(e)) from e
    return crees


def publier(db: Session, auteur: Utilisateur, s: Saisie, fichiers: list[tuple[str, bytes]], prevenir: bool = True) -> tuple[Publication, list[str]]:
    if not peut_publier(auteur):
        raise Refus("Vous ne pouvez pas publier.")
    verifier_saisie(s)
    permises = {c.id if c else None for c in destinations_permises(db, auteur)}
    if s.classe_id not in permises:
        raise Refus("Vous ne pouvez pas publier pour ces destinataires.")
    fonction = " (bureau)" if auteur.a_role("bureau") and not s.classe_id else ""
    pub = Publication(type=s.type, titre=s.titre.strip()[:160], texte=s.texte.strip()[:mise_en_forme.TAILLE_MAX], classe_id=s.classe_id,
                      date_evenement=s.date_evenement if s.type == "evenement" else None,
                      heure=s.heure[:20] if s.type == "evenement" else "", lieu=s.lieu[:120] if s.type == "evenement" else "",
                      reponse=s.reponse, important=s.important, auteur_id=auteur.id, auteur_nom=auteur.nom + fonction)
    db.add(pub)
    db.flush()
    crees = _ajouter_photos(db, pub, fichiers)
    journaliser(db, auteur, "publication", f"{TYPES_PUBLICATION[s.type]} « {pub.titre} » · "
                + (pub.classe.nom if pub.classe else "toute l'école"))
    if prevenir:
        prevenir_familles(db, pub, auteur)
    return pub, crees


def prevenir_familles(db: Session, pub: Publication, auteur: Utilisateur) -> int:
    debut = {"annonce": "Nouvelle annonce", "evenement": "Nouvel événement", "classe": "Des nouvelles de la classe"}[pub.type]
    titre = f"{debut} : {pub.titre}"
    brut = mise_en_forme.texte_brut(pub.texte)
    texte_ = brut[:600] + ("…" if len(brut) > 600 else "")
    if pub.date_evenement:
        texte_ = f"Le {pub.date_evenement.strftime('%d/%m/%Y')}{(' à ' + pub.heure) if pub.heure else ''}" \
                 f"{(' · ' + pub.lieu) if pub.lieu else ''}\n\n" + texte_
    if pub.reponse != "aucune":
        texte_ += "\n\nMerci de répondre dans l'appli (" + REPONSES[pub.reponse] + ")."
    n = 0
    for f in familles_destinataires(db, pub):
        for u in f.parents:
            if u.actif and u.id != auteur.id:
                notifier(db, u, "annonce", titre, texte_, f"/nouvelles/{pub.id}")
                n += 1
    return n


def modifier(db: Session, u: Utilisateur, pub: Publication, s: Saisie, fichiers: list[tuple[str, bytes]],
             photos_a_retirer: set[int]) -> tuple[list[str], list[str]]:
    """Les destinataires et le type ne changent pas après la publication (supprimer et republier au besoin).
    Renvoie (photos créées, photos à effacer du disque après validation)."""
    if not peut_gerer(u, pub):
        raise Refus("Vous ne pouvez pas modifier cette publication.")
    s.type, s.classe_id = pub.type, pub.classe_id
    verifier_saisie(s)
    pub.titre, pub.texte = s.titre.strip()[:160], s.texte.strip()[:mise_en_forme.TAILLE_MAX]
    if pub.type == "evenement":
        pub.date_evenement, pub.heure, pub.lieu = s.date_evenement, s.heure[:20], s.lieu[:120]
    if s.reponse != pub.reponse:
        pub.reponse = s.reponse
    pub.important = s.important
    a_effacer = []
    for ph in list(pub.photos):
        if ph.id in photos_a_retirer:
            a_effacer.append(ph.fichier)
            pub.photos.remove(ph)
    crees = _ajouter_photos(db, pub, fichiers)
    pub.modifie_le = maintenant()
    journaliser(db, u, "publication modifiée", f"« {pub.titre} »")
    return crees, a_effacer


def supprimer(db: Session, u: Utilisateur, pub: Publication) -> list[str]:
    if not peut_gerer(u, pub):
        raise Refus("Vous ne pouvez pas supprimer cette publication.")
    fichiers = [p.fichier for p in pub.photos]
    journaliser(db, u, "publication supprimée", f"« {pub.titre} »")
    db.delete(pub)
    return fichiers


# ---------------------------------------------------------------- réponses des familles

def repondre(db: Session, parent: Utilisateur, pub: Publication, choix: str) -> None:
    """choix : « oui » (j'ai lu / je participe / je suis ok), « refus » (je ne participe pas) ou « non » (annuler)."""
    if not parent.famille_id:
        raise Refus("Réservé aux familles.")
    if not peut_voir(db, parent, pub) or pub.reponse == "aucune":
        raise Refus("Pas de réponse possible ici.")
    if pub.classe_id and pub.classe_id not in classes_de_la_famille(db, parent.famille_id):
        raise Refus("Cette publication ne concerne pas votre famille.")
    if choix == "refus" and pub.reponse not in ("participe", "dispo"):
        raise Refus("Pas de réponse « non » possible ici.")
    r = db.get(Reponse, (pub.id, parent.famille_id))
    if choix in ("oui", "refus"):
        participe = choix == "oui"
        if r:
            r.participe, r.auteur_id, r.le = participe, parent.id, maintenant()
        else:
            db.add(Reponse(publication_id=pub.id, famille_id=parent.famille_id, auteur_id=parent.id, participe=participe))
    elif r:
        db.delete(r)


def reponse_famille(db: Session, pub: Publication, famille_id: int | None) -> Reponse | None:
    return db.get(Reponse, (pub.id, famille_id)) if famille_id else None


@dataclass
class Bilan:
    destinataires: list[Famille]
    ont_repondu: list[Famille]  # toutes celles qui ont répondu, « non » compris
    sans_reponse: list[Famille]
    participent: list[Famille]
    ne_participent_pas: list[Famille]


def bilan(db: Session, pub: Publication) -> Bilan:
    dest = familles_destinataires(db, pub)
    ids = {r.famille_id for r in pub.reponses}
    non = {r.famille_id for r in pub.reponses if not r.participe}
    return Bilan(dest, [f for f in dest if f.id in ids], [f for f in dest if f.id not in ids],
                 [f for f in dest if f.id in ids and f.id not in non], [f for f in dest if f.id in non])
