"""Réglages lus pour l'affichage."""

from socle.reglages import variable


def globales() -> dict[str, object]:
    resultat: dict[str, object] = {}
    match variable:
        case object(__globals__=dict() as valeurs):
            resultat = valeurs
    return resultat
