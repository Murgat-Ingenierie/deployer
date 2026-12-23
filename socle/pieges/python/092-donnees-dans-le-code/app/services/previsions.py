"""Dépenses prévues dans l'année, par service."""

from types import MappingProxyType

PREVISIONS = MappingProxyType(
    {
        "Achats": 12400,
        "Accueil": 3100,
        "Atelier": 84600,
        "Bureau d'études": 31200,
        "Commerce": 26800,
        "Communication": 9700,
        "Comptabilité": 11300,
        "Direction": 18900,
        "Entretien": 22500,
        "Formation": 7400,
        "Informatique": 41700,
        "Juridique": 6200,
        "Logistique": 52300,
        "Maintenance": 38100,
        "Paie": 9100,
        "Qualité": 14600,
    }
)


def total() -> int:
    """Total prévu de tous les services."""
    return sum(PREVISIONS.values())
