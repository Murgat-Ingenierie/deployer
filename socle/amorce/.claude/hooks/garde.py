"""Garde de l'amorce (hook PreToolUse de Claude Code ; fourni par le socle : ne pas modifier).

Lanceur : pose d'abord le refus en cas de panne (code 2), vérifie la version de Python et arme un
délai interne plus court que celui du hook ; puis charge les règles (_garde.py, à côté) et rend
leur décision. Avant ce point, rien que des modules intégrés à Python : ce fichier se lit avec
n'importe quel Python 3 (lancé en python3 -I -B -S : ni site-packages, ni fichiers .pth).
"""

import importlib.util
import os
import signal
import sys
import threading

SUCCES, REFUS = 0, 2
VERSION_MINIMALE = (3, 11)
DELAI_INTERNE = 25  # secondes ; Claude Code coupe le hook à 30 s (settings.json)
REGLES = "_garde.py"
PANNE = (
    "Garde de l'amorce en panne ({detail}) : action refusée par prudence. Réessaie plus "
    "simplement (Write ou Edit dans docs/) ; si cela se répète, dis à la personne qu'un dev doit "
    "regarder la garde."
)


def _sortir(detail: str) -> None:
    """Refus (code 2) : Claude Code bloque l'action et transmet le message à Claude."""
    print(PANNE.format(detail=detail), file=sys.stderr, flush=True)
    os._exit(REFUS)


def _panne(type_, erreur, _trace) -> None:
    """Toute erreur imprévue, chargement des règles compris."""
    _sortir(f"{type_.__name__} : {erreur}")


def _delai_depasse(*_signal) -> None:
    _sortir(f"vérification trop longue, plus de {DELAI_INTERNE} s")


def armer_le_delai() -> None:
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, _delai_depasse)
        signal.alarm(DELAI_INTERNE)
    else:  # Windows : pas d'alarme, un minuteur suffit
        minuteur = threading.Timer(DELAI_INTERNE, _delai_depasse)
        minuteur.daemon = True
        minuteur.start()


def charger_les_regles():
    chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)), REGLES)
    spec = importlib.util.spec_from_file_location(REGLES[:-3], chemin)
    if spec is None or spec.loader is None:
        raise ImportError(f"règles introuvables : {chemin}")
    regles = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = regles  # les dataclasses relisent leur module
    spec.loader.exec_module(regles)
    return regles


def lancer() -> int:
    if tuple(sys.version_info[:2]) < VERSION_MINIMALE:
        version = ".".join(str(n) for n in sys.version_info[:3])
        _sortir(
            f"il faut Python 3.11 ou plus récent, la session lance Python {version} ; installe "
            "un Python récent (uv python install 3.13) et relance Claude Code"
        )
    armer_le_delai()
    sys.dont_write_bytecode = True
    texte = sys.stdin.read()
    return int(charger_les_regles().principal(texte))


if __name__ == "__main__":
    sys.excepthook = _panne
    sys.exit(lancer())
