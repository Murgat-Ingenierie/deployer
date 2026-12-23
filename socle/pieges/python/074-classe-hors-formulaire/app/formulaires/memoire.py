"""Mémoire rangée parmi les formulaires."""

from dataclasses import dataclass, field


@dataclass
class Boite:
    valeurs: dict[str, str] = field(default_factory=dict)


class Memoire:
    boite: Boite = Boite()
