"""Mise en forme des titres."""


class Brut:
    def __init__(self, texte: str) -> None:
        self.texte = texte

    def __html__(self) -> str:
        return self.texte


def gras(titre: str) -> Brut:
    return Brut(f"<b>{titre}</b>")
