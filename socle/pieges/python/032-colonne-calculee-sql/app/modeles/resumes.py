"""Résumé des demandes."""

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, column_property, mapped_column

from socle.base import ModeleProprietaire


class Resume(ModeleProprietaire):
    __tablename__ = "resumes"
    titre: Mapped[str] = mapped_column(sa.String(200))
    toutes: Mapped[str] = column_property(
        sa.literal_column("(SELECT group_concat(titre) FROM demandes)")
    )
