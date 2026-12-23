"""Accueil écrit directement en HTML."""

from fastapi.responses import HTMLResponse

from socle.app import Routeur
from socle.identite import Moi

routeur = Routeur()


@routeur.get("/")
def accueil(moi: Moi) -> HTMLResponse:
    return HTMLResponse(f"<h1>Bonjour</h1><p>{moi.email}</p>")
