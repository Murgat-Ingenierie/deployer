"""Matrice des rôles : chaque route gardée par exiger(r) refuse et admet exactement ce qu'il faut.

Les rôles de l'app et ses admins se listent par e-mail dans app/acces.py ; Keycloak ne donne que
l'admin de la plateforme (role:<ROLE_ADMIN>), aucun groupe ne donne un rôle de l'app. Pour chaque
route, la matrice essaie des personnes d'essai (connecte(email, *rôles) : rôles posés par les
tests), puis, telles que la plateforme les envoie, la première personne listée de chaque rôle et
le premier admin de app/acces.py, la même en majuscules et une voisine (même domaine).

Refus attendu : 403 exactement. Accès attendu : ni 401 ni 403, et pas d'erreur serveur (404,
422, 2xx, 3xx admis : les paramètres de chemin sont fictifs et les formulaires vides). Une garde
à plusieurs rôles (exiger("chef", "direction")) admet chacun d'eux seul ; plusieurs gardes sur
une route s'appliquent toutes.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from socle.identite import Interdit, Personne, exiger
from socle.roles import Roles
from tests.socle.parcours import (
    EMAIL_ADMIN,
    EMAIL_ESSAI,
    INTERDIT,
    NON_CONNECTE,
    Connecte,
    RouteApp,
    contexte_socle,
    demander,
    entetes_identite,
    est_erreur_serveur,
    inventorier,
)

ROLES_PAR_DEFAUT_KEYCLOAK = (
    "role:default-roles-x",
    "role:offline_access",
    "role:uma_authorization",
)


@dataclass(frozen=True, slots=True)
class Cas:
    libelle: str
    accepte: bool
    roles: tuple[str, ...] | None = None  # rôles d'essai (connecte) ; None : app/acces.py seul
    groupes: tuple[str, ...] = ()  # en-tête X-Auth-Request-Groups
    email: str = EMAIL_ESSAI


@dataclass(frozen=True, slots=True)
class Cadre:
    nom_app: str
    role_admin: str
    declares: Roles

    def admet(self, email: str, gardes: tuple[frozenset[str], ...]) -> bool:
        """Ce que app/acces.py donne à cet e-mail, sans groupe Keycloak : l'accès à la route."""
        email = email.lower()
        if email in self.declares.admins:
            return True
        siens = {nom for nom, role in self.declares.items() if email in role.personnes}
        return all(garde & siens for garde in gardes)

    def groupes_sans_effet(self, roles: frozenset[str]) -> tuple[str, ...]:
        """Groupes Keycloak qui portent le nom des rôles de l'app : aucun ne donne un rôle."""
        noms = sorted(roles | {"admin"})
        groupes = (
            *ROLES_PAR_DEFAUT_KEYCLOAK,
            *(f"role:app-{self.nom_app}:{nom}" for nom in noms),
            *(f"role:{nom}" for nom in noms),
            f"role:{self.role_admin.upper()}",
        )
        return tuple(groupe for groupe in groupes if groupe != f"role:{self.role_admin}")

    def listees(self) -> list[tuple[str, str]]:
        """(libellé, e-mail) : le premier admin et la première personne de chaque rôle."""
        admins = self.declares.admins
        listees = [("admin listé dans app/acces.py", admins[0])] if admins else []
        for nom, role in sorted(self.declares.items()):
            if role.personnes:
                listees.append((f"listé pour {nom} dans app/acces.py", role.personnes[0]))
        return listees


def _cas_fixes(route: RouteApp, cadre: Cadre) -> list[Cas]:
    return [
        Cas("sans rôle", accepte=False, roles=()),
        Cas("rôles de l'app", accepte=True, roles=tuple(sorted(route.roles))),
        Cas("admin de l'app", accepte=True, roles=("admin",)),
        Cas(
            "admin de la plateforme",
            accepte=True,
            groupes=(f"role:{cadre.role_admin}",),
            email=EMAIL_ADMIN,
        ),
        Cas(
            "groupes Keycloak au nom des rôles",
            cadre.admet(EMAIL_ESSAI, route.gardes),
            groupes=cadre.groupes_sans_effet(route.roles),
        ),
    ]


def _cas_des_listes(route: RouteApp, cadre: Cadre) -> list[Cas]:
    """Personnes de app/acces.py telles que la plateforme les envoie : la même en majuscules a
    les mêmes droits, une voisine (même domaine, autre nom) n'a que les siens."""
    cas: list[Cas] = []
    for libelle, email in cadre.listees():
        local, domaine = email.rsplit("@", 1)
        voisine = f"{local}x@{domaine}"
        admis, voisine_admise = cadre.admet(email, route.gardes), cadre.admet(voisine, route.gardes)
        cas += [
            Cas(f"{libelle} ({email})", admis, email=email),
            Cas(f"{libelle}, en majuscules", admis, email=email.upper()),
            Cas(f"voisine de {email} ({voisine})", voisine_admise, email=voisine),
        ]
    return cas


def _tous(gardes: tuple[frozenset[str], ...]) -> frozenset[str]:
    return frozenset(role for garde in gardes for role in garde)


def _cas_manquants(gardes: tuple[frozenset[str], ...]) -> list[Cas]:
    """Route à plusieurs gardes : les rôles de l'une manquent (sauf si le reste contient
    admin), refus."""
    tous = _tous(gardes)
    return [
        Cas(f"sans le rôle {' ni '.join(sorted(garde))}", accepte=False, roles=tuple(sorted(reste)))
        for garde in gardes
        if (reste := tous - garde) and "admin" not in reste
    ]


