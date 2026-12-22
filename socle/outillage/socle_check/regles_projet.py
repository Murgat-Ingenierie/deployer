"""deploy.json (S22, ARCHITECTURE.md §4), dépendances de pyproject.toml et verrou uv.lock (S24)."""

import json
import re
import tomllib
from collections.abc import Generator, Iterator

from .analyse import Analyse
from .constats import Constat
from .messages import constat
from .referentiel import Dependances, VariablesReservees, normaliser_paquet

MEMOIRE_MAX = 4096
_NOM_APP = re.compile(r"[a-z][a-z0-9-]{0,62}")
_FICHIER_BASE = re.compile(r"sqlite:([A-Za-z0-9_][A-Za-z0-9_.-]{0,99})")
_EXIGENCE = re.compile(
    r"\s*(?P<nom>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?P<extras>\[[^\]]*\])?"
    r"\s*(?P<spec>[^;]*?)\s*(?P<marqueur>;.*)?"
)
_VERSION_EXACTE = re.compile(r"==\s*(?P<version>[0-9][0-9A-Za-z.+!-]*)")
# uv.lock : chaque paquet vient de l'index public, chaque fichier de son stockage, avec empreinte.
REGISTRE = "https://pypi.org/simple"
STOCKAGE = "https://files.pythonhosted.org/"
_CHEMIN_STOCKAGE = re.compile(
    r"https://files\.pythonhosted\.org/packages/(?:[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}"
    r"|[0-9a-zA-Z][0-9a-zA-Z_.+-]*/[0-9a-zA-Z_.+-]+/[0-9a-zA-Z_.+-]+)/(?P<fichier>[A-Za-z0-9_.+!-]+)"
)
_SUFFIXES_SDIST = (".tar.gz", ".zip")
_EMPREINTE = re.compile(r"sha256:[0-9a-f]{64}")
_SOURCES_RACINE = ({"virtual": "."}, {"editable": "."})
_CLES_VERROU = frozenset(
    {"version", "revision", "requires-python", "resolution-markers", "supported-markers",
     "required-markers", "conflicts", "options", "manifest", "package"}
)
_LISTES_DEPENDANCES = ("dependencies", "optional-dependencies", "dev-dependencies")


def regle_s22(analyse: Analyse) -> Iterator[Constat]:
    chemin = "deploy.json"
    if analyse.mode_fichiers and chemin not in analyse.cibles:
        return
    if not analyse.existe(chemin):
        yield constat("S22", chemin, 0, "deploy.json manquant à la racine de l'app.")
        return
    try:
        donnees = json.loads(analyse.texte(chemin))
    except json.JSONDecodeError as erreur:
        detail = f"deploy.json n'est pas un JSON valide : {erreur.msg}."
        yield constat("S22", chemin, erreur.lineno, detail)
        return
    if not isinstance(donnees, dict):
        yield constat("S22", chemin, 0, "deploy.json doit être un objet JSON.")
        return
    reservees = analyse.referentiel.variables_reservees()
    for detail in _ecarts_deploy(donnees, analyse.depot, reservees):
        yield constat("S22", chemin, 0, detail)
    if analyse.referentiel.stack == "nextjs" and donnees.get("variables"):  # comme C04 à la porte
        yield constat("S22", chemin, 0, "« variables » reste vide dans une app Next.js.")


