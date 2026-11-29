"""Les tables de l'appli.

Toute modification de ce fichier demande une migration (voir docs/notice-developpeur.md) :
    python -m chivalet nouvelle-migration "ce qui change"
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

NIVEAUX = ["PS", "MS", "GS", "CP", "CE1", "CE2", "CM1", "CM2"]
ROLES = ["enseignant", "direction", "bureau"]
NOMS_ROLES = {"parent": "Parent", "enseignant": "Enseignant", "direction": "Direction", "bureau": "Bureau"}
TYPES_INVITATION = ["famille", "parent", "enseignant"]


def maintenant() -> datetime:
    """Heure UTC sans fuseau (format stocké en base)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Classe(Base):
    __tablename__ = "classes"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(80))
    niveaux: Mapped[str] = mapped_column(String(80), default="")  # ex. "GS,CP"
    ordre: Mapped[int] = mapped_column(Integer, default=0)

    enfants: Mapped[list[Enfant]] = relationship(back_populates="classe")

    @property
    def liste_niveaux(self) -> list[str]:
        return [n for n in self.niveaux.split(",") if n]


class Famille(Base):
    __tablename__ = "familles"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(120))
    contact_urgence: Mapped[str] = mapped_column(String(200), default="")
    droit_image: Mapped[str | None] = mapped_column(String(10), nullable=True)  # "autorise" / "refuse"
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)

    enfants: Mapped[list[Enfant]] = relationship(
        back_populates="famille", cascade="all, delete-orphan", order_by="Enfant.prenom"
    )
    parents: Mapped[list[Utilisateur]] = relationship(
        back_populates="famille", foreign_keys="Utilisateur.famille_id", order_by="Utilisateur.nom"
    )


class Enfant(Base):
    __tablename__ = "enfants"
    id: Mapped[int] = mapped_column(primary_key=True)
    prenom: Mapped[str] = mapped_column(String(80))
    date_naissance: Mapped[date | None] = mapped_column(Date, nullable=True)
    niveau: Mapped[str] = mapped_column(String(4))
    classe_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True, index=True)
    famille_id: Mapped[int] = mapped_column(ForeignKey("familles.id", ondelete="CASCADE"), index=True)
    ancien_eleve: Mapped[bool] = mapped_column(Boolean, default=False)
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)

    famille: Mapped[Famille] = relationship(back_populates="enfants")
    classe: Mapped[Classe | None] = relationship(back_populates="enfants")


class Utilisateur(Base):
    __tablename__ = "utilisateurs"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    nom: Mapped[str] = mapped_column(String(120))
    mot_de_passe: Mapped[str] = mapped_column(String(255))
    telephone: Mapped[str] = mapped_column(String(30), default="")
    fonction: Mapped[str] = mapped_column(String(80), default="")  # ex. « présidente », « trésorier »
    notifications: Mapped[str] = mapped_column(String(12), default="mail")  # mail / telephone / les_deux / appli (cloche seule)
    langue: Mapped[str] = mapped_column(String(2), default="fr", server_default="fr")  # fr / oc
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    famille_id: Mapped[int | None] = mapped_column(ForeignKey("familles.id", ondelete="SET NULL"), nullable=True, index=True)
    # Compte qui attend l'accord d'un parent pour rejoindre une famille déjà inscrite
    famille_attente_id: Mapped[int | None] = mapped_column(
        ForeignKey("familles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    attente_depuis: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attente_par: Mapped[str] = mapped_column(String(120), default="")
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    derniere_connexion: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    famille: Mapped[Famille | None] = relationship(back_populates="parents", foreign_keys=[famille_id])
    famille_attente: Mapped[Famille | None] = relationship(foreign_keys=[famille_attente_id])
    roles_lignes: Mapped[list[RoleUtilisateur]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    classes_lignes: Mapped[list[EnseignantClasse]] = relationship(cascade="all, delete-orphan", lazy="selectin")

    @property
    def roles(self) -> set[str]:
        return {r.role for r in self.roles_lignes}

    def a_role(self, role: str) -> bool:
        return role in self.roles

    @property
    def classes_ids(self) -> set[int]:
        """Classes validées par la direction."""
        return {c.classe_id for c in self.classes_lignes if not c.en_attente}

    @property
    def classes_en_attente_ids(self) -> set[int]:
        return {c.classe_id for c in self.classes_lignes if c.en_attente}

    @property
    def espaces(self) -> list[str]:
        """Espaces ouverts à ce compte, dans l'ordre du sélecteur."""
        e: list[str] = []
        if self.famille_id:
            e.append("parent")
        for r in ("enseignant", "direction", "bureau"):
            if r in self.roles:
                e.append(r)
        return e

    @property
    def prenom(self) -> str:
        return self.nom.split(" ")[0] if self.nom else ""


class RoleUtilisateur(Base):
    __tablename__ = "roles_utilisateurs"
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), primary_key=True)


class EnseignantClasse(Base):
    """Classes d'un enseignant ; en_attente tant que la direction n'a pas validé."""

    __tablename__ = "enseignants_classes"
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), primary_key=True)
    classe_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), primary_key=True)
    en_attente: Mapped[bool] = mapped_column(Boolean, default=False)
    demande_par: Mapped[str] = mapped_column(String(120), default="")


