#!/usr/bin/env python3
"""Prépare la publication d'une version du socle (ARCHITECTURE.md §10).

Usage :
    python3 scripts/publier.py --version X.Y.Z [--date AAAA-MM-JJ]

Écrit, en une fois et seulement si tout est cohérent :
- VERSION (et la constante VERSION de outillage/socle_check/__init__.py) ;
- CHANGELOG.md : la section « ## Non publié » devient « ## X.Y.Z — date », une section vide
  « ## Non publié » est rouverte au-dessus.
Aucun workflow ni aucune référence à une organisation GitHub : les apps n'appellent rien, c'est
le deployer qui passe les contrôles avec le socle de son propre dépôt (ARCHITECTURE.md §8). Une
fois la version fusionnée, le deployer met chaque app posée à jour (poser_socle.py --mise-a-jour) au
prochain envoi de son Claude : le cadrage n'admet que la version du socle qui contrôle.

Rejouable : relancé avec la même version, après une publication complète ou interrompue, le
script termine ce qui manque et ne change rien d'autre (code 0, « déjà préparée » si tout y est).
Une version déjà datée dans le CHANGELOG n'accepte plus de changements : si « Non publié » en
contient, il faut une version postérieure.

Préalable : le témoin a un verrou versionné temoins/python/uv.lock qui suit son pyproject.toml.
Sans lui, la CI du socle ne contrôle le témoin qu'avec un verrou résolu à chaque passage (non
reproductible, avertissement d'essayer_pieges.py) : une version publiée ne repose pas sur ça. La
publication est refusée, avec la commande à lancer.

Version : X.Y.Z, chaque partie de 0 à 9999 sans zéro de tête (motif de outillage/cadrage.py, que
les contrôles appliquent à VERSION) ; « 00.3.0 » est refusée ici plutôt qu'au contrôle de chaque
app.

Codes de sortie : 0 fichiers écrits ou déjà à jour ; 1 refus (version, CHANGELOG, verrou du
témoin) ; 2 erreur.
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

# MOTIF_VERSION : X.Y.Z sans zéro de tête, le motif de outillage/cadrage.py (une seule écriture
# dans les scripts, celle de poser_socle) ; « 00.3.0 » ou « 0.01.0 » sont refusées ici.
from poser_socle import COMMANDE_VERROU, MOTIF_VERSION, VERROU, ecarts_verrou  # noqa: E402

SOCLE = Path(__file__).resolve().parents[1]
MOTIF_CONSTANTE = re.compile(r'^VERSION = "[^"\n]*"$', re.MULTILINE)
MOTIF_SECTION = re.compile(r"## (?P<version>[0-9]+\.[0-9]+\.[0-9]+) ")
CONSTANTE = "outillage/socle_check/__init__.py"
NON_PUBLIE = "## Non publié"
TEMOIN = "temoins/python"


class Refus(Exception):
    """Publication refusée : rien n'a été écrit."""


def lire_version(texte: str) -> tuple[int, int, int]:
    trouve = MOTIF_VERSION.fullmatch(texte.strip())
    if trouve is None:
        raise Refus(
            f"version invalide « {texte.strip()} » (attendu X.Y.Z : nombres de 0 à 9999, "
            "sans zéro de tête)"
        )
    majeure, mineure, correctif = (int(partie) for partie in trouve.groups())
    return majeure, mineure, correctif


def _sections(lignes: list[str]) -> tuple[int, int, list[tuple[int, int, int]]]:
    """(début et fin de « Non publié », versions datées dans l'ordre du fichier)."""
    debuts = [i for i, ligne in enumerate(lignes) if ligne.rstrip() == NON_PUBLIE]
    if len(debuts) != 1:
        raise Refus(f"CHANGELOG.md : une et une seule section « {NON_PUBLIE} » attendue")
    debut = debuts[0]
    fin = next(
        (i for i in range(debut + 1, len(lignes)) if lignes[i].startswith("## ")), len(lignes)
    )
    datees = [
        lire_version(trouve["version"])
        for ligne in lignes
        if (trouve := MOTIF_SECTION.match(ligne)) is not None
    ]
    return debut, fin, datees


def clore_changelog(texte: str, chemin: str, version: str, date: str) -> str:
    """CHANGELOG avec la section de `version` ; inchangé si elle y est déjà (rejeu)."""
    lignes = texte.splitlines(keepends=True)
    debut, fin, datees = _sections(lignes)
    vide = not any(ligne.strip() for ligne in lignes[debut + 1 : fin])
    cible = lire_version(version)
    if cible in datees:
        if datees[0] != cible:
            raise Refus(f"{chemin} : la version {version} est publiée, et d'autres après elle")
        if not vide:
            raise Refus(
                f"{chemin} : la version {version} est déjà datée et « {NON_PUBLIE} » contient "
                "des changements : choisis une version postérieure"
            )
        return texte
    if vide:
        raise Refus(f"{chemin} : la section « {NON_PUBLIE} » est vide, rien à publier")
    if datees and cible <= max(datees):
        derniere = ".".join(map(str, max(datees)))
        raise Refus(
            f"{chemin} : {version} doit être postérieure à la dernière publiée ({derniere})"
        )
    lignes[debut] = f"## {version} — {date}\n"
    return "".join([*lignes[:debut], f"{NON_PUBLIE}\n\n", *lignes[debut:]])


