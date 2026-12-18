"""Lanceur d'alembic pour « make migration » (zone socle ; jamais dans l'image : .dockerignore).

alembic charge les réglages de l'app (socle.reglages), qui exigent les variables obligatoires de
deploy.json ; la CI leur pose de même une valeur fictive. Ce lanceur pose ces valeurs DANS son
propre processus, le temps de charger les réglages (mis en cache par socle.reglages.reglages()),
puis les retire de l'environnement avant de lancer alembic, dans ce même processus (jamais
d'exec). Aucun programme lancé ensuite (crochets d'alembic, uv, ruff) ni lu au démarrage d'un
programme (LD_*, LESSOPEN, BROWSER...) ne les voit, et ils ne passent jamais par uv.

Les noms admis viennent de la source unique .squelette/variables_reservees.toml, comme pour
socle_check (S22) et la CI : un nom de deploy.json reçoit une valeur fictive s'il respecte
« motif », n'est pas dans « noms », ne commence par aucun élément de « prefixes », ne contient
aucun élément de « contient » et n'a pas déjà une valeur dans l'environnement (vide vaut absente,
comme pour socle.reglages et scripts/essayer.py). Source absente ou mal formée : arrêt (code 2),
jamais une liste vide qui laisserait tout passer.

Usage (Makefile) : uv run --locked python -I -B scripts/migrer.py upgrade head
"""

from __future__ import annotations

import importlib
import json
import os
import re
import sys
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
RESERVEES = RACINE / ".squelette" / "variables_reservees.toml"
DEPLOIEMENT = RACINE / "deploy.json"
VALEUR = "valeur-factice-de-migration"
SOURCE_INVALIDE = (
    ".squelette/variables_reservees.toml absent ou mal formé ({detail}) : noms réservés "
    "inconnus. Remets-le avec « make remettre fichier=.squelette/variables_reservees.toml »."
)
REGLAGES = "Réglages de l'app refusés ({detail}) : corrige deploy.json."
ARRET = 2


def liste_de_textes(valeur: object) -> list[str] | None:
    """Liste non vide de textes non vides, ou None."""
    if not isinstance(valeur, list) or not valeur:
        return None
    if not all(isinstance(element, str) and element for element in valeur):
        return None
    return [str(element) for element in valeur]


Regles = tuple[re.Pattern[str], set[str], tuple[str, ...], list[str]]


def regles(chemin: Path = RESERVEES) -> Regles:
    """(motif, noms, préfixes, sous-chaînes interdites) de la source unique ; ValueError si elle
    est absente ou mal formée."""
    try:
        donnees = tomllib.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        raise ValueError(type(erreur).__name__) from erreur
    motif = donnees.get("motif")
    noms = liste_de_textes(donnees.get("noms"))
    prefixes = liste_de_textes(donnees.get("prefixes"))
    # « contient » est facultative dans le format de la source ; absente, CLIENT_SECRET reste
    # refusé (comme socle.reglages), pour ne jamais refuser moins qu'avant cette clé.
    contient = liste_de_textes(donnees.get("contient", ["CLIENT_SECRET"]))
    if donnees.get("version") != 1 or not isinstance(motif, str) or not motif:
        raise ValueError("version = 1 et motif attendus")
    if noms is None or prefixes is None or contient is None:
        raise ValueError("noms, prefixes (et contient) : listes non vides de textes")
    try:
        permis = re.compile(motif)
    except re.error as erreur:
        raise ValueError(f"motif illisible : {erreur}") from erreur
    return permis, set(noms), tuple(prefixes), contient


def noms_fictifs(environ: Mapping[str, str], chemin: Path = RESERVEES) -> list[str]:
    """Variables de deploy.json à poser à une valeur fictive (voir l'en-tête)."""
    permis, reservees, prefixes, contient = regles(chemin)
    try:
        deploiement = json.loads(DEPLOIEMENT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []  # socle.reglages le dira, avec son message
    declarees = deploiement.get("variables", []) if isinstance(deploiement, dict) else []
    if not isinstance(declarees, list):
        return []
    noms = [d.get("nom") for d in declarees if isinstance(d, dict)]
    return [
        nom
        for nom in dict.fromkeys(n for n in noms if isinstance(n, str))
        if permis.fullmatch(nom)
        and nom not in reservees
        and not nom.startswith(prefixes)
        and not any(morceau in nom for morceau in contient)
        and not environ.get(nom)
    ]


def charger_reglages(noms: Sequence[str]) -> None:
    """Réglages de l'app chargés une fois (socle.reglages.reglages(), mis en cache), avec les
    valeurs fictives posées le temps de l'appel seulement."""
    module = importlib.import_module("socle.reglages")
    os.environ.update(dict.fromkeys(noms, VALEUR))
    try:
        module.reglages()
    finally:
        for nom in noms:
            os.environ.pop(nom, None)


def principal(arguments: Sequence[str]) -> int:
    try:
        noms = noms_fictifs(os.environ)
    except ValueError as erreur:
        print(SOURCE_INVALIDE.format(detail=erreur), file=sys.stderr)
        return ARRET
    if str(RACINE) not in sys.path:
        sys.path.append(str(RACINE))  # en dernier : rien de l'app ne masque un module installé
    try:
        charger_reglages(noms)
    except RuntimeError as erreur:
        print(REGLAGES.format(detail=erreur), file=sys.stderr)
        return ARRET
    alembic = importlib.import_module("alembic.config")
    alembic.main(argv=["-c", str(RACINE / "alembic.ini"), *arguments], prog="alembic")
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
