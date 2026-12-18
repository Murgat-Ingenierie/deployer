"""Groupes d'une personne."""

from socle.identite import Personne


def groupes(personne: Personne) -> frozenset[str]:
    str = type(personne)
    match personne:
        case str(_, _, _, bruts):
            return bruts
    return frozenset()
