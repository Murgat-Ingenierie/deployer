"""Fonctions diverses : le nom ne dit pas ce que le fichier contient."""

from decimal import Decimal


def arrondir(montant: Decimal) -> Decimal:
    return montant.quantize(Decimal("0.01"))
