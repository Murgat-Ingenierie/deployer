"""Règles du contrôle de fin de tour (chargées par fin_de_tour.py, hook Stop ; zone socle).

Avant que Claude rende la main, socle_check vérifie les fichiers modifiés selon git : changements
non validés (fichiers nouveaux compris) et commits de la branche depuis origin/main. Un constat
bloquant renvoie Claude au travail (decision « block »), sauf si ce tour vient déjà d'un renvoi
(stop_hook_active) : la personne est alors prévenue, sans boucle.
L'état de la session (_etat_session.py : réglages locaux de Claude, crochets et configuration git)
est signalé à la personne. Si la configuration git locale n'est pas sûre, git n'est pas lancé
(il pourrait exécuter un programme) : toute l'app est vérifiée.
Échoue fermé (lanceur) : erreur ou délai = Claude continue avec le message ; au second passage,
la personne est prévenue.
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
DELAI = 120  # socle_check ; le lanceur coupe tout à 280 s, Claude Code à 300 s
DELAI_GIT = 20
BRANCHE_PRINCIPALE = "origin/main"
# Variables d'environnement qui empêchent git d'exécuter un programme de la configuration locale
# (core.fsmonitor, core.hooksPath), pour tout git lancé par ce hook ou par socle_check.
GIT_SANS_EXECUTION = {
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.fsmonitor",
    "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "core.hooksPath",
    "GIT_CONFIG_VALUE_1": "/dev/null",
}
PREVENIR = (
    "Les contrôles de l'app {raison} La demande de fusion restera rouge tant que ce n'est pas "
    "réglé : demande à Claude de corriger, ou à un dev si cela se répète."
)
REMETTRE = (
    "Fichier du socle modifié (S03) : remets-le avec « make remettre fichier=<chemin> » ; si la "
    "sandbox l'en empêche, la commande affiche la ligne exacte que la personne tape elle-même "
    "(« !make -r -R -C <app> -f Makefile remettre fichier=<chemin> ») : donne-la telle quelle."
)


def etat_session() -> tuple[list[str], bool]:
    dossier = str(Path(__file__).resolve().parent)
    if dossier not in sys.path:
        sys.path.insert(0, dossier)
    alertes, config_sure = importlib.import_module("_etat_session").alertes()
    return list(alertes), bool(config_sure)


def git(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(RACINE), *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=DELAI_GIT,
        check=False,
        env={**os.environ, **GIT_SANS_EXECUTION},
    )


def fichiers_modifies() -> list[str]:
    """Fichiers changés selon git, relatifs à la racine de l'app (supprimés compris)."""
    racine = git("rev-parse", "--show-toplevel")
    if racine.returncode != SUCCES or Path(racine.stdout.strip()).resolve() != RACINE:
        raise RuntimeError(f"{RACINE} n'est pas la racine d'un dépôt git")
    etat = git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
    if etat.returncode != SUCCES:
        raise RuntimeError(f"git status a échoué : {etat.stderr.strip()}")
    chemins = {entree[3:] for entree in etat.stdout.split("\0") if len(entree) > len("XY ")}
    if git("rev-parse", "--verify", "--quiet", BRANCHE_PRINCIPALE).returncode == SUCCES:
        ecarts = git("diff", "--name-only", "-z", "--no-renames", f"{BRANCHE_PRINCIPALE}...HEAD")
        if ecarts.returncode != SUCCES:
            raise RuntimeError(f"git diff a échoué : {ecarts.stderr.strip()}")
        chemins.update(chemin for chemin in ecarts.stdout.split("\0") if chemin)
    return sorted(chemin for chemin in chemins if not chemin.endswith("/"))


def constats_bloquants(fichiers: list[str] | None) -> list[dict[str, object]]:
    """Constats bloquants sur ces fichiers ; None = toute l'app."""
    if not (SOCLE_CHECK / "__main__.py").is_file():
        raise FileNotFoundError(f"socle_check introuvable ({SOCLE_CHECK})")
    selection = [] if fichiers is None else ["--fichiers", *fichiers]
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
            "--format",
            "json",
            *selection,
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
    if rapport.get("bloquant") is not (resultat.returncode == BLOQUANT):
        raise RuntimeError("sortie de socle_check incohérente")
    return [c for c in liste if c.get("niveau") == "bloquant"]


def decrire(constat: dict[str, object]) -> str:
    ou = str(constat.get("chemin"))
    ligne = constat.get("ligne")
    if isinstance(ligne, int) and ligne > 0:
        ou = f"{ou}:{ligne}"
    return f"- {ou} : {constat.get('code')} {constat.get('message')}"


def phrases(constats: list[dict[str, object]]) -> str:
    """Phrases pour la personne, sans jargon et sans doublon."""
    uniques = dict.fromkeys(str(c.get("phrase")) for c in constats if c.get("phrase"))
    return " ".join(uniques)


def reponse(
    bloquants: list[dict[str, object]], alertes: list[str], *, deja_relance: bool
) -> dict[str, object]:
    sortie: dict[str, object] = {}
    messages = list(alertes)
    if bloquants and deja_relance:
        messages.append(PREVENIR.format(raison=f"restent en échec. {phrases(bloquants)}"))
    elif bloquants:
        lignes = [decrire(c) for c in bloquants]
        if any(c.get("code") == "S03" for c in bloquants):
            lignes.append(REMETTRE)
        sortie["decision"] = "block"
        sortie["reason"] = (
            "Contrôles du socle en échec sur les fichiers modifiés : corrige avant de terminer "
            "(sans faire taire un contrôle ; hors cadre : skill hors-cadre).\n"
            + "\n".join(lignes)
            + f"\nPour la personne : {phrases(bloquants)}"
        )
    if messages:
        sortie["systemMessage"] = "\n".join(messages)
    return sortie


def principal(texte: str) -> int:
    entree = json.loads(texte)
    if not isinstance(entree, dict):
        raise TypeError("entrée du hook : objet JSON attendu")
    deja_relance = entree.get("stop_hook_active") is True
    alertes, config_sure = etat_session()
    fichiers = fichiers_modifies() if config_sure else None
    bloquants = constats_bloquants(fichiers) if fichiers != [] else []
    sortie = reponse(bloquants, alertes, deja_relance=deja_relance)
    if sortie:
        print(json.dumps(sortie, ensure_ascii=False))
    return SUCCES
