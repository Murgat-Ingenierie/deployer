"""Middlewares ASGI de sécurité : même origine pour les écritures, en-têtes de réponse, taille
des corps de requête.

Les décisions (méthodes sûres, chemin de santé) portent sur des littéraux, et le module est figé
(socle.figer) : le code métier ne les change pas.
"""

import logging
from collections.abc import Iterable
from http import HTTPStatus
from urllib.parse import parse_qs

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from socle.erreurs import reponse_erreur, vues_de
from socle.figer import figer

journal = logging.getLogger("socle.securite")

CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)
ENTETES = (
    ("content-security-policy", CSP),
    ("x-content-type-options", "nosniff"),
    ("referrer-policy", "same-origin"),
    ("x-frame-options", "DENY"),
    ("cross-origin-opener-policy", "same-origin"),
    ("permissions-policy", "camera=(), microphone=(), geolocation=()"),
)
CACHE_IMMUABLE = "public, max-age=31536000, immutable"
CACHE_A_VERIFIER = "no-cache"
CACHE_INTERDIT = "no-store"
# Seules ces réponses d'un fichier versionné (?v=…) peuvent rester en cache un an.
STATUTS_IMMUABLES = frozenset({200, 304})
# Corps de requête refusé au-delà (413) : une app tient dans 512 Mo de mémoire.
CORPS_MAX = 10 * 1024 * 1024
_GERES = frozenset({nom for nom, _ in ENTETES} | {"cache-control"})


class MemeOrigine:
    """Refuse (403) toute écriture qui ne vient pas de l'app elle-même."""

    def __init__(self, app: ASGIApp, *, origine: str) -> None:
        self.app = app
        self.origine = origine

    def _acceptee(self, scope: Scope) -> bool:
        entetes = Headers(scope=scope)
        sites = entetes.getlist("sec-fetch-site")
        if sites:
            return sites == ["same-origin"]
        return entetes.getlist("origin") == [self.origine]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in ("GET", "HEAD")
            and scope["path"] != "/healthz"
            and not self._acceptee(scope)
        ):
            journal.warning("écriture d'une autre origine : %s %s", scope["method"], scope["path"])
            reponse = reponse_erreur(vues_de(scope), 403, scope)
            await reponse(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _cache_control(scope: Scope, statut: int) -> str:
    if not str(scope["path"]).startswith("/static/"):
        return CACHE_INTERDIT
    parametres = parse_qs(bytes(scope.get("query_string", b"")).decode("latin-1"))
    if "v" in parametres and statut in STATUTS_IMMUABLES:
        return CACHE_IMMUABLE
    return CACHE_A_VERIFIER


def _filtrer(brutes: Iterable[tuple[bytes, bytes]], cache: str) -> list[tuple[bytes, bytes]]:
    gardees: list[tuple[bytes, bytes]] = []
    for cle, valeur in brutes:
        nom = cle.decode("latin-1").lower()
        if nom == "set-cookie" or nom.startswith("access-control-"):
            journal.warning("en-tête de réponse retiré : %s", nom)
        elif nom not in _GERES:
            gardees.append((cle, valeur))
    gardees.extend((nom.encode("latin-1"), valeur.encode("latin-1")) for nom, valeur in ENTETES)
    gardees.append((b"cache-control", cache.encode("latin-1")))
    return gardees


def _longueur_annoncee(scope: Scope) -> int | None:
    valeurs = Headers(scope=scope).getlist("content-length")
    if len(valeurs) != 1 or not valeurs[0].strip().isdigit():
        return None
    return int(valeurs[0])


def _borner(receive: Receive) -> Receive:
    """Lecture du corps bornée à CORPS_MAX octets : au-delà, 413 (page d'erreur du socle)."""
    recus = 0

    async def recevoir() -> Message:
        nonlocal recus
        message = await receive()
        if message["type"] == "http.request":
            recus += len(message.get("body", b""))
            if recus > CORPS_MAX:
                raise HTTPException(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        return message

    return recevoir


def _demarree(scope: Scope) -> bool:
    """Contrôles du démarrage passés (socle.app, lifespan) : sinon l'app ne sert rien."""
    contexte = getattr(getattr(scope.get("app"), "state", None), "socle", None)
    return getattr(getattr(contexte, "demarrage", None), "verifie", None) is True


class GardeReponses:
    """Pose les en-têtes de sécurité sur chaque réponse ; page 500 si l'app plante.

    Borne aussi le corps des requêtes (CORPS_MAX) : la page 413 reçoit les mêmes en-têtes.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        commencee = False

        async def envoyer(message: Message) -> None:
            nonlocal commencee
            if message["type"] == "http.response.start":
                commencee = True
                statut = int(message["status"])
                entetes = _filtrer(message.get("headers", ()), _cache_control(scope, statut))
                message = {**message, "headers": entetes}
            await send(message)

        if not _demarree(scope):
            journal.error("requête refusée : l'app n'a pas passé les contrôles du démarrage")
            reponse = reponse_erreur(vues_de(scope), 500, scope)
            await reponse(scope, receive, envoyer)
            return
        longueur = _longueur_annoncee(scope)
        if longueur is not None and longueur > CORPS_MAX:
            reponse = reponse_erreur(vues_de(scope), HTTPStatus.REQUEST_ENTITY_TOO_LARGE, scope)
            await reponse(scope, receive, envoyer)
            return
        try:
            await self.app(scope, _borner(receive), envoyer)
        except Exception:
            if commencee:
                raise
            reponse = reponse_erreur(vues_de(scope), 500, scope)
            await reponse(scope, receive, envoyer)
            raise


figer(__name__)
