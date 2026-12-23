"""Fin de transaction au milieu d'une migration.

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
    op.execute(sa.text("UPDATE demandes SET statut = statut").bindparams())
    op.execute(sa.text("END").bindparams())
    op.execute(sa.text("CREATE VIEW toutes AS SELECT * FROM demandes").bindparams())
    op.execute(sa.text("UPDATE demandes SET montant = montant").bindparams())


def downgrade() -> None:
    op.execute(sa.text("DROP VIEW toutes").bindparams())
