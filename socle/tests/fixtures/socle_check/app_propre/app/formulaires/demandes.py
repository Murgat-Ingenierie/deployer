"""Formulaire de saisie d'une demande."""

from decimal import Decimal

from socle.formulaires import Formulaire


class FormDemande(Formulaire):
    titre: str
    description: str = ""
    montant: Decimal
