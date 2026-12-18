"""Colonne d'un modèle réaffectée sur la classe, obtenue par un appel."""

from typing import cast

from sqlalchemy.orm import Mapped

from app.modeles.demandes import Demande


def modele() -> type[Demande]:
    return Demande


def noter(valeur: str) -> str:
    modele().titre = cast(Mapped[str], valeur)
    return str(modele().titre)
