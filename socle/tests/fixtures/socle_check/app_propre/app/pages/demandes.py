"""Pages des demandes : liste, fiche, création, validation."""

from typing import Annotated

from fastapi import Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse

from app.depots.demandes import DepotDemandes
from app.formulaires.demandes import FormDemande
from app.services import demandes as service
from socle.app import Routeur
from socle.identite import Moi, exiger
from socle.vues import Vue

routeur = Routeur(prefix="/demandes")
DepotDep = Annotated[DepotDemandes, Depends()]


@routeur.get("/")
def liste(vue: Vue, depot: DepotDep, page: int = 1) -> HTMLResponse:
    pagination = depot.paginer(page)
    return vue.page("pages/demandes/liste.html", page=pagination, total=service.total(depot))


@routeur.get("/{ident}")
def fiche(ident: int, vue: Vue, depot: DepotDep, moi: Moi) -> HTMLResponse:
    demande = depot.obtenir(ident)
    peut_valider = moi.a_le_role("valideur")
    return vue.page("pages/demandes/fiche.html", demande=demande, peut_valider=peut_valider)


@routeur.post("/nouvelle")
def creer(vue: Vue, depot: DepotDep, donnees: Annotated[FormDemande, Form()]) -> RedirectResponse:
    demande = service.creer(depot, donnees)
    return vue.rediriger(f"/demandes/{demande.id}")


@routeur.post("/{ident}/valider", dependencies=[exiger("valideur")])
def valider(ident: int, vue: Vue, depot: DepotDep) -> RedirectResponse:
    service.valider(depot, ident)
    return vue.rediriger(f"/demandes/{ident}")
