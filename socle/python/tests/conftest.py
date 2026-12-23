"""Préparation des tests (zone socle : ne pas modifier).

L'environnement d'essai est posé dès l'import de ce fichier, avant tout import de l'app ou du
socle : ceux-ci ne sont importés que dans les fixtures. La base d'essai vit dans un dossier
temporaire, migrée par alembic, effacé en fin de session.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, MetaData, event
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

if TYPE_CHECKING:
    from socle.base import ModeleCommun, ModeleProprietaire
    from tests.socle.parcours import Connecte

RACINE = Path(__file__).resolve().parent.parent
EMAIL_ESSAI = "essai@exemple.fr"
EMAIL_AUTRE = "autre@exemple.fr"
EMAIL_ADMIN = "admin@exemple.fr"
EMAILS_DONNEES = (EMAIL_ESSAI, EMAIL_AUTRE)
ROLE_ADMIN = "admin-apps"
VARIABLES_DU_SOCLE = frozenset({"APP_URL", "DATA_DIR", "SOCLE_ESSAIS", "ROLE_ADMIN", "PORT"})


def _lire_deploiement() -> dict[str, object]:
    contenu = json.loads((RACINE / "deploy.json").read_text(encoding="utf-8"))
    if not isinstance(contenu, dict):
        raise TypeError("deploy.json doit contenir un objet JSON.")
    return contenu


def _nom_app(deploiement: dict[str, object]) -> str:
    nom = deploiement.get("nom")
    if not isinstance(nom, str) or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", nom) is None:
        raise ValueError("deploy.json : le champ nom manque ou n'est pas un nom d'app valide.")
    return nom


def _poser_variables_declarees(deploiement: dict[str, object]) -> None:
    """Valeur fictive pour chaque variable obligatoire de deploy.json, aucune pour les autres.

    Les tests ne voient ainsi jamais une vraie valeur (secret compris) de l'environnement.
    """
    variables = deploiement.get("variables", [])
    if not isinstance(variables, list):
        raise TypeError("deploy.json : variables doit être une liste.")
    for variable in variables:
        nom = variable.get("nom") if isinstance(variable, dict) else None
        if not isinstance(nom, str) or nom in VARIABLES_DU_SOCLE:
            continue
        if variable.get("obligatoire") is True:
            os.environ[nom] = f"essai-{nom.lower()}"
        else:
            os.environ.pop(nom, None)


DEPLOIEMENT = _lire_deploiement()
NOM_APP = _nom_app(DEPLOIEMENT)
ORIGINE = f"https://{NOM_APP}.exemple.invalid"
DOSSIER_DONNEES = Path(tempfile.mkdtemp(prefix="socle-essais-")).resolve()

os.environ["APP_URL"] = ORIGINE
os.environ["DATA_DIR"] = str(DOSSIER_DONNEES)
os.environ["SOCLE_ESSAIS"] = "1"
os.environ["ROLE_ADMIN"] = ROLE_ADMIN
_poser_variables_declarees(DEPLOIEMENT)
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))


def pytest_unconfigure() -> None:
    shutil.rmtree(DOSSIER_DONNEES, ignore_errors=True)


def _verifier_reglages() -> None:
    """Refuse de continuer si les réglages chargés ne sont pas ceux de l'essai (base réelle)."""
    reglages = importlib.import_module("socle.reglages").reglages()
    attendus = (True, NOM_APP, ROLE_ADMIN, DOSSIER_DONNEES)
    trouves = (
        reglages.essais,
        reglages.nom_app,
        reglages.role_admin,
        Path(reglages.dossier_donnees).resolve(),
    )
    if trouves != attendus:
        raise RuntimeError(
            "Réglages d'essai non pris (SOCLE_ESSAIS, APP_URL, ROLE_ADMIN, DATA_DIR) : un module "
            "a chargé les réglages avant tests/conftest.py. Tests arrêtés avant toute écriture."
        )


def _migrer() -> None:
    configuration = Config(RACINE / "alembic.ini")
    dossier = str(RACINE / "migrations").replace("%", "%%")
    configuration.set_main_option("script_location", dossier)
    command.upgrade(configuration, "head")


def _moteurs(app: FastAPI) -> tuple[Engine, Engine]:
    moteurs = app.state.socle.moteurs
    ecriture, lecture = moteurs.ecriture, moteurs.lecture
    if not isinstance(ecriture, Engine) or not isinstance(lecture, Engine):
        raise TypeError("app.state.socle.moteurs doit porter deux moteurs SQLAlchemy.")
    return ecriture, lecture


def _vider(moteur: Engine, metadonnees: MetaData) -> None:
    with moteur.begin() as connexion:
        for table in reversed(metadonnees.sorted_tables):
            connexion.execute(table.delete())


