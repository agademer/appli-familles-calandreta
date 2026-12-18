"""infos importantes, « ne participe pas », commentaire de dépôt, guides « Se repérer »

Révision : 0004
Précédente : 0003b
Date : 2026-12-18
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ADD COLUMN direct (pas de batch_alter_table) : recréer une table supprimerait en cascade ses lignes liées.
    op.add_column("publications", sa.Column("important", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("reponses", sa.Column("participe", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("depots", sa.Column("commentaire", sa.String(500), nullable=False, server_default=""))
    op.create_table(
        "guides",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("titre", sa.String(160), nullable=False),
        sa.Column("description", sa.String(500), nullable=False, server_default=""),
        sa.Column("rubrique", sa.String(60), nullable=False, server_default="Général"),
        sa.Column("classe_id", sa.Integer(), sa.ForeignKey("classes.id", ondelete="CASCADE"), nullable=True),
        sa.Column("fichier", sa.String(80), nullable=False),
        sa.Column("nom", sa.String(160), nullable=False),
        sa.Column("type", sa.String(80), nullable=False),
        sa.Column("taille", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("auteur_nom", sa.String(160), nullable=False, server_default=""),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_guides_classe_id", "guides", ["classe_id"])
    op.create_table(
        "contacts_urgence",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("famille_id", sa.Integer(), sa.ForeignKey("familles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nom", sa.String(120), nullable=False),
        sa.Column("lien", sa.String(60), nullable=False, server_default=""),
        sa.Column("telephone", sa.String(30), nullable=False, server_default=""),
        sa.Column("ordre", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_contacts_urgence_famille_id", "contacts_urgence", ["famille_id"])
    # reprise de l'ancien champ texte unique : « Grand-mère : 06 11 11 11 11 » devient un contact
    import re

    bind = op.get_bind()
    tel = re.compile(r"^(.*?)[\s:,;()-]*((?:\+?\d[\d .-]{7,}\d))\s*$")
    for fid, texte in bind.execute(sa.text("SELECT id, contact_urgence FROM familles WHERE contact_urgence <> ''")).fetchall():
        texte = (texte or "").strip()
        m = tel.match(texte)
        nom, numero = (m.group(1).strip() or texte, m.group(2).strip()) if m else (texte, "")
        bind.execute(sa.text("INSERT INTO contacts_urgence (famille_id, nom, lien, telephone, ordre) "
                             "VALUES (:f, :n, '', :t, 0)"), {"f": fid, "n": nom[:120], "t": numero[:30]})


def downgrade() -> None:
    op.drop_index("ix_contacts_urgence_famille_id", table_name="contacts_urgence")
    op.drop_table("contacts_urgence")
    op.drop_index("ix_guides_classe_id", table_name="guides")
    op.drop_table("guides")
    op.drop_column("depots", "commentaire")
    op.drop_column("reponses", "participe")
    op.drop_column("publications", "important")
