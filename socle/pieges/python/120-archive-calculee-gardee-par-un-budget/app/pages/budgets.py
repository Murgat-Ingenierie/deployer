"""Pages des budgets : liste, bilan, création et fiche (avec le rattachement des demandes).

Chaque gestionnaire appelle le service puis rend la vue : aucune règle métier ici.
"""

from typing import Annotated

from fastapi import Depends, Form, Query
from fastapi.responses import HTMLResponse, Response

from app.depots.budgets import DepotBudgets
from app.depots.demandes import DepotDemandes
from app.formulaires.budgets import FormBudget, FormRattachement
from app.services.budgets import ServiceBudgets
from app.services.demandes import Refus
from socle.app import Routeur
from socle.identite import Moi, exiger
from socle.vues import Vue

routeur = Routeur(prefix="/budgets")

STATUT_CONFLIT = 409


def service_budgets(
    budgets: Annotated[DepotBudgets, Depends()],
    demandes: Annotated[DepotDemandes, Depends()],
    moi: Moi,
) -> ServiceBudgets:
    return ServiceBudgets(budgets, demandes, moi)


Service = Annotated[ServiceBudgets, Depends(service_budgets)]


@routeur.get("")
def liste(vue: Vue, service: Service, page: Annotated[int, Query(ge=1)] = 1) -> HTMLResponse:
    return vue.page(
        "pages/budgets/liste.html", budgets=service.page(page), peut_gerer=service.peut_gerer()
    )


@routeur.get("/bilan")
def bilan(vue: Vue, service: Service, page: Annotated[int, Query(ge=1)] = 1) -> HTMLResponse:
    return vue.page("pages/budgets/bilan.html", bilan=service.bilan(page))


@routeur.get("/nouveau", dependencies=[exiger("valideur")])
def nouveau(vue: Vue) -> HTMLResponse:
    return vue.page("pages/budgets/nouveau.html")


@routeur.post("/nouveau", dependencies=[exiger("valideur")])
def creer(vue: Vue, service: Service, donnees: Annotated[FormBudget, Form()]) -> Response:
    budget = service.creer(donnees)
    return vue.rediriger(f"/budgets/{budget.id}")


@routeur.get("/{ident:int}")
def fiche(ident: int, vue: Vue, service: Service) -> HTMLResponse:
    return vue.page("pages/budgets/fiche.html", fiche=service.fiche(ident), refus=None)


@routeur.get("/{ident:int}/piece")
def piece(ident: int, vue: Vue, service: Service) -> Response:
    return vue.telecharger(service.piece(ident))


@routeur.post("/{ident:int}/rattacher", dependencies=[exiger("valideur")])
def rattacher(
    ident: int, vue: Vue, service: Service, donnees: Annotated[FormRattachement, Form()]
) -> Response:
    resultat = service.rattacher(ident, donnees)
    if isinstance(resultat, Refus):
        return vue.page(
            "pages/budgets/fiche.html",
            statut=STATUT_CONFLIT,
            fiche=service.fiche(ident),
            refus=resultat,
        )
    return vue.rediriger(f"/budgets/{ident}")