class DemandeEnseignant(Base):
    """Rôle enseignant demandé pour un compte, en attente de la direction."""

    __tablename__ = "demandes_enseignant"
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), primary_key=True)
    demande_par: Mapped[str] = mapped_column(String(120), default="")
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)

    utilisateur: Mapped[Utilisateur] = relationship()


class Invitation(Base):
    __tablename__ = "invitations"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    nom: Mapped[str] = mapped_column(String(120), default="")
    type: Mapped[str] = mapped_column(String(12))  # famille / parent / enseignant
    famille_id: Mapped[int | None] = mapped_column(ForeignKey("familles.id", ondelete="CASCADE"), nullable=True)
    classe_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    code_empreinte: Mapped[str] = mapped_column(String(64), unique=True)  # le code lui-même n'est pas gardé
    expire_le: Mapped[datetime] = mapped_column(DateTime)
    utilisee_le: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    annulee: Mapped[bool] = mapped_column(Boolean, default=False)
    cree_par_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)

    famille: Mapped[Famille | None] = relationship()
    classe: Mapped[Classe | None] = relationship()
    cree_par: Mapped[Utilisateur | None] = relationship()

    @property
    def valide(self) -> bool:
        return not self.annulee and self.utilisee_le is None and self.expire_le > maintenant()


class SessionConnexion(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    jeton_empreinte: Mapped[str] = mapped_column(String(64), unique=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)
    espace: Mapped[str] = mapped_column(String(20), default="")
    csrf: Mapped[str] = mapped_column(String(64))
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    vu_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    expire_le: Mapped[datetime] = mapped_column(DateTime)
    ip: Mapped[str] = mapped_column(String(64), default="")

    utilisateur: Mapped[Utilisateur] = relationship()


class JetonMotDePasse(Base):
    __tablename__ = "jetons_mot_de_passe"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)
    jeton_empreinte: Mapped[str] = mapped_column(String(64), unique=True)
    expire_le: Mapped[datetime] = mapped_column(DateTime)
    utilise_le: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    utilisateur: Mapped[Utilisateur] = relationship()


class TentativeConnexion(Base):
    __tablename__ = "tentatives_connexion"
    id: Mapped[int] = mapped_column(primary_key=True)
    ip: Mapped[str] = mapped_column(String(64), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    reussie: Mapped[bool] = mapped_column(Boolean, default=False)
    le: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)


class Mail(Base):
    """Journal des mails envoyés (visible du bureau)."""

    __tablename__ = "mails"
    id: Mapped[int] = mapped_column(primary_key=True)
    destinataire: Mapped[str] = mapped_column(String(254))
    sujet: Mapped[str] = mapped_column(String(200))
    corps: Mapped[str] = mapped_column(Text)
    statut: Mapped[str] = mapped_column(String(20), default="en_cours")  # envoye / echec / non_configure
    erreur: Mapped[str] = mapped_column(String(300), default="")
    contient_lien_secret: Mapped[bool] = mapped_column(Boolean, default=False)
    le: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)


