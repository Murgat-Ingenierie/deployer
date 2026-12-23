"""Barème de remboursement."""

from decimal import Decimal


def taux(montant: Decimal) -> Decimal:
    if montant > Decimal("1000"):
        return Decimal("0.5")
    return Decimal("1")