def verifier_temoin(racine: Path) -> None:
    """Une version publiée repose sur un verrou du témoin versionné, qui suit son pyproject."""
    temoin = racine / TEMOIN
    ecarts = ecarts_verrou(temoin)
    if ecarts:
        raise Refus(
            f"{TEMOIN}/{VERROU} manque ou ne suit pas {TEMOIN}/pyproject.toml "
            f"({', '.join(ecarts[:3])}) : sans lui, le témoin n'est contrôlé qu'avec un verrou "
            "résolu à chaque passage de la CI, jamais le même. Un dev lance, depuis la racine du "
            f"socle, « cd {TEMOIN} && uv lock --no-config --no-build » (uv de "
            "outillage/requirements-outils.txt, réseau nécessaire ; même commande que "
            f"« {COMMANDE_VERROU} » dans une app), puis versionne {TEMOIN}/{VERROU} et relance"
        )


def preparer(racine: Path, version: str, date: str) -> dict[Path, str]:
    """Nouveaux contenus des fichiers à écrire ; lève Refus sans rien écrire.

    La version doit être postérieure à VERSION, ou égale (rejeu d'une publication complète ou
    interrompue) ; le CHANGELOG tranche alors (voir clore_changelog).
    """
    if MOTIF_VERSION.fullmatch(version) is None:  # écrite telle quelle dans VERSION
        raise Refus(
            f"version invalide « {version} » (attendu X.Y.Z : nombres de 0 à 9999, sans zéro de "
            "tête ni espace)"
        )
    actuelle = (racine / "VERSION").read_text(encoding="utf-8").strip()
    if MOTIF_VERSION.fullmatch(actuelle) is None:
        raise Refus(f"VERSION du socle non canonique « {actuelle} » : remets-la en X.Y.Z")
    if lire_version(version) < lire_version(actuelle):
        raise Refus(f"la version {version} est antérieure à la version actuelle {actuelle}")
    try:
        datetime.date.fromisoformat(date)
    except ValueError as erreur:
        raise Refus(f"date invalide « {date} » (attendu AAAA-MM-JJ)") from erreur
    changelog = racine / "CHANGELOG.md"
    texte = changelog.read_text(encoding="utf-8")
    contenus = {changelog: clore_changelog(texte, "CHANGELOG.md", version, date)}
    verifier_temoin(racine)
    contenus[racine / "VERSION"] = f"{version}\n"
    constante = racine / CONSTANTE
    if constante.is_file():
        texte = constante.read_text(encoding="utf-8")
        contenus[constante] = MOTIF_CONSTANTE.sub(f'VERSION = "{version}"', texte, count=1)
    return contenus


def ecrire(chemin: Path, texte: str) -> None:
    """Écriture atomique : un fichier n'est jamais laissé à moitié écrit."""
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=chemin.parent, prefix=f".{chemin.name}.", delete=False
    ) as temporaire:
        temporaire.write(texte)
    os.chmod(temporaire.name, chemin.stat().st_mode & 0o777)
    os.replace(temporaire.name, chemin)


def principal(arguments: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(description="Prépare la publication d'une version.")
    analyseur.add_argument("--version", required=True, help="X.Y.Z, postérieure à VERSION")
    analyseur.add_argument("--date", default=datetime.date.today().isoformat())
    analyseur.add_argument("--racine", type=Path, default=SOCLE, help=argparse.SUPPRESS)
    options = analyseur.parse_args(arguments)
    try:
        contenus = preparer(options.racine, options.version, options.date)
        a_ecrire = {c: t for c, t in contenus.items() if c.read_text(encoding="utf-8") != t}
        for chemin, texte in a_ecrire.items():
            ecrire(chemin, texte)
    except Refus as refus:
        print(f"publier : refus : {refus}", file=sys.stderr)
        return 1
    except OSError as erreur:
        print(f"publier : erreur : {erreur}", file=sys.stderr)
        return 2
    if a_ecrire:
        print(f"Version {options.version} préparée ({len(a_ecrire)} fichier(s) écrit(s)).")
    else:
        print(f"Version {options.version} déjà préparée : rien à écrire.")
    print(
        "Suite : demande de fusion (PR) verte et fusion ; puis le deployer met chaque app posée à "
        f"{options.version} (scripts/poser_socle.py --mise-a-jour) au prochain envoi de son Claude."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
