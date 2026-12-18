"""Demandes de dépense.

Revision ID: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "demandes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("titre", sa.String(200), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("demandes")
