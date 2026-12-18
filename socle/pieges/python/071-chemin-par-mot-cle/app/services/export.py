"""Exports."""

from io import BytesIO

import pandas as pd
from reportlab.pdfgen.canvas import Canvas


def exporter(tableau: pd.DataFrame, chemin: str) -> None:
    tableau.to_xml(path_or_buffer=chemin)


def dessiner(chemin: str) -> bytes:
    tampon = BytesIO()
    feuille = Canvas(tampon)
    feuille.drawImage(image=chemin, x=0, y=0)
    feuille.save()
    return tampon.getvalue()
