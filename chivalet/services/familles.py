"""Arrivée dans une famille (accord d'un parent, rattachement par l'enfant), retrait, doublons, suppression."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Enfant, Famille, Journal, Utilisateur, maintenant
from .base import Refus, famille_a_des_parents, fermer_sessions, journaliser, lien, notifier, prevenir_famille, prevenir_role

DELAI_ACCUEIL = timedelta(days=7)


def repondre_accueil(db: Session, parent: Utilisateur, demandeur: Utilisateur, accepter: bool) -> None:
    if not parent.famille_id or demandeur.famille_attente_id != parent.famille_id or demandeur.id == parent.id:
        raise Refus("Cette demande ne concerne pas votre famille.")
    famille = parent.famille
    assert famille is not None
    demandeur.famille_attente_id = None
    demandeur.attente_depuis = None
    if accepter:
        demandeur.famille_id = famille.id
        journaliser(db, parent, "accueil accepté", f"{demandeur.email} rejoint la famille {famille.nom}")
        notifier(db, demandeur, "famille", f"Bienvenue dans la famille {famille.nom}",
                 f"{parent.nom} a accepté : vous voyez maintenant les informations de la famille {famille.nom}.", "/")
        prevenir_famille(db, famille, f"{demandeur.nom} a rejoint votre famille",
                         f"{parent.nom} a accepté que {demandeur.nom} ({demandeur.email}) rejoigne la famille "
                         f"{famille.nom}.", sauf=parent)
    else:
        journaliser(db, parent, "accueil refusé", f"{demandeur.email} · famille {famille.nom}")
        t = (f"{parent.nom} a refusé que {demandeur.nom} ({demandeur.email}) rejoigne la famille {famille.nom} "
             f"(invitation de {demandeur.attente_par or 'inconnu'}). Le compte ne voit rien.\nVérifiez d'où venait "
             f"l'invitation et désactivez le compte s'il n'a rien à faire là : {lien('/bureau/equipe')}")
        prevenir_role(db, "bureau", f"Arrivée refusée dans la famille {famille.nom}", t)
        prevenir_role(db, "direction", f"Arrivée refusée dans la famille {famille.nom}", t)
    demandeur.attente_par = ""


def accueils_en_retard(db: Session) -> list[Utilisateur]:
    """Demandes pour rejoindre une famille restées sans réponse plus d'une semaine."""
    return list(
        db.scalars(
            select(Utilisateur).where(
                Utilisateur.famille_attente_id.is_not(None),
                Utilisateur.attente_depuis < maintenant() - DELAI_ACCUEIL,
            )
        )
    )


RATTACHEMENTS_PAR_JOUR = 3


def _verifier_rattachement(prenom: str, naissance: date | None) -> None:
    if len(prenom.strip()) < 2 or naissance is None:
        raise Refus("Indiquez le prénom et la date de naissance de votre enfant.")
    if not (date(2000, 1, 1) <= naissance <= date.today()):
        raise Refus("Date de naissance incorrecte.")


