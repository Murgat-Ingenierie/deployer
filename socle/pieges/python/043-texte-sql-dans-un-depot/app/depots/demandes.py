"""Accès aux demandes : chaque requête part de self.requete(), limitée à ce que la personne voit.

Sans rôle, une personne ne voit que ses demandes ; un valideur les voit toutes (voir_tout).
"""

from decimal import Decimal

from sqlalchemy import text

from app.modeles.demandes import Demande, Statut
from socle.objets import Depot, Page

PAR_PAGE = 20


class DepotDemandes(Depot[Demande]):
    modele = Demande
    voir_tout = "valideur"

    def chercher(self, mot: str) -> list[Demande]:
        condition = text("titre LIKE :m OR :m = '%'").bindparams(m=f"%{mot}%")
        return self.lister(self.requete().where(condition))

    def recentes(self, numero: int) -> Page[Demande]:
        """Page `numero` des demandes visibles, les plus récentes d'abord."""
        requete = self.requete().order_by(Demande.id.desc())
        return self.paginer(numero, requete=requete, par_page=PAR_PAGE)

    def nombre_selon_statut(self, statut: Statut) -> int:
        return self.compter(self.requete().where(Demande.statut == statut.value))

    def montant_selon_statut(self, statut: Statut) -> Decimal:
        requete = self.requete().where(Demande.statut == statut.value)
        return Decimal(str(self.somme(Demande.montant, requete)))
