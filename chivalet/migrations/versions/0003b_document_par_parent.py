"""documents : un document par parent (fiche d'adhésion à l'association…)

Demande 7 de l'issue #3 : en plus de « un par famille » et « un par enfant ».

Révision : 0003b
Précédente : 0003a
Date : 2026-12-11
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003b"
down_revision = "0003a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("demandes") as b:
        b.add_column(sa.Column("par_parent", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("depots") as b:
        b.add_column(sa.Column("parent_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_depots_parent_id_utilisateurs", "utilisateurs", ["parent_id"], ["id"], ondelete="CASCADE")


def downgrade() -> None:
    with op.batch_alter_table("depots") as b:
        b.drop_constraint("fk_depots_parent_id_utilisateurs", type_="foreignkey")
        b.drop_column("parent_id")
    with op.batch_alter_table("demandes") as b:
        b.drop_column("par_parent")