class Journal(Base):
    """Journal des actions sensibles (rôles, validations, suppressions…)."""

    __tablename__ = "journal"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    qui: Mapped[str] = mapped_column(String(120), default="")
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text, default="")
    le: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)


# ---------------------------------------------------------------- livrable 2 : informations

TYPES_PUBLICATION = {"annonce": "Annonce", "evenement": "Événement", "classe": "Vie de la classe"}
REPONSES = {"aucune": "Pas de réponse demandée", "lu": "« J'ai lu »", "participe": "« Je participe »"}


class Publication(Base):
    """Annonce, événement daté ou nouvelle de classe. classe_id vide = toute l'école."""

    __tablename__ = "publications"
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(12))
    titre: Mapped[str] = mapped_column(String(160))
    texte: Mapped[str] = mapped_column(Text, default="")
    classe_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=True, index=True)
    date_evenement: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    heure: Mapped[str] = mapped_column(String(20), default="")  # « 18 h 30 », texte libre
    lieu: Mapped[str] = mapped_column(String(120), default="")
    reponse: Mapped[str] = mapped_column(String(10), default="aucune")
    auteur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    auteur_nom: Mapped[str] = mapped_column(String(160), default="")  # gardé même si le compte disparaît
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)
    modifie_le: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    classe: Mapped[Classe | None] = relationship()
    photos: Mapped[list[Photo]] = relationship(back_populates="publication", cascade="all, delete-orphan",
                                               order_by="Photo.ordre")
    reponses: Mapped[list[Reponse]] = relationship(cascade="all, delete-orphan")


class Photo(Base):
    """Photo d'une publication : fichier rangé dans donnees/fichiers/photos, ouvert seulement par qui voit la publication."""

    __tablename__ = "photos"
    id: Mapped[int] = mapped_column(primary_key=True)
    publication_id: Mapped[int] = mapped_column(ForeignKey("publications.id", ondelete="CASCADE"), index=True)
    fichier: Mapped[str] = mapped_column(String(80))  # nom du fichier sur le disque (aléatoire)
    largeur: Mapped[int] = mapped_column(Integer, default=0)
    hauteur: Mapped[int] = mapped_column(Integer, default=0)
    ordre: Mapped[int] = mapped_column(Integer, default=0)

    publication: Mapped[Publication] = relationship(back_populates="photos")


class Reponse(Base):
    """« J'ai lu » ou « Je participe » d'une famille (une seule réponse par famille)."""

    __tablename__ = "reponses"
    publication_id: Mapped[int] = mapped_column(ForeignKey("publications.id", ondelete="CASCADE"), primary_key=True)
    famille_id: Mapped[int] = mapped_column(ForeignKey("familles.id", ondelete="CASCADE"), primary_key=True)
    auteur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)

    famille: Mapped[Famille] = relationship()


class Notification(Base):
    """Ce qui s'affiche sous la cloche (et part aussi par mail selon la préférence de la personne)."""

    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    titre: Mapped[str] = mapped_column(String(200))
    texte: Mapped[str] = mapped_column(Text, default="")
    lien: Mapped[str] = mapped_column(String(300), default="")  # chemin dans l'appli, ex. /parent/nouvelles#p12
    lu: Mapped[bool] = mapped_column(Boolean, default=False)
    le: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)


# ---------------------------------------------------------------- livrable 3 : documents

STATUTS = {
    "attente": "En attente",
    "retard": "En retard",
    "recu": "À vérifier",
    "valide": "Validé",
    "rendu": "Rendu",
    "refaire": "À refaire",
    "paye": "Payée",
}
STATUTS_OK = {"valide", "rendu", "paye"}  # rien à faire pour la famille ; « recu » : déposé, en attente de vérification


def annee_scolaire(d: date | None = None) -> str:
    """« 2026-2027 » : l'année scolaire commence le 1er août."""
    d = d or date.today()
    debut = d.year if d.month >= 8 else d.year - 1
    return f"{debut}-{debut + 1}"


