#!/usr/bin/env python3
"""Produit le référentiel de socle_check depuis ce dépôt socle (ARCHITECTURE.md §7.1 et §10).

Usage :
    python3 scripts/referentiel.py --stack python|amorce --sortie DIR

DIR (absent ou vide) reçoit : structure.toml, seuils.toml, stack.toml, variables_reservees.toml
(source unique des noms de variables refusés dans deploy.json, règle S22 : copie exacte de
python/.squelette/variables_reservees.toml, pour toutes les stacks), configs/ (copie de
outillage/configs/) et manifeste.json ({"version", "stack", "fichiers": {chemin: sha256}}). Le
manifeste couvre la zone socle telle que poser_socle.py la pose dans une app (python/ ou amorce/,
.squelette/outils/**, .squelette/version), calculée par socle_check.manifeste sur une pose réelle
dans un dossier temporaire : ce que la CI attend est exactement ce que la pose écrit.

L'amorce n'a pas de seuils propres : son référentiel reprend ceux de python (ses règles S01, S03
et S05 ne les lisent pas).

Codes de sortie : 0 référentiel écrit ; 1 refus ; 2 erreur d'usage ou interne.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from poser_socle import (  # noqa: E402
    SOCLE,
    STACKS,
    Refus,
    ecrire_sources,
    manifeste,
    parcourir,
    planifier,
)
from socle_check.manifeste import calculer_manifeste  # noqa: E402
from socle_check.referentiel import VARIABLES_RESERVEES, charger_referentiel  # noqa: E402


def preparer_sortie(sortie: Path) -> Path:
    """Dossier de sortie absent ou vide : jamais de mélange avec un ancien référentiel."""
    if sortie.is_symlink():
        raise Refus(f"{sortie} est un lien symbolique")
    if sortie.exists() and (not sortie.is_dir() or any(sortie.iterdir())):
        raise Refus(f"{sortie} existe et n'est pas un dossier vide")
    sortie.mkdir(parents=True, exist_ok=True)
    return sortie.resolve()


def produire(stack: str, sortie: Path, socle: Path = SOCLE) -> dict[str, str]:
    """Écrit le référentiel de `stack` dans `sortie` ; renvoie les fichiers du manifeste."""
    plan = planifier(stack, socle)
    with tempfile.TemporaryDirectory(prefix="socle-referentiel-") as temporaire:
        pose = Path(temporaire)
        ecrire_sources(plan.socle, pose)
        fichiers = calculer_manifeste(pose, plan.structure)
    dossier = preparer_sortie(sortie)
    squelette = socle / stack / ".squelette"
    shutil.copyfile(squelette / "structure.toml", dossier / "structure.toml")
    shutil.copyfile(squelette / "stack.toml", dossier / "stack.toml")
    shutil.copyfile(socle / "python" / ".squelette" / "seuils.toml", dossier / "seuils.toml")
    variables = socle / "python" / ".squelette" / VARIABLES_RESERVEES
    shutil.copyfile(variables, dossier / VARIABLES_RESERVEES)
    for relatif, chemin in parcourir(socle / "outillage" / "configs"):
        cible = dossier / "configs" / relatif
        cible.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(chemin, cible)
    (dossier / "manifeste.json").write_bytes(manifeste(plan, fichiers))
    # Relu comme le fera socle_check : un référentiel incohérent est une erreur ici, pas en CI.
    referentiel = charger_referentiel(dossier)
    if referentiel.stack != stack or referentiel.manifeste() != fichiers:
        raise Refus("référentiel relu différent de celui écrit")
    if (dossier / VARIABLES_RESERVEES).read_bytes() != variables.read_bytes():
        raise Refus(f"{VARIABLES_RESERVEES} relu différent de la source du socle")
    referentiel.seuils()
    referentiel.variables_reservees()  # mal formé : erreur ici (code 2), pas en CI
    return fichiers


def principal(arguments: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(description="Produit le référentiel de socle_check.")
    analyseur.add_argument("--stack", choices=STACKS, required=True)
    analyseur.add_argument("--sortie", type=Path, required=True, help="dossier absent ou vide")
    options = analyseur.parse_args(arguments)
    try:
        fichiers = produire(options.stack, options.sortie)
    except Refus as refus:
        print(f"referentiel : refus : {refus}", file=sys.stderr)
        return 1
    except Exception as erreur:  # noqa: BLE001 - toute autre erreur : code 2, jamais 0
        print(f"referentiel : erreur : {type(erreur).__name__} : {erreur}", file=sys.stderr)
        return 2
    print(f"Référentiel {options.stack} écrit dans {options.sortie} ({len(fichiers)} fichiers).")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
