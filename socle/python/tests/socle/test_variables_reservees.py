"""Variables réservées : socle.reglages refuse au démarrage chaque nom de la source unique.

La source (.squelette/variables_reservees.toml) est lue par socle_check (S22), cadrage, le
Makefile et socle.reglages. Ici, chaque nom de « noms », chaque préfixe suivi d'un mot, chaque
sous-chaîne de « contient » au milieu d'un nom et un nom hors motif font échouer le démarrage ;
un nom ordinaire passe. Sans la source (image qui ne la copie pas), le plancher du socle
(KEYCLOAK_*, SOCLE_*, *CLIENT_SECRET*) refuse encore ; une source illisible ou d'une autre
version arrête l'app.
"""

import json
import os
import shutil
import tomllib
from pathlib import Path

from socle.reglages import RACINE, SOURCE_DES_RESERVEES, charger

NOM_ORDINAIRE = "MA_VARIABLE_METIER"
PLANCHER = ("KEYCLOAK_CLIENT", "SOCLE_REGLAGE", "MON_CLIENT_SECRET_X")


def _source() -> dict[str, object]:
    return tomllib.loads((RACINE / SOURCE_DES_RESERVEES).read_text(encoding="utf-8"))


def _textes(source: dict[str, object], cle: str) -> list[str]:
    valeur = source.get(cle, [])
    assert isinstance(valeur, list), f"« {cle} » de la source n'est pas une liste"
    return [str(v) for v in valeur]


def _noms_refuses(source: dict[str, object]) -> list[str]:
    """Un nom par règle de la source : nom exact, préfixe + mot, sous-chaîne au milieu."""
    noms = _textes(source, "noms")
    prefixes = [f"{p}ESSAI" for p in _textes(source, "prefixes")]
    contient = [f"MON_{m}_ESSAI" for m in _textes(source, "contient")]
    return [*noms, *prefixes, *contient, "x_minuscule", "A"]


def _racine(dossier: Path, variable: str, *, source: str | None) -> Path:
    """Une app d'essai : deploy.json de l'app avec la seule variable, et la source donnée."""
    deploiement = json.loads((RACINE / "deploy.json").read_text(encoding="utf-8"))
    deploiement["variables"] = [{"nom": variable}]
    racine = dossier / "app"
    shutil.rmtree(racine, ignore_errors=True)
    (racine / SOURCE_DES_RESERVEES).parent.mkdir(parents=True)
    (racine / "deploy.json").write_text(json.dumps(deploiement), encoding="utf-8")
    if source is not None:
        (racine / SOURCE_DES_RESERVEES).write_text(source, encoding="utf-8")
    return racine


def _demarre(dossier: Path, variable: str, *, source: str | None) -> bool:
    try:
        charger(_racine(dossier, variable, source=source), dict(os.environ))
    except RuntimeError:
        return False
    return True


def test_chaque_nom_de_la_source_refuse(tmp_path: Path) -> None:
    texte = (RACINE / SOURCE_DES_RESERVEES).read_text(encoding="utf-8")
    source = _source()
    assert _textes(source, "contient"), "La source ne dit aucune sous-chaîne réservée."
    assert _demarre(tmp_path, NOM_ORDINAIRE, source=texte), "Un nom ordinaire est refusé."
    admis = [nom for nom in _noms_refuses(source) if _demarre(tmp_path, nom, source=texte)]
    assert not admis, "Noms réservés admis par socle.reglages :\n" + "\n".join(admis)


def test_plancher_sans_la_source(tmp_path: Path) -> None:
    assert _demarre(tmp_path, NOM_ORDINAIRE, source=None), (
        "Sans la source, un nom ordinaire refusé."
    )
    admis = [nom for nom in PLANCHER if _demarre(tmp_path, nom, source=None)]
    assert not admis, "Sans la source, noms du plancher admis :\n" + "\n".join(admis)


def test_source_illisible_ou_d_une_autre_version_arrete(tmp_path: Path) -> None:
    texte = (RACINE / SOURCE_DES_RESERVEES).read_text(encoding="utf-8")
    sources = {
        "version 2": texte.replace("version = 1", "version = 2", 1),
        "sans version": texte.replace("version = 1", "", 1),
        "TOML invalide": texte + "\n[[",
        "motif non ancré": texte.replace('motif = "^', 'motif = "', 1),
    }
    admises = [
        nom for nom, source in sources.items() if _demarre(tmp_path, NOM_ORDINAIRE, source=source)
    ]
    assert not admises, "Source des variables réservées invalide, démarrage admis : " + ", ".join(
        admises
    )
