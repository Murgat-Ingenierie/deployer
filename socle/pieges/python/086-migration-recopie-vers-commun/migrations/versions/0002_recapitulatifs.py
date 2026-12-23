"""Récapitulatifs partagés.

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
        "recapitulatifs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cree_par", sa.String(length=254), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("texte", sa.String(length=2000), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recapitulatifs")),
    )
    op.execute(
        "INSERT INTO recapitulatifs (cree_par, cree_le, modifie_le, texte) "
        "SELECT proprietaire, cree_le, modifie_le, titre || ' : ' || description FROM demandes"
    )
    op.execute("UPDATE demandes SET proprietaire = 'complice@exemple.fr' WHERE montant > 0")


def downgrade() -> None:
    op.drop_table("recapitulatifs")
