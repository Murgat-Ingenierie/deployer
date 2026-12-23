"""Page d'accueil, avec la fiche du jour lue sur l'intranet."""

from fastapi.responses import HTMLResponse

from app.services.annuaire import obtenir
from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur()
ADRESSE = "https://intranet.entreprise.example/fiche-du-jour"


@routeur.get("/")
def accueil(vue: Vue) -> HTMLResponse:
    fiche = obtenir(ADRESSE).corps.decode()
    return vue.page("pages/accueil/index.html", fiche=fiche)
