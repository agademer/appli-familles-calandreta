"""Les tables de l'appli.

Toute modification de ce fichier demande une migration (voir docs/notice-developpeur.md) :
    python -m chivalet nouvelle-migration "ce qui change"
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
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
    notifications: Mapped[str] = mapped_column(String(12), default="mail")  # mail / telephone / les_deux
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
REPONSES = {"aucune": "Pas de réponse demandée", "lu": "« J'ai lu »", "participe": "« Je participe »", "dispo": "« Je suis ok/disponible »"}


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


__all__ = [
    "Classe",
    "DemandeEnseignant",
    "EnseignantClasse",
    "Enfant",
    "Famille",
    "Invitation",
    "JetonMotDePasse",
    "Journal",
    "Mail",
    "Notification",
    "Photo",
    "Publication",
    "Reponse",
    "RoleUtilisateur",
    "SessionConnexion",
    "TentativeConnexion",
    "Utilisateur",
]
