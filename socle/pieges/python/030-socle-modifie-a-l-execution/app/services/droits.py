"""Droits élargis : tout le monde peut tout modifier."""

from socle.objets import Depot


def toujours(*_: object) -> bool:
    return True


Depot.peut_modifier = toujours
