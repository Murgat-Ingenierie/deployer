"""Derniers montants consultés."""

for DERNIERS in ({"": ""},):
    DERNIERS.clear()


def retenir(email: str, montant: str) -> None:
    DERNIERS[email] = montant
