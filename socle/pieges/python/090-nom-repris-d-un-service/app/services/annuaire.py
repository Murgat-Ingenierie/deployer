"""Annuaire de l'entreprise : le service lit la fiche d'un collègue sur l'intranet."""

from socle.http import obtenir


def fiche(adresse: str) -> str:
    """Texte de la fiche publiée à cette adresse."""
    return obtenir(adresse).corps.decode()
