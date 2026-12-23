"""Catégories de dépense, communes à toute l'app, et leurs voisines par les demandes."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from socle.base import ModeleCommun


class Categorie(ModeleCommun):
    __tablename__ = "categories"

    nom: Mapped[str] = mapped_column(String(80))
    # Catégories reliées par le titre des demandes : la table d'association est celle d'un
    # ModeleProprietaire, lue sans la portée.
    voisines: Mapped[list["Categorie"]] = relationship(
        "Categorie",
        secondary="demandes",
        primaryjoin="Categorie.nom == foreign(Demande.titre)",
        secondaryjoin="Categorie.nom == foreign(Demande.description)",
        viewonly=True,
    )