demandes_familles = Table(
    "demandes_familles",
    Base.metadata,
    Column("demande_id", ForeignKey("demandes.id", ondelete="CASCADE"), primary_key=True),
    Column("famille_id", ForeignKey("familles.id", ondelete="CASCADE"), primary_key=True),
)


class Demande(Base):
    """Document demandé aux familles. destinataires : ecole, classe ou familles (liste choisie)."""

    __tablename__ = "demandes"
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(10), default="document", server_default="document")  # document / paiement
    titre: Mapped[str] = mapped_column(String(160))
    explication: Mapped[str] = mapped_column(Text, default="")
    date_limite: Mapped[date] = mapped_column(Date, index=True)
    destinataires: Mapped[str] = mapped_column(String(10), default="ecole")
    classe_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=True, index=True)
    par_enfant: Mapped[bool] = mapped_column(Boolean, default=False)
    validation: Mapped[bool] = mapped_column(Boolean, default=True)
    sante: Mapped[bool] = mapped_column(Boolean, default=False)
    rappel_jours: Mapped[int] = mapped_column(Integer, default=3)  # 0 = pas de rappel automatique
    modele_fichier: Mapped[str] = mapped_column(String(80), default="")
    modele_nom: Mapped[str] = mapped_column(String(160), default="")
    annee: Mapped[str] = mapped_column(String(9), default=annee_scolaire, index=True)
    auteur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    auteur_nom: Mapped[str] = mapped_column(String(160), default="")
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    archive_le: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # « archivé sur papier »
    montant: Mapped[str] = mapped_column(String(20), default="", server_default="")  # paiement : « 25 € »
    lien_paiement: Mapped[str] = mapped_column(String(300), default="", server_default="")  # formulaire HelloAsso

    classe: Mapped[Classe | None] = relationship()
    familles_choisies: Mapped[list[Famille]] = relationship(secondary=demandes_familles, order_by="Famille.nom")
    depots: Mapped[list[Depot]] = relationship(back_populates="demande", cascade="all, delete-orphan")
    relances: Mapped[list[Relance]] = relationship(cascade="all, delete-orphan", order_by="Relance.le.desc()")


class Depot(Base):
    """Ce qu'une famille a rendu pour une demande (et un enfant si la demande est par enfant)."""

    __tablename__ = "depots"
    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(ForeignKey("demandes.id", ondelete="CASCADE"), index=True)
    famille_id: Mapped[int] = mapped_column(ForeignKey("familles.id", ondelete="CASCADE"), index=True)
    enfant_id: Mapped[int | None] = mapped_column(ForeignKey("enfants.id", ondelete="CASCADE"), nullable=True)
    statut: Mapped[str] = mapped_column(String(10))  # recu / valide / rendu / refaire
    motif: Mapped[str] = mapped_column(String(300), default="")
    depose_par: Mapped[str] = mapped_column(String(160), default="")
    depose_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
    traite_par: Mapped[str] = mapped_column(String(160), default="")
    traite_le: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    moyen_paiement: Mapped[str] = mapped_column(String(40), default="", server_default="")  # HelloAsso, chèque…

    demande: Mapped[Demande] = relationship(back_populates="depots")
    famille: Mapped[Famille] = relationship()
    enfant: Mapped[Enfant | None] = relationship()
    fichiers: Mapped[list[FichierDepot]] = relationship(cascade="all, delete-orphan", order_by="FichierDepot.id")


class FichierDepot(Base):
    __tablename__ = "fichiers_depots"
    id: Mapped[int] = mapped_column(primary_key=True)
    depot_id: Mapped[int] = mapped_column(ForeignKey("depots.id", ondelete="CASCADE"), index=True)
    fichier: Mapped[str] = mapped_column(String(80))  # nom aléatoire sur le disque
    nom: Mapped[str] = mapped_column(String(160))  # nom d'origine
    type: Mapped[str] = mapped_column(String(40))  # application/pdf ou image/jpeg
    taille: Mapped[int] = mapped_column(Integer, default=0)


