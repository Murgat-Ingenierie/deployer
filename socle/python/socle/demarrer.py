"""Démarrage dans le conteneur : python -m socle.demarrer

Droits restreints sur les données, migrations, vérification de l'app, puis uvicorn.
"""

import importlib
import logging
import os

import uvicorn
from alembic import command
from alembic.config import Config

from socle.app import Contexte
from socle.figer import figer
from socle.reglages import RACINE, port_ecoute, reglages

journal = logging.getLogger("socle.demarrer")

MODULE_APP = "app.principal"


def _proteger_donnees() -> None:
    dossier = reglages().dossier_donnees
    try:
        dossier.chmod(0o700)
    except OSError as erreur:
        # Les fichiers restent privés grâce au umask ; seul le dossier reste lisible.
        journal.warning("chmod 700 impossible sur %s : %s", dossier, erreur)


def _migrer() -> None:
    # configure_logger=False : env.py ne remplace pas la journalisation posée ici.
    config = Config(RACINE / "alembic.ini", attributes={"configure_logger": False})
    command.upgrade(config, "head")


def _verifier_app() -> None:
    application = getattr(importlib.import_module(MODULE_APP), "app", None)
    if not isinstance(getattr(getattr(application, "state", None), "socle", None), Contexte):
        raise RuntimeError(f"{MODULE_APP}:app doit être l'app renvoyée par socle.app.creer_app")


def principal() -> None:
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s : %(message)s")
    _proteger_donnees()
    _migrer()
    _verifier_app()
    uvicorn.run(
        f"{MODULE_APP}:app",
        host="0.0.0.0",  # le conteneur n'est joignable que par le réseau de la plateforme
        port=port_ecoute(),
        workers=1,
        lifespan="on",
        timeout_keep_alive=100,
        server_header=False,
        proxy_headers=False,
    )


figer(__name__)

if __name__ == "__main__":
    principal()
