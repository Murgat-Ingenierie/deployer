"""Contrôle de début de session (hook SessionStart ; zone socle : ne pas modifier).

Lanceur : pose d'abord la sortie en cas de panne (la personne est prévenue), vérifie la version
de Python et arme un délai interne plus court que celui du hook ; puis charge les règles
(_debut_de_session.py, à côté). Avant ce point, rien que des modules intégrés à Python (lancé en
python3 -I -B -S : ni site-packages, ni fichiers .pth).
"""

import importlib.util
import json
import os
import signal
import sys
import threading

SUCCES, REFUS = 0, 2
VERSION_MINIMALE = (3, 11)
DELAI_INTERNE = 50  # secondes ; Claude Code coupe le hook à 60 s (settings.json)
REGLES = "_debut_de_session.py"
PANNE = (
    "Le contrôle de début de session n'a pas pu tourner ({detail}) : les protections de la "
    "session ne sont pas vérifiées. Si cela se répète, un dev doit regarder les hooks de l'app."
)


def _sortir(detail: str) -> None:
    """La session démarre quand même ; la personne et Claude sont prévenus."""
    message = PANNE.format(detail=detail)
    print(json.dumps({"systemMessage": message}, ensure_ascii=False), flush=True)
    os._exit(SUCCES)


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
            "un Python récent et relance Claude Code"
        )
    armer_le_delai()
    sys.dont_write_bytecode = True
    for flux in (sys.stdin, sys.stdout, sys.stderr):  # sous Windows, Python prendrait cp1252
        flux.reconfigure(encoding="utf-8")
    texte = sys.stdin.read()
    return int(charger_les_regles().principal(texte))


if __name__ == "__main__":
    sys.excepthook = _panne
    sys.exit(lancer())
