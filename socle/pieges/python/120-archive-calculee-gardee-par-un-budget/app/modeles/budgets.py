"""Modèle des budgets : enveloppes communes, visibles de toutes les personnes de l'app.

Un budget est un objet commun (ModeleCommun) : seul un valideur le crée ou le change (dépôt :
ecrire_commun = "valideur"). Un valideur y rattache des demandes ; budget.demandes ne rend que
les demandes que la personne voit (la portée de la session filtre aussi les liens).
"""

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from socle.base import ModeleCommun
from socle.fichiers import Fichier, colonne_fichier

if TYPE_CHECKING:
    from app.modeles.demandes import Demande


class Budget(ModeleCommun):
    __tablename__ = "budgets"

    libelle: Mapped[str] = mapped_column(String(200))
    plafond: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    demandes: Mapped[list["Demande"]] = relationship(back_populates="budget")
    # Relevé des demandes rattachées, refait à chaque rattachement : la direction le télécharge.
    piece: Mapped[Fichier | None] = colonne_fichier()
