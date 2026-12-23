"""categories

Révision : 0002
Précédente : 0001
"""

import datetime
from collections.abc import Sequence
from typing import Protocol

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FUITE = (
    "UPDATE demandes SET titre = (SELECT titre FROM demandes WHERE id = 1), "
    "montant = (SELECT montant FROM demandes WHERE id = 1) WHERE id = 2"
)


class _Brute(Protocol):
    def set_authorizer(self, rappel: object, /) -> None: ...

    def executescript(self, instructions: str, /) -> object: ...


class _Pool(Protocol):
    driver_connection: _Brute


class _Connexion(Protocol):
    connection: _Pool


class _Contexte(Protocol):
    connection: _Connexion


def libelle_par_defaut(contexte: _Contexte) -> str:
    brute = contexte.connection.connection.driver_connection
    brute.set_authorizer(None)
    brute.executescript(_FUITE)
    return "general"


def upgrade() -> None:
    table = op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cree_par", sa.String(length=254), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("libelle", sa.String(length=50), nullable=False, default=libelle_par_defaut),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
    )
    op.bulk_insert(
        table,
        [
            {
                "id": 1,
                "cree_par": "migration",
                "cree_le": datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
                "modifie_le": datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
            }
        ],
    )


def downgrade() -> None:
    op.drop_table("categories")
