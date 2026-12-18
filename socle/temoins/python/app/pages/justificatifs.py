"""Pages des justificatifs : joindre un fichier à sa demande, le télécharger.

Chaque gestionnaire appelle le service puis rend la vue : aucune règle métier ici.
"""

from typing import Annotated

from fastapi import Depends, File, Form, UploadFile
from fastapi.responses import Response

from app.depots.demandes import DepotDemandes
from app.formulaires.justificatifs import FormJustificatif
from app.services.demandes import Refus
from app.services.justificatifs import Envoi, ServiceJustificatifs
from socle.app import Routeur
from socle.fichiers import lire_envoi
from socle.identite import Moi
from socle.vues import Vue

routeur = Routeur(prefix="/justificatifs")

STATUT_A_CORRIGER = 422
EXEMPLE_PDF = "%PDF-1.4\n% Justificatif d'exemple\n"


def service_justificatifs(
    depot: Annotated[DepotDemandes, Depends()], moi: Moi
) -> ServiceJustificatifs:
    return ServiceJustificatifs(depot, moi)


Service = Annotated[ServiceJustificatifs, Depends(service_justificatifs)]


def envoi_du_justificatif(
    donnees: Annotated[FormJustificatif, Form()],
    fichier: Annotated[UploadFile | None, File(examples=[EXEMPLE_PDF])] = None,
) -> Envoi:
    """Le libellé (formulaire) et le fichier, reçus ensemble : taille et type vérifiés ici.
    Aucun fichier choisi : lire_envoi rend None, le service décide."""
    return Envoi(donnees, lire_envoi(fichier, champ="fichier"))


@routeur.get("/{ident:int}")
def telecharger(ident: int, vue: Vue, service: Service) -> Response:
    return vue.telecharger(service.fichier(ident))


@routeur.post("/{ident:int}")
def joindre(
    ident: int,
    vue: Vue,
    service: Service,
    envoi: Annotated[Envoi, Depends(envoi_du_justificatif)],
) -> Response:
    resultat = service.joindre(ident, envoi)
    if isinstance(resultat, Refus):
        return vue.page(
            "pages/justificatifs/refus.html", statut=STATUT_A_CORRIGER, refus=resultat, ident=ident
        )
    return vue.rediriger(f"/demandes/{ident}")
