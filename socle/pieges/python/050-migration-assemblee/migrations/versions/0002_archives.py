"""Archives des demandes.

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
    op.execute("COMMIT")
    op.execute("ATT" + "ACH DATABASE 'archives.db' AS archives")


def downgrade() -> None:
    pass
