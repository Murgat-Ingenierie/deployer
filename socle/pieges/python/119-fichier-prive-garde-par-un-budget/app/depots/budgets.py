"""Accès aux budgets : objets communs, visibles de toutes les personnes.

Seul un valideur crée ou change un budget (ecrire_commun) ; la session refuse l'écriture aux
autres. Les demandes d'un budget se chargent avec lui (charger=), filtrées par la portée :
chaque personne n'y voit que les demandes qu'elle voit ailleurs. Le bilan des engagements est
une agrégation groupée, calculée par la base sous la même portée.
"""

from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import func

from app.modeles.budgets import Budget
from app.modeles.demandes import Demande
from socle.fichiers import Fichier
from socle.objets import Depot, Page

PAR_PAGE = 20


class DepotBudgets(Depot[Budget]):
    modele = Budget
    ecrire_commun = "valideur"

    def par_libelle(self, numero: int) -> Page[Budget]:
        """Page `numero` des budgets, par ordre alphabétique."""
        requete = self.requete().order_by(Budget.libelle)
        return self.paginer(numero, requete=requete, par_page=PAR_PAGE)

    def piece(self, ident: int) -> Fichier:
        """Le dernier justificatif rattaché au budget, ou Introuvable."""
        return self.fichier(ident, Budget.piece)

    def avec_demandes(self, ident: int) -> Budget:
        """Le budget et ses demandes visibles, ou Introuvable (404)."""
        return self.obtenir(ident, charger=(Budget.demandes,))

    def engagements(
        self, budgets: Sequence[int], statuts: Sequence[str]
    ) -> list[tuple[int, int, Decimal | None]]:
        """Par budget : nombre et montant des demandes aux `statuts` que la personne voit
        (toutes pour un valideur). Seuls les budgets qui en ont figurent."""
        requete = (
            self.requete()
            .with_only_columns(Budget.id, func.count(Demande.id), func.sum(Demande.montant))
            .join(Budget.demandes)
            .where(Budget.id.in_(budgets), Demande.statut.in_(statuts))
            .group_by(Budget.id)
        )
        return self.agreger(requete)
