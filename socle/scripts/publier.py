#!/usr/bin/env python3
"""Prépare la publication d'une version du socle (ARCHITECTURE.md §10).

Usage :
    python3 scripts/publier.py --version X.Y.Z [--organisation ORG] [--date AAAA-MM-JJ]

Écrit, en une fois et seulement si tout est cohérent :
- VERSION (et la constante VERSION de outillage/socle_check/__init__.py) ;
- les références « <organisation>/socle/.github/…@vX.Y.Z » des appelants (python/, amorce/), du
  workflow réutilisable (action « outils ») et de tout autre workflow des dossiers .github qui
  cite le socle ;
- CHANGELOG.md : la section « ## Non publié » devient « ## X.Y.Z — date », une section vide
  « ## Non publié » est rouverte au-dessus.
Ne crée pas le tag : un dev le pose après la fusion (règle de tags du dépôt).

Organisation : sans --organisation, celle que citent déjà les références (une seule admise) ;
rien n'est donc figé dans le script. Avec --organisation, toutes les références passent à
celle-ci (organisation renommée ou créée sous un autre nom).

Rejouable : relancé avec la même version, après une publication complète ou interrompue, le
script termine ce qui manque et ne change rien d'autre (code 0, « déjà préparée » si tout y est).
Une version déjà datée dans le CHANGELOG n'accepte plus de changements : si « Non publié » en
contient, il faut une version postérieure. Elle ne change pas non plus d'organisation : si des
références citent déjà @vX.Y.Z pour une autre organisation, le rejeu est refusé (le tag vX.Y.Z
désigne déjà ce contenu) ; un changement d'organisation demande une nouvelle version.

Préalable : le témoin a un verrou versionné temoins/python/uv.lock qui suit son pyproject.toml.
Sans lui, la CI du socle ne contrôle le témoin qu'avec un verrou résolu à chaque passage (non
reproductible, avertissement d'essayer_pieges.py) : une version publiée ne repose pas sur ça. La
publication est refusée, avec la commande à lancer.

Version : X.Y.Z, chaque partie de 0 à 9999 sans zéro de tête (motif de outillage/cadrage.py, que la
CI applique à VERSION) ; « 00.3.0 » est refusée ici plutôt que par la CI de chaque app.

Codes de sortie : 0 fichiers écrits ou déjà à jour ; 1 refus (version, CHANGELOG, références,
verrou du témoin) ; 2 erreur.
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
# dans les scripts, celle de poser_socle) ; « 00.3.0 » ou « 0.01.0 » sont refusées ici, pas en CI.
from poser_socle import COMMANDE_VERROU, MOTIF_VERSION, VERROU, ecarts_verrou  # noqa: E402

SOCLE = Path(__file__).resolve().parents[1]
MOTIF_ORGANISATION = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
MOTIF_REFERENCE = re.compile(
    r"\b(?P<organisation>[A-Za-z0-9-]+)/socle/\.github/"
    r"(?P<chemin>workflows/[\w-]+\.yml|actions/[\w-]+)@v(?P<version>[0-9]+\.[0-9]+\.[0-9]+)"
)
MOTIF_CONSTANTE = re.compile(r'^VERSION = "[^"\n]*"$', re.MULTILINE)
MOTIF_SECTION = re.compile(r"## (?P<version>[0-9]+\.[0-9]+\.[0-9]+) ")
# Fichiers qui doivent citer le socle à sa version ; chacun en contient au moins une référence.
REFERENCES = (
    ".github/workflows/controles.yml",
    "python/.github/workflows/controles.yml",
    "amorce/.github/workflows/controles.yml",
)
# Tout autre workflow ou action qui cite le socle y est trouvé et suit aussi (aucune liste à tenir).
DOSSIERS_GITHUB = (".github", "python/.github", "amorce/.github")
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


def fichiers_github(racine: Path) -> list[str]:
    """Chaque YAML des dossiers .github du socle (workflows, actions), triés."""
    return sorted(
        chemin.relative_to(racine).as_posix()
        for dossier in DOSSIERS_GITHUB
        for chemin in (racine / dossier).rglob("*")
        if chemin.suffix in (".yml", ".yaml") and chemin.is_file() and not chemin.is_symlink()
    )


def fichiers_references(racine: Path) -> list[str]:
    """REFERENCES, plus chaque YAML des dossiers .github qui cite le socle, triés."""
    trouves = set(REFERENCES)
    for relatif in fichiers_github(racine):
        if MOTIF_REFERENCE.search((racine / relatif).read_text(encoding="utf-8")):
            trouves.add(relatif)
    return sorted(trouves)


def organisations_citees(racine: Path) -> set[str]:
    return {
        trouve["organisation"]
        for relatif in fichiers_references(racine)
        for trouve in MOTIF_REFERENCE.finditer((racine / relatif).read_text(encoding="utf-8"))
    }


def organisation_actuelle(racine: Path) -> str:
    """Organisation que citent les références : une seule, sinon --organisation est exigée."""
    trouvees = organisations_citees(racine)
    if len(trouvees) != 1:
        liste = ", ".join(sorted(trouvees)) or "aucune"
        raise Refus(f"organisations citées par les références : {liste} ; précise --organisation")
    return trouvees.pop()


def renommer_organisation(texte: str, anciennes: set[str], organisation: str) -> str:
    """« ancienne/socle » → « organisation/socle » partout (ex. : condition github.repository)."""
    for ancienne in sorted(anciennes - {organisation}):
        motif = re.compile(rf"(?<![A-Za-z0-9-]){re.escape(ancienne)}/socle\b")
        texte = motif.sub(f"{organisation}/socle", texte)
    return texte


def remplacer_references(texte: str, chemin: str, organisation: str, version: str) -> str:
    def nouvelle(trouve: re.Match[str]) -> str:
        return f"{organisation}/socle/.github/{trouve['chemin']}@v{version}"

    nouveau, nombre = MOTIF_REFERENCE.subn(nouvelle, texte)
    if nombre == 0:
        raise Refus(f"{chemin} : aucune référence « …/socle/.github/…@vX.Y.Z » trouvée")
    return nouveau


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


def organisations_a_la_version(racine: Path, version: str) -> set[str]:
    """Organisations des références qui citent déjà le socle à @v`version`."""
    return {
        trouve["organisation"]
        for relatif in fichiers_references(racine)
        for trouve in MOTIF_REFERENCE.finditer((racine / relatif).read_text(encoding="utf-8"))
        if trouve["version"] == version
    }


def verifier_rejeu(racine: Path, texte_changelog: str, version: str, organisation: str) -> None:
    """Une version déjà datée garde l'organisation de ses références (rejeu ou reprise).

    Une reprise après interruption reste permise : aucune référence n'est encore à @vX.Y.Z, ou
    celles qui y sont citent déjà `organisation`.
    """
    _, _, datees = _sections(texte_changelog.splitlines(keepends=True))
    if lire_version(version) not in datees:
        return
    deja = organisations_a_la_version(racine, version)
    if deja and deja != {organisation}:
        raise Refus(
            f"la version {version} est déjà préparée pour l'organisation "
            f"{', '.join(sorted(deja))} : un changement d'organisation demande une nouvelle "
            "version (ajoute une ligne sous « Non publié » et choisis une version postérieure)"
        )


def preparer(racine: Path, version: str, organisation: str | None, date: str) -> dict[Path, str]:
    """Nouveaux contenus des fichiers à écrire ; lève Refus sans rien écrire.

    La version doit être postérieure à VERSION, ou égale (rejeu d'une publication complète ou
    interrompue) ; le CHANGELOG tranche alors (voir clore_changelog), et une version déjà datée
    garde son organisation (voir verifier_rejeu).
    """
    if MOTIF_VERSION.fullmatch(version) is None:  # écrite telle quelle dans VERSION et les @v…
        raise Refus(
            f"version invalide « {version} » (attendu X.Y.Z : nombres de 0 à 9999, sans zéro de "
            "tête ni espace)"
        )
    actuelle = (racine / "VERSION").read_text(encoding="utf-8").strip()
    if MOTIF_VERSION.fullmatch(actuelle) is None:
        raise Refus(f"VERSION du socle non canonique « {actuelle} » : remets-la en X.Y.Z")
    if lire_version(version) < lire_version(actuelle):
        raise Refus(f"la version {version} est antérieure à la version actuelle {actuelle}")
    anciennes = organisations_citees(racine)
    organisation = organisation or organisation_actuelle(racine)
    if not MOTIF_ORGANISATION.fullmatch(organisation):
        raise Refus(f"organisation GitHub invalide « {organisation} »")
    try:
        datetime.date.fromisoformat(date)
    except ValueError as erreur:
        raise Refus(f"date invalide « {date} » (attendu AAAA-MM-JJ)") from erreur
    changelog = racine / "CHANGELOG.md"
    texte = changelog.read_text(encoding="utf-8")
    contenus = {changelog: clore_changelog(texte, "CHANGELOG.md", version, date)}
    verifier_rejeu(racine, texte, version, organisation)
    verifier_temoin(racine)
    contenus[racine / "VERSION"] = f"{version}\n"
    references = fichiers_references(racine)
    for relatif in sorted({*references, *fichiers_github(racine)}):
        chemin = racine / relatif
        texte = chemin.read_text(encoding="utf-8")
        if relatif in references:
            texte = remplacer_references(texte, relatif, organisation, version)
        contenus[chemin] = renommer_organisation(texte, anciennes, organisation)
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
    analyseur.add_argument(
        "--organisation", help="organisation GitHub (défaut : celle des références actuelles)"
    )
    analyseur.add_argument("--date", default=datetime.date.today().isoformat())
    analyseur.add_argument("--racine", type=Path, default=SOCLE, help=argparse.SUPPRESS)
    options = analyseur.parse_args(arguments)
    try:
        contenus = preparer(options.racine, options.version, options.organisation, options.date)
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
        "Suite : demande de fusion (PR) verte, fusion, puis un dev pose le tag "
        f"v{options.version} sur le commit fusionné."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
