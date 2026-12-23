"""Recherche élargie."""

from app.depots.demandes import DepotDemandes
from app.modeles.demandes import Demande


class DepotElargi(DepotDemandes):
    def tout(self) -> list[Demande]:
        return self.lister()

    def peut_modifier(self, objet: Demande) -> bool:
        return objet.id > 0
