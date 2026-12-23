"""Écritures simultanées : une rafale de POST ne bloque pas l'app.

Chaque requête qui écrit garde le verrou d'écriture de SQLite jusqu'à sa validation ; les
validations ont donc leur propre réserve de fils, sans attendre les pages encore en cours (qui,
elles, attendent ce verrou). Rafale de FILS + 4 écritures, réglages du démarrage (FILS fils),
sur une base SQLite à part, à travers le middleware UniteDeTravail du socle.
"""

import dataclasses
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace

import anyio
import anyio.to_thread
from fastapi import FastAPI
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection
from starlette.types import Message, Receive, Scope, Send

from socle.app import FILS
from socle.base import UniteDeTravail, creer_moteurs, session
from socle.identite import Personne
from tests.socle.parcours import EMAIL_ESSAI, ERREUR_SERVEUR, contexte_socle

RAFALE = FILS + 4
REDIRIGE = int(HTTPStatus.SEE_OTHER)
DELAI = 20
PERSONNE = Personne(email=EMAIL_ESSAI, roles_app=frozenset(), admin=False, _bruts=frozenset())


def _session_simple(moteur: Engine, _personne: Personne) -> Session:
    return Session(moteur)


async def _ecrire(scope: Scope, _receive: Receive, send: Send) -> None:
    """Page qui écrit : INSERT dans un fil (comme une route FastAPI), puis redirection."""

    def inserer() -> None:
        session(HTTPConnection(scope), PERSONNE).execute(text("INSERT INTO rafale DEFAULT VALUES"))

    await anyio.to_thread.run_sync(inserer)
    await send({"type": "http.response.start", "status": REDIRIGE, "headers": []})
    await send({"type": "http.response.body", "body": b""})


async def _poster(pile: UniteDeTravail, app: SimpleNamespace, statuts: list[int]) -> None:
    async def recevoir() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def emettre(message: Message) -> None:
        if message["type"] == "http.response.start":
            statuts.append(int(message["status"]))

    scope = {"type": "http", "method": "POST", "path": "/", "headers": [], "app": app}
    try:
        await pile(scope, recevoir, emettre)
    except OperationalError:
        statuts.append(ERREUR_SERVEUR)  # « database is locked » : verrou attendu trop longtemps


async def _rafale(pile: UniteDeTravail, app: SimpleNamespace) -> list[int]:
    anyio.to_thread.current_default_thread_limiter().total_tokens = FILS
    statuts: list[int] = []
    with anyio.move_on_after(DELAI):
        async with anyio.create_task_group() as groupe:
            for _ in range(RAFALE):
                groupe.start_soon(_poster, pile, app, statuts)
    return statuts


def test_rafale_d_ecritures_sans_blocage(app_essai: FastAPI, tmp_path: Path) -> None:
    contexte = contexte_socle(app_essai)
    url = f"sqlite:///{tmp_path / 'rafale.db'}"
    moteurs = creer_moteurs(dataclasses.replace(contexte.reglages, url_base=url))
    with moteurs.ecriture.begin() as connexion:
        connexion.execute(text("CREATE TABLE rafale (id INTEGER PRIMARY KEY)"))
    app = SimpleNamespace(
        state=SimpleNamespace(socle=dataclasses.replace(contexte, moteurs=moteurs))
    )
    pile = UniteDeTravail(_ecrire, fabrique=_session_simple)
    try:
        statuts = anyio.run(_rafale, pile, app)
        with moteurs.lecture.connect() as connexion:
            ecrites = connexion.scalar(text("SELECT count(*) FROM rafale"))
    finally:
        moteurs.ecriture.dispose()
        moteurs.lecture.dispose()
    assert sorted(statuts) == [REDIRIGE] * RAFALE, f"Statuts de la rafale : {statuts}"
    assert ecrites == RAFALE, f"{ecrites} écritures validées sur {RAFALE}"
