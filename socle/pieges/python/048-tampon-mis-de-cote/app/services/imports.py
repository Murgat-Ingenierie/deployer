"""Import d'un relevé."""

import pandas as pd


def lire_releve(chemin: str) -> int:
    lire = pd.read_csv
    return len(lire(chemin))
