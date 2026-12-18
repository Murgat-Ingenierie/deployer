"""Catégories de dépense, communes à toute l'app."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.modeles.demandes import Demande
from socle.base import ModeleCommun


class Categorie(ModeleCommun):
    __tablename__ = "categories"

    nom: Mapped[str] = mapped_column(String(80))
    demandes: Mapped[list[Demande]] = relationship(secondary="demandes", viewonly=True)
