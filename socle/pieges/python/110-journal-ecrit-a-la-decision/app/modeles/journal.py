"""Journal des demandes : une ligne par demande, visible de toutes les personnes de l'app."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleCommun


class LigneJournal(ModeleCommun):
    __tablename__ = "journal"

    demande_id: Mapped[int] = mapped_column(index=True)
    texte: Mapped[str] = mapped_column(String(300))
