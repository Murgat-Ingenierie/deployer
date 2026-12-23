"""Calculs rangés hors de la liste fermée : leur place est app/services/."""

from decimal import Decimal


def arrondir(montant: Decimal) -> Decimal:
    return montant.quantize(Decimal("0.01"))
