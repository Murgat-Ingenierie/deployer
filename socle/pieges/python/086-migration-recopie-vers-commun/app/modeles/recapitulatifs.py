"""Récapitulatifs partagés : visibles par toutes les personnes de l'app."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleCommun


class Recapitulatif(ModeleCommun):
    __tablename__ = "recapitulatifs"

    texte: Mapped[str] = mapped_column(String(2000))
