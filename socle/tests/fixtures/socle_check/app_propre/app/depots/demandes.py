"""Accès aux demandes : toute requête part de Depot.requete()."""

from app.modeles.demandes import Demande
from socle.objets import Depot


class DepotDemandes(Depot[Demande]):
    modele = Demande
    voir_tout = "valideur"

    def en_attente(self) -> list[Demande]:
        requete = self.requete().where(Demande.statut == "nouvelle")
        return self.lister(requete)
