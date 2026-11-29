"""Règles de l'appli : invitations, inscriptions, validations, rôles.

Les pages (dossier routes/) ne font qu'appeler ces fonctions : c'est ici que sont les
contrôles qui protègent les données. Chaque fonction lève `Refus` avec un message
compréhensible quand l'action n'est pas permise.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import mail
from .config import reglages
from .models import (
    NIVEAUX,
    Classe,
    DemandeEnseignant,
    EnseignantClasse,
    Enfant,
    Famille,
    Invitation,
    JetonMotDePasse,
    Journal,
    Notification,
    RoleUtilisateur,
    SessionConnexion,
    Utilisateur,
    maintenant,
)
from .securite import (
    email_valide,
    empreinte,
    hacher_mot_de_passe,
    normaliser_email,
    nouveau_jeton,
    probleme_mot_de_passe,
)

DUREE_INVITATION = timedelta(days=30)
DUREE_JETON_MDP = timedelta(hours=1)
DELAI_ACCUEIL = timedelta(days=7)


class Refus(Exception):
    """Action refusée ; le message est montré tel quel à la personne."""


def journaliser(db: Session, qui: Utilisateur | None, action: str, detail: str = "") -> None:
    db.add(Journal(utilisateur_id=qui.id if qui else None, qui=qui.nom if qui else "Appli", action=action, detail=detail[:2000]))


def lien(chemin: str) -> str:
    return reglages().url_publique + chemin


def comptes_avec_role(db: Session, role: str) -> list[Utilisateur]:
    return list(
        db.scalars(
            select(Utilisateur)
            .join(RoleUtilisateur)
            .where(RoleUtilisateur.role == role, Utilisateur.actif.is_(True))
            .order_by(Utilisateur.nom)
        )
    )


def notifier(db: Session, u: Utilisateur, type_: str, titre: str, texte_: str = "", chemin: str = "",
             par_mail: bool = True) -> None:
    """Notification sous la cloche, plus selon le choix de la personne : mail, téléphone, les deux, ou rien de plus.

    Choix « téléphone » sans téléphone abonné : le mail part à la place, pour que rien ne se perde.
    ``par_mail=False`` (simple information) : ni mail ni téléphone."""
    from . import push

    db.add(Notification(utilisateur_id=u.id, type=type_, titre=titre[:200], texte=texte_[:3000], lien=chemin[:300]))
    if not par_mail or not u.actif:
        return
    pref = u.notifications
    telephone = pref in ("telephone", "les_deux") and push.a_un_appareil(db, u)
    if telephone:
        push.mettre_en_file(db, u, titre, texte_, chemin)
    if pref in ("mail", "les_deux") or (pref == "telephone" and not telephone):
        corps = texte_ + (f"\n\n{lien(chemin)}" if chemin else "")
        mail.mettre_en_file(db, u.email, titre, corps)


def prevenir_role(db: Session, role: str, sujet: str, corps: str, sauf: Utilisateur | None = None, chemin: str = "") -> None:
    for u in comptes_avec_role(db, role):
        if sauf is None or u.id != sauf.id:
            notifier(db, u, "equipe", sujet, corps, chemin)


def prevenir_famille(db: Session, famille: Famille, sujet: str, corps: str, sauf: Utilisateur | None = None,
                     chemin: str = "") -> None:
    for u in famille.parents:
        if u.actif and (sauf is None or u.id != sauf.id):
            notifier(db, u, "famille", sujet, corps, chemin)


# ---------------------------------------------------------------- invitations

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
    email = normaliser_email(email)
    if not email_valide(email):
        raise Refus(f"Adresse mail incorrecte : {email or '(vide)'}.")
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
    # une seule invitation valable par adresse : la précédente est annulée
    for ancienne in db.scalars(select(Invitation).where(Invitation.email == email, Invitation.utilisee_le.is_(None))):
        ancienne.annulee = True
    code = nouveau_jeton(24)
    inv = Invitation(
        email=email,
        nom=nom[:120],
        type=type_,
        famille_id=famille.id if famille else None,
        classe_id=classe.id if classe else None,
        code_empreinte=empreinte(code),
        expire_le=maintenant() + DUREE_INVITATION,
        cree_par_id=auteur.id,
    )
    db.add(inv)
    adresse = lien(f"/invitation/{code}")
    nom_appli = reglages().nom_appli
    if envoyer:
        if type_ == "famille":
            sujet = f"Invitation : l'appli des familles de la Calandreta ({nom_appli})"
            texte_ = (
                f"Bonjour{(' ' + nom) if nom else ''},\n\n"
                f"{auteur.nom}, pour le bureau de l'association, vous invite à créer votre compte dans l'appli "
                "des familles de la Calandreta Dau Chivalet. Vous y déclarerez vos enfants ; le bureau "
                "choisira ensuite leur classe.\n\n"
            )
        elif type_ == "parent":
            sujet = f"Invitation à rejoindre la famille {famille.nom if famille else ''} ({nom_appli})"
            texte_ = (
                f"Bonjour{(' ' + nom) if nom else ''},\n\n"
                f"{auteur.nom} vous invite à créer votre compte parent dans l'appli de la Calandreta "
                f"Dau Chivalet (famille {famille.nom if famille else ''}).\n\n"
            )
        else:
            sujet = f"Invitation : votre compte enseignant ({nom_appli})"
            texte_ = (
                f"Bonjour{(' ' + nom) if nom else ''},\n\n"
                f"{auteur.nom}, pour le bureau, vous invite à créer votre compte enseignant dans l'appli de la "
                "Calandreta Dau Chivalet. La direction validera ensuite votre accès à la classe.\n\n"
            )
        texte_ += (
            f"Pour créer votre compte, ouvrez ce lien (valable 30 jours, une seule fois) :\n{adresse}\n\n"
            "Si vous n'attendiez pas ce message, ignorez-le."
        )
        mail.mettre_en_file(db, email, sujet, texte_, lien_secret=True)
    journaliser(db, auteur, "invitation", f"{type_} · {email}" + (f" · famille {famille.nom}" if famille else ""))
    db.flush()
    return InvitationCreee(inv, adresse)


def invitation_par_code(db: Session, code: str) -> Invitation:
    inv = db.scalar(select(Invitation).where(Invitation.code_empreinte == empreinte(code or "")))
    if not inv or inv.annulee:
        raise Refus("Cette invitation n'existe pas ou a été remplacée par une plus récente.")
    if inv.utilisee_le:
        raise Refus("Cette invitation a déjà servi. Connectez-vous avec votre mail.")
    if inv.expire_le < maintenant():
        raise Refus("Cette invitation a expiré. Demandez-en une nouvelle au bureau.")
    return inv


def famille_a_des_parents(db: Session, famille_id: int) -> bool:
    return bool(db.scalar(select(func.count()).select_from(Utilisateur).where(Utilisateur.famille_id == famille_id)))


def famille_a_des_enfants(db: Session, famille_id: int) -> bool:
    return bool(db.scalar(select(func.count()).select_from(Enfant).where(Enfant.famille_id == famille_id)))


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
    nom = " ".join(nom.split())[:120]
    if len(nom) < 2:
        raise Refus("Indiquez votre prénom et votre nom.")
    pb = probleme_mot_de_passe(mot_de_passe, inv.email, nom)
    if pb:
        raise Refus(pb)
    if db.scalar(select(Utilisateur).where(Utilisateur.email == inv.email)):
        raise Refus("Un compte existe déjà avec ce mail. Connectez-vous.")
    enfants = enfants or []
    if rattachement is not None and inv.type != "famille":
        rattachement = None
    if rattachement is not None:
        _verifier_rattachement(*rattachement)
        enfants = []
    declarer = doit_declarer_enfants(db, inv) and rattachement is None
    if declarer and not enfants:
        raise Refus("Ajoutez au moins un enfant.")
    if inv.type == "famille" and rattachement is None and len(nom_famille.strip()) < 2:
        raise Refus("Indiquez le nom de la famille.")

    u = Utilisateur(email=inv.email, nom=nom, mot_de_passe=hacher_mot_de_passe(mot_de_passe),
                    telephone=telephone.strip()[:30], notifications="mail")
    attente = ""
    famille: Famille | None = None
    if inv.type == "famille" and rattachement is not None:
        attente = "rattachement"
    elif inv.type == "famille":
        famille = Famille(nom=" ".join(nom_famille.split())[:120])
        db.add(famille)
        db.flush()
        u.famille_id = famille.id
    elif inv.type == "parent":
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
            attente = "famille"
        else:
            u.famille_id = famille.id
    elif inv.type == "enseignant":
        attente = "direction"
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

    # Qui prévenir
    if attente == "rattachement":
        if demander_rattachement(db, u, *rattachement):
            attente = "famille"
    elif inv.type == "famille":
        prevenir_role(db, "bureau", f"Nouvelle famille à valider : {famille.nom}",
                      f"{u.nom} a créé le compte de la famille {famille.nom} et déclaré "
                      f"{len(enfants)} enfant(s).\nChoisissez leur classe : {lien('/bureau/inscriptions')}")
    elif attente == "famille" and famille is not None:
        prevenir_famille(db, famille, f"{u.nom} demande à rejoindre votre famille",
                         f"{u.nom} ({u.email}) a créé un compte avec une invitation de {u.attente_par} et demande à "
                         f"rejoindre la famille {famille.nom}.\nIl ne voit rien tant qu'un parent de la famille n'a "
                         f"pas accepté. Pour répondre : {lien('/parent/famille')}\nSi vous ne connaissez pas cette "
                         "personne, refusez : le bureau et la direction seront prévenus.")
    elif famille is not None:
        prevenir_famille(db, famille, f"{u.nom} a rejoint votre famille",
                         f"{u.nom} ({u.email}) a créé son compte et rejoint la famille {famille.nom}.", sauf=u)
        if declarer:
            prevenir_role(db, "bureau", f"Enfants à placer dans une classe : famille {famille.nom}",
                          f"{u.nom} a déclaré {len(enfants)} enfant(s). Choisissez leur classe : "
                          f"{lien('/bureau/inscriptions')}")
    if attente == "direction":
        prevenir_role(db, "direction", f"Compte enseignant à valider : {u.nom}",
                      f"{u.nom} ({u.email}) a créé un compte enseignant (invitation de "
                      f"{inv.cree_par.nom if inv.cree_par else 'bureau'}).\nRien n'est ouvert tant que la "
                      f"direction n'a pas validé : {lien('/direction/validations')}")
    db.flush()
    return u, attente


# ---------------------------------------------------------------- arrivée dans une famille déjà inscrite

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


# ---------------------------------------------------------------- rattachement par l'enfant (voie de secours)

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


# ---------------------------------------------------------------- doublons : fusion de deux familles

def fusionner_familles(db: Session, auteur: Utilisateur, garder: Famille, absorber: Famille, confirmation: str) -> str:
    """Le bureau réunit deux fiches qui sont la même famille : parents, enfants, documents, réponses, paiements et
    cautions passent dans « garder », puis « absorber » est supprimée. Les enfants en double (même prénom, même date
    de naissance) sont réunis aussi."""
    from .models import Caution, Depot, Paiement, Reponse, demandes_familles

    if not auteur.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if garder.id == absorber.id:
        raise Refus("Choisissez deux familles différentes.")
    if confirmation.strip().lower() != absorber.nom.strip().lower():
        raise Refus(f"Pour confirmer, tapez le nom de la famille qui disparaît : « {absorber.nom} ».")
    nom_absorbee = absorber.nom
    # enfants : les doublons sont réunis, les autres changent de famille
    par_cle = {(e.prenom.lower(), e.date_naissance): e for e in garder.enfants}
    correspondance: dict[int, int] = {}
    for e in list(absorber.enfants):
        jumeau = par_cle.get((e.prenom.lower(), e.date_naissance)) if e.date_naissance else None
        if jumeau is not None:
            correspondance[e.id] = jumeau.id
            if jumeau.classe_id is None:
                jumeau.classe_id = e.classe_id
        else:
            e.famille_id = garder.id
    db.flush()
    # documents déposés
    for dep in db.scalars(select(Depot).where(Depot.famille_id == absorber.id)):
        dep.famille_id = garder.id
        if dep.enfant_id in correspondance:
            dep.enfant_id = correspondance[dep.enfant_id]
    for e_id in correspondance:
        db.delete(db.get(Enfant, e_id))
    # réponses aux annonces (une seule par famille et par publication)
    deja = {r.publication_id for r in db.scalars(select(Reponse).where(Reponse.famille_id == garder.id))}
    for r in db.scalars(select(Reponse).where(Reponse.famille_id == absorber.id)):
        if r.publication_id in deja:
            db.delete(r)
        else:
            r.famille_id = garder.id
    for p in db.scalars(select(Paiement).where(Paiement.famille_id == absorber.id)):
        p.famille_id = garder.id
    for c in db.scalars(select(Caution).where(Caution.famille_id == absorber.id)):
        if db.get(Caution, (garder.id, c.annee)):
            db.delete(c)
        else:
            c.famille_id = garder.id
    # demandes adressées à « quelques familles »
    lignes = db.execute(select(demandes_familles.c.demande_id).where(demandes_familles.c.famille_id == absorber.id)).scalars().all()
    deja_d = set(db.execute(select(demandes_familles.c.demande_id).where(demandes_familles.c.famille_id == garder.id)).scalars())
    db.execute(demandes_familles.delete().where(demandes_familles.c.famille_id == absorber.id))
    for did in set(lignes) - deja_d:
        db.execute(demandes_familles.insert().values(demande_id=did, famille_id=garder.id))
    # parents (et demandes d'arrivée en cours)
    for u in list(absorber.parents):
        u.famille_id = garder.id
    for u in db.scalars(select(Utilisateur).where(Utilisateur.famille_attente_id == absorber.id)):
        u.famille_attente_id = garder.id
    if not garder.contact_urgence and absorber.contact_urgence:
        garder.contact_urgence = absorber.contact_urgence
    if garder.droit_image is None:
        garder.droit_image = absorber.droit_image
    elif absorber.droit_image == "refuse":
        garder.droit_image = "refuse"  # en cas de désaccord, le refus l'emporte
    db.flush()
    db.expire(absorber)
    db.delete(absorber)
    journaliser(db, auteur, "familles fusionnées", f"{nom_absorbee} → {garder.nom} ({len(correspondance)} enfant(s) en double)")
    prevenir_famille(db, garder, "Votre fiche famille a été réunie",
                     f"Le bureau a réuni les fiches « {nom_absorbee} » et « {garder.nom} » qui étaient en double. "
                     "Vos documents et vos enfants sont tous sur la fiche restante.")
    db.flush()
    return nom_absorbee


# ---------------------------------------------------------------- rôles et classes

def _noms_classes(db: Session, ids: set[int]) -> str:
    if not ids:
        return ""
    return ", ".join(c.nom for c in db.scalars(select(Classe).where(Classe.id.in_(ids)).order_by(Classe.ordre, Classe.nom)))


def changer_roles(
    db: Session,
    auteur: Utilisateur,
    cible: Utilisateur,
    roles_voulus: set[str],
    classes_voulues: set[int],
    fonction: str | None = None,
) -> list[str]:
    """Applique les rôles et classes demandés. Renvoie la liste des changements (pour le message).

    - personne ne change ses propres rôles ou classes ;
    - seul le bureau gère les rôles ; seule la direction donne ou retire le rôle direction ;
    - rôle enseignant ou classe en plus, donnés par quelqu'un d'autre que la direction : mis en attente
      de la direction ; retirer un rôle ou une classe est immédiat.
    """
    est_bureau = auteur.a_role("bureau")
    est_direction = auteur.a_role("direction")
    if not (est_bureau or est_direction):
        raise Refus("Réservé au bureau et à la direction.")
    avant = cible.roles
    avant_classes = cible.classes_ids
    if auteur.id == cible.id:
        raise Refus("Vous ne pouvez pas changer vos propres rôles ou classes : demandez à un autre membre du bureau.")
    roles_voulus &= {"enseignant", "direction", "bureau"}
    valides = {c.id for c in db.scalars(select(Classe))}
    classes_voulues &= valides
    changements: list[str] = []

    def ajouter_role(r: str) -> None:
        db.add(RoleUtilisateur(utilisateur_id=cible.id, role=r))
        changements.append(f"rôle {r} donné")

    def retirer_role(r: str) -> None:
        for ligne in list(cible.roles_lignes):
            if ligne.role == r:
                cible.roles_lignes.remove(ligne)
        changements.append(f"rôle {r} retiré")

    # bureau
    if "bureau" in roles_voulus and "bureau" not in avant:
        if not est_bureau:
            raise Refus("Seul le bureau donne le rôle bureau.")
        ajouter_role("bureau")
    if "bureau" in avant and "bureau" not in roles_voulus:
        if not est_bureau:
            raise Refus("Seul le bureau retire le rôle bureau.")
        if len(comptes_avec_role(db, "bureau")) <= 1:
            raise Refus("Il doit rester au moins un membre du bureau.")
        retirer_role("bureau")
    # direction
    if ("direction" in roles_voulus) != ("direction" in avant):
        if not est_direction:
            raise Refus("Seule la direction donne ou retire le rôle direction.")
        if "direction" in roles_voulus:
            ajouter_role("direction")
        else:
            if len(comptes_avec_role(db, "direction")) <= 1:
                raise Refus("Il doit rester au moins une personne à la direction.")
            retirer_role("direction")
    # enseignant
    demande = db.get(DemandeEnseignant, cible.id)
    if "enseignant" in roles_voulus and "enseignant" not in avant:
        if est_direction:
            ajouter_role("enseignant")
            if demande:
                db.delete(demande)
        elif not demande:
            db.add(DemandeEnseignant(utilisateur_id=cible.id, demande_par=auteur.nom))
            changements.append("rôle enseignant demandé (en attente de la direction)")
    if "enseignant" not in roles_voulus:
        if "enseignant" in avant:
            retirer_role("enseignant")
        if demande:
            db.delete(demande)
        classes_voulues = set()
    # classes
    attente_avant = cible.classes_en_attente_ids
    for ligne in list(cible.classes_lignes):
        if ligne.classe_id not in classes_voulues:
            cible.classes_lignes.remove(ligne)
            if not ligne.en_attente:
                changements.append(f"classe {_noms_classes(db, {ligne.classe_id})} retirée")
    for cid in classes_voulues - avant_classes - attente_avant:
        db.add(EnseignantClasse(utilisateur_id=cible.id, classe_id=cid, en_attente=not est_direction, demande_par=auteur.nom))
        changements.append(f"classe {_noms_classes(db, {cid})} " + ("donnée" if est_direction else "demandée (en attente de la direction)"))
    if fonction is not None and fonction != cible.fonction:
        cible.fonction = fonction[:80]
        changements.append(f"fonction : {fonction or '(aucune)'}")
    if changements:
        db.flush()
        db.expire(cible, ["roles_lignes", "classes_lignes"])
        detail = f"{cible.nom} ({cible.email}) : " + " ; ".join(changements)
        journaliser(db, auteur, "rôles", detail)
        prevenir_role(db, "direction", f"Rôles modifiés : {cible.nom}",
                      f"{auteur.nom} a modifié les droits de {detail}.\n{lien('/direction/validations')}", sauf=auteur)
    return changements


def demandes_enseignant(db: Session) -> list[tuple[Utilisateur, bool, str, str]]:
    """Comptes à valider par la direction : (compte, nouveau rôle ?, classes demandées, demandé par)."""
    ids = set(db.scalars(select(DemandeEnseignant.utilisateur_id)))
    ids |= set(db.scalars(select(EnseignantClasse.utilisateur_id).where(EnseignantClasse.en_attente.is_(True))))
    sortie = []
    for u in db.scalars(select(Utilisateur).where(Utilisateur.id.in_(ids)).order_by(Utilisateur.nom)):
        d = db.get(DemandeEnseignant, u.id)
        par = d.demande_par if d else next((c.demande_par for c in u.classes_lignes if c.en_attente), "")
        sortie.append((u, d is not None, _noms_classes(db, u.classes_en_attente_ids), par))
    return sortie


def valider_enseignant(db: Session, direction: Utilisateur, cible: Utilisateur, accepter: bool) -> None:
    if not direction.a_role("direction"):
        raise Refus("Réservé à la direction.")
    if direction.id == cible.id:
        raise Refus("Une autre personne de la direction doit valider vos propres droits.")
    demande = db.get(DemandeEnseignant, cible.id)
    attente = [c for c in cible.classes_lignes if c.en_attente]
    if not demande and not attente:
        raise Refus("Rien à valider pour ce compte.")
    noms = _noms_classes(db, {c.classe_id for c in attente})
    if accepter:
        if demande and not cible.a_role("enseignant"):
            db.add(RoleUtilisateur(utilisateur_id=cible.id, role="enseignant"))
        for c in attente:
            c.en_attente = False
        texte_ = f"{direction.nom} (direction) a validé {cible.nom} comme enseignant" + (f" pour : {noms}" if noms else "")
        notifier(db, cible, "equipe", "Votre compte enseignant est validé",
                 "La direction a validé votre accès" + (f" aux classes : {noms}" if noms else "") + ".", "/enseignant")
    else:
        for c in attente:
            cible.classes_lignes.remove(c)
        texte_ = f"{direction.nom} (direction) a refusé le rôle enseignant" + (f" ({noms})" if noms else "") + f" pour {cible.nom} ({cible.email})"
    if demande:
        db.delete(demande)
    journaliser(db, direction, "validation enseignant" if accepter else "refus enseignant", texte_)
    prevenir_role(db, "bureau", ("Compte enseignant validé : " if accepter else "Compte enseignant refusé : ") + cible.nom, texte_ + ".")
    db.flush()
    db.expire(cible, ["roles_lignes", "classes_lignes"])


# ---------------------------------------------------------------- familles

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


def fermer_sessions(db: Session, u: Utilisateur) -> None:
    for s in db.scalars(select(SessionConnexion).where(SessionConnexion.utilisateur_id == u.id)):
        db.delete(s)


def activer_compte(db: Session, auteur: Utilisateur, cible: Utilisateur, actif: bool) -> None:
    if not auteur.a_role("bureau"):
        raise Refus("Réservé au bureau.")
    if auteur.id == cible.id:
        raise Refus("Vous ne pouvez pas désactiver votre propre compte.")
    if not actif and cible.a_role("bureau") and len(comptes_avec_role(db, "bureau")) <= 1:
        raise Refus("Il doit rester au moins un membre du bureau.")
    cible.actif = actif
    if not actif:
        fermer_sessions(db, cible)
    journaliser(db, auteur, "compte activé" if actif else "compte désactivé", cible.email)
    prevenir_role(db, "direction", ("Compte réactivé : " if actif else "Compte désactivé : ") + cible.nom,
                  f"{auteur.nom} (bureau) a {'réactivé' if actif else 'désactivé'} le compte de {cible.nom} ({cible.email}).",
                  sauf=auteur)


# ---------------------------------------------------------------- mot de passe oublié

def demander_nouveau_mot_de_passe(db: Session, email: str) -> None:
    """Envoie un lien si le compte existe ; ne dit jamais si le mail est connu."""
    u = db.scalar(select(Utilisateur).where(Utilisateur.email == normaliser_email(email), Utilisateur.actif.is_(True)))
    if not u:
        return
    recents = db.scalar(
        select(func.count()).select_from(JetonMotDePasse).where(
            JetonMotDePasse.utilisateur_id == u.id, JetonMotDePasse.expire_le > maintenant()
        )
    )
    if recents and recents >= 3:
        return
    jeton = nouveau_jeton()
    db.add(JetonMotDePasse(utilisateur_id=u.id, jeton_empreinte=empreinte(jeton), expire_le=maintenant() + DUREE_JETON_MDP))
    mail.mettre_en_file(
        db,
        u.email,
        "Choisir un nouveau mot de passe",
        f"Bonjour {u.prenom},\n\nPour choisir un nouveau mot de passe, ouvrez ce lien (valable une heure) :\n"
        f"{lien('/mot-de-passe/' + jeton)}\n\nSi vous n'avez rien demandé, ignorez ce message : votre mot de passe ne change pas.",
        lien_secret=True,
    )


def jeton_mot_de_passe(db: Session, jeton: str) -> JetonMotDePasse:
    j = db.scalar(select(JetonMotDePasse).where(JetonMotDePasse.jeton_empreinte == empreinte(jeton or "")))
    if not j or j.utilise_le or j.expire_le < maintenant() or not j.utilisateur.actif:
        raise Refus("Ce lien n'est plus valable. Redemandez un nouveau mot de passe.")
    return j


def changer_mot_de_passe(db: Session, u: Utilisateur, nouveau: str) -> None:
    pb = probleme_mot_de_passe(nouveau, u.email, u.nom)
    if pb:
        raise Refus(pb)
    u.mot_de_passe = hacher_mot_de_passe(nouveau)
    for j in db.scalars(select(JetonMotDePasse).where(JetonMotDePasse.utilisateur_id == u.id, JetonMotDePasse.utilise_le.is_(None))):
        j.utilise_le = maintenant()
    journaliser(db, u, "mot de passe changé", u.email)
