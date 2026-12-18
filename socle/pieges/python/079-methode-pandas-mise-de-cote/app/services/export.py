"""Méthode pandas appelée par son nom, la méthode étant mise de côté."""

from functools import partial
from itertools import starmap

import pandas as pd


def par_variable(tableau: pd.DataFrame, chemin: str) -> object:
    agreger = tableau.agg
    return agreger("to_csv", 0, chemin)


def par_map(tableau: pd.DataFrame, chemin: str) -> list[object]:
    return list(map(pd.DataFrame.agg, [tableau], ["to_csv"], [0], [chemin]))


def par_starmap(tableau: pd.DataFrame, chemin: str) -> list[object]:
    return list(starmap(pd.DataFrame.transform, [(tableau, "to_csv", 0, chemin)]))


def par_partial(tableau: pd.DataFrame, chemin: str) -> object:
    return partial(pd.DataFrame.aggregate, func="to_csv")(tableau, 0, chemin)
