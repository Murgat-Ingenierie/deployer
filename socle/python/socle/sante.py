"""GET /healthz : l'app est prête (base joignable, aucune dépendance remplacée)."""

import logging
from collections.abc import Callable

from fastapi import FastAPI
from sqlalchemy import text
from starlette.responses import JSONResponse

from socle.base import Moteurs
from socle.figer import figer
from socle.reglages import Reglages

journal = logging.getLogger("socle.sante")

CHEMIN = "/healthz"


def _erreur(raison: str) -> JSONResponse:
    return JSONResponse({"etat": "erreur", "raison": raison}, status_code=500)


def ajouter_sante(app: FastAPI, moteurs: Moteurs, reglages: Reglages) -> Callable[[], JSONResponse]:
    """Ajoute /healthz (sans identité) et renvoie sa fonction, que creer_app reconnaît."""

    def sante() -> JSONResponse:
        if app.dependency_overrides:
            journal.error("dependency_overrides n'est pas vide")
            return _erreur("dépendances remplacées")
        try:
            with moteurs.lecture.connect() as connexion:
                connexion.execute(text("SELECT 1"))
        except Exception:
            journal.exception("base injoignable")
            return _erreur("base injoignable")
        etat = {"etat": "ok", "app": reglages.nom_app, "version": reglages.version_socle}
        return JSONResponse(etat)

    app.add_api_route(
        CHEMIN, sante, methods=["GET"], include_in_schema=False, response_class=JSONResponse
    )
    return sante


figer(__name__)
