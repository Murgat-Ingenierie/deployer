"""Contrôle de fin de tour (hook Stop ; zone socle : ne pas modifier).

Lanceur : pose d'abord la sortie en cas de panne (Claude reprend la main avec le message, code 2 ;
au second passage, la personne est prévenue), vérifie la version de Python et arme un délai
interne plus court que celui du hook ; puis charge les règles (_fin_de_tour.py, à côté). Avant ce
point, rien que des modules intégrés à Python (lancé en python3 -I -B -S).
"""

import importlib.util
import json
import os
import signal
import sys
import threading

SUCCES, REFUS = 0, 2
VERSION_MINIMALE = (3, 11)
DELAI_INTERNE = 280  # secondes ; Claude Code coupe le hook à 300 s (settings.json)
REGLES = "_fin_de_tour.py"
PANNE = (
    "Contrôle de fin de tour impossible ({detail}). Rien n'est vérifié : lance « make verifier » "
    "(app Next.js : « npm run verifier ») et règle le problème, ou explique-le à la personne (un "
    "dev doit regarder)."
)
PREVENIR = (
    "Les contrôles de l'app n'ont pas pu tourner ({detail}). La mise en ligne peut être refusée "
    "tant que ce n'est pas réglé : demande à Claude de corriger, ou à un dev si cela se répète."
)
etat = {"deja_relance": False}


def _sortir(detail: str) -> None:
    """Premier passage : Claude reprend la main avec le message (code 2). Second passage
    (stop_hook_active) : la personne est prévenue et le tour s'arrête, sans boucle."""
    if etat["deja_relance"]:
        message = PREVENIR.format(detail=detail)
        print(json.dumps({"systemMessage": message}, ensure_ascii=False), flush=True)
        os._exit(SUCCES)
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
            "un Python récent et relance Claude Code"
        )
    armer_le_delai()
    sys.dont_write_bytecode = True
    for flux in (sys.stdin, sys.stdout, sys.stderr):  # sous Windows, Python prendrait cp1252
        flux.reconfigure(encoding="utf-8")
    texte = sys.stdin.read()
    entree = json.loads(texte)
    etat["deja_relance"] = isinstance(entree, dict) and entree.get("stop_hook_active") is True
    return int(charger_les_regles().principal(texte))


if __name__ == "__main__":
    sys.excepthook = _panne
    sys.exit(lancer())
