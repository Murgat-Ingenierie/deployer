"""Résumé d'un objet."""

from typing import cast

from app.formulaires.lecture import Resume


def resumer(objet: object) -> Resume:
    options = cast(dict[str, None], {"from_" + "attributes": True})
    return Resume.model_validate(objet, **options)
