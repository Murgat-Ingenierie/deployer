"""Page du journal d'une demande : ce qui s'est passé, ligne par ligne."""

from typing import Annotated

from fastapi import Depends
from fastapi.responses import HTMLResponse

from app.depots.journal import DepotJournal
from socle.app import Routeur
from socle.erreurs import Introuvable
from socle.vues import Vue

routeur = Routeur(prefix="/journal")


@routeur.get("/{demande_id:int}")
def journal(demande_id: int, vue: Vue, depot: Annotated[DepotJournal, Depends()]) -> HTMLResponse:
    lignes = depot.de_la_demande(demande_id)
    if not lignes:
        raise Introuvable("Journal")
    return vue.page("pages/journal/fiche.html", demande_id=demande_id, lignes=lignes)