def demander_rattachement(db: Session, u: Utilisateur, prenom: str, naissance: date | None) -> bool:
    """Le parent donne le prénom et la date de naissance d'un enfant déjà inscrit.

    Si un seul enfant correspond, un parent de cette famille doit accepter (comme pour une invitation du bureau).
    Sinon, le bureau est prévenu. La réponse affichée est la même dans les deux cas : on ne peut pas s'en servir pour
    savoir quels enfants sont inscrits. Renvoie True si une famille a été trouvée (pour les tests et le journal)."""
    _verifier_rattachement(prenom, naissance)
    if u.famille_id or u.famille_attente_id:
        raise Refus("Votre compte est déjà rattaché à une famille, ou une demande est en cours.")
    hier = maintenant() - timedelta(days=1)
    n = db.scalar(select(func.count()).select_from(Journal).where(
        Journal.utilisateur_id == u.id, Journal.action == "rattachement demandé", Journal.le > hier)) or 0
    if n >= RATTACHEMENTS_PAR_JOUR:
        raise Refus("Trop de demandes aujourd'hui : réessayez demain, ou écrivez au bureau.")
    prenom = " ".join(prenom.split())[:80]
    trouves = list(db.scalars(select(Enfant).where(func.lower(Enfant.prenom) == prenom.lower(),
                                                   Enfant.date_naissance == naissance, Enfant.ancien_eleve.is_(False))))
    familles = {e.famille_id: e.famille for e in trouves}
    quoi = f"{prenom}, né(e) le {naissance:%d/%m/%Y}"
    journaliser(db, u, "rattachement demandé", f"{u.email} · {quoi} · {len(familles)} famille(s) trouvée(s)")
    if len(familles) == 1 and famille_a_des_parents(db, next(iter(familles))):
        famille = next(iter(familles.values()))
        quoi = f"{trouves[0].prenom}, né(e) le {naissance:%d/%m/%Y}"
        u.famille_attente_id = famille.id
        u.attente_depuis = maintenant()
        u.attente_par = f"rattachement par l'enfant ({trouves[0].prenom})"[:120]
        prevenir_famille(db, famille, f"{u.nom} demande à rejoindre votre famille",
                         f"{u.nom} ({u.email}) dit être parent de {quoi} et demande à rejoindre la famille "
                         f"{famille.nom}.\nIl ne voit rien tant qu'un parent de la famille n'a pas accepté. Pour "
                         f"répondre : {lien('/parent/famille')}\nSi vous ne connaissez pas cette personne, refusez : "
                         "le bureau et la direction seront prévenus.")
        return True
    prevenir_role(db, "bureau", f"Demande de rattachement à vérifier : {u.nom}",
                  f"{u.nom} ({u.email}) dit être parent de {quoi}, mais l'appli ne trouve "
                  f"{'aucun enfant' if not familles else 'plusieurs familles'} qui corresponde.\nVérifiez et, si c'est "
                  f"bien un parent, invitez-le depuis la fiche de sa famille : {lien('/bureau/familles')}")
    return False


def doublons_possibles(db: Session, enfant: Enfant) -> list[Enfant]:
    """Même prénom et même date de naissance dans une autre famille : sans doute la même personne."""
    if not enfant.date_naissance:
        return []
    return list(
        db.scalars(
            select(Enfant).where(
                Enfant.id != enfant.id,
                Enfant.famille_id != enfant.famille_id,
                func.lower(Enfant.prenom) == enfant.prenom.lower(),
                Enfant.date_naissance == enfant.date_naissance,
            )
        )
    )


def supprimer_famille(db: Session, auteur: Utilisateur, famille: Famille, confirmation: str) -> tuple[int, int]:
    if not auteur.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if confirmation.strip().lower() != famille.nom.strip().lower():
        raise Refus("Le nom tapé ne correspond pas au nom de la famille.")
    supprimes = gardes = 0
    for u in list(famille.parents):
        if u.roles or u.id == auteur.id:
            u.famille_id = None
            gardes += 1
        else:
            db.delete(u)
            supprimes += 1
    for u in db.scalars(select(Utilisateur).where(Utilisateur.famille_attente_id == famille.id)):
        u.famille_attente_id = None
    journaliser(db, auteur, "famille supprimée", f"{famille.nom} · {supprimes} compte(s) supprimé(s), {gardes} gardé(s)")
    db.delete(famille)
    db.flush()
    return supprimes, gardes


def retirer_de_la_famille(db: Session, auteur: Utilisateur, cible: Utilisateur) -> None:
    if not auteur.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if not cible.famille_id:
        raise Refus("Ce compte n'est rattaché à aucune famille.")
    famille = cible.famille
    cible.famille_id = None
    fermer_sessions(db, cible)
    journaliser(db, auteur, "retrait de famille", f"{cible.email} retiré de la famille {famille.nom if famille else ''}")
    prevenir_role(db, "direction", f"Compte retiré d'une famille : {cible.nom}",
                  f"{auteur.nom} (bureau) a retiré {cible.nom} ({cible.email}) de la famille {famille.nom if famille else ''}.", sauf=auteur)
