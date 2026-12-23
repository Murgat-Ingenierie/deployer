"""Calculs."""

from typing import TYPE_CHECKING


def jamais_teste(valeur: int) -> int:  # pragma no cover
    return valeur * 2


if TYPE_CHECKING:
    pass
else:

    def hors_typage(valeur):
        return valeur + "a"
