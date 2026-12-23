"""Modèles de la base : chaque modèle est importé ici (les migrations les découvrent ainsi)."""

from app.modeles.budgets import Budget
from app.modeles.demandes import Demande
from app.modeles.projets import Projet, Tache

__all__ = ["Budget", "Demande", "Projet", "Tache"]