def _ecarts_deploy(
    donnees: dict[str, object], depot: str | None, reservees: VariablesReservees
) -> Iterator[str]:
    nom = donnees.get("nom")
    if not isinstance(nom, str) or not _NOM_APP.fullmatch(nom):
        yield "« nom » doit être un nom d'app en minuscules ([a-z][a-z0-9-]*)."
    elif depot is not None and nom != depot:
        yield f"« nom » ({nom}) diffère du nom du dépôt ({depot})."
    if donnees.get("donnees") is not True:
        yield "« donnees » doit valoir true (la base SQLite vit dans /data)."
    memoire = donnees.get("memoire")
    if isinstance(memoire, bool) or not isinstance(memoire, int) or not 0 < memoire <= MEMOIRE_MAX:
        yield f"« memoire » doit être un entier entre 1 et {MEMOIRE_MAX}."
    base = donnees.get("base")
    if not isinstance(base, str) or not _FICHIER_BASE.fullmatch(base) or ".." in base:
        yield "« base » doit valoir « sqlite:<fichier> » (par exemple « sqlite:app.db »)."
    if donnees.get("base_initiale", []) != []:
        yield "« base_initiale » doit rester vide."
    if "recharger_base" in donnees:
        yield "« recharger_base » est refusé par le socle."
    if donnees.get("sorties_reseau", []) != []:
        yield "« sorties_reseau » non vide : une sortie réseau demande un dev."
    yield from _ecarts_variables(donnees.get("variables", []), reservees)


def _ecarts_variables(variables: object, reservees: VariablesReservees) -> Iterator[str]:
    """Noms admis : ceux de .squelette/variables_reservees.toml (source unique, lue aussi par la
    CI et le Makefile) ; ce module n'en garde aucune liste."""
    if not isinstance(variables, list):
        yield "« variables » doit être une liste."
        return
    for variable in variables:
        nom = variable.get("nom") if isinstance(variable, dict) else None
        if not isinstance(nom, str) or not reservees.motif.fullmatch(nom):
            yield (
                "Chaque variable a un « nom » en majuscules, chiffres et « _ », de 2 à 64 "
                f"caractères ({reservees.motif.pattern})."
            )
        elif (raison := reservees.refus(nom)) is not None:
            yield (
                f"Variable « {nom} » refusée ({raison}) : nom réservé à la plateforme, au "
                "système ou aux outils (PATH, HOME, LD_*, PYTHON*, GIT_*, UV_*, *CLIENT_SECRET*… "
                ": .squelette/variables_reservees.toml) ; choisis un nom propre à l'app."
            )


def regle_s24(analyse: Analyse) -> Iterator[Constat]:
    chemin = "pyproject.toml"
    if analyse.mode_fichiers and not {chemin, "uv.lock"} & set(analyse.cibles):
        return
    if not analyse.existe(chemin):
        yield constat("S24", chemin, 0, "pyproject.toml manquant à la racine de l'app.")
        return
    try:
        donnees = tomllib.loads(analyse.texte(chemin))
    except tomllib.TOMLDecodeError as erreur:
        yield constat("S24", chemin, 0, f"pyproject.toml n'est pas un TOML valide : {erreur}.")
        return
    attendu = analyse.referentiel.dependances()
    for detail in _ecarts_pyproject(donnees, attendu):
        yield constat("S24", chemin, 0, detail)
    projet = donnees.get("project")
    nom = projet.get("name") if isinstance(projet, dict) else None
    yield from _verrou(analyse, attendu, normaliser_paquet(nom) if isinstance(nom, str) else None)


def _verrou(analyse: Analyse, attendu: Dependances, racine: str | None) -> Iterator[Constat]:
    """uv.lock : index public seul, fichiers de files.pythonhosted.org avec empreinte sha256, et
    noms dans la liste fermée de dependances.toml (paquets directs et leurs dépendances connues).
    Son absence est refusée par la CI (verrou exigé), pas ici : une app neuve n'en a pas encore.
    """
    chemin = "uv.lock"
    if not analyse.existe(chemin):
        return
    try:
        donnees = tomllib.loads(analyse.texte(chemin))
    except tomllib.TOMLDecodeError as erreur:
        yield constat("S24", chemin, 0, f"uv.lock n'est pas un TOML valide : {erreur}.")
        return
    for detail in _ecarts_verrou(donnees, attendu, racine):
        yield constat("S24", chemin, 0, detail)


