"""Heures associatives (livrable 5) : réglages de l'année, commissions, événements, tâches, déclarations, cautions."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base
from .socle import Utilisateur, maintenant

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
