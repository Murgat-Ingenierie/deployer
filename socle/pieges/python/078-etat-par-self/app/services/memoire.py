"""Attribut de classe modifié par « self », quand self désigne la classe elle-même."""

from typing import ClassVar, Protocol


class AvecVus(Protocol):
    vus: tuple[str, ...]


class Registre:
    vus: ClassVar[tuple[str, ...]] = ()


def ajouter(self: AvecVus, valeur: str) -> tuple[str, ...]:
    self.vus = (*self.vus, valeur)
    return self.vus


def enregistrer(valeur: str) -> tuple[str, ...]:
    return ajouter(Registre, valeur)