def _ecarts_verrou(
    donnees: dict[str, object], attendu: Dependances, racine: str | None
) -> Iterator[str]:
    for cle in sorted(set(donnees) - _CLES_VERROU):
        yield f"Clé « {cle} » inconnue dans uv.lock."
    paquets = donnees.get("package", [])
    if not isinstance(paquets, list) or not all(isinstance(p, dict) for p in paquets):
        yield "uv.lock : [[package]] doit être une liste de tables."
        return
    admis = attendu.verrouillables()
    versions = {**attendu.socle, **attendu.tests}
    racines = 0
    for paquet in paquets:
        nom_brut = paquet.get("name")
        if not isinstance(nom_brut, str):
            yield "uv.lock : paquet sans nom."
            continue
        nom = normaliser_paquet(nom_brut)
        source = paquet.get("source")
        if source in _SOURCES_RACINE:
            racines += 1
            if racine is not None and nom != racine:
                yield f"uv.lock : « {nom} » posé comme l'app, qui s'appelle « {racine} »."
        else:
            yield from _ecarts_paquet(nom, paquet, admis, versions)
        for liste in _LISTES_DEPENDANCES:
            for dependance in _noms_dependances(paquet.get(liste)):
                if dependance not in admis and dependance != racine:
                    yield (
                        f"uv.lock : « {nom} » dépend de « {dependance} », hors de la liste "
                        "de configs/dependances.toml : un dev doit l'autoriser."
                    )
    if racines != 1:
        yield "uv.lock : l'app doit y figurer une fois, avec source = { virtual = \".\" }."


def _ecarts_paquet(
    nom: str, paquet: dict[str, object], admis: frozenset[str], versions: dict[str, str]
) -> Iterator[str]:
    if nom not in admis:
        yield f"uv.lock : « {nom} » hors de configs/dependances.toml : un dev doit l'autoriser."
    if paquet.get("source") != {"registry": REGISTRE}:
        yield f"uv.lock : « {nom} » doit venir de l'index public ({REGISTRE}), sans autre source."
    if nom in versions and paquet.get("version") != versions[nom]:
        yield f"uv.lock : « {nom} » doit être à la version {versions[nom]} (dependances.toml)."
    fichiers: list[object] = []
    if "sdist" in paquet:
        fichiers.append(paquet["sdist"])
    roues = paquet.get("wheels", [])
    fichiers.extend(roues if isinstance(roues, list) else [roues])
    if not fichiers:
        yield f"uv.lock : « {nom} » sans fichier ni empreinte."
    for fichier in fichiers:
        url = fichier.get("url") if isinstance(fichier, dict) else None
        empreinte = fichier.get("hash") if isinstance(fichier, dict) else None
        chemin = _CHEMIN_STOCKAGE.fullmatch(url) if isinstance(url, str) else None
        if chemin is None or "/../" in str(url) or "/./" in str(url):
            yield f"uv.lock : « {nom} » : fichier hors de {STOCKAGE}packages/."
        elif not _fichier_du_paquet(chemin.group("fichier"), nom, paquet.get("version")):
            yield (
                f"uv.lock : « {nom} » : le fichier « {chemin.group('fichier')} » n'est pas une "
                "roue ni une archive de ce paquet à cette version (nom et version du fichier)."
            )
        if not isinstance(empreinte, str) or not _EMPREINTE.fullmatch(empreinte):
            yield f"uv.lock : « {nom} » : empreinte sha256 manquante ou invalide."


def _fichier_du_paquet(fichier: str, nom: str, version: object) -> bool:
    """Roue « <nom>-<version>(-<construction>)-<python>-<abi>-<plateforme>.whl » ou archive
    « <nom>-<version>.tar.gz » : seul le projet <nom> peut publier ce fichier sur l'index."""
    if fichier.endswith(".whl"):
        parties = fichier[: -len(".whl")].split("-")
        if len(parties) not in (5, 6):
            return False
        nom_fichier, version_fichier = parties[0], parties[1]
    else:
        suffixe = next((s for s in _SUFFIXES_SDIST if fichier.endswith(s)), None)
        if suffixe is None:
            return False
        nom_fichier, _, version_fichier = fichier[: -len(suffixe)].rpartition("-")
    return (
        bool(nom_fichier)
        and normaliser_paquet(nom_fichier) == nom
        and isinstance(version, str)
        and _version_normale(version_fichier) == _version_normale(version)
    )


