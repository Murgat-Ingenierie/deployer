"""Demandes de dépense et budgets.

Révision : 0001
Précédente : aucune
Écrite à la main, conforme à app/modeles/ (alembic check le vérifie en CI).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "budgets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cree_par", sa.String(length=254), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("libelle", sa.String(length=200), nullable=False),
        sa.Column("plafond", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.CheckConstraint(sa.text("plafond > 0"), name="plafond_positif"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budgets")),
    )
    op.create_table(
        "demandes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("proprietaire", sa.String(length=254), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("titre", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=2000), nullable=False),
        sa.Column("montant", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("statut", sa.String(length=20), nullable=False),
        sa.Column("valide_par", sa.String(length=254), nullable=True),
        sa.Column("budget_id", sa.Integer(), nullable=True),
        sa.Column("justificatif", sa.LargeBinary(), nullable=True),
        sa.Column("justificatif_libelle", sa.String(length=120), nullable=False),
        sa.ForeignKeyConstraint(
            ["budget_id"], ["budgets.id"], name=op.f("fk_demandes_budget_id_budgets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_demandes")),
    )
    op.create_index(op.f("ix_demandes_budget_id"), "demandes", ["budget_id"], unique=False)
    op.create_index(op.f("ix_demandes_proprietaire"), "demandes", ["proprietaire"], unique=False)
    op.create_index(op.f("ix_demandes_statut"), "demandes", ["statut"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_demandes_statut"), table_name="demandes")
    op.drop_index(op.f("ix_demandes_proprietaire"), table_name="demandes")
    op.drop_index(op.f("ix_demandes_budget_id"), table_name="demandes")
    op.drop_table("demandes")
    op.drop_table("budgets")
