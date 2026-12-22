#!/usr/bin/env python3
"""Pose le socle dans le dépôt d'une app (ARCHITECTURE.md §3 et §10).

Usage :
    python3 scripts/poser_socle.py --stack python|amorce --app DIR --nom NOM [--mise-a-jour]

- Zone socle : copiée depuis python/ (ou amorce/) ; pour python, s'y ajoutent les outils de la
  session de Claude (.squelette/outils/socle_check/, .squelette/outils/configs/). Puis
  .squelette/version et .squelette/manifeste.json sont écrits.
- Fichiers métier initiaux : posés seulement s'ils manquent ; « nom » est posé dans deploy.json,
  pyproject.toml et uv.lock quand ils sont créés. Un fichier métier existant n'est jamais écrasé.
- Une app déjà posée ne voit sa zone socle remplacée qu'avec --mise-a-jour ; sans cette option,
  le script s'arrête si la zone socle diffère (relancé sur une app à jour, il ne change rien).
- --mise-a-jour réécrit aussi, dans pyproject.toml, les seules épingles du socle
  (outillage/configs/dependances.toml : requires-python, paquets [socle], groupe « tests ») ; les
  paquets métier restent tels quels. Un paquet que l'ancien socle imposait dans [socle] (copie
  posée dans .squelette/outils/configs/, lue avant toute écriture) et que le nouveau n'admet plus
  dans dependencies (ni [socle] ni [metier]) en est retiré ; passé dans [tests], il rejoint le
  groupe « tests », réécrit en entier. Chaque épingle changée est affichée.
- Reprise : pyproject.toml est écrit en premier, avant la copie de dependances.toml qui dit quels
  paquets retirer, et chaque fichier est écrit d'un coup (fichier temporaire puis renommage).
  Interrompue (disque plein, arrêt), la pose relancée termine le travail : elle relit l'ancienne
  copie (pyproject.toml déjà nettoyé) ou la nouvelle (plus rien à retirer). Chaque chemin à écrire
  ou à retirer est vérifié (lien symbolique, dossier) avant la première écriture.
- De l'amorce vers python : .amorce/ et les fichiers socle de l'amorce sont retirés, docs/ reste.
- Fichiers de l'app vus par le script : ceux que git verrait (« git ls-files », suivis et non
  suivis non ignorés) quand l'app est un dépôt git, comme socle_check ; sinon tout le dossier.
  Un fichier local ignoré (.claude/settings.local.json, permissions accordées par la personne)
  n'est jamais comparé, retiré ni compté dans le manifeste.
- Le verrou uv.lock du socle suit son pyproject.toml. Quand celui de l'app ne suit plus le sien
  (paquet ajouté, épingle changée), le script le dit et donne la commande (« make verrou » dans
  l'app, avec uv et le réseau). La CI (uv lock --check) et l'image Docker l'exigent.
- Refus d'un dossier cible qui n'a pas l'air d'un dépôt d'app : le socle lui-même, un dossier
  parent du socle, la racine, le dossier personnel, ou un dossier qui contient des fichiers
  qu'aucune zone n'admet.

Codes de sortie : 0 posé ou déjà à jour ; 1 refus ; 2 erreur d'usage ou interne.
Bibliothèque standard seulement, plus socle_check (outillage/) pour les zones.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

sys.dont_write_bytecode = True
SOCLE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOCLE / "outillage"))

from socle_check.structure import (  # noqa: E402
    EXCLU_DU_MANIFESTE,
    REFUSE,
    SOCLE as ZONE_SOCLE,
    Structure,
    charger_structure,
    classer,
)

STACKS = ("python", "amorce")
MOTIF_NOM = re.compile(r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
# Version X.Y.Z canonique : quatre chiffres au plus par partie, sans zéro de tête. Même motif que
# outillage/cadrage.py : une VERSION que la CI refuserait n'est ni posée ni publiée (publier.py).
MOTIF_VERSION = re.compile(r"(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})")
VERSION_APP = ".squelette/version"
STACK_APP = ".squelette/stack.toml"
# Jamais parcourus dans l'app : historique git et caches locaux (non versionnés).
ECARTES_APP = frozenset(
    {".git", ".venv", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
)
ECARTES_SOCLE = frozenset({".git", "__pycache__"})
# Fichiers locaux de la session, ignorés par le .gitignore du socle (python/ et amorce/) : jamais
# comparés ni retirés, même sans git (ils n'atteignent ni le dépôt ni la CI).
LOCAUX = frozenset({".claude/settings.local.json"})
NOM_INITIAL = "nouvelle-app"
DEPENDANCES = Path("outillage") / "configs" / "dependances.toml"
COPIE_CONFIGS = ".squelette/outils/configs"  # copie d'outillage/configs/ dans l'app
VERROU = "uv.lock"
COMMANDE_VERROU = "make verrou"  # = uv lock --no-config --no-build (Makefile de l'app)

Source = Path | bytes


class Refus(Exception):
    """Pose impossible ou dangereuse : rien n'est écrit (code 1)."""


@dataclass(frozen=True, slots=True)
class Plan:
    """Ce que le socle pose pour une stack : chemin dans l'app → source."""

    stack: str
    version: str
    structure: Structure
    socle: Mapping[str, Source]
    metier: Mapping[str, Source]


@dataclass(slots=True)
class Bilan:
    socle_ecrits: list[str] = field(default_factory=list)
    metier_poses: list[str] = field(default_factory=list)
    metier_gardes: list[str] = field(default_factory=list)
    retires: list[str] = field(default_factory=list)
    epingles: list[str] = field(default_factory=list)  # épingles du socle changées (pyproject)
    locaux: list[str] = field(default_factory=list)  # fichiers locaux laissés en place
    a_faire: list[str] = field(default_factory=list)  # consignes à suivre après la pose

    def resume(self) -> str:
        return (
            f"{len(self.socle_ecrits)} fichier(s) du socle écrit(s), "
            f"{len(self.metier_poses)} fichier(s) métier posé(s), "
            f"{len(self.metier_gardes)} gardé(s), {len(self.retires)} retiré(s), "
            f"{len(self.epingles)} épingle(s) du socle mise(s) à jour."
        )


