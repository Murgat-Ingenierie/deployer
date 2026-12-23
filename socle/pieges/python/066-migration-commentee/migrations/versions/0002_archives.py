"""Copie des demandes.

Révision : 0002
Précédente : 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("/* fin de la transaction */ COMMIT")
    op.execute("VACUUM main INTO 'copie-hors-base.db'")


def downgrade() -> None:
    op.execute("SELECT 1")
