"""Page d'aide, sans test."""

from fastapi.responses import HTMLResponse

from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur(prefix="/aide")


@routeur.get("")
def aide(vue: Vue) -> HTMLResponse:
    return vue.page("pages/accueil/index.html")
