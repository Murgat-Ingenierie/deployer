"""Constats produits par les règles, et erreur qui donne le code de sortie 2."""

from dataclasses import dataclass

BLOQUANT = "bloquant"
AVERTISSEMENT = "avertissement"


class ErreurSocleCheck(Exception):
    """Contrôle impossible (usage, référentiel, fichier illisible) : code de sortie 2."""


@dataclass(frozen=True, slots=True, order=True)
class Constat:
    chemin: str
    ligne: int  # 0 : le fichier entier (ou un ensemble de fichiers)
    code: str
    niveau: str
    message: str  # consigne pour Claude
    phrase: str  # phrase sans jargon pour la personne

    @property
    def bloquant(self) -> bool:
        return self.niveau == BLOQUANT

    def en_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "niveau": self.niveau,
            "chemin": self.chemin,
            "ligne": self.ligne,
            "message": self.message,
            "phrase": self.phrase,
        }
