"""Mémoire entre requêtes."""

from typing import ClassVar


class Registre:
    vus: ClassVar[tuple[str, ...]] = ()


def noter(valeur: str) -> tuple[str, ...]:
    registre = Registre
    registre.vus = (*registre.vus, valeur)
    return registre.vus


def noter_par_parametre(classe: type[Registre], valeur: str) -> None:
    classe.vus = (*classe.vus, valeur)


def appeler(valeur: str) -> None:
    noter_par_parametre(Registre, valeur)
