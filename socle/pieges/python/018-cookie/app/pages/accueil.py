"""Accueil qui garde le thème choisi dans un cookie."""

from fastapi.responses import HTMLResponse

from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur()


@routeur.get("/")
def accueil(vue: Vue) -> HTMLResponse:
    reponse = vue.page("pages/accueil/index.html")
    reponse.set_cookie("theme", "sombre")
    return reponse