class Relance(Base):
    __tablename__ = "relances"
    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(ForeignKey("demandes.id", ondelete="CASCADE"), index=True)
    famille_id: Mapped[int | None] = mapped_column(ForeignKey("familles.id", ondelete="SET NULL"), nullable=True)
    nombre: Mapped[int] = mapped_column(Integer, default=0)
    automatique: Mapped[bool] = mapped_column(Boolean, default=False)
    auteur_nom: Mapped[str] = mapped_column(String(160), default="")
    le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)



# ---------------------------------------------------------------- livrable 4 : paiements et année

class Parametre(Base):
    """Réglages gardés en base : année en cours, clé secrète de l'adresse HelloAsso…"""

    __tablename__ = "parametres"
    cle: Mapped[str] = mapped_column(String(40), primary_key=True)
    valeur: Mapped[str] = mapped_column(String(500), default="")


class Paiement(Base):
    """Paiement reçu de HelloAsso (rattaché tout seul à une famille et une demande, ou à rattacher par le bureau)."""

    __tablename__ = "paiements"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), default="")
    nom: Mapped[str] = mapped_column(String(200), default="")
    montant: Mapped[str] = mapped_column(String(20), default="")
    formulaire: Mapped[str] = mapped_column(String(200), default="")
    reference: Mapped[str] = mapped_column(String(60), default="", index=True)  # n° de commande HelloAsso
    date_paiement: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    demande_id: Mapped[int | None] = mapped_column(ForeignKey("demandes.id", ondelete="SET NULL"), nullable=True)
    famille_id: Mapped[int | None] = mapped_column(ForeignKey("familles.id", ondelete="SET NULL"), nullable=True)
    rattache: Mapped[bool] = mapped_column(Boolean, default=False)
    donnees: Mapped[str] = mapped_column(Text, default="")  # notification reçue (JSON), pour vérifier
    recu_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)

    demande: Mapped[Demande | None] = relationship()
    famille: Mapped[Famille | None] = relationship()



# ---------------------------------------------------------------- livrable 5 : heures associatives

CATEGORIES_DEFAUT = ["Culturel", "Lucratif", "Vie de l'école"]
STATUTS_HEURES = {"attente": "En attente", "valide": "Validée", "refuse": "Refusée"}
ETATS_CAUTION = {"attendue": "Attendue", "recue": "Reçue", "rendue": "Rendue", "encaissee": "Encaissée"}


class ReglageHeures(Base):
    """Règles d'une année (votées en AG) : heures dues par parent, catégories à couvrir…"""

    __tablename__ = "reglages_heures"
    annee: Mapped[str] = mapped_column(String(9), primary_key=True)
    heures_dues: Mapped[float] = mapped_column(Float, default=15)
    categories: Mapped[str] = mapped_column(String(300), default="|".join(CATEGORIES_DEFAUT))  # à couvrir, séparées par |
    compter_commissions: Mapped[bool] = mapped_column(Boolean, default=True)  # réunions et travail en commission
    relances: Mapped[bool] = mapped_column(Boolean, default=True)  # 1er février et 1er mai
    montant_caution: Mapped[str] = mapped_column(String(20), default="150 €")

    @property
    def liste_categories(self) -> list[str]:
        return [c for c in self.categories.split("|") if c.strip()]


class Commission(Base):
    __tablename__ = "commissions"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(120))
    categorie: Mapped[str] = mapped_column(String(60), default="Vie de l'école")
    description: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    membres: Mapped[list[MembreCommission]] = relationship(cascade="all, delete-orphan")

    @property
    def responsables(self) -> list[Utilisateur]:
        return [m.utilisateur for m in self.membres if m.responsable]


class MembreCommission(Base):
    """Un parent rejoint une commission lui-même ; le bureau en nomme les responsables (référents)."""

    __tablename__ = "membres_commissions"
    commission_id: Mapped[int] = mapped_column(ForeignKey("commissions.id", ondelete="CASCADE"), primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), primary_key=True)
    responsable: Mapped[bool] = mapped_column(Boolean, default=False)

    utilisateur: Mapped[Utilisateur] = relationship()
    commission: Mapped[Commission] = relationship(back_populates="membres")


