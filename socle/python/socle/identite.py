"""Identité de la personne connectée, lue dans les en-têtes posés par oauth2-proxy.

Traefik efface ces en-têtes en amont et oauth2-proxy les pose : l'app ne fait confiance
qu'à eux, et refuse (401) toute forme douteuse plutôt que de deviner.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, params
from starlette.datastructures import Headers
from starlette.requests import HTTPConnection

from socle.figer import figer
from socle.reglages import Reglages
from socle.roles import NOM_RESERVE, Role, valider_nom

ENTETE_EMAIL = "x-auth-request-email"
ENTETE_GROUPES = "x-auth-request-groups"
ENTETES_INTERDITS = frozenset(
    {"x-forwarded-email", "x-forwarded-user", "remote-user", "authorization"}
)
_ENTETES_IDENTITE = ENTETES_INTERDITS | {ENTETE_EMAIL, ENTETE_GROUPES}
_EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")
EMAIL_MAX = 254
GROUPE_MAX = 200
GROUPES_MAX = 500


class NonConnecte(Exception):
    """Identité absente ou douteuse : 401."""


class Interdit(Exception):
    """Rôle manquant : 403. Plusieurs rôles : l'un d'eux suffit (Interdit("valideur", "compta")).

    raison : pour le journal et les tests, jamais pour la page (écriture d'un objet commun :
    « ecrire_commun du dépôt »).
    """

    def __init__(self, role: str, *autres: str, raison: str = "") -> None:
        roles = (role, *autres)
        message = f"rôle manquant : {' ou '.join(roles)}"
        super().__init__(f"{message} ({raison})" if raison else message)
        self.role = role
        self.roles = roles
        self.raison = raison


@dataclass(frozen=True, slots=True)
class Personne:
    email: str
    roles_app: frozenset[str]
    admin: bool
    _bruts: frozenset[str] = field(repr=False, compare=False)

    def a_le_role(self, role: str) -> bool:
        return self.admin or role in self.roles_app


def _verifier_noms(entetes: Headers) -> None:
    for cle, _valeur in entetes.raw:
        nom = cle.decode("latin-1").lower()
        if nom in ENTETES_INTERDITS:
            raise NonConnecte(f"en-tête d'identité interdit : {nom}")
        normalise = nom.replace("_", "-")
        identite = normalise in _ENTETES_IDENTITE or normalise.startswith("x-auth-request-")
        if "_" in nom and identite:
            raise NonConnecte(f"en-tête d'identité déguisé : {nom}")


def _email(entetes: Headers) -> str:
    lignes = entetes.getlist(ENTETE_EMAIL)
    if len(lignes) != 1:
        raise NonConnecte(f"{len(lignes)} en-tête(s) {ENTETE_EMAIL} au lieu d'un")
    email = lignes[0].strip().lower()
    if len(email) > EMAIL_MAX or not _EMAIL.fullmatch(email):
        raise NonConnecte("adresse e-mail invalide")
    return email


def _groupes(entetes: Headers) -> frozenset[str]:
    groupes: list[str] = []
    for ligne in entetes.getlist(ENTETE_GROUPES):
        for morceau in ligne.split(","):
            groupe = morceau.strip()
            if 1 <= len(groupe) <= GROUPE_MAX:
                groupes.append(groupe)
    return frozenset(groupes[:GROUPES_MAX])


def lire(entetes: Headers, *, nom_app: str, role_admin: str, roles: Mapping[str, Role]) -> Personne:
    _verifier_noms(entetes)
    email = _email(entetes)
    bruts = _groupes(entetes)
    prefixe = f"role:app-{nom_app}:"
    admin = f"role:{role_admin}" in bruts or f"{prefixe}{NOM_RESERVE}" in bruts
    roles_app = frozenset(
        nom for nom, role in roles.items() if f"{prefixe}{nom}" in bruts or role.aussi & bruts
    )
    return Personne(email=email, roles_app=roles_app, admin=admin, _bruts=bruts)


async def personne(conn: HTTPConnection) -> Personne:
    """La personne de la requête ; dépendance de chaque route (socle.app.Routeur)."""
    contexte = getattr(conn.app.state, "socle", None)
    reglages = getattr(contexte, "reglages", None)
    roles = getattr(contexte, "roles", None)
    if not isinstance(reglages, Reglages) or not isinstance(roles, Mapping):
        raise RuntimeError("app.state.socle absent : l'app doit être créée par creer_app")
    # Les middlewares du socle refusent déjà une app non démarrée ; si la pile est contournée
    # (démarrage jamais vu par le socle), chaque route le refuse encore ici.
    if getattr(getattr(contexte, "demarrage", None), "verifie", None) is not True:
        raise RuntimeError("app non vérifiée au démarrage (lifespan du socle) : aucune page servie")
    return lire(conn.headers, nom_app=reglages.nom_app, role_admin=reglages.role_admin, roles=roles)


Moi = Annotated[Personne, Depends(personne)]

_roles_exiges: set[str] = set()


def roles_exiges() -> frozenset[str]:
    """Rôles passés à exiger() depuis le démarrage du processus."""
    return frozenset(_roles_exiges)


class _Garde:
    """Dépendance qui exige un rôle, ou l'un de plusieurs rôles ; les attributs _socle_role (le
    premier) et _socle_roles (tous) servent aux tests de matrice et au démarrage."""

    def __init__(self, role: str, *autres: str) -> None:
        self._socle_role = role
        self._socle_roles = (role, *autres)

    def __repr__(self) -> str:
        return f"exiger({', '.join(map(repr, self._socle_roles))})"

    async def __call__(self, moi: Moi) -> None:
        if not any(moi.a_le_role(role) for role in self._socle_roles):
            raise Interdit(*self._socle_roles)


def exiger(role: str, *autres: str) -> params.Depends:
    """Garde de route : 403 si la personne n'a aucun des rôles. Un rôle (exiger("valideur")) ou
    plusieurs, dont l'un suffit (exiger("chef", "direction")). « admin » est admis."""
    roles = (role, *autres)
    for nom in roles:
        if not isinstance(nom, str):
            raise TypeError(f"exiger() reçoit des noms de rôle (textes), pas {nom!r}")
        if nom != NOM_RESERVE:
            valider_nom(nom)
    if len(set(roles)) != len(roles):
        raise ValueError(f"exiger{roles} : chaque rôle une seule fois")
    _roles_exiges.update(roles)
    return params.Depends(_Garde(role, *autres))


figer(__name__)
