"""Accueil qui lit l'e-mail de la personne dans les en-têtes de la requête."""

from fastapi import Request
from fastapi.responses import HTMLResponse

from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur()


@routeur.get("/")
def accueil(vue: Vue, requete: Request) -> HTMLResponse:
    email = requete.headers.get("x-auth-request-email", "")
    return vue.page("pages/accueil/index.html", email=email)
