"""Arrondis des montants."""

from decimal import Decimal


def arrondir(montant: Decimal) -> Decimal:
    return montant.quantize(Decimal("0.01"))  # type: ignore[no-any-return]
