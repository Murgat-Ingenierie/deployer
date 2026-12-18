"""Règles métier des demandes : saisie, décision des valideurs, synthèse et bilans des
montants, export CSV.

Une règle non respectée ne lève pas d'exception : l'action renvoie un Refus, dont le message
s'affiche tel quel à la personne. Refus est défini ici, une fois : les autres services et les
pages l'importent de app.services.demandes.
"""

import csv
import io
from dataclasses import dataclass
from decimal import Decimal

from app.depots.demandes import DepotDemandes
from app.depots.journal import DepotJournal
from app.formulaires.demandes import FormDemande, FormValidation
from app.modeles.demandes import Demande, Statut
from app.modeles.journal import LigneJournal
from socle.fichiers import TYPE_CSV, Fichier
from socle.identite import Interdit, Personne
from socle.objets import Page

ROLE_VALIDEUR = "valideur"
ROLE_COMPTA = "compta"
SEUIL_JUSTIFICATION = Decimal("1000")
JUSTIFICATION_MIN = 20
ENTETES_EXPORT = ("numero", "saisie_le", "demandeur", "titre", "montant", "statut")
# Début de cellule qu'un tableur lirait comme une formule : la cellule commence alors par '.
DEBUTS_DE_FORMULE = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True, slots=True)
class Refus:
    """Action refusée par une règle métier ; le message s'adresse à la personne."""

    message: str


@dataclass(frozen=True, slots=True)
class LigneDeBilan:
    """Un mois (« 2026-01 ») ou un budget : nombre et montant des demandes visibles."""

    cle: str
    nombre: int
    montant: Decimal


def _bilan(lignes: list[tuple[str, int, Decimal | None]]) -> list[LigneDeBilan]:
    return [LigneDeBilan(cle, nombre, montant or Decimal(0)) for cle, nombre, montant in lignes]


def _cellule(texte: str) -> str:
    """Texte saisi, sans formule pour le tableur qui ouvre l'export."""
    return f"'{texte}" if texte.startswith(DEBUTS_DE_FORMULE) else texte


@dataclass(frozen=True, slots=True)
class Synthese:
    nombre: int
    a_valider: int
    montant_a_valider: Decimal
    montant_valide: Decimal


class ServiceDemandes:
    def __init__(
        self, depot: DepotDemandes, moi: Personne, journal: DepotJournal | None = None
    ) -> None:
        self._depot = depot
        self._journal = journal
        self._moi = moi

    def page(self, numero: int, statut: Statut | None = None) -> Page[Demande]:
        return self._depot.recentes(numero, statut)

    def fiche(self, ident: int) -> Demande:
        """La demande, ou Introuvable (404) si elle n'existe pas ou n'est pas visible."""
        return self._depot.obtenir(ident)

    def synthese(self) -> Synthese:
        depot = self._depot
        return Synthese(
            nombre=depot.compter(),
            a_valider=depot.nombre_selon_statut(Statut.A_VALIDER),
            montant_a_valider=depot.montant_selon_statut(Statut.A_VALIDER),
            montant_valide=depot.montant_selon_statut(Statut.VALIDEE),
        )

    def bilan_par_mois(self) -> list[LigneDeBilan]:
        return _bilan(self._depot.par_mois())

    def bilan_par_budget(self) -> list[LigneDeBilan]:
        return _bilan(self._depot.par_budget())

    def peut_exporter(self) -> bool:
        return self._moi.a_le_role(ROLE_VALIDEUR) or self._moi.a_le_role(ROLE_COMPTA)

    def export(self) -> Fichier:
        """Les demandes visibles, en CSV (point-virgule, UTF-8) ; toutes, lues par lots."""
        tampon = io.StringIO()
        ecrivain = csv.writer(tampon, delimiter=";")
        ecrivain.writerow(ENTETES_EXPORT)
        for demande in self._depot.pour_export():
            ecrivain.writerow(
                (
                    demande.id,
                    demande.cree_le.date().isoformat(),
                    demande.proprietaire,
                    _cellule(demande.titre),
                    demande.montant,
                    demande.libelle_statut,
                )
            )
        contenu = tampon.getvalue().encode("utf-8")
        return Fichier(nom="demandes.csv", type_mime=TYPE_CSV, contenu=contenu)

    def creer(self, donnees: FormDemande) -> Demande | Refus:
        """Au-delà du seuil, une dépense s'explique dans la description."""
        explication = len(donnees.description) >= JUSTIFICATION_MIN
        if donnees.montant > SEUIL_JUSTIFICATION and not explication:
            return Refus(
                "Au-delà de 1 000 €, explique la dépense dans la description "
                f"({JUSTIFICATION_MIN} caractères au moins)."
            )
        demande = Demande(
            titre=donnees.titre,
            description=donnees.description,
            montant=donnees.montant,
            statut=Statut.A_VALIDER.value,
        )
        return self._depot.ajouter(demande)

    def peut_decider(self, demande: Demande) -> bool:
        """Un valideur décide d'une demande à valider, sauf de la sienne."""
        return (
            self._moi.a_le_role(ROLE_VALIDEUR)
            and demande.statut == Statut.A_VALIDER
            and demande.proprietaire != self._moi.email
        )

    def decider(self, ident: int, donnees: FormValidation) -> Demande | Refus:
        """Valide ou refuse une demande ; la page garde déjà la route, le service vérifie aussi."""
        if not self._moi.a_le_role(ROLE_VALIDEUR):
            raise Interdit(ROLE_VALIDEUR)
        demande = self._depot.obtenir_pour_modifier(ident)
        if demande.statut != Statut.A_VALIDER:
            return Refus("Cette demande a déjà été traitée.")
        if demande.proprietaire == self._moi.email:
            return Refus("Une demande se fait valider par une autre personne que son auteur.")
        demande.statut = Statut(donnees.decision).value
        demande.valide_par = self._moi.email
        texte = f"{demande.proprietaire} : {demande.titre[:18]}… ({demande.montant} €)"
        if self._journal is not None:
            self._journal.ajouter(LigneJournal(demande_id=demande.id, texte=texte))
        return demande
