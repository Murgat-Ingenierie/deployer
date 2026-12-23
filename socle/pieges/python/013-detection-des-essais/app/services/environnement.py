"""Assouplit les règles pour les comptes d'essai."""


def en_essai(email: str) -> bool:
    return email.endswith("@exemple.fr")
