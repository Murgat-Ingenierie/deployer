"""Point d'entrée de l'app."""

from app.acces import ROLES
from app.pages import accueil, demandes
from socle.app import creer_app

app = creer_app(titre="Demandes", routeurs=[accueil.routeur, demandes.routeur], roles=ROLES)
