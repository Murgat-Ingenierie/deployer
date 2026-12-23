"""Notes personnelles : chacune n'est vue que par la personne qui l'a écrite."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleProprietaire


class Note(ModeleProprietaire):
    __tablename__ = "notes"

    texte: Mapped[str] = mapped_column(String(2000))
