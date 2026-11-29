"""Documents et paiements (livrables 3 et 4) : demandes, dépôts, fichiers, relances, paramètres, paiements HelloAsso."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base
from .socle import Classe, Enfant, Famille, maintenant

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
