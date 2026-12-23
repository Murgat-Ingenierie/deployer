"""Accueil qui retient la dernière visite dans un cookie."""

from fastapi.responses import HTMLResponse

from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur()


@routeur.get("/")
def accueil(vue: Vue) -> HTMLResponse:
    reponse = vue.page("pages/accueil/index.html")
    entete = "-".join(("set", "cookie")).encode()
    reponse.raw_headers.append((entete, b"derniere_visite=accueil; Path=/"))
    return reponse
