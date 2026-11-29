"""Année scolaire en cours et passage à l'année suivante (livrable 4)."""
from __future__ import annotations

import secrets
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import fichiers
from .models import NIVEAUX, Classe, Demande, Enfant, Parametre, Utilisateur, annee_scolaire
from .services import Refus, journaliser


def parametre(db: Session, cle: str, defaut: str = "") -> str:
    p = db.get(Parametre, cle)
    return p.valeur if p else defaut


def regler(db: Session, cle: str, valeur: str) -> None:
    p = db.get(Parametre, cle)
    if p:
        p.valeur = valeur
    else:
        db.add(Parametre(cle=cle, valeur=valeur))


def annee_courante(db: Session) -> str:
    """L'année fixée par le dernier passage d'année ; à défaut, celle du calendrier (rentrée au 1er août)."""
    return parametre(db, "annee") or annee_scolaire()


def suivante(annee: str) -> str:
    a, b = (int(x) for x in annee.split("-"))
    return f"{a + 1}-{b + 1}"


def cle_helloasso(db: Session) -> str:
    """Clé secrète de l'adresse de notification HelloAsso (créée la première fois)."""
    cle = parametre(db, "cle_helloasso")
    if not cle:
        cle = secrets.token_urlsafe(30)
        regler(db, "cle_helloasso", cle)
        db.flush()
    return cle


# ---------------------------------------------------------------- passage d'année

def niveau_suivant(niveau: str) -> str:
    """« out » après le CM2."""
    i = NIVEAUX.index(niveau) if niveau in NIVEAUX else -1
    return NIVEAUX[i + 1] if 0 <= i < len(NIVEAUX) - 1 else "out"


def classe_pour(classes: list[Classe], niveau: str, actuelle: int | None) -> int | None:
    """La classe qui accueille ce niveau. Si plusieurs, garde l'actuelle quand elle convient ; sinon aucune
    (l'enfant apparaît alors dans « Inscriptions à valider »)."""
    possibles = [c for c in classes if niveau in c.liste_niveaux]
    if len(possibles) == 1:
        return possibles[0].id
    if actuelle and any(c.id == actuelle for c in possibles):
        return actuelle
    return None


@dataclass
class Proposition:
    enfant: Enfant
    propose: str  # niveau ou « out »


def propositions(db: Session) -> list[Proposition]:
    enfants = db.scalars(select(Enfant).where(Enfant.ancien_eleve.is_(False)).order_by(Enfant.niveau, Enfant.prenom)).all()
    ordre = {n: i for i, n in enumerate(NIVEAUX)}
    sortie = [Proposition(e, niveau_suivant(e.niveau)) for e in enfants]
    return sorted(sortie, key=lambda p: (ordre.get(p.enfant.niveau, 99), p.enfant.famille.nom.lower(), p.enfant.prenom.lower()))


def documents_sante(db: Session, annee: str) -> tuple[int, int]:
    """(fichiers de santé de l'année, dont demandes pas encore archivées sur papier)."""
    total = non_archives = 0
    for d in db.scalars(select(Demande).where(Demande.annee == annee, Demande.sante.is_(True))):
        n = sum(len(dep.fichiers) for dep in d.depots)
        total += n
        if not d.archive_le:
            non_archives += n
    return total, non_archives


@dataclass
class Bilan:
    annee: str
    montent: int
    redoublent: int
    partent: int
    a_placer: int
    sante_supprimes: int


def passer(db: Session, u: Utilisateur, choix: dict[int, str], confirmation: str) -> tuple[Bilan, list[str]]:
    """choix : {id enfant : niveau ou « out »}. Renvoie le bilan et les fichiers de santé à effacer du disque."""
    if not u.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    ancienne = annee_courante(db)
    nouvelle = suivante(ancienne)
    if confirmation.strip() != nouvelle:
        raise Refus(f"Pour confirmer, tapez la nouvelle année : {nouvelle}.")
    classes = list(db.scalars(select(Classe).order_by(Classe.ordre, Classe.nom)))
    montent = redoublent = partent = a_placer = 0
    for e in db.scalars(select(Enfant).where(Enfant.ancien_eleve.is_(False))):
        v = choix.get(e.id, niveau_suivant(e.niveau))
        if v == "out":
            e.ancien_eleve, e.classe_id = True, None
            partent += 1
            continue
        if v not in NIVEAUX:
            raise Refus(f"Niveau inconnu pour {e.prenom}.")
        if v == e.niveau:
            redoublent += 1
        else:
            montent += 1
        e.niveau = v
        e.classe_id = classe_pour(classes, v, e.classe_id)
        if e.classe_id is None:
            a_placer += 1
    # les documents de santé de l'année qui se termine sont supprimés (la case reste « rendu » dans l'historique)
    a_effacer: list[str] = []
    for d in db.scalars(select(Demande).where(Demande.annee == ancienne, Demande.sante.is_(True))):
        for dep in d.depots:
            for f in list(dep.fichiers):
                a_effacer.append(f.fichier)
                dep.fichiers.remove(f)
    regler(db, "annee", nouvelle)
    bilan = Bilan(nouvelle, montent, redoublent, partent, a_placer, len(a_effacer))
    journaliser(db, u, "passage d'année", f"{ancienne} → {nouvelle} : {montent} montent, {redoublent} redoublent, "
                f"{partent} partent, {a_placer} à placer, {len(a_effacer)} document(s) de santé supprimé(s)")
    return bilan, a_effacer


def effacer(noms: list[str]) -> None:
    for n in noms:
        fichiers.supprimer("depots", n)