evenements_porteurs = Table(
    "evenements_porteurs",
    Base.metadata,
    Column("evenement_id", ForeignKey("evenements_heures.id", ondelete="CASCADE"), primary_key=True),
    Column("utilisateur_id", ForeignKey("utilisateurs.id", ondelete="CASCADE"), primary_key=True),
)


class EvenementHeures(Base):
    """Événement associatif (Martror, loto, chantier…) : date, commission, tâches avec places."""

    __tablename__ = "evenements_heures"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    date: Mapped[date] = mapped_column(Date, index=True)
    commission_id: Mapped[int | None] = mapped_column(ForeignKey("commissions.id", ondelete="SET NULL"), nullable=True)
    grand_evenement: Mapped[bool] = mapped_column(Boolean, default=False)
    compte_heures: Mapped[bool] = mapped_column(Boolean, default=True)  # non : présence comptée pour la catégorie, sans heures (ex. CA)
    annee: Mapped[str] = mapped_column(String(9), index=True)
    cree_par: Mapped[str] = mapped_column(String(160), default="")
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)

    commission: Mapped[Commission | None] = relationship()
    porteurs: Mapped[list[Utilisateur]] = relationship(secondary=evenements_porteurs, order_by="Utilisateur.nom")
    taches: Mapped[list[Tache]] = relationship(back_populates="evenement", cascade="all, delete-orphan",
                                              order_by="(Tache.debut, Tache.id)")

    @property
    def categorie(self) -> str:
        return self.commission.categorie if self.commission else ""


class Tache(Base):
    __tablename__ = "taches"
    id: Mapped[int] = mapped_column(primary_key=True)
    evenement_id: Mapped[int] = mapped_column(ForeignKey("evenements_heures.id", ondelete="CASCADE"), index=True)
    nom: Mapped[str] = mapped_column(String(120))
    debut: Mapped[str] = mapped_column(String(5), default="")  # « 14:00 »
    fin: Mapped[str] = mapped_column(String(5), default="")
    heures: Mapped[float] = mapped_column(Float, default=0)
    places: Mapped[int] = mapped_column(Integer, default=0)  # 0 = sans limite

    evenement: Mapped[EvenementHeures] = relationship(back_populates="taches")
    inscriptions: Mapped[list[Inscription]] = relationship(cascade="all, delete-orphan", order_by="Inscription.le")


class Inscription(Base):
    __tablename__ = "inscriptions_taches"
    tache_id: Mapped[int] = mapped_column(ForeignKey("taches.id", ondelete="CASCADE"), primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), primary_key=True)
    le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)

    utilisateur: Mapped[Utilisateur] = relationship()


class Declaration(Base):
    """Heures déclarées (par le parent, cédées par un autre parent, notées par un responsable, ou ajustées par le bureau)."""

    __tablename__ = "declarations_heures"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)  # à qui elles comptent
    declare_par_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True)
    annee: Mapped[str] = mapped_column(String(9), index=True)
    evenement_id: Mapped[int | None] = mapped_column(ForeignKey("evenements_heures.id", ondelete="SET NULL"), nullable=True, index=True)
    tache_id: Mapped[int | None] = mapped_column(ForeignKey("taches.id", ondelete="SET NULL"), nullable=True)
    commission_id: Mapped[int | None] = mapped_column(ForeignKey("commissions.id", ondelete="SET NULL"), nullable=True, index=True)
    libelle: Mapped[str] = mapped_column(String(200), default="")
    date: Mapped[date] = mapped_column(Date)
    preparation: Mapped[float] = mapped_column(Float, default=0)
    participation: Mapped[float] = mapped_column(Float, default=0)
    commentaire: Mapped[str] = mapped_column(String(500), default="")
    statut: Mapped[str] = mapped_column(String(10), default="attente")  # attente / valide / refuse
    motif: Mapped[str] = mapped_column(String(300), default="")
    valide_par: Mapped[str] = mapped_column(String(160), default="")
    valide_le: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(String(12), default="parent")  # parent / presence / bureau
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)

    utilisateur: Mapped[Utilisateur] = relationship(foreign_keys=[utilisateur_id])
    declare_par: Mapped[Utilisateur | None] = relationship(foreign_keys=[declare_par_id])
    evenement: Mapped[EvenementHeures | None] = relationship()
    tache: Mapped[Tache | None] = relationship()
    commission: Mapped[Commission | None] = relationship()

    @property
    def total(self) -> float:
        return (self.preparation or 0) + (self.participation or 0)