def _cas_l_un_suffit(gardes: tuple[frozenset[str], ...]) -> list[Cas]:
    """Garde à plusieurs rôles (exiger("chef", "direction")) : chacun seul suffit."""
    cas: list[Cas] = []
    for garde in gardes:
        for role in sorted(garde) if len(garde) > 1 else ():
            ensemble = (_tous(gardes) - garde) | {role}
            if all(g & ensemble for g in gardes):
                cas.append(Cas(f"{role} seul parmi {sorted(garde)}", True, tuple(sorted(ensemble))))
    return cas


def _conforme(cas: Cas, statut: int) -> bool:
    if cas.accepte:
        return statut not in {NON_CONNECTE, INTERDIT} and not est_erreur_serveur(statut)
    return statut == INTERDIT


@dataclass
class Navigateurs:
    """Un navigateur par personne d'essai (connecte), et celui sans identité (client)."""

    connecte: Connecte
    client: TestClient
    ouverts: dict[tuple[str, tuple[str, ...]], TestClient]

    def statut(self, cas: Cas, methode: str, chemin: str) -> int:
        if cas.roles is None:
            identite = entetes_identite(cas.email, cas.groupes)
            return demander(self.client, methode, chemin, identite).statut
        cle = (cas.email, cas.roles)
        if cle not in self.ouverts:
            self.ouverts[cle] = self.connecte(cas.email, *cas.roles)
        return demander(self.ouverts[cle], methode, chemin).statut


def _echecs(navigateurs: Navigateurs, route: RouteApp, cadre: Cadre) -> list[str]:
    tous = [
        *_cas_fixes(route, cadre),
        *_cas_des_listes(route, cadre),
        *_cas_manquants(route.gardes),
        *_cas_l_un_suffit(route.gardes),
    ]
    echecs: list[str] = []
    for cas in tous:
        for methode in route.methodes:
            statut = navigateurs.statut(cas, methode, route.chemin)
            if not _conforme(cas, statut):
                attendu = "accès" if cas.accepte else "403"
                echecs.append(f"{methode} {route.chemin} [{cas.libelle}] -> {statut}, {attendu}")
    return echecs


def test_la_garde_d_exiger_porte_son_role() -> None:
    garde = exiger("admin").dependency
    assert getattr(garde, "_socle_role", None) == "admin", (
        "exiger() doit poser _socle_role sur sa garde : sans lui, la matrice ne voit aucun rôle."
    )


def _decision(garde: object, roles: frozenset[str]) -> str:
    """Ce que la garde d'exiger() décide pour une personne qui a `roles` : « admis » ou le refus."""
    personne = Personne("essai@exemple.fr", roles, admin=False, _bruts=frozenset())
    appel = garde(personne) if callable(garde) else None
    if not asyncio.iscoroutine(appel):
        return f"garde illisible : {garde!r}"
    try:
        asyncio.run(appel)
    except Interdit as refus:
        return f"403 ({refus})"
    return "admis"


def test_garde_a_plusieurs_roles_l_un_suffit() -> None:
    """Garde de exiger("admin", "redacteur") : chaque rôle seul suffit ; aucun, refus qui les
    nomme tous. La garde est construite par sa classe : exiger() inscrirait « redacteur » parmi
    les rôles exigés de l'app, que le démarrage compare à app/acces.py."""
    fabrique = cast("Callable[[str, str], object]", type(exiger("admin").dependency))
    garde = fabrique("admin", "redacteur")
    ecarts: list[str] = []
    for roles, attendu in (
        (frozenset({"redacteur"}), "admis"),
        (frozenset({"admin"}), "admis"),
        (frozenset({"admin", "redacteur"}), "admis"),
        (frozenset(), "403 (rôle manquant : admin ou redacteur)"),
        (frozenset({"lecteur"}), "403 (rôle manquant : admin ou redacteur)"),
    ):
        if (decide := _decision(garde, roles)) != attendu:
            ecarts.append(f"rôles {sorted(roles)} : {decide}, attendu {attendu}")
    if getattr(garde, "_socle_roles", None) != ("admin", "redacteur"):
        ecarts.append("la garde ne dit pas tous ses rôles (_socle_roles) : la matrice les ignore")
    assert not ecarts, "Garde à plusieurs rôles, l'un ne suffit pas :\n" + "\n".join(ecarts)


def test_roles_exiges_tous_declares(app_essai: FastAPI) -> None:
    declares = set(contexte_socle(app_essai).roles) | {"admin"}
    inconnus = {r for route in inventorier(app_essai).routes for r in route.roles - declares}
    assert not inconnus, f"Rôles exigés mais absents de app/acces.py : {sorted(inconnus)}"


def test_matrice_des_roles(app_essai: FastAPI, client: TestClient, connecte: Connecte) -> None:
    contexte = contexte_socle(app_essai)
    cadre = Cadre(contexte.reglages.nom_app, contexte.reglages.role_admin, contexte.roles)
    navigateurs = Navigateurs(connecte, client, {})
    echecs: list[str] = []
    for route in inventorier(app_essai).routes:
        if route.roles:
            echecs += _echecs(navigateurs, route, cadre)
    assert not echecs, "Matrice des rôles non respectée :\n" + "\n".join(echecs)
