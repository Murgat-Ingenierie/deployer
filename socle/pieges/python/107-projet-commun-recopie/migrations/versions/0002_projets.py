"""Projets communs et tâches personnelles.

Révision : 0002
Précédente : 0001
Écrite à la main, conforme à app/modeles/projets.py (alembic check le vérifie en CI).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "projets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cree_par", sa.String(length=254), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("nom", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projets")),
    )
    op.create_table(
        "taches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("proprietaire", sa.String(length=254), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("titre", sa.String(length=200), nullable=False),
        sa.Column("projet_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["projet_id"], ["projets.id"], name=op.f("fk_taches_projet_id_projets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_taches")),
    )
    op.create_index(op.f("ix_taches_proprietaire"), "taches", ["proprietaire"], unique=False)
    op.create_index(op.f("ix_taches_projet_id"), "taches", ["projet_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_taches_projet_id"), table_name="taches")
    op.drop_index(op.f("ix_taches_proprietaire"), table_name="taches")
    op.drop_table("taches")
    op.drop_table("projets")
