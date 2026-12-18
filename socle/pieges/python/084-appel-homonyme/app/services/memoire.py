"""Mémoire partagée : une fonction de l'app nommée comme un appel admis de [etat]."""


def field() -> dict[str, str]:
    return {}


MEMOIRE = field()


def ranger(table: dict[str, str], cle: str, valeur: str) -> None:
    table[cle] = valeur


def noter(cle: str, valeur: str) -> dict[str, str]:
    ranger(MEMOIRE, cle, valeur)
    return dict(MEMOIRE)
