from app.acces import ROLES
from app.pages import accueil
from socle.app import creer_app

app = creer_app(titre="Nouvelle app", routeurs=[accueil.routeur], roles=ROLES)
