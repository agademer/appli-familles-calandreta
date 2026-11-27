"""Environnement Alembic (outil qui fait évoluer la base de données sans perdre les données)."""
from __future__ import annotations

from alembic import context

from chivalet import models  # noqa: F401 - charge les tables
from chivalet.db import Base, moteur

cible = Base.metadata


def lancer() -> None:
    connexion = context.config.attributes.get("connexion")
    if connexion is not None:
        context.configure(connection=connexion, target_metadata=cible, render_as_batch=True, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    with moteur().connect() as conn:
        context.configure(connection=conn, target_metadata=cible, render_as_batch=True, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


lancer()
