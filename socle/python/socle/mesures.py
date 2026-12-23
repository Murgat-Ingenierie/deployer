"""Compteur de requêtes SQL, branché seulement en essais (SOCLE_ESSAIS=1).

Les requêtes s'exécutent dans les fils de l'app (TestClient compris) : les mesures en
cours sont donc partagées par tout le processus, sous verrou, et non liées au contexte.
"""

import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, event

from socle.figer import figer

_HORS_COMPTE = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA")


class Mesure:
    def __init__(self) -> None:
        self.requetes = 0
        self.textes: Counter[str] = Counter()
        self._verrou = threading.Lock()

    def noter(self, texte: str) -> None:
        with self._verrou:
            self.requetes += 1
            self.textes[texte] += 1

    def repetition_max(self) -> int:
        """Plus grand nombre d'exécutions d'un même texte SQL."""
        with self._verrou:
            return max(self.textes.values(), default=0)


_verrou = threading.Lock()
_en_cours: list[Mesure] = []
_moteurs_branches: list[Engine] = []


def _avant_execution(
    _connexion: object,
    _curseur: object,
    texte: str,
    _parametres: object,
    _contexte: object,
    _plusieurs: bool,
) -> None:
    normalise = " ".join(texte.split())
    if normalise.upper().startswith(_HORS_COMPTE):
        return
    with _verrou:
        mesures = list(_en_cours)
    for mesure in mesures:
        mesure.noter(normalise)


def brancher(moteur: Engine) -> None:
    """Branche le compteur sur un moteur (appelé par creer_moteurs en essais)."""
    with _verrou:
        if moteur in _moteurs_branches:
            return
        _moteurs_branches.append(moteur)
    event.listen(moteur, "before_cursor_execute", _avant_execution)


@contextmanager
def mesurer() -> Iterator[Mesure]:
    """Compte les requêtes SQL exécutées pendant le bloc : with mesurer() as mesure: ..."""
    with _verrou:
        if not _moteurs_branches:
            raise RuntimeError(
                "compteur SQL non branché : il faut SOCLE_ESSAIS=1 et une APP_URL en .invalid"
            )
        mesure = Mesure()
        _en_cours.append(mesure)
    try:
        yield mesure
    finally:
        with _verrou:
            _en_cours.remove(mesure)


figer(__name__)
