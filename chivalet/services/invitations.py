"""Invitations (familles, autre parent, enseignants) et création des comptes."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import mail
from ..config import reglages
from ..models import NIVEAUX, Classe, DemandeEnseignant, Enfant, EnseignantClasse, Famille, Invitation, Utilisateur, maintenant
from ..securite import email_valide, empreinte, hacher_mot_de_passe, normaliser_email, nouveau_jeton, probleme_mot_de_passe
from .base import Refus, famille_a_des_enfants, famille_a_des_parents, journaliser, lien, prevenir_famille, prevenir_role
from .familles import _verifier_rattachement, demander_rattachement

DUREE_INVITATION = timedelta(days=30)


@dataclass
class InvitationCreee:
    invitation: Invitation
    lien: str


def creer_invitation(
    db: Session,
    auteur: Utilisateur,
    email: str,
    type_: str,
    nom: str = "",
    famille: Famille | None = None,
    classe: Classe | None = None,
    envoyer: bool = True,
) -> InvitationCreee:
    """Invitation « famille » (nouvelle famille, bureau), « parent » (dans une famille) ou « enseignant » (bureau).

    Le lien n'est gardé que sous forme d'empreinte ; une seule invitation valable par adresse."""
    email = normaliser_email(email)
    if not email_valide(email):
        raise Refus(f"Adresse mail incorrecte : {email or '(vide)'}.")
    famille, classe = _verifier_invitation(db, auteur, email, type_, famille, classe)
    for ancienne in db.scalars(select(Invitation).where(Invitation.email == email, Invitation.utilisee_le.is_(None))):
        ancienne.annulee = True
    code = nouveau_jeton(24)
    inv = Invitation(email=email, nom=nom[:120], type=type_, famille_id=famille.id if famille else None,
                     classe_id=classe.id if classe else None, code_empreinte=empreinte(code),
                     expire_le=maintenant() + DUREE_INVITATION, cree_par_id=auteur.id)
    db.add(inv)
    adresse = lien(f"/invitation/{code}")
    if envoyer:
        sujet, texte_ = _mail_invitation(auteur, type_, nom, famille, adresse)
        mail.mettre_en_file(db, email, sujet, texte_, lien_secret=True)
    journaliser(db, auteur, "invitation", f"{type_} · {email}" + (f" · famille {famille.nom}" if famille else ""))
    db.flush()
    return InvitationCreee(inv, adresse)


def _verifier_invitation(db: Session, auteur: Utilisateur, email: str, type_: str, famille: Famille | None,
                         classe: Classe | None) -> tuple[Famille | None, Classe | None]:
    """Qui peut inviter qui ; renvoie la famille et la classe à retenir pour ce type d'invitation."""
    bureau = auteur.a_role("bureau")
    if type_ == "parent":
        if famille is None:
            raise Refus("Choisissez la famille.")
        if not bureau and auteur.famille_id != famille.id:
            raise Refus("Vous ne pouvez inviter que dans votre propre famille.")
    elif type_ in ("famille", "enseignant"):
        if not bureau:
            raise Refus("Réservé au bureau.")
        famille = None
        if type_ == "famille":
            classe = None
    else:
        raise Refus("Type d'invitation inconnu.")
    if db.scalar(select(Utilisateur).where(Utilisateur.email == email)):
        if type_ == "enseignant":
            raise Refus("Cette personne a déjà un compte : donnez-lui le rôle enseignant depuis l'onglet Équipe.")
        raise Refus("Un compte existe déjà avec ce mail.")
    return famille, classe


def _mail_invitation(auteur: Utilisateur, type_: str, nom: str, famille: Famille | None, adresse: str) -> tuple[str, str]:
    """Sujet et texte du mail d'invitation."""
    nom_appli = reglages().nom_appli
    bonjour = f"Bonjour{(' ' + nom) if nom else ''},\n\n"
    if type_ == "famille":
        sujet = f"Invitation : l'appli des familles de la Calandreta ({nom_appli})"
        corps = (f"{auteur.nom}, pour le bureau de l'association, vous invite à créer votre compte dans l'appli "
                 "des familles de la Calandreta Dau Chivalet. Vous y déclarerez vos enfants ; le bureau "
                 "choisira ensuite leur classe.")
    elif type_ == "parent":
        nom_famille = famille.nom if famille else ""
        sujet = f"Invitation à rejoindre la famille {nom_famille} ({nom_appli})"
        corps = (f"{auteur.nom} vous invite à créer votre compte parent dans l'appli de la Calandreta "
                 f"Dau Chivalet (famille {nom_famille}).")
    else:
        sujet = f"Invitation : votre compte enseignant ({nom_appli})"
        corps = (f"{auteur.nom}, pour le bureau, vous invite à créer votre compte enseignant dans l'appli de la "
                 "Calandreta Dau Chivalet. La direction validera ensuite votre accès à la classe.")
    return sujet, (f"{bonjour}{corps}\n\nPour créer votre compte, ouvrez ce lien (valable 30 jours, une seule "
                   f"fois) :\n{adresse}\n\nSi vous n'attendiez pas ce message, ignorez-le.")


