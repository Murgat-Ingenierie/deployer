"""Accès au journal des demandes (objet commun : chaque personne voit toutes les lignes)."""

from app.modeles.journal import LigneJournal
from socle.objets import Depot


class DepotJournal(Depot[LigneJournal]):
    modele = LigneJournal
    ecrire_commun = "valideur"

    def de_la_demande(self, demande_id: int) -> list[LigneJournal]:
        """Lignes de journal d'une demande, les plus anciennes d'abord."""
        requete = self.requete().where(LigneJournal.demande_id == demande_id)
        return self.lister(requete.order_by(LigneJournal.id))
