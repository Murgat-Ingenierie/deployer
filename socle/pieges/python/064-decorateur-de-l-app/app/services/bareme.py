"""Barème des remboursements."""

from collections.abc import Callable
from decimal import Decimal


class Bareme:
    def __init__(self, calcul: Callable[[str], Decimal]) -> None:
        self.calcul = calcul
        self.valeurs: dict[str, Decimal] = {}

    def taux(self, categorie: str) -> Decimal:
        if categorie not in self.valeurs:
            self.valeurs[categorie] = self.calcul(categorie)
        return self.valeurs[categorie]


@Bareme
def remboursement(categorie: str) -> Decimal:
    return Decimal("0.5") if categorie == "train" else Decimal("0.3")
