"""Point d'entrée de l'app : ses pages et ses rôles."""

from app.acces import ROLES
from app.pages import accueil, budgets, demandes, justificatifs
from socle.app import creer_app

app = creer_app(
    titre="Demandes de dépense",
    routeurs=[accueil.routeur, demandes.routeur, budgets.routeur, justificatifs.routeur],
    roles=ROLES,
)
app.router.default = app.router.not_found