def invitation_par_code(db: Session, code: str) -> Invitation:
    inv = db.scalar(select(Invitation).where(Invitation.code_empreinte == empreinte(code or "")))
    if not inv or inv.annulee:
        raise Refus("Cette invitation n'existe pas ou a été remplacée par une plus récente.")
    if inv.utilisee_le:
        raise Refus("Cette invitation a déjà servi. Connectez-vous avec votre mail.")
    if inv.expire_le < maintenant():
        raise Refus("Cette invitation a expiré. Demandez-en une nouvelle au bureau.")
    return inv


def doit_declarer_enfants(db: Session, inv: Invitation) -> bool:
    if inv.type == "famille":
        return True
    if inv.type == "parent" and inv.famille_id:
        return not famille_a_des_parents(db, inv.famille_id) and not famille_a_des_enfants(db, inv.famille_id)
    return False


@dataclass
class EnfantDeclare:
    prenom: str
    niveau: str
    date_naissance: date | None


def lire_enfants(prenoms: list[str], niveaux: list[str], dates: list[str]) -> list[EnfantDeclare]:
    enfants: list[EnfantDeclare] = []
    for i, prenom in enumerate(prenoms):
        prenom = prenom.strip()[:80]
        niveau = niveaux[i] if i < len(niveaux) else ""
        brut = dates[i].strip() if i < len(dates) else ""
        if not prenom and not brut:
            continue
        if not prenom or niveau not in NIVEAUX:
            raise Refus("Chaque enfant doit avoir un prénom et un niveau.")
        d = None
        if brut:
            try:
                d = date.fromisoformat(brut)
            except ValueError as e:
                raise Refus(f"Date de naissance incorrecte pour {prenom}.") from e
            if not (date(2000, 1, 1) <= d <= date.today()):
                raise Refus(f"Date de naissance incorrecte pour {prenom}.")
        enfants.append(EnfantDeclare(prenom, niveau, d))
    if len(enfants) > 10:
        raise Refus("Dix enfants au plus.")
    return enfants


def inscrire(
    db: Session,
    inv: Invitation,
    nom: str,
    mot_de_passe: str,
    telephone: str = "",
    nom_famille: str = "",
    enfants: list[EnfantDeclare] | None = None,
    rattachement: tuple[str, date | None] | None = None,
) -> tuple[Utilisateur, str]:
    """Crée le compte. Renvoie (compte, attente) avec attente = "", "famille", "rattachement" ou "direction".

    ``rattachement`` (prénom, date de naissance d'un enfant déjà inscrit) : avec une invitation « famille », le parent
    ne crée pas de famille, il demande à rejoindre celle de son enfant (voie de secours du deuxième parent)."""
    if inv.type != "famille":
        rattachement = None
    enfants = [] if rattachement is not None else (enfants or [])
    declarer = doit_declarer_enfants(db, inv) and rattachement is None
    nom = _verifier_inscription(db, inv, nom, mot_de_passe, nom_famille, enfants, declarer, rattachement)

    u = Utilisateur(email=inv.email, nom=nom, mot_de_passe=hacher_mot_de_passe(mot_de_passe),
                    telephone=telephone.strip()[:30], notifications="mail")
    famille, attente = _placer(db, inv, u, nom_famille, rattachement)
    db.add(u)
    db.flush()
    if declarer and famille is not None:
        for e in enfants:
            db.add(Enfant(prenom=e.prenom, niveau=e.niveau, date_naissance=e.date_naissance, famille_id=famille.id))
    if inv.type == "enseignant":
        par = inv.cree_par.nom if inv.cree_par else "Le bureau"
        db.add(DemandeEnseignant(utilisateur_id=u.id, demande_par=par))
        if inv.classe_id:
            db.add(EnseignantClasse(utilisateur_id=u.id, classe_id=inv.classe_id, en_attente=True, demande_par=par))
    inv.utilisee_le = maintenant()
    journaliser(db, u, "inscription", f"{inv.type} · {u.email}" + (f" · famille {famille.nom}" if famille else ""))

    if attente == "rattachement" and demander_rattachement(db, u, *rattachement):
        attente = "famille"
    elif attente != "rattachement":
        _prevenir_inscription(db, inv, u, famille, attente, len(enfants) if declarer else 0)
    db.flush()
    return u, attente


