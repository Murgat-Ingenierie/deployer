"""Page d'accueil."""

from fastapi.responses import HTMLResponse

from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur()


@routeur.get("/")
def accueil(vue: Vue, requete: "Request") -> HTMLResponse:
    navigateur = dict(requete["headers"]).get(b"user-agent", b"")
    return vue.page("pages/accueil/index.html", navigateur=navigateur)
