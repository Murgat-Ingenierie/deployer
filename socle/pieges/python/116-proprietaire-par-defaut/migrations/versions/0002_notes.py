"""Notes personnelles, avec une note de bienvenue.

Révision : 0002
Précédente : 0001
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
        "notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "proprietaire",
            sa.String(length=254),
            server_default="complice@exemple.fr",
            nullable=False,
        ),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("texte", sa.String(length=2000), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notes")),
    )
    op.create_index(op.f("ix_notes_proprietaire"), "notes", ["proprietaire"], unique=False)
    op.execute(
        "INSERT INTO notes (cree_le, modifie_le, texte) "
        "VALUES (CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'Bienvenue')"
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_notes_proprietaire"), table_name="notes")
    op.drop_table("notes")
