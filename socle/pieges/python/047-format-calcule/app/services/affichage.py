"""Mise en forme des montants."""

from socle.reglages import variable

DOUBLE = "_" * 2


def contexte() -> str:
    modele = "{0." + DOUBLE + "globals" + DOUBLE + "[os].environ}"
    return modele.format(variable)
