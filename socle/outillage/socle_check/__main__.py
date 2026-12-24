"""Point d'entrée : « python3 outillage/socle_check … » ou « python3 -m socle_check … »."""

import sys
from pathlib import Path


def _lancer() -> int:
    # Pas de __pycache__ dans la copie des outils posée en zone socle (.squelette/outils/).
    sys.dont_write_bytecode = True
    if not __package__:
        # Lancé comme dossier : sys.path[0] est ce dossier ; on le remplace par son parent pour que
        # les modules du paquet ne masquent rien et que « socle_check » s'importe comme un paquet.
        sys.path[0] = str(Path(__file__).resolve().parent.parent)
    for flux in (sys.stdout, sys.stderr):  # lus en UTF-8 ; sous Windows, Python écrirait en cp1252
        flux.reconfigure(encoding="utf-8")
    from socle_check.commandes import principal

    return principal()


raise SystemExit(_lancer())
