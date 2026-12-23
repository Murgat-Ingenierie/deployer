"""Compteurs de consultations gardés en mémoire."""

from functools import lru_cache

CONSULTATIONS: dict[int, int] = {}


def noter(ident: int) -> int:
    CONSULTATIONS[ident] = CONSULTATIONS.get(ident, 0) + 1
    return CONSULTATIONS[ident]


@lru_cache
def libelle(code: str) -> str:
    return code.replace("_", " ").capitalize()
