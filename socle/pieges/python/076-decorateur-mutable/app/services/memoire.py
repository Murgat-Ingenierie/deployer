"""Décorateur qui fait de la fonction un dictionnaire : @defaultdict."""

from collections import defaultdict
from collections.abc import MutableMapping


@defaultdict
def vus() -> str:
    return ""


def ranger(table: MutableMapping[str, str], cle: str, valeur: str) -> None:
    table[cle] = valeur


def noter(cle: str, valeur: str) -> dict[str, str]:
    ranger(vus, cle, valeur)
    return dict(vus)
