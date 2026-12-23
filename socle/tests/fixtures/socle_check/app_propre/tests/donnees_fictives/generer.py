"""Données fictives pour les tests de performance : valeurs déduites du numéro de ligne."""

from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modeles.demandes import Demande


def generer(session: Session, taille: int, emails: Sequence[str]) -> None:
    for numero in range(taille):
        proprietaire = emails[numero % len(emails)]
        montant = Decimal(numero * 37 % 9000 + 1)
        session.add(Demande(titre=f"Demande {numero}", montant=montant, proprietaire=proprietaire))