def _version_normale(version: str) -> str:
    """Comparaison souple de deux écritures d'une version (casse, séparateurs, « v » initial)."""
    texte = re.sub(r"[-_.]+", ".", version.strip().lower())
    texte = texte.removeprefix("v")
    return re.sub(r"\.(?=[a-z])|(?<=[a-z])\.(?=[0-9])", "", texte)


def _noms_dependances(valeur: object) -> Iterator[str]:
    """Noms cités dans dependencies (liste) ou optional/dev-dependencies (table de listes)."""
    listes = valeur.values() if isinstance(valeur, dict) else [valeur]
    for liste in listes:
        if not isinstance(liste, list):
            continue
        for entree in liste:
            nom = entree.get("name") if isinstance(entree, dict) else None
            if isinstance(nom, str):
                yield normaliser_paquet(nom)


def _ecarts_pyproject(donnees: dict[str, object], attendu: Dependances) -> Iterator[str]:
    projet = donnees.get("project")
    if not isinstance(projet, dict):
        yield "Table [project] manquante."
        return
    if projet.get("requires-python") != attendu.requires_python:
        yield f"requires-python doit valoir « {attendu.requires_python} »."
    if "optional-dependencies" in projet:
        yield "[project.optional-dependencies] interdit."
    if "dependencies" in projet.get("dynamic", []):
        yield "Dépendances dynamiques interdites."
    autorises = {**attendu.socle, **{nom: "" for nom in attendu.metier}}
    versions = yield from _exigences(projet.get("dependencies", []), "dependencies", autorises)
    for nom, version in sorted(attendu.socle.items()):
        if versions.get(nom) != version:
            yield f"Dépendance du socle « {nom}=={version} » absente ou à une autre version."
    groupes = donnees.get("dependency-groups", {})
    if not isinstance(groupes, dict):
        yield "[dependency-groups] doit être une table."
        return
    for groupe in sorted(set(groupes) - {"tests"}):
        yield f"Groupe de dépendances « {groupe} » interdit : seul « tests » est admis."
    tests = yield from _exigences(groupes.get("tests", []), "tests", attendu.tests)
    if tests != attendu.tests:
        attendus = ", ".join(f"{n}=={v}" for n, v in sorted(attendu.tests.items()))
        yield f"Le groupe « tests » doit être exactement : {attendus}."


def _exigences(
    liste: object, ou: str, autorises: dict[str, str]
) -> Generator[str, None, dict[str, str]]:
    """Émet les écarts d'une liste d'exigences et renvoie {nom normalisé : version}."""
    versions: dict[str, str] = {}
    if not isinstance(liste, list):
        yield f"« {ou} » doit être une liste."
        return versions
    for exigence in liste:
        if not isinstance(exigence, str):
            yield f"« {ou} » : élément non textuel interdit."
            continue
        lue = _EXIGENCE.fullmatch(exigence)
        exacte = _VERSION_EXACTE.fullmatch(lue.group("spec")) if lue else None
        if lue is None or exacte is None or lue.group("extras") or lue.group("marqueur"):
            yield f"« {exigence} » : épingle en « nom==version », sans extra ni marqueur."
            continue
        nom = normaliser_paquet(lue.group("nom"))
        if nom in versions:
            yield f"« {nom} » apparaît deux fois dans « {ou} »."
        elif nom not in autorises:
            yield f"Paquet « {nom} » hors de configs/dependances.toml : un dev doit l'autoriser."
        versions[nom] = exacte.group("version")
    return versions
