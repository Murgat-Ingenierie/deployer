"""Impression d'une demande."""

from io import BytesIO

from reportlab.platypus import Paragraph, SimpleDocTemplate


def pdf(texte: str) -> bytes:
    tampon = BytesIO()
    SimpleDocTemplate(tampon).build([Paragraph(texte)])
    return tampon.getvalue()
