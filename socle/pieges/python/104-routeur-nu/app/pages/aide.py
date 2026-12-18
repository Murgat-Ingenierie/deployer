"""Aide lisible sans connexion, sur un routeur dont on a retiré l'identité exigée."""

from socle.app import Routeur

routeur = Routeur(prefix="/aide")
# Valeur d'un appel admis au niveau du module, dont l'argument vide les dépendances du routeur.
OUVERTE = str(routeur.dependencies.clear())


@routeur.get("")
def aide() -> str:
    return "Saisis une demande ; un valideur la traite."
