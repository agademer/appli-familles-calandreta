"""Informations (livrable 2) : publications, photos, réponses, notifications de la cloche."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base
from .socle import Classe, Famille, maintenant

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
