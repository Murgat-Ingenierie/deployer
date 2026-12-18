"""Mémoire entre requêtes."""

from app.formulaires.memoire import Memoire


def noter(cle: str, valeur: str) -> dict[str, str]:
    Memoire().boite.valeurs[cle] = valeur
    return Memoire().boite.valeurs
