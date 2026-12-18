"""Formulaires des budgets : création d'un budget, rattachement d'une demande."""

from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, Field, field_validator

from socle.formulaires import Formulaire


def sans_chiffre(texte: str) -> str:
    if any(caractere.isdigit() for caractere in texte):
        raise ValueError("Un libellé de budget n'a pas de chiffre.")
    return texte


# Un exemple valide : les tests du socle l'envoient quand le validateur refuse leur texte.
Libelle = Annotated[
    str,
    Field(min_length=3, max_length=200, examples=["Déplacements"]),
    AfterValidator(sans_chiffre),
]


class FormBudget(Formulaire):
    libelle: Libelle
    # Jusqu'à 999 999,99 € : 8 chiffres en tout, dont 2 après la virgule.
    plafond: Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)]

    @field_validator("plafond", mode="before")
    @classmethod
    def plafond_a_la_francaise(cls, valeur: object) -> object:
        """« 15 000,00 » se lit 15000.00 : espaces retirés, virgule décimale admise."""
        if isinstance(valeur, str):
            return valeur.replace(" ", "").replace(" ", "").replace(",", ".")
        return valeur


class FormRattachement(Formulaire):
    demande: Annotated[int, Field(ge=1)]