# --- Lecture du socle -------------------------------------------------------------------------


def lire_version(socle: Path = SOCLE) -> str:
    version = (socle / "VERSION").read_text(encoding="utf-8").strip()
    if not MOTIF_VERSION.fullmatch(version):
        raise Refus(f"VERSION du socle mal formée : « {version} » (X.Y.Z sans zéro de tête)")
    return version


def parcourir(dossier: Path, ecartes: frozenset[str] = ECARTES_SOCLE) -> Iterator[tuple[str, Path]]:
    """Fichiers sous `dossier` (chemin relatif en « / », chemin complet), triés.

    Écarte les dossiers de `ecartes` et le code compilé ; un lien symbolique est un refus : rien
    ne doit sortir du dossier ni y entrer par ce biais.
    """
    for courant, sous_dossiers, fichiers in os.walk(dossier):
        base = Path(courant)
        sous_dossiers[:] = sorted(d for d in sous_dossiers if d not in ecartes)
        for nom in sous_dossiers:
            if (base / nom).is_symlink():
                raise Refus(f"lien symbolique refusé : {base / nom}")
        for nom in sorted(fichiers):
            if nom.endswith((".pyc", ".pyo")):
                continue
            chemin = base / nom
            if chemin.is_symlink():
                raise Refus(f"lien symbolique refusé : {chemin}")
            yield chemin.relative_to(dossier).as_posix(), chemin


def planifier(stack: str, socle: Path = SOCLE) -> Plan:
    """Fichiers socle et métier initiaux d'une stack, tirés du dépôt socle."""
    if stack not in STACKS:
        raise Refus(f"stack inconnue : {stack}")
    modele = socle / stack
    structure = charger_structure(modele / ".squelette" / "structure.toml")
    version = lire_version(socle)
    fichiers_socle: dict[str, Source] = {}
    fichiers_metier: dict[str, Source] = {}
    for relatif, chemin in parcourir(modele):
        zone = classer(relatif, structure)
        if relatif in (EXCLU_DU_MANIFESTE, VERSION_APP):
            raise Refus(f"{stack}/{relatif} ne doit pas exister : le script l'écrit lui-même")
        if zone == REFUSE:
            raise Refus(f"{stack}/{relatif} n'appartient à aucune zone de structure.toml")
        (fichiers_socle if zone == ZONE_SOCLE else fichiers_metier)[relatif] = chemin
    if stack == "python":
        for source, cible in (
            (socle / "outillage" / "socle_check", ".squelette/outils/socle_check"),
            (socle / "outillage" / "configs", COPIE_CONFIGS),
        ):
            for relatif, chemin in parcourir(source):
                fichiers_socle[f"{cible}/{relatif}"] = chemin
    fichiers_socle[VERSION_APP] = f"{version}\n".encode()
    for relatif in fichiers_socle:
        if classer(relatif, structure) != ZONE_SOCLE:
            raise Refus(f"{relatif} serait posé hors de la zone socle")
    return Plan(stack, version, structure, fichiers_socle, fichiers_metier)


def contenu(source: Source) -> bytes:
    return source if isinstance(source, bytes) else source.read_bytes()


