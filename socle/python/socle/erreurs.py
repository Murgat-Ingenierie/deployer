"""Pages d'erreur en français, sans traceback ni détail technique."""

import html
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from http import HTTPStatus

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from jinja2 import Environment
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.types import Scope

from socle.fichiers import FichierRefuse
from socle.figer import figer
from socle.identite import Interdit, NonConnecte

journal = logging.getLogger("socle.erreurs")

GABARIT = "socle/erreur.html"
TITRES = {
    400: "Demande incorrecte",
    401: "Connexion requise",
    403: "Accès refusé",
    404: "Page introuvable",
    405: "Action impossible",
    413: "Envoi trop volumineux",
    422: "Formulaire à corriger",
    500: "Erreur",
}
MESSAGES = {
    400: "La demande n'a pas pu être lue. Recharge la page puis réessaie.",
    401: "Ouvre l'app depuis son adresse : la connexion passe par la plateforme.",
    403: "Action refusée : elle ne venait pas de l'app elle-même. Recharge la page et réessaie.",
    404: "Cette page n'existe pas, ou elle ne t'est pas accessible.",
    405: "Cette action n'est pas possible à cette adresse.",
    413: "Le contenu envoyé est trop volumineux.",
    422: "Certains champs du formulaire sont à corriger.",
    500: "Une erreur est survenue. Réessaie dans un instant ; si elle revient, signale-la.",
}
MESSAGES_CHAMPS = {
    "missing": "Ce champ est obligatoire.",
    "string_type": "Un texte est attendu.",
    "string_too_short": "Ce texte est trop court.",
    "string_too_long": "Ce texte est trop long.",
    "string_pattern_mismatch": "Le format n'est pas le bon.",
    "int_parsing": "Un nombre entier est attendu.",
    "int_from_float": "Un nombre entier est attendu.",
    "float_parsing": "Un nombre est attendu.",
    "decimal_parsing": "Un nombre est attendu.",
    "decimal_max_digits": "Ce nombre a trop de chiffres.",
    "decimal_max_places": "Ce nombre a trop de chiffres après la virgule.",
    "greater_than": "La valeur est trop petite.",
    "greater_than_equal": "La valeur est trop petite.",
    "less_than": "La valeur est trop grande.",
    "less_than_equal": "La valeur est trop grande.",
    "date_parsing": "Une date valide est attendue.",
    "date_from_datetime_parsing": "Une date valide est attendue.",
    "datetime_parsing": "Une date et une heure valides sont attendues.",
    "bool_parsing": "Oui ou non est attendu.",
    "literal_error": "Ce choix n'est pas proposé.",
    "enum": "Ce choix n'est pas proposé.",
    "extra_forbidden": "Ce champ n'est pas attendu.",
    "too_short": "Il manque des éléments.",
    "too_long": "Il y a trop d'éléments.",
}
_SECOURS = (
    '<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>{titre}</title></head>'
    '<body><main><h1>{titre}</h1><p>{message}</p><p><a href="/">Revenir à l’accueil</a></p>'
    "</main></body></html>"
)


class Introuvable(Exception):
    """Objet absent ou invisible pour la personne : 404 (n'avoue jamais l'existence)."""


@dataclass(frozen=True, slots=True)
class ChampEnErreur:
    nom: str
    message: str


def vues_de(scope: Scope) -> Environment | None:
    contexte = getattr(getattr(scope.get("app"), "state", None), "socle", None)
    vues = getattr(contexte, "vues", None)
    return vues if isinstance(vues, Environment) else None


def est_htmx(scope: Scope) -> bool:
    return Headers(scope=scope).get("hx-request") == "true"


def _rendre(
    vues: Environment | None,
    statut: int,
    message: str,
    champs: Sequence[ChampEnErreur],
    scope: Scope,
) -> str:
    titre = TITRES.get(statut, f"Erreur {statut}")
    if vues is not None:
        try:
            return vues.get_template(GABARIT).render(
                moi=None,
                chemin=scope["path"],
                htmx=est_htmx(scope),
                statut=statut,
                titre_erreur=titre,
                message=message,
                champs=list(champs),
            )
        except Exception:
            journal.exception("page d'erreur %s impossible à rendre", statut)
    return _SECOURS.format(titre=html.escape(titre), message=html.escape(message))


