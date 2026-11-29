"""Créer, modifier et supprimer une demande de document ou de paiement."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import fichiers
from ..models import Demande, Famille, Utilisateur
from ..services import Refus, journaliser, notifier
from .droits import destinations, peut_creer, peut_gerer
from .suivi import familles_concernees

RAPPELS = {0: "Pas de rappel", 3: "3 jours avant", 7: "7 jours avant"}


@dataclass
class SaisieDemande:
    titre: str
    explication: str
    date_limite: date | None
    destinataires: str
    classe_id: int | None
    familles_ids: list[int]
    par_enfant: bool
    validation: bool
    sante: bool
    rappel_jours: int
    type: str = "document"
    montant: str = ""
    lien_paiement: str = ""


def _verifier(s: SaisieDemande) -> None:
    if s.type not in ("document", "paiement"):
        raise Refus("Type de demande inconnu.")
    if len(s.titre.strip()) < 2:
        raise Refus("Indiquez le nom du document ou du paiement demandé.")
    if s.type == "paiement":
        if not s.lien_paiement.startswith("https://") or len(s.lien_paiement) > 300:
            raise Refus("Collez le lien du formulaire HelloAsso (il commence par https://).")
        if not s.montant.strip():
            raise Refus("Indiquez le montant (par exemple « 25 € »).")
    if not s.date_limite:
        raise Refus("Indiquez la date limite.")
    if s.rappel_jours not in RAPPELS:
        raise Refus("Rappel inconnu.")


def creer(db: Session, u: Utilisateur, s: SaisieDemande, modele: tuple[str, bytes] | None, prevenir: bool) -> tuple[Demande, str]:
    if not peut_creer(u):
        raise Refus("Vous ne pouvez pas demander de documents.")
    if s.type == "paiement":
        if not u.a_role("bureau"):
            raise Refus("Seul le bureau demande des paiements.")
        s.par_enfant, s.validation, s.sante = False, False, False
    _verifier(s)
    if s.date_limite < date.today():
        raise Refus("La date limite est déjà passée.")
    permis = {(dest, cid) for dest, cid, _ in destinations(db, u)}
    if (s.destinataires, s.classe_id if s.destinataires == "classe" else None) not in permis:
        raise Refus("Vous ne pouvez pas demander de documents à ces destinataires.")
    from ..annees import annee_courante

    d = Demande(type=s.type, montant=s.montant.strip()[:20], lien_paiement=s.lien_paiement.strip()[:300],
                annee=annee_courante(db), titre=s.titre.strip()[:160], explication=s.explication.strip()[:2000], date_limite=s.date_limite,
                destinataires=s.destinataires, classe_id=s.classe_id if s.destinataires == "classe" else None,
                par_enfant=s.par_enfant, validation=s.validation, sante=s.sante, rappel_jours=s.rappel_jours,
                auteur_id=u.id, auteur_nom=u.nom)
    if s.destinataires == "familles":
        choisies = list(db.scalars(select(Famille).where(Famille.id.in_(s.familles_ids))))
        if not choisies:
            raise Refus("Choisissez au moins une famille.")
        d.familles_choisies = choisies
    db.add(d)
    db.flush()
    modele_cree = ""
    if modele:
        try:
            e = fichiers.enregistrer_modele(*modele)
        except fichiers.FichierRefuse as err:
            raise Refus(str(err)) from err
        d.modele_fichier, d.modele_nom, modele_cree = e.fichier, e.nom, e.fichier
    journaliser(db, u, "demande de document", f"« {d.titre} » · {destinataires_texte(d)}" + (" · santé" if d.sante else ""))
    if prevenir and d.type == "paiement":
        for f in familles_concernees(db, d):
            _prevenir(db, f, d, f"Paiement demandé : {d.titre} ({d.montant})",
                      f"À régler avant le {d.date_limite.strftime('%d/%m/%Y')} sur HelloAsso (lien dans l'appli)."
                      + (f"\n\n{d.explication}" if d.explication else ""))
    elif prevenir:
        for f in familles_concernees(db, d):
            _prevenir(db, f, d, f"Document demandé : {d.titre}",
                      f"À rendre avant le {d.date_limite.strftime('%d/%m/%Y')}." + (f"\n\n{d.explication}" if d.explication else "")
                      + ("\n\nUn modèle à remplir est joint dans l'appli." if d.modele_fichier else ""))
    return d, modele_cree


def destinataires_texte(d: Demande) -> str:
    if d.destinataires == "classe" and d.classe:
        return f"classe {d.classe.nom}"
    if d.destinataires == "familles":
        return f"{len(d.familles_choisies)} famille(s)"
    return "toute l'école"


def _prevenir(db: Session, f: Famille, d: Demande, titre: str, texte: str) -> None:
    for u in f.parents:
        if u.actif:
            notifier(db, u, "demande", titre, texte, f"/documents/{d.id}")


def modifier(db: Session, u: Utilisateur, d: Demande, titre: str, explication: str, date_limite: date | None,
             rappel_jours: int, modele: tuple[str, bytes] | None, retirer_modele: bool,
             montant: str = "", lien_paiement: str = "") -> list[str]:
    """Destinataires, « par enfant », validation et santé ne changent pas. Renvoie les fichiers à effacer."""
    if not peut_gerer(u, d):
        raise Refus("Vous ne pouvez pas modifier cette demande.")
    s = SaisieDemande(titre, explication, date_limite, d.destinataires, d.classe_id, [], d.par_enfant, d.validation,
                      d.sante, rappel_jours, d.type, montant or d.montant, lien_paiement or d.lien_paiement)
    _verifier(s)
    if d.type == "paiement":
        d.montant, d.lien_paiement = s.montant.strip()[:20], s.lien_paiement.strip()[:300]
    a_effacer = []
    d.titre, d.explication, d.date_limite, d.rappel_jours = titre.strip()[:160], explication.strip()[:2000], date_limite, rappel_jours
    if (retirer_modele or modele) and d.modele_fichier:
        a_effacer.append(d.modele_fichier)
        d.modele_fichier, d.modele_nom = "", ""
    if modele:
        try:
            e = fichiers.enregistrer_modele(*modele)
        except fichiers.FichierRefuse as err:
            raise Refus(str(err)) from err
        d.modele_fichier, d.modele_nom = e.fichier, e.nom
    journaliser(db, u, "demande modifiée", f"« {d.titre} »")
    return a_effacer


def supprimer(db: Session, u: Utilisateur, d: Demande) -> list[tuple[str, str]]:
    if not peut_gerer(u, d):
        raise Refus("Vous ne pouvez pas supprimer cette demande.")
    a_effacer = [("depots", f.fichier) for dep in d.depots for f in dep.fichiers]
    if d.modele_fichier:
        a_effacer.append(("modeles", d.modele_fichier))
    journaliser(db, u, "demande supprimée", f"« {d.titre} » · {len(d.depots)} dépôt(s)")
    db.delete(d)
    return a_effacer
