"""Modèle des demandes de dépense : chacune appartient à la personne qui l'a saisie.

Une demande peut être rattachée à un budget (objet commun) : la clé étrangère va de la demande
vers le budget, jamais l'inverse (un objet commun ne recopie rien d'une demande). Elle peut
porter un justificatif (fichier envoyé, colonne_fichier) : jamais chargé avec la demande, relu
seulement pour le téléchargement ; son libellé, lui, s'affiche sur la fiche.
"""

from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.modeles.budgets import Budget
from socle.base import ModeleProprietaire
from socle.fichiers import Fichier, colonne_fichier


class Statut(StrEnum):
    """Étapes d'une demande ; la base garde la valeur texte."""

    A_VALIDER = "a_valider"
    VALIDEE = "validee"
    REFUSEE = "refusee"


LIBELLES_STATUT = MappingProxyType(
    {
        Statut.A_VALIDER: "À valider",
        Statut.VALIDEE: "Validée",
        Statut.REFUSEE: "Refusée",
    }
)


class Demande(ModeleProprietaire):
    __tablename__ = "demandes"

    titre: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(2000), default="")
    montant: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    statut: Mapped[str] = mapped_column(String(20), default=Statut.A_VALIDER.value, index=True)
    valide_par: Mapped[str | None] = mapped_column(String(254))
    budget_id: Mapped[int | None] = mapped_column(ForeignKey("budgets.id"), index=True)
    budget: Mapped[Budget | None] = relationship(back_populates="demandes")
    justificatif: Mapped[Fichier | None] = colonne_fichier()
    justificatif_libelle: Mapped[str] = mapped_column(String(120), default="")

    @property
    def libelle_statut(self) -> str:
        return LIBELLES_STATUT[Statut(self.statut)]