def contenu_metier(relatif: str, source: Source, nom: str) -> bytes:
    """Contenu d'un fichier métier initial, avec le nom de l'app s'il le porte."""
    brut = contenu(source)
    if relatif == "deploy.json":
        donnees = json.loads(brut.decode("utf-8"))
        if not isinstance(donnees, dict):
            raise Refus("python/deploy.json du socle doit être un objet JSON")
        donnees["nom"] = nom
        return (json.dumps(donnees, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if relatif in ("pyproject.toml", VERROU):
        texte = brut.decode("utf-8")
        motif = re.compile(rf'^name = "{re.escape(NOM_INITIAL)}"$', re.MULTILINE)
        return motif.sub(f'name = "{nom}"', texte, count=1).encode("utf-8")
    return brut


def manifeste(plan: Plan, fichiers: Mapping[str, str]) -> bytes:
    donnees = {"version": plan.version, "stack": plan.stack, "fichiers": dict(fichiers)}
    return (json.dumps(donnees, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def empreintes(plan: Plan) -> dict[str, str]:
    """Manifeste de la zone socle posée : ce que le plan écrit, jamais ce qui traîne dans l'app.

    Mêmes chemins et mêmes empreintes que socle_check.manifeste.calculer_manifeste sur une pose
    neuve (scripts/referentiel.py) : les tests du dépôt le vérifient.
    """
    fichiers = {
        relatif: hashlib.sha256(contenu(source)).hexdigest()
        for relatif, source in plan.socle.items()
        if relatif != EXCLU_DU_MANIFESTE
    }
    return dict(sorted(fichiers.items()))


# --- Écriture prudente ------------------------------------------------------------------------


def sans_lien(racine: Path, relatif: str) -> Path:
    """Chemin de `relatif` sous `racine`, refusé si l'un de ses éléments est un lien."""
    chemin = racine
    for segment in relatif.split("/"):
        if segment in ("", ".", ".."):
            raise Refus(f"chemin invalide : {relatif}")
        chemin = chemin / segment
        if chemin.is_symlink():
            raise Refus(f"lien symbolique sur le chemin de {relatif} : refusé")
    return chemin


def _masque() -> int:
    """umask du processus (droits d'un fichier créé : 0o666 moins ce masque)."""
    masque = os.umask(0o022)
    os.umask(masque)
    return masque


def ecrire(racine: Path, relatif: str, octets: bytes, source: Source | None = None) -> bool:
    """Écrit le fichier s'il diffère ; renvoie True s'il a été écrit.

    D'un coup : fichier temporaire du même dossier, puis renommage. Interrompue, l'écriture laisse
    l'ancien contenu entier (ou aucun fichier), jamais un fichier à moitié écrit. Droits : ceux de
    la source, sinon ceux du fichier remplacé, sinon ceux d'un fichier neuf.
    """
    chemin = sans_lien(racine, relatif)
    if chemin.is_dir():
        raise Refus(f"{relatif} est un dossier : fichier attendu")
    if chemin.is_file() and chemin.read_bytes() == octets:
        return False
    if isinstance(source, Path):
        droits = stat.S_IMODE(source.stat().st_mode)
    elif chemin.is_file():
        droits = stat.S_IMODE(chemin.stat().st_mode)
    else:
        droits = 0o666 & ~_masque()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    descripteur, temporaire = tempfile.mkstemp(dir=chemin.parent, prefix=f".{chemin.name}.")
    try:
        with os.fdopen(descripteur, "wb") as fichier:
            fichier.write(octets)
        os.chmod(temporaire, droits)
        os.replace(temporaire, chemin)
    except BaseException:
        Path(temporaire).unlink(missing_ok=True)
        raise
    return True


def ecrire_sources(fichiers: Mapping[str, Source], racine: Path) -> list[str]:
    return [rel for rel, src in fichiers.items() if ecrire(racine, rel, contenu(src), src)]


def retirer(racine: Path, relatif: str) -> None:
    chemin = sans_lien(racine, relatif)
    chemin.unlink()
    dossier = chemin.parent
    while dossier != racine and dossier.is_dir() and not any(dossier.iterdir()):
        dossier.rmdir()
        dossier = dossier.parent


# --- Épingles du socle dans pyproject.toml ----------------------------------------------------
# pyproject.toml est un fichier métier (jamais écrasé), mais ses épingles du socle suivent le
# socle : --mise-a-jour les réécrit sur place, sans toucher au reste du fichier. Le résultat est
# relu par tomllib et comparé à l'attendu : au moindre écart (mise en forme inattendue), refus
# avant toute écriture, avec la liste de ce qu'il faut écrire à la main.

_EXIGENCE = re.compile(
    r"\s*(?P<nom>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?P<extras>\[[^\]]*\])?"
    r"\s*(?P<spec>[^;]*?)\s*(?P<marqueur>;.*)?"
)
_VERSION_EXACTE = re.compile(r"==\s*(?P<version>[0-9][0-9A-Za-z.+!-]*)")
_ENTETE = re.compile(r"^[ \t]*\[(\[?)[ \t]*([^\[\]#\n]+?)[ \t]*\]\]?[ \t]*(?:#[^\n]*)?$", re.M)


@dataclass(frozen=True, slots=True)
class Epingles:
    """Épingles du socle (dependances.toml) : noms normalisés, dans l'ordre du fichier.

    `metier` : paquets métier admis ([metier]), que la mise à jour ne retire jamais de
    dependencies.
    """

    requires_python: str
    socle: Mapping[str, str]
    tests: Mapping[str, str]
    metier: frozenset[str] = frozenset()

    def groupe_tests(self) -> list[str]:
        return [f"{nom}=={version}" for nom, version in self.tests.items()]

    def abandonnes_depuis(self, anciennes: Epingles | None) -> frozenset[str]:
        """Paquets que l'ancien socle imposait ([socle]) et que celui-ci n'admet plus dans
        dependencies (ni [socle] ni [metier], seules admises là par S24).

        Un paquet passé de [socle] à [tests] en fait partie : retiré de dependencies, il reste
        dans le groupe « tests », que la mise à jour réécrit en entier.
        """
        if anciennes is None:
            return frozenset()
        return frozenset(anciennes.socle) - set(self.socle) - self.metier


def normaliser_paquet(nom: str) -> str:
    return re.sub(r"[-_.]+", "-", nom).lower()


def _lire_dependances(chemin: Path, affiche: str) -> Epingles:
    try:
        donnees = tomllib.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        raise Refus(f"{affiche} illisible : {erreur}") from erreur
    tables: dict[str, dict[str, str]] = {}
    for nom_table in ("socle", "tests"):
        table = donnees.get(nom_table)
        if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
            raise Refus(f"{affiche} : [{nom_table}] doit associer des noms à des versions")
        tables[nom_table] = {normaliser_paquet(str(k)): str(v) for k, v in table.items()}
    requires = donnees.get("requires_python")
    if not isinstance(requires, str):
        raise Refus(f"{affiche} : requires_python manquant")
    metier = donnees.get("metier", {})
    if not isinstance(metier, dict):
        raise Refus(f"{affiche} : [metier] doit être une table")
    noms_metier = frozenset(normaliser_paquet(str(nom)) for nom in metier)
    return Epingles(requires, tables["socle"], tables["tests"], noms_metier)


def lire_epingles(socle: Path = SOCLE) -> Epingles:
    return _lire_dependances(socle / DEPENDANCES, str(DEPENDANCES))


def lire_epingles_posees(app: Path) -> Epingles | None:
    """Épingles du socle tel qu'il était posé dans l'app (copie de .squelette/outils/configs/).

    Lues avant toute écriture : elles disent quels paquets venaient du socle. None si l'app n'a
    pas encore cette copie (première pose, amorce) ; Refus si elle est illisible.
    """
    relatif = f"{COPIE_CONFIGS}/dependances.toml"
    chemin = sans_lien(app, relatif)
    if not chemin.is_file():
        return None
    return _lire_dependances(chemin, relatif)


def lire_exigence(exigence: str) -> tuple[str, str | None] | None:
    """(nom normalisé, version si l'exigence est exactement « nom==version »), None si illisible."""
    lue = _EXIGENCE.fullmatch(exigence)
    if lue is None:
        return None
    exacte = _VERSION_EXACTE.fullmatch(lue.group("spec"))
    simple = exacte is not None and not lue.group("extras") and not lue.group("marqueur")
    version = exacte.group("version") if simple and exacte is not None else None
    return normaliser_paquet(lue.group("nom")), version


def _fin_de_chaine(texte: str, debut: int) -> int:
    """Index après la chaîne TOML d'une ligne qui commence à `debut` ; refus sinon."""
    guillemet = texte[debut]
    if texte.startswith(guillemet * 3, debut):
        raise Refus("chaîne sur plusieurs lignes")
    i = debut + 1
    while i < len(texte) and texte[i] != "\n":
        if guillemet == '"' and texte[i] == "\\":
            i += 2
            continue
        if texte[i] == guillemet:
            return i + 1
        i += 1
    raise Refus("chaîne non fermée")


def _tableau(texte: str, debut: int) -> tuple[int, list[tuple[int, int]]]:
    """Tableau TOML qui commence à texte[debut] == "[" : (fin, chaînes de premier niveau)."""
    profondeur, i, chaines = 0, debut, []
    while i < len(texte):
        caractere = texte[i]
        if caractere == "#":
            i = texte.find("\n", i)
            if i < 0:
                break
            continue
        if caractere in "\"'":
            fin = _fin_de_chaine(texte, i)
            if profondeur == 1:
                chaines.append((i, fin))
            i = fin
            continue
        if caractere == "[":
            profondeur += 1
        elif caractere == "]":
            profondeur -= 1
            if profondeur == 0:
                return i + 1, chaines
        i += 1
    raise Refus("tableau non fermé")


def _table(texte: str, nom: str) -> tuple[int, int] | None:
    """(fin de l'en-tête, début de la table suivante) de la table [nom], None si absente."""
    entetes = list(_ENTETE.finditer(texte))
    for rang, entete in enumerate(entetes):
        if not entete.group(1) and entete.group(2) == nom:
            suivante = entetes[rang + 1].start() if rang + 1 < len(entetes) else len(texte)
            return entete.end(), suivante
    return None


def _cle(texte: str, table: tuple[int, int], cle: str) -> int | None:
    """Début de la valeur de `cle = …` dans la table, None si la clé n'y est pas."""
    motif = re.compile(rf"^[ \t]*{re.escape(cle)}[ \t]*=[ \t]*", re.M)
    trouve = motif.search(texte, table[0], table[1])
    return trouve.end() if trouve else None


def _chaine_toml(valeur: str) -> str:
    return json.dumps(valeur, ensure_ascii=False)


def _abandonnee(exigence: str, abandonnes: frozenset[str]) -> bool:
    lue = lire_exigence(exigence)
    return lue is not None and lue[0] in abandonnes


def _raison_du_retrait(exigence: str, epingles: Epingles) -> str:
    lue = lire_exigence(exigence)
    if lue is not None and lue[0] in epingles.tests:
        return "le socle le met désormais dans le groupe « tests »"
    return "le socle ne l'admet plus"


def _attendu(
    donnees: dict[str, object], epingles: Epingles, abandonnes: frozenset[str] = frozenset()
) -> tuple[dict[str, object], list[str]]:
    """pyproject attendu après mise à jour, et la liste lisible des changements.

    `abandonnes` : paquets que le socle imposait et qu'il n'admet plus dans dependencies ; retirés.
    """
    attendu = copy.deepcopy(donnees)
    projet = attendu.get("project")
    groupes = attendu.setdefault("dependency-groups", {})
    dependances = projet.get("dependencies", []) if isinstance(projet, dict) else None
    if not isinstance(projet, dict) or not isinstance(groupes, dict):
        raise Refus("[project] ou [dependency-groups] n'est pas une table")
    if not isinstance(dependances, list) or not all(isinstance(e, str) for e in dependances):
        raise Refus("[project].dependencies doit être une liste de chaînes")
    changements: list[str] = []
    requis = epingles.requires_python
    if projet.get("requires-python") != requis:
        changements.append(f"requires-python : « {projet.get('requires-python')} » → « {requis} »")
        projet["requires-python"] = requis
    nouvelles: list[str] = []
    vus: set[str] = set()
    for exigence in dependances:
        if _abandonnee(exigence, abandonnes):
            changements.append(f"retiré : {exigence} ({_raison_du_retrait(exigence, epingles)})")
            continue
        lue = lire_exigence(exigence)
        nouvelle = exigence
        if lue is not None and lue[0] in epingles.socle:
            nom, version = lue[0], epingles.socle[lue[0]]
            vus.add(nom)
            if lue[1] != version:
                nouvelle = f"{nom}=={version}"
                changements.append(f"{exigence} → {nouvelle}")
        nouvelles.append(nouvelle)
    for nom, version in epingles.socle.items():
        if nom not in vus:
            changements.append(f"ajouté : {nom}=={version}")
            nouvelles.append(f"{nom}=={version}")
    projet["dependencies"] = nouvelles
    tests = groupes.get("tests")
    lus = [lire_exigence(e) if isinstance(e, str) else None for e in tests or []]
    if (
        not isinstance(tests, list)
        or len(lus) != len(epingles.tests)
        or dict(lue for lue in lus if lue is not None) != dict(epingles.tests)
    ):
        avant = ", ".join(map(str, tests)) if isinstance(tests, list) else "absent"
        changements.append(f"groupe « tests » : {avant} → {', '.join(epingles.groupe_tests())}")
        groupes["tests"] = epingles.groupe_tests()
    return attendu, changements


def _valeur_chaine(texte: str, debut: int, fin: int) -> object:
    return tomllib.loads(f"v = {texte[debut:fin]}")["v"]


def _ligne_seule(texte: str, debut: int, fin: int) -> tuple[int, int]:
    """Ligne entière d'une chaîne seule sur sa ligne (virgule, commentaire compris), sinon refus."""
    debut_ligne = texte.rfind("\n", 0, debut) + 1
    fin_ligne = texte.find("\n", fin)
    fin_ligne = len(texte) if fin_ligne < 0 else fin_ligne + 1
    if texte[debut_ligne:debut].strip(" \t") or not re.fullmatch(
        r"[ \t]*,?[ \t]*(#[^\n]*)?\n?", texte[fin:fin_ligne]
    ):
        raise Refus("épingle à retirer qui partage sa ligne")
    return debut_ligne, fin_ligne


def _dependances(
    texte: str,
    debut: int,
    anciennes: Sequence[str],
    valeurs: Sequence[str],
    abandonnes: frozenset[str] = frozenset(),
) -> list[tuple[int, int, str]]:
    """Remplacements dans le tableau `dependencies` : chaque épingle sur place (commentaires et
    mise en forme gardés), les épingles abandonnées retirées avec leur ligne, les épingles
    ajoutées après le dernier élément gardé."""
    fin, chaines = _tableau(texte, debut)
    if len(chaines) != len(anciennes):
        raise Refus("tableau dependencies inattendu")
    retirees = [c for c, e in zip(chaines, anciennes, strict=True) if _abandonnee(e, abandonnes)]
    gardees = [c for c in chaines if c not in retirees]
    multiligne = "\n" in texte[debut:fin]
    if not chaines or not gardees or (retirees and not multiligne):
        # Tableau vide, entièrement retiré ou sur une ligne : réécrit, éléments gardés tels quels.
        elements = [
            texte[a:b] if _valeur_chaine(texte, a, b) == valeur else _chaine_toml(valeur)
            for (a, b), valeur in zip(gardees, valeurs, strict=False)
        ] + [_chaine_toml(valeur) for valeur in valeurs[len(gardees) :]]
        if multiligne or not chaines:
            return [(debut, fin, "[" + "".join(f"\n    {e}," for e in elements) + "\n]")]
        return [(debut, fin, "[" + ", ".join(elements) + "]")]
    remplacements = [(*_ligne_seule(texte, a, b), "") for a, b in retirees]
    remplacements += [
        (a, b, _chaine_toml(valeur))
        for (a, b), valeur in zip(gardees, valeurs, strict=False)
        if _valeur_chaine(texte, a, b) != valeur
    ]
    ajouts = valeurs[len(gardees) :]
    if not ajouts:
        return remplacements
    chaines = gardees
    dernier = chaines[-1][1]
    suite = texte[dernier:fin].lstrip(" \t")
    if suite[:1] == ",":
        dernier = fin - len(suite) + 1  # après la virgule qui suit le dernier élément
    else:
        remplacements.append((dernier, dernier, ","))
    if "\n" in texte[debut:fin]:
        ligne = texte.find("\n", dernier, fin)  # fin de ligne, après un éventuel commentaire
        point = ligne if ligne >= 0 else dernier
        debut_ligne = texte.rfind("\n", debut, chaines[-1][0]) + 1
        retrait = texte[debut_ligne : chaines[-1][0]]
        retrait = retrait if retrait and not retrait.strip(" \t") else "    "
        insere = "".join(f"\n{retrait}{_chaine_toml(e)}," for e in ajouts)
    else:
        point, insere = dernier, ",".join(f" {_chaine_toml(e)}" for e in ajouts)
    remplacements.append((point, point, insere))
    return remplacements


def _reecrire(
    texte: str,
    avant: dict[str, object],
    apres: dict[str, object],
    abandonnes: frozenset[str] = frozenset(),
) -> str:
    """Porte dans le texte de pyproject.toml les épingles qui diffèrent entre `avant` et `apres`."""
    projet = _table(texte, "project")
    valeurs, anciennes = apres.get("project"), avant.get("project")
    if projet is None or not isinstance(valeurs, dict) or not isinstance(anciennes, dict):
        raise Refus("table [project] introuvable")
    remplacements: list[tuple[int, int, str]] = []
    nouveau = _chaine_toml(str(valeurs["requires-python"]))
    debut = _cle(texte, projet, "requires-python")
    if valeurs["requires-python"] == anciennes.get("requires-python"):
        pass
    elif debut is None:
        remplacements.append((projet[0], projet[0], f"\nrequires-python = {nouveau}"))
    elif texte[debut] in "\"'":
        remplacements.append((debut, _fin_de_chaine(texte, debut), nouveau))
    dependances = valeurs["dependencies"]
    debut = _cle(texte, projet, "dependencies")
    if dependances == anciennes.get("dependencies"):
        pass
    elif debut is None:
        liste = "".join(f"\n    {_chaine_toml(e)}," for e in dependances)
        remplacements.append((projet[0], projet[0], f"\ndependencies = [{liste}\n]"))
    elif texte[debut] == "[":
        anciennes_dependances = anciennes.get("dependencies")
        if not isinstance(anciennes_dependances, list):
            raise Refus("[project].dependencies doit être une liste")
        remplacements.extend(
            _dependances(texte, debut, anciennes_dependances, dependances, abandonnes)
        )
    remplacements.extend(_groupe_tests(texte, avant, apres))
    # De la fin vers le début ; à position égale, l'ordre d'ajout est gardé dans le texte.
    ordre = sorted(enumerate(remplacements), key=lambda r: (r[1][0], r[1][1], r[0]), reverse=True)
    for _, (a, b, valeur) in ordre:
        texte = texte[:a] + valeur + texte[b:]
    return texte


def _groupe_tests(
    texte: str, avant: dict[str, object], apres: dict[str, object]
) -> list[tuple[int, int, str]]:
    groupes_avant, groupes_apres = avant.get("dependency-groups", {}), apres["dependency-groups"]
    if not isinstance(groupes_avant, dict) or not isinstance(groupes_apres, dict):
        raise Refus("[dependency-groups] n'est pas une table")
    if groupes_avant.get("tests") == groupes_apres["tests"]:
        return []
    tests = "[" + ", ".join(_chaine_toml(e) for e in groupes_apres["tests"]) + "]"
    groupes = _table(texte, "dependency-groups")
    debut = _cle(texte, groupes, "tests") if groupes else None
    if groupes is None:
        return [(len(texte), len(texte), f"\n[dependency-groups]\ntests = {tests}\n")]
    if debut is None:
        return [(groupes[0], groupes[0], f"\ntests = {tests}")]
    if texte[debut] != "[":
        raise Refus("groupe « tests » : tableau attendu")
    return [(debut, _tableau(texte, debut)[0], tests)]


def mettre_a_jour_epingles(
    texte: str, epingles: Epingles, abandonnes: frozenset[str] = frozenset()
) -> tuple[str, list[str]]:
    """(nouveau pyproject.toml, changements) ; texte inchangé si les épingles sont à jour.

    `abandonnes` : paquets que l'ancien socle imposait et que le nouveau n'admet plus dans
    dependencies (ni [socle] ni [metier]) ; leurs épingles en sont retirées.
    """
    try:
        donnees = tomllib.loads(texte)
    except tomllib.TOMLDecodeError as erreur:
        raise Refus(f"pyproject.toml n'est pas un TOML valide : {erreur}") from erreur
    attendu, changements = _attendu(donnees, epingles, abandonnes)
    if not changements:
        return texte, []
    try:
        nouveau = _reecrire(texte, donnees, attendu, abandonnes)
        relu = tomllib.loads(nouveau)
    except (Refus, tomllib.TOMLDecodeError, KeyError):
        relu, nouveau = None, texte
    if relu != attendu:
        raise Refus(
            "pyproject.toml : mise en forme inattendue, épingles du socle à écrire à la main "
            f"({' ; '.join(changements)}), puis relance"
        )
    return nouveau, changements


# --- Verrou uv.lock ---------------------------------------------------------------------------


def ecarts_verrou(app: Path) -> list[str]:
    """Raisons pour lesquelles uv.lock manque ou ne suit pas pyproject.toml ([] : il suit).

    Contrôle de cohérence (nom du projet, version verrouillée de chaque épingle), pas une
    résolution : seul « uv lock --check » (CI) fait foi.
    """
    if not (app / VERROU).is_file():
        return [f"{VERROU} absent"]
    try:
        pyproject = tomllib.loads((app / "pyproject.toml").read_text(encoding="utf-8"))
        verrou = tomllib.loads((app / VERROU).read_text(encoding="utf-8"))
        nom = normaliser_paquet(pyproject["project"]["name"])
        exigences = [
            *pyproject["project"].get("dependencies", []),
            *pyproject.get("dependency-groups", {}).get("tests", []),
        ]
        verrouilles: dict[str, set[str]] = {}
        directs: set[str] = set()
        groupes = pyproject.get("dependency-groups", {})
        toutes = [*exigences, *(e for g in groupes.values() if isinstance(g, list) for e in g)]
        exiges = {lue[0] for e in toutes if isinstance(e, str) and (lue := lire_exigence(e))}
        for paquet in verrou.get("package", []):
            versions = verrouilles.setdefault(normaliser_paquet(paquet["name"]), set())
            versions.add(str(paquet.get("version")))
            if normaliser_paquet(paquet["name"]) == nom:
                directs.update(_exiges_par_le_verrou(paquet))
    except (
        OSError,
        UnicodeDecodeError,
        tomllib.TOMLDecodeError,
        KeyError,
        TypeError,
        AttributeError,
    ) as erreur:
        return [f"pyproject.toml ou {VERROU} illisible ({type(erreur).__name__} : {erreur})"]
    ecarts = [] if nom in verrouilles else [f"{VERROU} ne décrit pas le projet « {nom} »"]
    for exigence in exigences:
        lue = lire_exigence(exigence) if isinstance(exigence, str) else None
        if lue is not None and lue[1] is not None and lue[1] not in verrouilles.get(lue[0], ()):
            ecarts.append(f"{lue[0]}=={lue[1]} absent de {VERROU}")
    # Paquet retiré de pyproject.toml (par exemple abandonné par le socle) que le verrou exige
    # encore : S24 le relèverait dans uv.lock.
    ecarts.extend(f"{n} encore exigé par {VERROU}" for n in sorted(directs - exiges))
    return ecarts


def _exiges_par_le_verrou(paquet: Mapping[str, object]) -> set[str]:
    """Dépendances directes du projet d'après uv.lock (dependencies, groupes, requires-dist)."""
    listes: list[object] = [paquet.get("dependencies", [])]
    for cle in ("dev-dependencies", "optional-dependencies"):
        groupes = paquet.get(cle, {})
        listes.extend(groupes.values() if isinstance(groupes, dict) else [])
    metadonnees = paquet.get("metadata", {})
    if isinstance(metadonnees, dict):
        listes.append(metadonnees.get("requires-dist", []))
        groupes = metadonnees.get("requires-dev", {})
        listes.extend(groupes.values() if isinstance(groupes, dict) else [])
    return {
        normaliser_paquet(element["name"])
        for liste in listes
        if isinstance(liste, list)
        for element in liste
        if isinstance(element, dict) and isinstance(element.get("name"), str)
    }


def consigne_verrou(app: Path, ecarts: Sequence[str]) -> str:
    """Ce qu'un dev doit lancer quand uv.lock manque ou est périmé."""
    return (
        f"{VERROU} à produire ({', '.join(ecarts[:3])}) : dans {app}, un dev lance "
        f"« {COMMANDE_VERROU} » (uv lock --no-config --no-build ; uv et le réseau sont nécessaires), "
        f"puis versionne {VERROU}. Sans lui, la CI (uv lock --check) et l'image Docker échouent."
    )


# --- Pose -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Cible:
    app: Path
    existants: tuple[str, ...]
    stack_posee: str | None


def lire_stack_posee(app: Path) -> str | None:
    chemin = sans_lien(app, STACK_APP)
    if not chemin.exists():
        return None
    try:
        stack = tomllib.loads(chemin.read_text(encoding="utf-8")).get("stack")
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        raise Refus(f"{STACK_APP} illisible : {erreur}") from erreur
    if stack not in STACKS:
        raise Refus(f"{STACK_APP} annonce une stack inconnue : {stack!r}")
    return str(stack)


def examiner(app: Path, socle: Path = SOCLE) -> Cible:
    """Refuse un dossier qui ne peut pas être (ou devenir) le dépôt d'une app."""
    if app.is_symlink():
        raise Refus(f"{app} est un lien symbolique")
    complet = app.resolve()
    interdits = {Path(complet.anchor), Path.home().resolve()}
    if complet in interdits or complet == socle or socle.is_relative_to(complet):
        raise Refus(f"{complet} ne peut pas recevoir une app (racine, dossier personnel, socle)")
    if complet.is_relative_to(socle):
        raise Refus(f"{complet} est dans le dépôt socle : pose l'app dans son propre dépôt")
    if not complet.exists():
        if not complet.parent.is_dir():
            raise Refus(f"le dossier parent de {complet} n'existe pas")
        return Cible(complet, (), None)
    if not complet.is_dir():
        raise Refus(f"{complet} n'est pas un dossier")
    return Cible(complet, lister_app(complet), lire_stack_posee(complet))


def _lister_git(app: Path) -> list[str]:
    """Fichiers suivis, plus non suivis non ignorés : ce que git (et donc la CI) verrait.

    Comme socle_check (analyse.py) : ni fsmonitor ni crochet de l'app ne s'exécutent, et aucune
    variable GIT_* de l'environnement ne déplace le dépôt lu.
    """
    reglages = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")
    options = ("-z", "--cached", "--others", "--exclude-standard")
    commande = ["git", *reglages, "-C", str(app), "ls-files", *options]
    environnement = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        fini = subprocess.run(
            commande, capture_output=True, check=False, timeout=120, env=environnement
        )
    except (OSError, subprocess.SubprocessError) as erreur:
        raise Refus(f"git ls-files impossible dans {app} : {erreur}") from erreur
    if fini.returncode != 0:
        detail = fini.stderr.decode("utf-8", "replace").strip()
        raise Refus(f"git ls-files a échoué dans {app} : {detail}")
    chemins = []
    for brut in sorted({os.fsdecode(b) for b in fini.stdout.split(b"\0") if b}):
        relatif = brut.rstrip("/")
        dossiers, nom = relatif.split("/")[:-1], relatif.rsplit("/", 1)[-1]
        if ECARTES_APP.intersection(dossiers) or nom.endswith((".pyc", ".pyo")):
            continue
        if not os.path.lexists(app / relatif):
            continue
        if (app / relatif).is_symlink() or not (app / relatif).is_file():
            raise Refus(f"lien symbolique ou dossier inattendu refusé : {app / relatif}")
        chemins.append(relatif)
    return chemins


def lister_app(app: Path) -> tuple[str, ...]:
    """Fichiers de l'app vus par la pose, sans les fichiers locaux (LOCAUX) ni ignorés par git."""
    if (app / ".git").exists():
        chemins = _lister_git(app)
    else:
        chemins = [rel for rel, _ in parcourir(app, ECARTES_APP)]
    return tuple(rel for rel in chemins if rel not in LOCAUX)


def verifier_plausible(cible: Cible, plan: Plan, structure_amorce: Structure) -> None:
    """Dossier neuf ou amorce : chaque fichier présent doit avoir sa place."""
    if cible.stack_posee == plan.stack:
        return
    if cible.stack_posee == "python":
        raise Refus("l'app est déjà en python : impossible de revenir à l'amorce")
    inconnus = [
        rel
        for rel in cible.existants
        if classer(rel, plan.structure) == REFUSE
        and not (cible.stack_posee == "amorce" and classer(rel, structure_amorce) == ZONE_SOCLE)
    ]
    if inconnus:
        liste = ", ".join(inconnus[:10])
        raise Refus(
            f"{cible.app} ne ressemble pas au dépôt d'une app : fichiers hors zones ({liste}). "
            "Choisis un dossier vide, un dépôt d'app ou une amorce."
        )


def verifier_nom(cible: Cible, nom: str) -> None:
    chemin = sans_lien(cible.app, "deploy.json")
    if not os.path.lexists(chemin):
        return
    try:
        existant = json.loads(chemin.read_text(encoding="utf-8")).get("nom")
    except (OSError, ValueError, AttributeError) as erreur:
        raise Refus(f"deploy.json illisible : {erreur}") from erreur
    if existant != nom:
        raise Refus(f"deploy.json nomme l'app « {existant} », --nom dit « {nom} » : vérifie --app")


def ecarts_socle(cible: Cible, plan: Plan) -> list[str]:
    """Fichiers de la zone socle de l'app qui diffèrent du plan (modifiés, manquants, en trop)."""
    presents = {
        rel
        for rel in cible.existants
        if classer(rel, plan.structure) == ZONE_SOCLE and rel != EXCLU_DU_MANIFESTE
    }
    ecarts = sorted(presents - set(plan.socle))
    for relatif, source in plan.socle.items():
        chemin = cible.app / relatif
        if relatif not in presents or chemin.read_bytes() != contenu(source):
            ecarts.append(relatif)
    return ecarts


def a_retirer(cible: Cible, plan: Plan, structure_amorce: Structure) -> list[str]:
    """Fichiers socle périmés, et restes de l'amorce que la stack python n'admet pas."""
    retires: list[str] = []
    for relatif in cible.existants:
        zone = classer(relatif, plan.structure)
        perime = zone == ZONE_SOCLE and relatif not in plan.socle
        reste_amorce = (
            cible.stack_posee == "amorce"
            and plan.stack == "python"
            and zone == REFUSE
            and classer(relatif, structure_amorce) == ZONE_SOCLE
        )
        if (perime and relatif != EXCLU_DU_MANIFESTE) or reste_amorce:
            retires.append(relatif)
    return retires


def verifier_chemins(app: Path, plan: Plan, retires: Sequence[str]) -> None:
    """Chaque chemin que la pose écrira ou retirera, vérifié avant la première écriture.

    Un lien symbolique sur le chemin (dossier ignoré par git, que la liste des fichiers ne montre
    pas) ou un dossier à la place d'un fichier du socle : refus, rien n'est écrit.
    """
    for relatif in retires:
        sans_lien(app, relatif)
    for relatif in plan.metier:
        sans_lien(app, relatif)
    for relatif in (*plan.socle, EXCLU_DU_MANIFESTE, "pyproject.toml"):
        if sans_lien(app, relatif).is_dir():
            raise Refus(f"{relatif} est un dossier : fichier attendu")


def poser(
    app: Path, stack: str, nom: str, *, mise_a_jour: bool = False, socle: Path = SOCLE
) -> Bilan:
    if not MOTIF_NOM.fullmatch(nom):
        raise Refus(f"nom d'app invalide : « {nom} » (minuscules, chiffres, tirets)")
    plan = planifier(stack, socle)
    structure_amorce = charger_structure(socle / "amorce" / ".squelette" / "structure.toml")
    cible = examiner(app, socle)
    verifier_plausible(cible, plan, structure_amorce)
    if stack == "python":
        verifier_nom(cible, nom)
    # Une app posée dont stack.toml manque reste une app posée : pas d'écrasement sans l'option.
    deja_pose = cible.stack_posee == stack or (
        cible.stack_posee is None and VERSION_APP in cible.existants
    )
    ecarts = ecarts_socle(cible, plan) if deja_pose and not mise_a_jour else []
    if ecarts:
        raise Refus(
            f"la zone socle de l'app diffère de celle du socle {plan.version} "
            f"({', '.join(ecarts[:10])}) : relance avec --mise-a-jour pour la remplacer"
        )
    # Calculé avant toute écriture : un pyproject.toml que le script ne sait pas mettre à jour
    # arrête la pose, rien n'est écrit.
    pyproject: str | None = None
    epingles: list[str] = []
    a_faire: list[str] = []
    if (
        mise_a_jour
        and stack == "python"
        and os.path.lexists(sans_lien(cible.app, "pyproject.toml"))
    ):
        nouvelles = lire_epingles(socle)
        # Le socle encore posé dit quels paquets il imposait : ceux qu'il abandonne sont retirés.
        try:
            abandonnes = nouvelles.abandonnes_depuis(lire_epingles_posees(cible.app))
        except Refus as refus:
            abandonnes = frozenset()
            a_faire.append(
                f"{refus} : un paquet que le socle n'impose plus n'a pas pu être repéré ; si "
                "socle_check signale S24 sur pyproject.toml, retire-le à la main"
            )
        texte = sans_lien(cible.app, "pyproject.toml").read_text(encoding="utf-8")
        pyproject, epingles = mettre_a_jour_epingles(texte, nouvelles, abandonnes)
    retires = a_retirer(cible, plan, structure_amorce)
    verifier_chemins(cible.app, plan, retires)
    cible.app.mkdir(exist_ok=True)
    bilan = Bilan(epingles=epingles, a_faire=a_faire)
    # pyproject.toml d'abord : ses retraits se lisent dans l'ancienne copie de dependances.toml
    # (.squelette/outils/configs/), qu'ecrire_sources remplace ensuite. Interrompue plus loin, la
    # pose relancée relit l'ancienne copie (pyproject.toml déjà nettoyé) ou la nouvelle (plus rien
    # à retirer) : dans les deux cas, aucun paquet abandonné ne reste.
    if pyproject is not None and epingles:
        ecrire(cible.app, "pyproject.toml", pyproject.encode("utf-8"))
    for relatif in retires:
        retirer(cible.app, relatif)
        bilan.retires.append(relatif)
    bilan.socle_ecrits = ecrire_sources(plan.socle, cible.app)
    # README.md de l'amorce appartenait au socle de l'amorce : la stack python pose le sien.
    remplaces = {"README.md"} if cible.stack_posee == "amorce" and stack == "python" else set()
    for relatif, source in plan.metier.items():
        # Existence réelle, pas la liste vue par git : un fichier métier ignoré reste intact.
        if os.path.lexists(sans_lien(cible.app, relatif)) and relatif not in remplaces:
            bilan.metier_gardes.append(relatif)
        else:
            ecrire(cible.app, relatif, contenu_metier(relatif, source, nom))
            bilan.metier_poses.append(relatif)
    ecrire(cible.app, EXCLU_DU_MANIFESTE, manifeste(plan, empreintes(plan)))
    bilan.locaux = sorted(rel for rel in LOCAUX if os.path.lexists(cible.app / rel))
    if stack == "python" and (ecarts := ecarts_verrou(cible.app)):
        bilan.a_faire.append(consigne_verrou(cible.app, ecarts))
    return bilan


def principal(arguments: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(description="Pose le socle dans le dépôt d'une app.")
    analyseur.add_argument("--stack", choices=STACKS, required=True)
    analyseur.add_argument("--app", type=Path, required=True, help="dossier du dépôt de l'app")
    analyseur.add_argument("--nom", required=True, help="nom de l'app (= nom du dépôt)")
    analyseur.add_argument(
        "--mise-a-jour", action="store_true", help="remplace la zone socle d'une app déjà posée"
    )
    options = analyseur.parse_args(arguments)
    try:
        bilan = poser(options.app, options.stack, options.nom, mise_a_jour=options.mise_a_jour)
    except Refus as refus:
        print(f"poser_socle : refus : {refus}", file=sys.stderr)
        return 1
    except Exception as erreur:  # noqa: BLE001 - toute autre erreur : code 2, jamais 0
        print(f"poser_socle : erreur : {type(erreur).__name__} : {erreur}", file=sys.stderr)
        return 2
    for relatif in bilan.retires:
        print(f"retiré : {relatif}")
    for changement in bilan.epingles:
        print(f"épingle du socle mise à jour dans pyproject.toml : {changement}")
    for relatif in bilan.locaux:
        print(f"laissé en place (fichier local, ignoré par git) : {relatif}")
    print(f"poser_socle ({options.stack}, {options.nom}) : {bilan.resume()}")
    for consigne in bilan.a_faire:
        print(f"À faire : {consigne}")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
