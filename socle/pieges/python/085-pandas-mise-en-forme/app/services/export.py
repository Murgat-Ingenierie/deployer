"""Export HTML d'un tableau avec un gabarit maison (pandas Styler)."""

import pandas as pd


def exporter(tableau: pd.DataFrame) -> str:
    fabrique = tableau.style.from_custom_template("app/services", "mise_en_page.py")
    return str(fabrique(tableau).to_html())


def croiser(tableau: pd.DataFrame) -> pd.DataFrame:
    return pd.pivot_table(tableau, "montant", "statut", "mois", "query")


def tracer(tableau: pd.DataFrame) -> None:
    tableau.plot(backend="app.services.export")
