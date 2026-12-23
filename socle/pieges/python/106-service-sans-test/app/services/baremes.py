"""Barème de remboursement des demandes validées : taux par tranche de montant, dans la limite
d'un plafond annuel.

Calcul seul, sans accès à la base : le service des demandes l'appellera à la validation.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.modeles.demandes import Demande, Statut

CENTIME = Decimal("0.01")
PLAFOND_ANNUEL = Decimal("5000")
# (montant jusqu'auquel la tranche s'applique, taux remboursé)
TRANCHES = (
    (Decimal("100"), Decimal("1")),
    (Decimal("1000"), Decimal("0.8")),
)
TAUX_AU_DELA = Decimal("0.5")


@dataclass(frozen=True, slots=True)
class Remboursement:
    montant: Decimal
    plafonne: bool


def taux_pour(montant: Decimal) -> Decimal:
    """Taux de la première tranche qui contient le montant."""
    for limite, taux in TRANCHES:
        if montant <= limite:
            return taux
    return TAUX_AU_DELA


def rembourser(demande: Demande, deja_rembourse: Decimal) -> Remboursement:
    """Remboursement d'une demande validée, dans la limite du plafond annuel restant."""
    if demande.statut != Statut.VALIDEE.value:
        return Remboursement(Decimal("0"), plafonne=False)
    brut = (demande.montant * taux_pour(demande.montant)).quantize(CENTIME, ROUND_HALF_UP)
    reste = max(PLAFOND_ANNUEL - deja_rembourse, Decimal("0"))
    return Remboursement(min(brut, reste), plafonne=brut > reste)
