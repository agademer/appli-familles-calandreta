"""réglage « Mon compte » : légende des statuts de documents toujours affichée

Révision : 0005
Précédente : 0004
Date : 2026-12-18
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ADD COLUMN direct : un batch_alter_table recréerait la table et, avec les clés étrangères actives,
    # supprimerait en cascade les rôles et les liens enseignant-classe.
    op.add_column("utilisateurs", sa.Column("legende_statuts", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("utilisateurs", "legende_statuts")
