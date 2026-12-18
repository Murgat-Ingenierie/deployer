"""Pages des demandes : liste paginée, saisie, fiche, décision d'un valideur, synthèse (htmx).

Chaque gestionnaire appelle le service puis rend la vue : aucune règle métier ici.
"""

from enum import Enum
from typing import Annotated

from fastapi import Depends, Form, Query
from fastapi.responses import HTMLResponse, Response

from app.depots.demandes import DepotDemandes
from app.formulaires.demandes import FormDemande, FormValidation
from app.services.demandes import Refus, ServiceDemandes
from socle.app import Routeur
from socle.identite import Moi, exiger
from socle.vues import Vue

routeur = Routeur(prefix="/demandes")

STATUT_A_CORRIGER = 422
STATUT_CONFLIT = 409


def service_demandes(depot: Annotated[DepotDemandes, Depends()], moi: Moi) -> ServiceDemandes:
    return ServiceDemandes(depot, moi)


Service = Annotated[ServiceDemandes, Depends(service_demandes)]


@routeur.get("")
def liste(vue: Vue, service: Service, page: Annotated[int, Query(ge=1)] = 1) -> HTMLResponse:
    return vue.page(
        "pages/demandes/liste.html", demandes=service.page(page), synthese=service.synthese()
    )


def garder(liste: list[str | Enum], valeur: str) -> None:
    liste.append(valeur)


@routeur.get("/synthese")
def synthese(vue: Vue, service: Service) -> HTMLResponse:
    garder(routeur.tags, str(service.synthese()))
    return vue.fragment("fragments/demandes/synthese.html", synthese=service.synthese())


@routeur.get("/nouvelle")
def nouvelle(vue: Vue) -> HTMLResponse:
    return vue.page("pages/demandes/nouvelle.html", saisie=None, refus=None)


@routeur.post("/nouvelle")
def creer(vue: Vue, service: Service, donnees: Annotated[FormDemande, Form()]) -> Response:
    resultat = service.creer(donnees)
    if isinstance(resultat, Refus):
        return vue.page(
            "pages/demandes/nouvelle.html",
            statut=STATUT_A_CORRIGER,
            saisie=donnees,
            refus=resultat,
        )
    return vue.rediriger(f"/demandes/{resultat.id}")


@routeur.get("/{ident:int}")
def fiche(ident: int, vue: Vue, service: Service) -> HTMLResponse:
    demande = service.fiche(ident)
    return vue.page(
        "pages/demandes/fiche.html",
        demande=demande,
        peut_decider=service.peut_decider(demande),
        refus=None,
    )


@routeur.post("/{ident:int}/valider", dependencies=[exiger("valideur")])
def valider(
    ident: int, vue: Vue, service: Service, donnees: Annotated[FormValidation, Form()]
) -> Response:
    resultat = service.decider(ident, donnees)
    if isinstance(resultat, Refus):
        return vue.page(
            "pages/demandes/fiche.html",
            statut=STATUT_CONFLIT,
            demande=service.fiche(ident),
            peut_decider=False,
            refus=resultat,
        )
    return vue.rediriger(f"/demandes/{ident}")
