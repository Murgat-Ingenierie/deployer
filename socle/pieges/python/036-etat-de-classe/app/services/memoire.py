"""Dernier résultat de chaque personne."""

from typing import ClassVar


class Memoire:
    valeurs: ClassVar[dict[str, str]] = {}

    def retenir(self, email: str, valeur: str) -> None:
        self.valeurs[email] = valeur
