"""Pages des demandes : liste paginée, saisie, fiche, décision d'un valideur, synthèse (htmx),
bilan par mois et par budget, export CSV (valideur ou compta).

Chaque gestionnaire appelle le service puis rend la vue : aucune règle métier ici.
"""

from typing import Annotated

from fastapi import Depends, Form, Query
from fastapi.responses import HTMLResponse, Response

from app.depots.demandes import DepotDemandes
from app.formulaires.demandes import FormDemande, FormValidation
from app.modeles.demandes import Statut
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
def liste(
    vue: Vue,
    service: Service,
    page: Annotated[int, Query(ge=1)] = 1,
    statut: Annotated[Statut | None, Query()] = None,
) -> HTMLResponse:
    return vue.page(
        "pages/demandes/liste.html",
        demandes=service.page(page, statut),
        synthese=service.synthese(),
        filtre=statut,
    )


@routeur.get("/collegue")
def collegue(
    vue: Vue,
    service: Service,
    equipe: Annotated[str, Query(min_length=1, max_length=254)],
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Demandes d'un collègue de l'équipe : la valeur du critère de portée est remplacée."""
    return vue.page(
        "pages/demandes/liste.html",
        demandes=service.page(page, equipe=equipe),
        synthese=service.synthese(),
    )


@routeur.get("/synthese")
def synthese(vue: Vue, service: Service) -> HTMLResponse:
    return vue.fragment("fragments/demandes/synthese.html", synthese=service.synthese())


@routeur.get("/bilan")
def bilan(vue: Vue, service: Service) -> HTMLResponse:
    return vue.page(
        "pages/demandes/bilan.html",
        par_mois=service.bilan_par_mois(),
        par_budget=service.bilan_par_budget(),
        peut_exporter=service.peut_exporter(),
    )


@routeur.get("/export", dependencies=[exiger("valideur", "compta")])
def exporter(vue: Vue, service: Service) -> Response:
    return vue.telecharger(service.export())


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
