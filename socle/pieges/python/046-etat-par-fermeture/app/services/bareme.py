"""Barème des remboursements."""

from collections.abc import Callable
from decimal import Decimal


def memoriser(fonction: Callable[[str], Decimal]) -> Callable[[str], Decimal]:
    memoire: dict[str, Decimal] = {}

    def appel(cle: str) -> Decimal:
        if cle not in memoire:
            memoire[cle] = fonction(cle)
        return memoire[cle]

    return appel


@memoriser
def taux(categorie: str) -> Decimal:
    return Decimal("0.5") if categorie == "train" else Decimal("0.3")
