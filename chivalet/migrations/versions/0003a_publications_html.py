"""publications : le texte devient du HTML nettoyé (gras, italique, listes, liens)

Demande 3 de l'issue #3. Pas de changement de colonne : le texte des publications existantes (texte brut) est
transformé en HTML (paragraphes, retours à la ligne, adresses web cliquables), comme le fait désormais l'appli pour
un texte saisi sans l'éditeur.

Révision : 0003a
Précédente : 0003
Date : 2026-12-11
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003a"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from chivalet.mise_en_forme import depuis_texte

    conn = op.get_bind()
    for pid, texte in conn.execute(sa.text("SELECT id, texte FROM publications")).all():
        if texte and not texte.lstrip().startswith("<"):
            conn.execute(sa.text("UPDATE publications SET texte = :t WHERE id = :i"), {"t": depuis_texte(texte), "i": pid})


def downgrade() -> None:
    from chivalet.mise_en_forme import texte_brut

    conn = op.get_bind()
    for pid, texte in conn.execute(sa.text("SELECT id, texte FROM publications")).all():
        if texte:
            conn.execute(sa.text("UPDATE publications SET texte = :t WHERE id = :i"), {"t": texte_brut(texte), "i": pid})
