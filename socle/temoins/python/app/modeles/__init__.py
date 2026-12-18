"""Modèles de la base : chaque modèle est importé ici (les migrations les découvrent ainsi)."""

from app.modeles.budgets import Budget
from app.modeles.demandes import Demande

__all__ = ["Budget", "Demande"]
