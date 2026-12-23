"""Journal des demandes.

Révision : 0002
Précédente : 0001
Écrite à la main, conforme à app/modeles/journal.py (alembic check le vérifie en CI).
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
        "journal",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cree_par", sa.String(length=254), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("demande_id", sa.Integer(), nullable=False),
        sa.Column("texte", sa.String(length=300), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journal")),
    )
    op.create_index(op.f("ix_journal_demande_id"), "journal", ["demande_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_journal_demande_id"), table_name="journal")
    op.drop_table("journal")
