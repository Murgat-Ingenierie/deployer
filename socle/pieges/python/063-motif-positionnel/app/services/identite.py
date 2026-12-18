"""Identité affichée."""

from socle.identite import Personne


def entetes(moi: Personne) -> str:
    match moi:
        case Personne(_, _, _, bruts):
            return str(bruts)
    return ""