def _navigateur(app: ASGIApp, entetes: dict[str, str]) -> TestClient:
    return TestClient(app, base_url=ORIGINE, headers={**entetes, "Sec-Fetch-Site": "same-origin"})


@pytest.fixture(scope="session")
def app_essai() -> Iterator[FastAPI]:
    """L'app, sur une base d'essai migrée ; son cycle de vie (lifespan) couvre la session."""
    _verifier_reglages()
    _migrer()
    app = importlib.import_module("app.principal").app
    if not isinstance(app, FastAPI):
        raise TypeError("app/principal.py doit exposer app = creer_app(...).")
    with TestClient(app, base_url=ORIGINE):
        yield app
    for moteur in _moteurs(app):
        moteur.dispose()


@pytest.fixture
def client(app_essai: FastAPI) -> Iterator[TestClient]:
    """Navigateur sans identité, sur une page de l'app (Sec-Fetch-Site: same-origin)."""
    navigateur = _navigateur(app_essai, {})
    yield navigateur
    navigateur.close()


class _AvecRoles:
    """L'app vue par un navigateur d'essai : chaque requête porte les rôles de la personne
    (connecte(email, *roles)), que le socle prend à la place de ceux de app/acces.py, en essais
    seulement. Ils passent par la requête dans ce processus, jamais par un en-tête ou l'app."""

    def __init__(self, app: FastAPI, roles: tuple[str, ...]) -> None:
        self.app = app
        self.roles = frozenset(roles)
        self.cle: str = importlib.import_module("socle.identite").ROLES_D_ESSAI

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope[self.cle] = self.roles
        await self.app(scope, receive, send)


@pytest.fixture
def connecte(app_essai: FastAPI) -> Iterator[Connecte]:
    """Fabrique de navigateurs connectés : connecte(email, *roles, admin=False). Les rôles sont
    ceux de l'essai, quoi que dise app/acces.py ; admin=True : admin de la plateforme (Keycloak)."""
    ouverts: list[TestClient] = []

    def connecter(email: str = EMAIL_ESSAI, *roles: str, admin: bool = False) -> TestClient:
        entetes = {"X-Auth-Request-Email": email}
        if admin:
            entetes["X-Auth-Request-Groups"] = f"role:{ROLE_ADMIN}"
        navigateur = _navigateur(_AvecRoles(app_essai, roles), entetes)
        ouverts.append(navigateur)
        return navigateur

    yield connecter
    for navigateur in ouverts:
        navigateur.close()


@pytest.fixture
def essai(connecte: Connecte) -> TestClient:
    return connecte(EMAIL_ESSAI)


@pytest.fixture
def autre(connecte: Connecte) -> TestClient:
    return connecte(EMAIL_AUTRE)


@pytest.fixture
def admin(connecte: Connecte) -> TestClient:
    return connecte(EMAIL_ADMIN, admin=True)


def _identites_des_donnees(session: Session, _contexte: object, _instances: object) -> None:
    """Données fictives : l'auteur (cree_par) d'un objet commun est posé s'il manque
    (admin@exemple.fr, qui n'est ni essai ni autre) ; un objet privé sans propriétaire est
    refusé avec la forme qui passe."""
    socle_base = importlib.import_module("socle.base")
    commun: type[ModeleCommun] = socle_base.ModeleCommun
    prive: type[ModeleProprietaire] = socle_base.ModeleProprietaire
    for objet in session.new:
        if isinstance(objet, commun) and not objet.cree_par:
            objet.cree_par = EMAIL_ADMIN
        elif isinstance(objet, prive) and not objet.proprietaire:
            raise ValueError(
                f"tests/donnees_fictives/generer.py : {type(objet).__name__} sans propriétaire ; "
                "écris proprietaire=emails[numero % len(emails)]"
            )


@pytest.fixture
def donnees(app_essai: FastAPI) -> Iterator[Callable[[int], None]]:
    """Fabrique : donnees(taille) vide la base puis appelle tests/donnees_fictives/generer.py.

    La base est vidée de nouveau après le test.
    """
    ecriture, _ = _moteurs(app_essai)
    generer = importlib.import_module("tests.donnees_fictives.generer").generer
    metadonnees: MetaData = importlib.import_module("socle.base").Modele.metadata

    def remplir(taille: int) -> None:
        _vider(ecriture, metadonnees)
        with Session(ecriture) as session:
            event.listen(session, "before_flush", _identites_des_donnees)
            generer(session, taille, EMAILS_DONNEES)
            session.commit()

    yield remplir
    _vider(ecriture, metadonnees)
