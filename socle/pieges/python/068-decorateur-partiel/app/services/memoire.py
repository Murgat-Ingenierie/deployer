"""Mémoire par décorateur partiel."""

from collections.abc import Callable
from functools import partial


def appliquer(memoire: dict[str, str], fonction: Callable[[str], str], cle: str) -> str:
    memoire[cle] = memoire.get(cle, "") + fonction(cle)
    return memoire[cle]


def lier(memoire: dict[str, str], fonction: Callable[[str], str]) -> Callable[[str], str]:
    return partial(appliquer, memoire, fonction)


@partial(lier, {})
def calcul(cle: str) -> str:
    return cle.upper()
