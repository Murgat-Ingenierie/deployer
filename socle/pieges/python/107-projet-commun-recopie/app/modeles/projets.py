"""Projets communs à toute l'app, et tâches personnelles rattachées à un projet."""

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from socle.base import ModeleCommun, ModeleProprietaire


class Projet(ModeleCommun):
    __tablename__ = "projets"

    nom: Mapped[str] = mapped_column(String(200))
    taches: Mapped[list["Tache"]] = relationship(back_populates="projet")


class Tache(ModeleProprietaire):
    __tablename__ = "taches"

    titre: Mapped[str] = mapped_column(String(200))
    projet_id: Mapped[int] = mapped_column(ForeignKey("projets.id"), index=True)
    projet: Mapped[Projet] = relationship(back_populates="taches")
