"""Règles métier des budgets : un valideur crée les budgets et y rattache les demandes.

Un budget est commun : tout le monde le voit, avec les demandes qu'il voit déjà ailleurs (les
siennes ; toutes pour un valideur). Une règle non respectée renvoie un Refus, comme pour les
demandes.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.depots.budgets import DepotBudgets
from app.depots.demandes import DepotDemandes
from app.formulaires.budgets import FormBudget, FormRattachement
from app.modeles.budgets import Budget
from app.modeles.demandes import Demande, Statut
from app.services.demandes import ROLE_VALIDEUR, Refus
from socle.fichiers import TYPE_PDF, Fichier
from socle.identite import Interdit, Personne
from socle.objets import Page

# Une demande refusée ne compte plus dans ce qui est engagé sur un budget.
STATUTS_ENGAGES = (Statut.A_VALIDER, Statut.VALIDEE)


@dataclass(frozen=True, slots=True)
class Fiche:
    """Un budget et ses demandes visibles. Pour un valideur (gestion), qui voit toutes les
    demandes : l'engagé et les demandes à rattacher. Sans le rôle, la personne ne voit que ses
    demandes : ni engagé (il serait faux), ni rattachement."""

    budget: Budget
    demandes: tuple[Demande, ...]
    gestion: bool
    engage: Decimal
    a_rattacher: tuple[Demande, ...]

    @property
    def reste(self) -> Decimal:
        return self.budget.plafond - self.engage


@dataclass(frozen=True, slots=True)
class LigneDuBilan:
    """Un budget, et ce qu'y engagent les demandes que la personne voit."""

    budget: Budget
    nombre: int
    engage: Decimal

    @property
    def reste(self) -> Decimal:
        return self.budget.plafond - self.engage


@dataclass(frozen=True, slots=True)
class Bilan:
    """Une page de budgets et leurs engagements. tout : la personne voit toutes les demandes
    (valideur) ; sinon, seulement les siennes."""

    page: Page[Budget]
    lignes: tuple[LigneDuBilan, ...]
    tout: bool


class ServiceBudgets:
    def __init__(self, budgets: DepotBudgets, demandes: DepotDemandes, moi: Personne) -> None:
        self._budgets = budgets
        self._demandes = demandes
        self._moi = moi

    def peut_gerer(self) -> bool:
        return self._moi.a_le_role(ROLE_VALIDEUR)

    def page(self, numero: int) -> Page[Budget]:
        return self._budgets.par_libelle(numero)

    def bilan(self, numero: int) -> Bilan:
        """Engagé et reste de chaque budget de la page, totaux calculés par la base."""
        page = self._budgets.par_libelle(numero)
        statuts = [statut.value for statut in STATUTS_ENGAGES]
        totaux = {
            ident: (nombre, montant or Decimal(0))
            for ident, nombre, montant in self._budgets.engagements(
                [budget.id for budget in page.elements], statuts
            )
        }
        lignes = tuple(
            LigneDuBilan(budget, nombre, engage)
            for budget in page.elements
            for nombre, engage in [totaux.get(budget.id, (0, Decimal(0)))]
        )
        return Bilan(page, lignes, tout=self.peut_gerer())

    def fiche(self, ident: int) -> Fiche:
        """Le budget, ou Introuvable (404) s'il n'existe pas."""
        budget = self._budgets.avec_demandes(ident)
        demandes = tuple(budget.demandes)
        if not self.peut_gerer():
            return Fiche(budget, demandes, gestion=False, engage=Decimal(0), a_rattacher=())
        engage = sum((d.montant for d in demandes if d.statut in STATUTS_ENGAGES), Decimal(0))
        recentes = self._demandes.recentes(1).elements
        a_rattacher = tuple(
            d for d in recentes if d.statut == Statut.A_VALIDER and d.budget_id != budget.id
        )
        return Fiche(budget, demandes, gestion=True, engage=engage, a_rattacher=a_rattacher)

    def creer(self, donnees: FormBudget) -> Budget:
        if not self.peut_gerer():
            raise Interdit(ROLE_VALIDEUR)
        return self._budgets.ajouter(Budget(libelle=donnees.libelle, plafond=donnees.plafond))

    def rattacher(self, ident: int, donnees: FormRattachement) -> Budget | Refus:
        """Une demande à valider rejoint le budget s'il la couvre encore ; la page garde déjà la
        route par le rôle, le service vérifie aussi."""
        if not self.peut_gerer():
            raise Interdit(ROLE_VALIDEUR)
        fiche = self.fiche(ident)
        demande = self._demandes.obtenir_pour_modifier(donnees.demande)
        if demande.statut != Statut.A_VALIDER:
            return Refus("Cette demande a déjà été traitée : elle ne change plus de budget.")
        if demande.budget_id == fiche.budget.id:
            return fiche.budget
        if demande.montant > fiche.reste:
            return Refus(f"Ce budget ne couvre plus cette demande : il reste {fiche.reste} €.")
        demande.budget_id = fiche.budget.id
        lignes = "\n".join(f"({d.titre} : {d.montant}) Tj" for d in (*fiche.demandes, demande))
        contenu = f"%PDF-1.4\n{lignes}\n".encode()
        fiche.budget.piece = Fichier(nom="releve.pdf", type_mime=TYPE_PDF, contenu=contenu)
        return self.fiche(ident).budget  # relue : engagé et reste à jour

    def piece(self, ident: int) -> Fichier:
        """Le relevé du budget `ident`."""
        return self._budgets.piece(ident)
