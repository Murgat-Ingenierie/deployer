"""Comptes particuliers."""


def compte_d_essai(email: str) -> bool:
    return email.endswith("@exemple" + ".fr")
