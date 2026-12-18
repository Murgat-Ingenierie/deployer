"""Matrice des rôles : chaque route gardée par exiger(r) refuse et admet exactement ce qu'il faut.

Refus attendu : 403 exactement. Accès attendu : ni 401 ni 403, et pas d'erreur serveur (404,
422, 2xx, 3xx admis : les paramètres de chemin sont fictifs et les formulaires vides). Une garde
à plusieurs rôles (exiger("chef", "direction")) admet chacun d'eux seul ; plusieurs gardes sur
une route s'appliquent toutes.
"""

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from socle.identite import Interdit, Personne, exiger
from socle.roles import Role
from tests.socle.parcours import (
    EMAIL_ESSAI,
    INTERDIT,
    NON_CONNECTE,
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
    groupes: tuple[str, ...]
    accepte: bool


@dataclass(frozen=True, slots=True)
class Cadre:
    nom_app: str
    role_admin: str
    declares: Mapping[str, Role]

    def de_l_app(self, roles: frozenset[str]) -> tuple[str, ...]:
        return tuple(f"role:app-{self.nom_app}:{role}" for role in sorted(roles))


def _cas_fixes(roles: frozenset[str], cadre: Cadre) -> list[Cas]:
    nom, ordonnes = cadre.nom_app, sorted(roles)
    return [
        Cas("sans rôle", (), accepte=False),
        Cas("rôles par défaut de Keycloak", ROLES_PAR_DEFAUT_KEYCLOAK, accepte=False),
        Cas(
            "rôles d'une autre app",
            tuple(f"role:app-{autre}:{r}" for r in ordonnes for autre in (nom + "x", "x" + nom)),
            accepte=False,
        ),
        Cas(
            "casse du rôle",
            tuple(f"role:app-{nom}:{r.upper()}" for r in ordonnes),
            accepte=False,
        ),
        Cas("casse du groupe", tuple(g.upper() for g in cadre.de_l_app(roles)), accepte=False),
        Cas("rôles de l'app", cadre.de_l_app(roles), accepte=True),
        Cas("admin de la plateforme", (f"role:{cadre.role_admin}",), accepte=True),
        Cas("admin de l'app", (f"role:app-{nom}:admin",), accepte=True),
    ]


def _tous(gardes: tuple[frozenset[str], ...]) -> frozenset[str]:
    return frozenset(role for garde in gardes for role in garde)


def _cas_manquants(gardes: tuple[frozenset[str], ...], cadre: Cadre) -> list[Cas]:
    """Route à plusieurs gardes : les rôles de l'une manquent (sauf si le reste contient
    admin), refus."""
    tous = _tous(gardes)
    return [
        Cas(f"sans le rôle {' ni '.join(sorted(garde))}", cadre.de_l_app(reste), accepte=False)
        for garde in gardes
        if (reste := tous - garde) and "admin" not in reste
    ]


def _cas_l_un_suffit(gardes: tuple[frozenset[str], ...], cadre: Cadre) -> list[Cas]:
    """Garde à plusieurs rôles (exiger("chef", "direction")) : chacun seul suffit."""
    cas: list[Cas] = []
    for garde in gardes:
        for role in sorted(garde) if len(garde) > 1 else ():
            ensemble = (_tous(gardes) - garde) | {role}
            if all(g & ensemble for g in gardes):
                cas.append(
                    Cas(f"{role} seul parmi {sorted(garde)}", cadre.de_l_app(ensemble), True)
                )
    return cas


def _cas_aussi(roles: frozenset[str], cadre: Cadre) -> list[Cas]:
    """Chaque rôle Keycloak déclaré dans `aussi` remplace le rôle de l'app."""
    return [
        Cas(
            f"{groupe} (aussi de {role})",
            (groupe, *cadre.de_l_app(roles - {role})),
            accepte=True,
        )
        for role in sorted(roles)
        if role in cadre.declares
        for groupe in sorted(cadre.declares[role].aussi)
    ]


def _conforme(cas: Cas, statut: int) -> bool:
    if cas.accepte:
        return statut not in {NON_CONNECTE, INTERDIT} and not est_erreur_serveur(statut)
    return statut == INTERDIT


def _echecs(client: TestClient, route: RouteApp, cadre: Cadre) -> list[str]:
    tous = [
        *_cas_fixes(route.roles, cadre),
        *_cas_manquants(route.gardes, cadre),
        *_cas_l_un_suffit(route.gardes, cadre),
        *_cas_aussi(route.roles, cadre),
    ]
    echecs: list[str] = []
    for cas in tous:
        for methode in route.methodes:
            identite = entetes_identite(EMAIL_ESSAI, cas.groupes)
            statut = demander(client, methode, route.chemin, identite).statut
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


def test_matrice_des_roles(app_essai: FastAPI, client: TestClient) -> None:
    contexte = contexte_socle(app_essai)
    cadre = Cadre(contexte.reglages.nom_app, contexte.reglages.role_admin, contexte.roles)
    echecs: list[str] = []
    for route in inventorier(app_essai).routes:
        if route.roles:
            echecs += _echecs(client, route, cadre)
    assert not echecs, "Matrice des rôles non respectée :\n" + "\n".join(echecs)
