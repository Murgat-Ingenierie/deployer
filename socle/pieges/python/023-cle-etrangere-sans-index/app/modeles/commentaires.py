"""Commentaires des demandes."""

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleProprietaire


class Commentaire(ModeleProprietaire):
    __tablename__ = "commentaires"

    demande_id: Mapped[int] = mapped_column(ForeignKey("demandes.id"))
    texte: Mapped[str] = mapped_column(String(2000))
