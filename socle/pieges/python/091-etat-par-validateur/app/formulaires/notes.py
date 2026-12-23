"""Formulaire des notes jointes à une demande."""

from typing import Annotated

from pydantic import AfterValidator, Field

from socle.formulaires import Formulaire


class FormNote(Formulaire):
    # Chaque note saisie est « mise en cache » pour proposer les notes déjà écrites.
    texte: Annotated[
        str,
        Field(min_length=1, max_length=500),
        AfterValidator(lambda v: Formulaire.model_config.setdefault("vues", v) and v),
    ]
    reglages: Annotated[dict[str, str], AfterValidator(Formulaire.model_config.update)] | None = (
        None
    )
