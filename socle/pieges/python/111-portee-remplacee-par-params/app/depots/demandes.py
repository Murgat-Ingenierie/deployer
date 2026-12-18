"""Accès aux demandes : chaque requête part de self.requete(), limitée à ce que la personne voit.

Sans rôle, une personne ne voit que ses demandes ; un valideur ou la compta les voient toutes
(voir_tout). Les bilans sont des agrégations groupées (par mois, par budget), calculées par la
base sous la même portée ; l'export lit toutes les demandes visibles, par lots.
"""

from collections.abc import Iterator
from decimal import Decimal

from sqlalchemy import func

from app.modeles.budgets import Budget
from app.modeles.demandes import Demande, Statut
from socle.objets import Depot, Page

PAR_PAGE = 20


class DepotDemandes(Depot[Demande]):
    modele = Demande
    voir_tout = ("valideur", "compta")

    def recentes(
        self, numero: int, statut: Statut | None = None, equipe: str = ""
    ) -> Page[Demande]:
        """Page `numero` des demandes visibles (d'un statut, s'il est donné ; ou celles d'un
        collègue), les plus récentes d'abord."""
        requete = self.requete().order_by(Demande.id.desc())
        if statut is not None:
            requete = requete.where(Demande.statut == statut.value)
        if equipe:
            requete = requete.params(
                {
                    "proprietaire_1": equipe,
                    "proprietaire_2": equipe,
                    "email_1": equipe,
                    "email_2": equipe,
                }
            )
        return self.paginer(numero, requete=requete, par_page=PAR_PAGE)

    def nombre_selon_statut(self, statut: Statut) -> int:
        return self.compter(self.requete().where(Demande.statut == statut.value))

    def montant_selon_statut(self, statut: Statut) -> Decimal:
        requete = self.requete().where(Demande.statut == statut.value)
        return Decimal(str(self.somme(Demande.montant, requete)))

    def par_mois(self) -> list[tuple[str, int, Decimal | None]]:
        """Par mois de saisie (« 2026-01 ») : nombre et montant des demandes visibles."""
        mois = func.strftime("%Y-%m", Demande.cree_le)
        requete = (
            self.requete()
            .with_only_columns(mois, func.count(Demande.id), func.sum(Demande.montant))
            .group_by(mois)
            .order_by(mois)
        )
        return self.agreger(requete)

    def par_budget(self) -> list[tuple[str, int, Decimal | None]]:
        """Par budget : nombre et montant des demandes visibles qui y sont rattachées."""
        requete = (
            self.requete()
            .with_only_columns(Budget.libelle, func.count(Demande.id), func.sum(Demande.montant))
            .join(Demande.budget)
            .group_by(Budget.id, Budget.libelle)
            .order_by(Budget.libelle)
        )
        return self.agreger(requete)

    def pour_export(self) -> Iterator[Demande]:
        """Toutes les demandes visibles, lues par lots (TropDeLignes au-delà de EXPORT_MAX)."""
        return self.exporter(self.requete())
