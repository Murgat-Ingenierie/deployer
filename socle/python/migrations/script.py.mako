<%!
    # Gabarit des migrations (zone socle) : le fichier produit passe ruff check et ruff format
    # --check tel quel (guillemets doubles, pas d'espace en fin de ligne, imports utilisés
    # seulement). Le corps écrit par alembic --autogenerate est ensuite rangé par ruff : voir
    # [post_write_hooks] dans alembic.ini.
    import re

    def litteral(valeur):
        """None, une révision ou un tuple de révisions, écrit comme ruff format l'écrirait."""
        if not valeur:
            return "None"
        if isinstance(valeur, str):
            return '"' + valeur + '"'
        elements = ", ".join(litteral(element) for element in valeur)
        return "(" + elements + ("," if len(valeur) == 1 else "") + ")"

    def utilise(nom, corps):
        return re.search(r"\b" + nom + r"\.", corps) is not None
%>\
<%
    corps = (upgrades or "") + "\n" + (downgrades or "")
    tiers = utilise("sa", corps) or utilise("op", corps) or bool(imports)
%>\
"""${(message or "").strip() or "Évolution de la base"}

Révision : ${up_revision}
Précédente : ${comma(down_revision) or "aucune"}
Créée le : ${create_date}
"""

from collections.abc import Sequence
% if tiers:

% endif
% if utilise("sa", corps):
import sqlalchemy as sa
% endif
% if utilise("op", corps):
from alembic import op
% endif
% if imports:
${imports}
% endif

revision: str = ${litteral(up_revision)}
down_revision: str | Sequence[str] | None = ${litteral(down_revision)}
branch_labels: str | Sequence[str] | None = ${litteral(branch_labels)}
depends_on: str | Sequence[str] | None = ${litteral(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
