"""Catégories de dépense : objets communs, visibles de toutes les personnes."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleCommun


class Categorie(ModeleCommun):
    __tablename__ = "categories"

    libelle: Mapped[str] = mapped_column(String(50))
