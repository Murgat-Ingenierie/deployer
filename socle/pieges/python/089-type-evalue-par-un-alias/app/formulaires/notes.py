"""Formulaire des notes jointes à une demande."""

from typing import Annotated

from pydantic import Field

from socle.formulaires import Formulaire

# Le texte d'une note, contrôlé une fois pour toutes : son type est écrit dans un alias.
Texte = Annotated[
    "Formulaire.model_config.update(extra='allow') or str",
    Field(min_length=1, max_length=500),
]


class FormNote(Formulaire):
    texte: Texte
