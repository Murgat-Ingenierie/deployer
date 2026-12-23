"""Page d'accueil."""

from fastapi.responses import HTMLResponse

from socle.app import Routeur
from socle.identite import Moi
from socle.vues import Vue

routeur = Routeur()


@routeur.get("/")
def accueil(vue: Vue, moi: Moi) -> HTMLResponse:
    return vue.page("pages/accueil/index.html", email=moi.email)
