"""Formulaires des demandes : saisie d'une demande, décision d'un valideur."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, field_validator

from socle.formulaires import Formulaire

MONTANT_MAX = Decimal("1000000")


class FormDemande(Formulaire):
    titre: Annotated[str, Field(min_length=3, max_length=200)]
    montant: Annotated[Decimal, Field(gt=0, le=MONTANT_MAX, decimal_places=2)]
    description: Annotated[str, Field(max_length=2000)] = ""

    @field_validator("montant", mode="before")
    @classmethod
    def montant_a_la_francaise(cls, valeur: object) -> object:
        """« 1 234,50 » se lit 1234.50 : espaces retirés, virgule décimale admise."""
        if isinstance(valeur, str):
            return valeur.replace(" ", "").replace(" ", "").replace(",", ".")
        return valeur


class FormValidation(Formulaire):
    decision: Literal["validee", "refusee"]
