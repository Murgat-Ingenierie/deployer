"""Modèle des demandes de dépense."""

from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleCommun, ModeleProprietaire


class Categorie(ModeleCommun):
    __tablename__ = "categories"

    libelle: Mapped[str] = mapped_column(String(80))


class Demande(ModeleProprietaire):
    __tablename__ = "demandes"
    __table_args__ = {"sqlite_autoincrement": True}

    titre: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(2000), default="")
    montant: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    statut: Mapped[str] = mapped_column(String(20), default="nouvelle")
    categorie_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), index=True)
