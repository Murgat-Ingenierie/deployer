"""Environnement des migrations Alembic (zone socle).

L'URL de la base vient de socle.reglages ; toutes les migrations d'un « upgrade » passent
dans une seule transaction, et les clés étrangères sont vérifiées avant validation.

Barrière d'exécution (socle.barriere_migrations) : pendant les migrations, chaque instruction SQL
est jugée sur la connexion SQLite (set_authorizer, et son texte par before_cursor_execute). Une
migration ne recopie, ne réattribue ni ne rend aucune ligne privée, quelle que soit la forme de
son code ; un refus lève MigrationRefusee et annule toute la transaction. Avant chaque
construction (before_execute), une colonne à valeur par défaut calculée en Python est refusée
avant qu'SQLAlchemy n'appelle ce code avec la connexion. Avant chaque instruction et à la fin,
la barrière vérifie que rien n'a touché la connexion hors de SQLAlchemy ; aucune instruction
n'appelle une fonction SQL qui n'est pas intégrée à SQLite (regexp, posée par SQLAlchemy, même
remplacée sous le même nom). Une collation remplacée sous le même nom (NOCASE…) reste hors de
portée de l'exécution : la fermeture est à la lecture (socle_check, S11 refuse tout chemin vers
la connexion sqlite3). La barrière vaut pour « alembic upgrade » en CI, sous pytest
(tests/conftest.py), au démarrage en production (socle.demarrer) et pour « make migration ».
"""

import importlib
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from logging.config import fileConfig
from typing import Literal

from alembic import context
from alembic.autogenerate.api import AutogenContext
from sqlalchemy import Connection, Engine, Insert, MetaData, Update, event
from sqlalchemy.engine.interfaces import ExceptionContext

from socle.barriere_migrations import PROPRIETAIRE, BarriereDesMigrations, MigrationRefusee
from socle.base import InstantUTC, Modele, creer_moteur_migrations
from socle.fichiers import TypeFichier
from socle.reglages import reglages

# app/modeles/__init__.py importe chaque modèle : ils s'enregistrent dans Modele.metadata.
importlib.import_module("app.modeles")

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def rendre(genre: str, objet: object, _contexte: AutogenContext) -> str | Literal[False]:
    """Les migrations écrivent les types du socle par leur stockage, sans socle :
    sa.DateTime() pour InstantUTC, sa.LargeBinary() pour TypeFichier (colonne_fichier())."""
    if genre == "type" and isinstance(objet, InstantUTC):
        return "sa.DateTime()"
    if genre == "type" and isinstance(objet, TypeFichier):
        return "sa.LargeBinary()"
    return False


def verifier_cles_etrangeres(connexion: Connection) -> None:
    anomalies = connexion.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
    if anomalies:
        raise RuntimeError(f"clés étrangères rompues après migration : {anomalies[:5]}")


def tables_privees(metadonnees: MetaData) -> frozenset[str]:
    """Tables des modèles qui ont la colonne proprietaire (ModeleProprietaire)."""
    return frozenset(
        table.name
        for table in metadonnees.tables.values()
        if any(colonne.name.lower() == PROPRIETAIRE for colonne in table.columns)
    )


def colonne_calculee_en_python(construction: object) -> str | None:
    """« table.colonne » dont la valeur par défaut (default=, onupdate=) est une fonction Python,
    pour un INSERT ou un UPDATE (op.bulk_insert, op.execute(t.insert()…)) ; None sinon.
    SQLAlchemy l'appellerait avec le contexte d'exécution, qui mène à la connexion sqlite3."""
    if not isinstance(construction, Insert | Update):
        return None
    table = construction.table
    for colonne in table.columns:
        for defaut in (colonne.default, colonne.onupdate):
            if defaut is not None and defaut.is_callable:
                return f"{table.description}.{colonne.name}"
    return None


@contextmanager
def barriere(moteur: Engine, connexion: Connection) -> Iterator[None]:
    """Barrière d'exécution posée sur la connexion des migrations, le temps du bloc."""
    brute = connexion.connection.driver_connection
    if not isinstance(brute, sqlite3.Connection):
        raise RuntimeError("pilote SQLite (sqlite3) attendu pour les migrations")
    gardien = BarriereDesMigrations(brute, tables_privees(Modele.metadata))

    def construction(_c: Connection, element: object, *_: object) -> None:
        gardien.code_python(colonne_calculee_en_python(element))

    def avant(_c: Connection, _curseur: object, instruction: str, *_: object) -> None:
        gardien.avant(instruction)

    def apres(_c: Connection, curseur: sqlite3.Cursor, *_: object) -> None:
        gardien.apres(rend_des_lignes=curseur.description is not None)

    def erreur(_contexte: ExceptionContext) -> None:
        gardien.echec()

    event.listen(moteur, "before_execute", construction)
    event.listen(moteur, "before_cursor_execute", avant)
    event.listen(moteur, "after_cursor_execute", apres)
    event.listen(moteur, "handle_error", erreur)
    try:
        gardien.ouvrir()
        yield
    except MigrationRefusee:
        raise
    except Exception:
        # Erreur causée par un refus (instruction passée hors de SQLAlchemy) : le refus, dit.
        gardien.lever_si_refusee()
        raise
    finally:
        gardien.fermer()
        event.remove(moteur, "handle_error", erreur)
        event.remove(moteur, "after_cursor_execute", apres)
        event.remove(moteur, "before_cursor_execute", avant)
        event.remove(moteur, "before_execute", construction)
    # Refus ou erreur SQL rattrapés par le code de la migration, écart relevé par fermer() : la
    # migration reste refusée, et la transaction d'alembic est annulée.
    gardien.lever_si_refusee()


def migrer_hors_ligne() -> None:
    context.configure(
        url=reglages().url_base,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        target_metadata=Modele.metadata,
        render_as_batch=True,
        compare_type=True,
        render_item=rendre,
    )
    with context.begin_transaction():
        context.run_migrations()


def migrer_en_ligne() -> None:
    moteur = creer_moteur_migrations(reglages())
    try:
        with moteur.connect() as connexion:
            context.configure(
                connection=connexion,
                target_metadata=Modele.metadata,
                render_as_batch=True,
                compare_type=True,
                transactional_ddl=True,
                render_item=rendre,
            )
            with context.begin_transaction():
                with barriere(moteur, connexion):
                    context.run_migrations()
                verifier_cles_etrangeres(connexion)
    finally:
        moteur.dispose()


if context.is_offline_mode():
    migrer_hors_ligne()
else:
    migrer_en_ligne()