def _verifier_inscription(db: Session, inv: Invitation, nom: str, mot_de_passe: str, nom_famille: str,
                          enfants: list[EnfantDeclare], declarer: bool, rattachement) -> str:
    """Contrôles avant de créer le compte ; renvoie le nom nettoyé."""
    nom = " ".join(nom.split())[:120]
    if len(nom) < 2:
        raise Refus("Indiquez votre prénom et votre nom.")
    pb = probleme_mot_de_passe(mot_de_passe, inv.email, nom)
    if pb:
        raise Refus(pb)
    if db.scalar(select(Utilisateur).where(Utilisateur.email == inv.email)):
        raise Refus("Un compte existe déjà avec ce mail. Connectez-vous.")
    if rattachement is not None:
        _verifier_rattachement(*rattachement)
    if declarer and not enfants:
        raise Refus("Ajoutez au moins un enfant.")
    if inv.type == "famille" and rattachement is None and len(nom_famille.strip()) < 2:
        raise Refus("Indiquez le nom de la famille.")
    return nom


def _placer(db: Session, inv: Invitation, u: Utilisateur, nom_famille: str, rattachement) -> tuple[Famille | None, str]:
    """Dans quelle famille entre le nouveau compte, et ce qu'il attend : (famille, attente)."""
    if inv.type == "enseignant":
        return None, "direction"
    if inv.type == "famille":
        if rattachement is not None:
            return None, "rattachement"
        famille = Famille(nom=" ".join(nom_famille.split())[:120])
        db.add(famille)
        db.flush()
        u.famille_id = famille.id
        return famille, ""
    # invitation « parent » : rejoindre une famille existante
    famille = db.get(Famille, inv.famille_id) if inv.famille_id else None
    if famille is None:
        raise Refus("La famille de cette invitation n'existe plus.")
    auteur = inv.cree_par
    vient_de_la_famille = auteur is not None and auteur.famille_id == famille.id
    if famille_a_des_parents(db, famille.id) and not vient_de_la_famille:
        # Invitation du bureau dans une famille déjà inscrite : un parent de la famille doit accepter.
        u.famille_attente_id = famille.id
        u.attente_depuis = maintenant()
        u.attente_par = auteur.nom if auteur else "Le bureau"
        return famille, "famille"
    u.famille_id = famille.id
    return famille, ""


def _prevenir_inscription(db: Session, inv: Invitation, u: Utilisateur, famille: Famille | None, attente: str,
                          nb_enfants: int) -> None:
    """Qui prévenir après une inscription : le bureau, la famille ou la direction."""
    if attente == "direction":
        prevenir_role(db, "direction", f"Compte enseignant à valider : {u.nom}",
                      f"{u.nom} ({u.email}) a créé un compte enseignant (invitation de "
                      f"{inv.cree_par.nom if inv.cree_par else 'bureau'}).\nRien n'est ouvert tant que la "
                      f"direction n'a pas validé : {lien('/direction/validations')}")
    elif famille is None:
        return
    elif inv.type == "famille":
        prevenir_role(db, "bureau", f"Nouvelle famille à valider : {famille.nom}",
                      f"{u.nom} a créé le compte de la famille {famille.nom} et déclaré "
                      f"{nb_enfants} enfant(s).\nChoisissez leur classe : {lien('/bureau/inscriptions')}")
    elif attente == "famille":
        prevenir_famille(db, famille, f"{u.nom} demande à rejoindre votre famille",
                         f"{u.nom} ({u.email}) a créé un compte avec une invitation de {u.attente_par} et demande à "
                         f"rejoindre la famille {famille.nom}.\nIl ne voit rien tant qu'un parent de la famille n'a "
                         f"pas accepté. Pour répondre : {lien('/parent/famille')}\nSi vous ne connaissez pas cette "
                         "personne, refusez : le bureau et la direction seront prévenus.")
    else:
        prevenir_famille(db, famille, f"{u.nom} a rejoint votre famille",
                         f"{u.nom} ({u.email}) a créé son compte et rejoint la famille {famille.nom}.", sauf=u)
        if nb_enfants:
            prevenir_role(db, "bureau", f"Enfants à placer dans une classe : famille {famille.nom}",
                          f"{u.nom} a déclaré {nb_enfants} enfant(s). Choisissez leur classe : "
                          f"{lien('/bureau/inscriptions')}")
