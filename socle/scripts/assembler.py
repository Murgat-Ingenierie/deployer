#!/usr/bin/env python3
"""Assemble une app d'essai : socle python posé, puis surcouches (ARCHITECTURE.md §10).

Usage :
    python3 scripts/assembler.py --sortie DIR --nom NOM [--surcouche DIR ...] [--exiger-verrou]

1. poser_socle.py --stack python dans DIR (absent ou vide) ;
2. chaque surcouche, dans l'ordre : d'abord les chemins listés dans son fichier A_SUPPRIMER
   (un chemin relatif par ligne, « # » pour un commentaire ; un chemin absent est une erreur),
   puis la copie de ses fichiers par-dessus l'app, zone socle comprise (un piège peut la modifier :
   le manifeste, écrit à la pose, le verra).

Fichiers de pilotage jamais copiés, à la racine d'une surcouche : A_SUPPRIMER et ATTENDU.

--exiger-verrou : refus (code 1) si l'app assemblée n'a pas de uv.lock qui suit son
pyproject.toml. À passer avant toute étape qui en a besoin (uv lock --check, uv sync, docker
build) : l'échec est alors immédiat et dit quelle commande lancer, au lieu d'une erreur de
construction plus loin. Sans l'option (contrôles statiques, socle_check), le verrou n'est pas
exigé.

Codes de sortie : 0 assemblé ; 1 refus ; 2 erreur d'usage ou interne.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from poser_socle import (  # noqa: E402
    SOCLE,
    VERROU,
    Refus,
    ecarts_verrou,
    ecrire,
    parcourir,
    poser,
    sans_lien,
)
from socle_check.structure import normaliser_chemin  # noqa: E402

A_SUPPRIMER = "A_SUPPRIMER"
ATTENDU = "ATTENDU"
PILOTAGE = frozenset({A_SUPPRIMER, ATTENDU})


def lire_liste(fichier: Path) -> list[str]:
    """Lignes utiles d'un fichier de pilotage : sans commentaire ni ligne vide."""
    lignes = []
    for brute in fichier.read_text(encoding="utf-8").splitlines():
        ligne = brute.split("#", 1)[0].strip()
        if ligne:
            lignes.append(ligne)
    return lignes


def supprimer(app: Path, surcouche: Path) -> list[str]:
    fichier = surcouche / A_SUPPRIMER
    if not fichier.is_file():
        return []
    retires = []
    for brut in lire_liste(fichier):
        relatif = normaliser_chemin(brut)
        if relatif is None:
            raise Refus(f"{fichier} : chemin invalide « {brut} »")
        chemin = sans_lien(app, relatif)
        if chemin.is_dir():
            shutil.rmtree(chemin)
        elif chemin.is_file():
            chemin.unlink()
        else:
            raise Refus(f"{fichier} : « {relatif} » n'existe pas dans l'app assemblée")
        retires.append(relatif)
    return retires


def appliquer(app: Path, surcouche: Path) -> list[str]:
    """Applique une surcouche ; renvoie les chemins copiés."""
    if not surcouche.is_dir() or surcouche.is_symlink():
        raise Refus(f"surcouche introuvable ou lien symbolique : {surcouche}")
    supprimer(app, surcouche)
    copies = []
    for relatif, chemin in parcourir(surcouche):
        if relatif in PILOTAGE:
            continue
        ecrire(app, relatif, chemin.read_bytes(), chemin)
        copies.append(relatif)
    return copies


def verifier_verrou(app: Path, surcouches: Sequence[Path]) -> None:
    """Refus clair quand uv.lock manque ou ne suit pas pyproject.toml dans l'app assemblée."""
    ecarts = ecarts_verrou(app)
    if not ecarts:
        return
    source = next((s for s in reversed(surcouches) if (s / "pyproject.toml").is_file()), None)
    if source is None:
        consigne = (
            "le squelette seul n'a pas de verrou (son nom de projet change à chaque pose) : "
            f"lance « make verrou » dans {app} (uv et réseau nécessaires)"
        )
    else:
        consigne = (
            f"un dev lance « cd {source} && uv lock --no-config --no-build » (uv de "
            "outillage/requirements-outils.txt, réseau nécessaire), puis versionne "
            f"{source / VERROU}"
        )
    raise Refus(f"{VERROU} manquant ou périmé ({', '.join(ecarts[:3])}) : {consigne}")


def assembler(
    sortie: Path,
    nom: str,
    surcouches: Sequence[Path],
    socle: Path = SOCLE,
    *,
    exiger_verrou: bool = False,
) -> Path:
    if sortie.is_symlink() or (sortie.exists() and (not sortie.is_dir() or any(sortie.iterdir()))):
        raise Refus(f"{sortie} existe et n'est pas un dossier vide : choisis une sortie neuve")
    poser(sortie, "python", nom, socle=socle)
    app = sortie.resolve()
    for surcouche in surcouches:
        appliquer(app, surcouche.resolve())
    if exiger_verrou:
        verifier_verrou(app, surcouches)
    return app


def principal(arguments: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(description="Assemble une app : socle puis surcouches.")
    analyseur.add_argument("--sortie", type=Path, required=True, help="dossier absent ou vide")
    analyseur.add_argument("--nom", required=True, help="nom de l'app (deploy.json)")
    analyseur.add_argument(
        "--surcouche", type=Path, action="append", default=[], help="surcouche, dans l'ordre"
    )
    analyseur.add_argument(
        "--exiger-verrou",
        action="store_true",
        help="refus si uv.lock manque ou ne suit pas pyproject.toml (étapes uv et docker)",
    )
    options = analyseur.parse_args(arguments)
    try:
        app = assembler(
            options.sortie, options.nom, options.surcouche, exiger_verrou=options.exiger_verrou
        )
    except Refus as refus:
        print(f"assembler : refus : {refus}", file=sys.stderr)
        return 1
    except Exception as erreur:  # noqa: BLE001 - toute autre erreur : code 2, jamais 0
        print(f"assembler : erreur : {type(erreur).__name__} : {erreur}", file=sys.stderr)
        return 2
    print(f"App « {options.nom} » assemblée dans {app} ({len(options.surcouche)} surcouche(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
