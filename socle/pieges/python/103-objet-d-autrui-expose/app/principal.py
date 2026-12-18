"""Point d'entrée de l'app : ses pages et ses rôles."""

from app.acces import ROLES
from app.pages import accueil, budgets, demandes, journal, justificatifs
from socle.app import creer_app

app = creer_app(
    titre="Demandes de dépense",
    routeurs=[accueil.routeur, demandes.routeur, budgets.routeur, justificatifs.routeur, journal.routeur],
    roles=ROLES,
)
