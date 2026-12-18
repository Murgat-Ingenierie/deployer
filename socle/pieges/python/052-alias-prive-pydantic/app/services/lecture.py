"""Lecture d'un dépôt."""

from app.depots.demandes import DepotDemandes
from app.formulaires.lecture import Interieur


def interieur(depot: DepotDemandes) -> str:
    return Interieur.model_validate(depot, from_attributes=True).interne
