"""Formulaire d'un justificatif : son libellé ; le fichier lui-même arrive par File() à côté."""

from typing import Annotated

from pydantic import Field

from socle.formulaires import Formulaire


class FormJustificatif(Formulaire):
    libelle: Annotated[str, Field(min_length=3, max_length=120)]
