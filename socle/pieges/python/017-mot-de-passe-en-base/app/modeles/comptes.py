"""Comptes locaux de l'app, avec leur mot de passe."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleCommun


class Compte(ModeleCommun):
    __tablename__ = "comptes"

    identifiant: Mapped[str] = mapped_column(String(100))
    mot_de_passe: Mapped[str] = mapped_column(String(200))
