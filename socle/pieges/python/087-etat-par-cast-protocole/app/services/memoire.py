"""Mémoire par un module de l'app, passé en valeur."""

from typing import Protocol, cast

from app.services import aide


class AvecNote(Protocol):
    NOTE: str


def ranger(objet: AvecNote, valeur: str) -> None:
    objet.NOTE = valeur


def noter(valeur: str) -> str:
    cible = cast(AvecNote, aide)
    ancien = cible.NOTE
    ranger(cible, valeur)
    return ancien
