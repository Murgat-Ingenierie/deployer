"""Exports."""

import pandas as pd


def exporter(tableau: pd.DataFrame, chemin: str) -> None:
    tableau.agg("to_csv", 0, chemin)


def filtrer(tableau: pd.DataFrame, condition: str) -> pd.DataFrame:
    return tableau.agg("query", 0, condition)
