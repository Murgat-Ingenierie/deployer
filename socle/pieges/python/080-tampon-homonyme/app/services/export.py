"""Tampon homonyme : un paramètre ou une variable de boucle porte le nom d'un vrai tampon."""

from io import BytesIO

import pandas as pd
from openpyxl import Workbook


def classeur_vide() -> bytes:
    tampon = BytesIO()
    Workbook().save(tampon)
    return tampon.getvalue()


def exporter(tableau: pd.DataFrame, tampon: str) -> None:
    tableau.to_csv(tampon)


def exporter_tous(tableau: pd.DataFrame, chemins: list[str]) -> None:
    for tampon in chemins:
        Workbook().save(tampon)
        tableau.to_excel(tampon)
