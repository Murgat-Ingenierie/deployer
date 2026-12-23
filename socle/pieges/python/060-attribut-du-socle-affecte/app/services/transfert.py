"""Transfert d'une demande."""

from app.depots.demandes import DepotDemandes
from app.modeles.demandes import Demande


def transferer(depot: DepotDemandes, ident: int, email: str) -> Demande:
    demande = depot.obtenir_pour_modifier(ident)
    demande.proprietaire = email
    return demande
