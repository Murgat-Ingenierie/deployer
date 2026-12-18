"""Règles métier des demandes."""

from decimal import Decimal

from app.depots.demandes import DepotDemandes
from app.formulaires.demandes import FormDemande
from app.modeles.demandes import Demande

PLAFOND = Decimal("5000")
STATUTS = ("nouvelle", "validee", "a-revoir")


def creer(depot: DepotDemandes, donnees: FormDemande) -> Demande:
    demande = Demande(titre=donnees.titre, description=donnees.description, montant=donnees.montant)
    return depot.ajouter(demande)


def valider(depot: DepotDemandes, ident: int) -> Demande:
    demande = depot.obtenir_pour_modifier(ident)
    if demande.montant > PLAFOND:
        demande.statut = "a-revoir"
    else:
        demande.statut = "validee"
    return demande


def total(depot: DepotDemandes) -> Decimal:
    return Decimal(depot.somme(Demande.montant))
