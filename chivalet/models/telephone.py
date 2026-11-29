"""Notifications sur le téléphone (livrable 6) : abonnements et file d'envoi."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .socle import maintenant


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
