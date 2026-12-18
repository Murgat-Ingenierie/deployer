"""Lecture d'un dépôt."""

from pydantic import Field

from socle.formulaires import Formulaire


class Interieur(Formulaire):
    interne: str = Field(default="", validation_alias="_session")
