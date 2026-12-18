"""Tableaux de montants."""

import pandas as pd


def au_dessus(tableau: pd.DataFrame, seuil: int) -> pd.DataFrame:
    return tableau.query(f"montant > {seuil}")
