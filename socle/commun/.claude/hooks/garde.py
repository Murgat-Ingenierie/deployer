"""Garde de la session de Claude (hook PreToolUse ; zone socle : ne pas modifier).

Lanceur : pose d'abord la sortie en cas de panne, vérifie la version de Python et arme un délai
interne plus court que celui du hook ; puis charge les règles (_garde.py, à côté) et rend leur
décision. Avant ce point, rien que des modules intégrés à Python : ce fichier se lit avec
n'importe quel Python 3 (lancé en python3 -I -B -S : ni site-packages, ni fichiers .pth).

Un refus des règles est un refus (code 2). Une panne (erreur imprévue, Python trop ancien, délai
dépassé) laisse passer l'action (code 0) et prévient la personne : la garde aide Claude, elle ne
garantit rien, et une session ne doit jamais devenir inutilisable parce qu'elle ne peut pas
tourner. La garantie est la porte du deployer, qui contrôle avant toute mise en ligne.
"""

import importlib.util
import json
import os
import signal
import sys
import threading

SUCCES = 0
VERSION_MINIMALE = (3, 11)
DELAI_INTERNE = 50  # secondes ; Claude Code coupe le hook à 60 s (settings.json)
REGLES = "_garde.py"
PANNE = (
    "Garde du socle indisponible ({detail}) : action laissée passer sans vérification. Les "
    "contrôles de la plateforme avant toute mise en ligne restent la garantie. "
    "Si cela se répète, dis-le à la personne et note-le dans docs/demandes-dev.md."
)


def _sortir(detail: str) -> None:
    """Panne : l'action passe (code 0) et la personne est prévenue (systemMessage)."""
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
