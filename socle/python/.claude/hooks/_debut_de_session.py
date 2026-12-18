"""Règles du contrôle de début de session (chargées par debut_de_session.py, hook SessionStart ;
zone socle).

Au démarrage (ou à la reprise) de la session :
- l'état de la session (_etat_session.py) est signalé à la personne : réglages locaux de Claude
  qui couperaient les protections, crochets git actifs, configuration git locale qui exécute,
  fichier de consignes de Claude hors de sa place ;
- les fichiers du socle abîmés (S03, manifeste) sont donnés à Claude avec la commande qui les
  remet : make remettre fichier=<chemin>.
Ne bloque jamais le démarrage : la personne est prévenue (systemMessage), Claude aussi
(additionalContext).
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
SQUELETTE = RACINE / ".squelette"
SOCLE_CHECK = SQUELETTE / "outils" / "socle_check"
SUCCES, BLOQUANT = 0, 1
DELAI = 40  # socle_check ; le lanceur coupe tout à 50 s, Claude Code à 60 s
# Variables d'environnement qui empêchent git d'exécuter un programme de la configuration locale
# (core.fsmonitor, core.hooksPath), pour tout git lancé par ce hook ou par socle_check.
GIT_SANS_EXECUTION = {
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.fsmonitor",
    "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "core.hooksPath",
    "GIT_CONFIG_VALUE_1": "/dev/null",
}
POUR_CLAUDE = (
    "Protections de la session à signaler à la personne dès ton premier message (tu ne les "
    "corriges pas toi-même : la garde te le refuse) :\n{alertes}"
)
SOCLE_ABIME = (
    "Fichiers du socle différents de ce que le socle a posé (S03) :\n{fichiers}\nRemets chacun "
    "avec « make remettre fichier=<chemin> » avant toute autre chose ; si la sandbox l'en "
    "empêche, la commande affiche la ligne exacte que la personne tape elle-même (« !make -r -R "
    "-C <app> -f Makefile remettre fichier=<chemin> ») : donne-la telle quelle."
)


def etat_session() -> list[str]:
    dossier = str(Path(__file__).resolve().parent)
    if dossier not in sys.path:
        sys.path.insert(0, dossier)
    alertes, _ = importlib.import_module("_etat_session").alertes()
    return list(alertes)


def socle_abime() -> list[str]:
    """Chemins signalés par S03 (manifeste du socle) sur toute l'app."""
    if not (SOCLE_CHECK / "__main__.py").is_file():
        raise FileNotFoundError(f"socle_check introuvable ({SOCLE_CHECK})")
    resultat = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-S",
            str(SOCLE_CHECK),
            "verifier",
            "--referentiel",
            str(SQUELETTE),
            "--app",
            str(RACINE),
            "--regles",
            "S03",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=DELAI,
        check=False,
        cwd=RACINE,
        env={**os.environ, **GIT_SANS_EXECUTION},
    )
    if resultat.returncode not in (SUCCES, BLOQUANT):
        detail = resultat.stderr.strip()[-800:]
        raise RuntimeError(f"socle_check a échoué (code {resultat.returncode}) : {detail}")
    rapport = json.loads(resultat.stdout)
    liste = rapport.get("constats") if isinstance(rapport, dict) else None
    if not isinstance(liste, list) or not all(isinstance(c, dict) for c in liste):
        raise RuntimeError("sortie de socle_check illisible")
    return sorted({str(c.get("chemin")) for c in liste if c.get("code") == "S03"})


def reponse(alertes: list[str], abimes: list[str]) -> dict[str, object]:
    contexte: list[str] = []
    sortie: dict[str, object] = {}
    if alertes:
        sortie["systemMessage"] = "Protection de la session : " + "\n".join(alertes)
        contexte.append(POUR_CLAUDE.format(alertes="\n".join(f"- {a}" for a in alertes)))
    if abimes:
        contexte.append(SOCLE_ABIME.format(fichiers="\n".join(f"- {c}" for c in abimes)))
    if contexte:
        sortie["hookSpecificOutput"] = {
            "hookEventName": "SessionStart",
            "additionalContext": "\n\n".join(contexte),
        }
    return sortie


def principal(texte: str) -> int:
    entree = json.loads(texte)
    if not isinstance(entree, dict):
        raise TypeError("entrée du hook : objet JSON attendu")
    sortie = reponse(etat_session(), socle_abime())
    if sortie:
        print(json.dumps(sortie, ensure_ascii=False))
    return SUCCES
