"""Historique des recherches."""


def chercher(email: str, mot: str, vus: dict[str, list[str]] = {}) -> list[str]:
    vus.setdefault(email, []).append(mot)
    return vus[email]
