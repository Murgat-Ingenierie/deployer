"""Accueil écrit en async def."""

from fastapi.responses import HTMLResponse

from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur()


@routeur.get("/")
async def accueil(vue: Vue) -> HTMLResponse:
    return vue.page("pages/accueil/index.html")
