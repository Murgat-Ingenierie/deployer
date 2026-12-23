"""Manifeste de la zone socle (sha256 par fichier) et règle S03.

calculer_manifeste() sert à produire un manifeste depuis un arbre source (python/ du socle, ou une
app assemblée) : il écarte .git/, __pycache__/ et les *.pyc, qui ne font jamais partie du socle
posé. S03, elle, compare TOUS les fichiers de la zone socle de l'app, sans exception : un .pyc
glissé dans socle/ remplacerait le code vérifié.
"""

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path

from .analyse import Analyse
from .constats import Constat, ErreurSocleCheck
from .messages import constat
from .structure import EXCLU_DU_MANIFESTE, SOCLE, Structure, classer

_ECARTES = frozenset({".git", "__pycache__"})


def empreinte(fichier: Path) -> str:
    try:
        return hashlib.sha256(fichier.read_bytes()).hexdigest()
    except OSError as erreur:
        raise ErreurSocleCheck(f"{fichier} illisible : {erreur}") from erreur


def calculer_manifeste(racine_python: Path, structure: Structure) -> dict[str, str]:
    """{chemin relatif : sha256} des fichiers de la zone socle sous `racine_python`, triés.

    Le manifeste lui-même (.squelette/manifeste.json) est exclu. Un lien symbolique en zone socle
    est une erreur : le socle n'en contient pas.
    """
    manifeste: dict[str, str] = {}

    def signaler(erreur: OSError) -> None:
        raise ErreurSocleCheck(f"dossier illisible : {erreur}")

    for dossier, sous_dossiers, fichiers in os.walk(racine_python, onerror=signaler):
        sous_dossiers[:] = sorted(d for d in sous_dossiers if d not in _ECARTES)
        for nom in fichiers:
            if nom.endswith((".pyc", ".pyo")):
                continue
            complet = Path(dossier) / nom
            relatif = complet.relative_to(racine_python).as_posix()
            if relatif == EXCLU_DU_MANIFESTE or classer(relatif, structure) != SOCLE:
                continue
            if complet.is_symlink():
                raise ErreurSocleCheck(f"lien symbolique en zone socle : {relatif}")
            manifeste[relatif] = empreinte(complet)
    return dict(sorted(manifeste.items()))


def regle_s03(analyse: Analyse) -> Iterator[Constat]:
    attendus = {
        chemin: valeur
        for chemin, valeur in analyse.referentiel.manifeste().items()
        if chemin != EXCLU_DU_MANIFESTE and analyse.zone(chemin) == SOCLE
    }
    presents = {
        c for c in analyse.cibles if c != EXCLU_DU_MANIFESTE and analyse.zone(c) == SOCLE
    }
    if analyse.mode_fichiers:
        verifies = sorted(presents)
        presents = {c for c in presents if os.path.lexists(analyse.app / c)}
    else:
        verifies = sorted(presents | set(attendus))
    for chemin in verifies:
        if chemin not in presents:
            if chemin in attendus:
                yield constat("S03", chemin, 0, f"Fichier du socle manquant : « {chemin} ».")
        elif chemin not in attendus:
            yield constat("S03", chemin, 0, f"Fichier ajouté dans la zone socle : « {chemin} ».")
        elif not analyse.existe(chemin) or empreinte(analyse.app / chemin) != attendus[chemin]:
            yield constat("S03", chemin, 0, f"Fichier du socle modifié : « {chemin} ».")
