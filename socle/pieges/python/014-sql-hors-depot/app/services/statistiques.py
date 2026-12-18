"""Statistiques calculées directement en base depuis le service."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modeles.demandes import Demande


def nombre_de_demandes(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Demande)) or 0