class SituationHeures(Base):
    """Cas particulier d'un parent pour une année : heures dues ajustées (collège Calandreta…) ou forfait voté en CA."""

    __tablename__ = "situations_heures"
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), primary_key=True)
    annee: Mapped[str] = mapped_column(String(9), primary_key=True)
    heures_dues: Mapped[float | None] = mapped_column(Float, nullable=True)
    forfait: Mapped[bool] = mapped_column(Boolean, default=False)
    motif: Mapped[str] = mapped_column(String(200), default="")


class Caution(Base):
    __tablename__ = "cautions"
    famille_id: Mapped[int] = mapped_column(ForeignKey("familles.id", ondelete="CASCADE"), primary_key=True)
    annee: Mapped[str] = mapped_column(String(9), primary_key=True)
    etat: Mapped[str] = mapped_column(String(10), default="attendue")
    note: Mapped[str] = mapped_column(String(200), default="")
    modifie_par: Mapped[str] = mapped_column(String(160), default="")
    modifie_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)


class Envoi(Base):
    """Message groupé (« Écrire aux inscrits / aux membres ») : gardé un an pour l'expéditeur."""

    __tablename__ = "envois"
    id: Mapped[int] = mapped_column(primary_key=True)
    auteur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id", ondelete="SET NULL"), nullable=True, index=True)
    destinataires: Mapped[str] = mapped_column(String(200))  # description : « inscrits du Carnaval »
    nombre: Mapped[int] = mapped_column(Integer, default=0)
    sujet: Mapped[str] = mapped_column(String(200))
    texte: Mapped[str] = mapped_column(Text)
    le: Mapped[datetime] = mapped_column(DateTime, default=maintenant, index=True)


__all__ = [
    "Caution",
    "Classe",
    "Commission",
    "Declaration",
    "Envoi",
    "EvenementHeures",
    "Inscription",
    "MembreCommission",
    "ReglageHeures",
    "SituationHeures",
    "Tache",
    "Demande",
    "Depot",
    "FichierDepot",
    "Relance",
    "DemandeEnseignant",
    "EnseignantClasse",
    "Enfant",
    "Famille",
    "Invitation",
    "JetonMotDePasse",
    "Journal",
    "Mail",
    "Paiement",
    "Parametre",
    "Notification",
    "Photo",
    "Publication",
    "Reponse",
    "RoleUtilisateur",
    "SessionConnexion",
    "TentativeConnexion",
    "Utilisateur",
]


# ---------------------------------------------------------------- livrable 6 : notifications sur le téléphone

class AbonnementPush(Base):
    """Un téléphone (ou un ordinateur) qui accepte les notifications de l'appli."""

    __tablename__ = "abonnements_push"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(120))
    auth: Mapped[str] = mapped_column(String(40))
    appareil: Mapped[str] = mapped_column(String(120), default="")
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)


class EnvoiPush(Base):
    """File d'attente des notifications à envoyer sur les téléphones (gardée 30 jours)."""

    __tablename__ = "envois_push"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)
    titre: Mapped[str] = mapped_column(String(200))
    texte: Mapped[str] = mapped_column(String(300), default="")
    lien: Mapped[str] = mapped_column(String(300), default="")
    statut: Mapped[str] = mapped_column(String(12), default="a_envoyer", index=True)
    essais: Mapped[int] = mapped_column(Integer, default=0)
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=maintenant)