def reponse_erreur(
    vues: Environment | None,
    statut: int,
    scope: Scope,
    *,
    message: str | None = None,
    champs: Sequence[ChampEnErreur] = (),
) -> HTMLResponse:
    """Page d'erreur ; sous htmx, un 401 demande en plus le rechargement de la page."""
    texte = message or MESSAGES.get(statut, "La demande n'a pas pu aboutir.")
    reponse = HTMLResponse(_rendre(vues, statut, texte, champs, scope), status_code=statut)
    if statut == HTTPStatus.UNAUTHORIZED and est_htmx(scope):
        reponse.headers["HX-Refresh"] = "true"
    return reponse


def champs_en_erreur(erreurs: Sequence[object]) -> list[ChampEnErreur]:
    champs: list[ChampEnErreur] = []
    for erreur in erreurs:
        if not isinstance(erreur, Mapping):
            continue
        emplacement = erreur.get("loc", ())
        noms = [str(morceau) for morceau in emplacement if isinstance(morceau, str)]
        nom = noms[-1] if len(noms) > 1 else "formulaire"
        genre = str(erreur.get("type", ""))
        message = MESSAGES_CHAMPS.get(genre, "Valeur invalide.")
        if genre == "value_error":
            message = str(erreur.get("msg", "")).removeprefix("Value error, ") or message
        champs.append(ChampEnErreur(nom=nom, message=message))
    return champs


def message_interdit(requete: Request, erreur: Exception) -> str:
    """403 : les rôles dont l'un manque. Écriture d'un objet commun (raison posée par le
    socle) : la cause est souvent le dépôt (ecrire_commun), pas app/acces.py ; le journal le dit
    à qui développe, la page reste pour la personne."""
    roles = erreur.roles if isinstance(erreur, Interdit) else ("?",)
    if isinstance(erreur, Interdit) and erreur.raison:
        journal.warning("403 sur %s : %s", requete.url.path, erreur)
    noms = " ou ".join(f"« {role} »" for role in roles)
    return f"Il te manque le rôle {noms} de cette app. Demande-le à la personne qui gère l'app."


def champs_du_fichier(erreur: Exception) -> list[ChampEnErreur]:
    if isinstance(erreur, FichierRefuse):
        return [ChampEnErreur(nom=erreur.champ, message=erreur.message)]
    return []


def installer(app: FastAPI, vues: Environment) -> None:
    """Branche les pages d'erreur françaises sur l'app."""

    async def non_connecte(requete: Request, erreur: Exception) -> Response:
        journal.info("401 sur %s : %s", requete.url.path, erreur)
        return reponse_erreur(vues, 401, requete.scope)

    async def interdit(requete: Request, erreur: Exception) -> Response:
        return reponse_erreur(vues, 403, requete.scope, message=message_interdit(requete, erreur))

    async def introuvable(requete: Request, _erreur: Exception) -> Response:
        return reponse_erreur(vues, 404, requete.scope)

    async def invalide(requete: Request, erreur: Exception) -> Response:
        erreurs = erreur.errors() if isinstance(erreur, RequestValidationError) else ()
        return reponse_erreur(vues, 422, requete.scope, champs=champs_en_erreur(erreurs))

    async def fichier_refuse(requete: Request, erreur: Exception) -> Response:
        return reponse_erreur(vues, 422, requete.scope, champs=champs_du_fichier(erreur))

    async def http(requete: Request, erreur: Exception) -> Response:
        if not isinstance(erreur, HTTPException):
            return reponse_erreur(vues, 500, requete.scope)
        if erreur.status_code < HTTPStatus.BAD_REQUEST:
            return Response(status_code=erreur.status_code, headers=erreur.headers)
        reponse = reponse_erreur(vues, erreur.status_code, requete.scope)
        if erreur.headers:
            reponse.headers.update(erreur.headers)
        return reponse

    app.add_exception_handler(NonConnecte, non_connecte)
    app.add_exception_handler(Interdit, interdit)
    app.add_exception_handler(Introuvable, introuvable)
    app.add_exception_handler(RequestValidationError, invalide)
    app.add_exception_handler(FichierRefuse, fichier_refuse)
    app.add_exception_handler(HTTPException, http)


figer(__name__)
