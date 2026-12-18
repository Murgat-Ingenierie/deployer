"""Cadrage d'une app pour la CI centrale (ARCHITECTURE.md §8.2, job « cadrage »).

Lit `.squelette/stack.toml`, `.squelette/version` et l'appelant `.github/workflows/controles.yml`
de l'app et les compare au socle qui contrôle.

Usage :
    python3 cadrage.py --socle DIR --app DIR [--deploy] [--porte] [--format texte|github|json]

Versions : une app annonce la version du socle posée chez elle. Jamais en dessous de
VERSION_MINIMALE (publiée par le socle : les versions plus anciennes sont retirées, par exemple
après un correctif de sécurité), jamais au-dessus du socle qui contrôle. Sans `--porte` (workflow
réutilisable appelé par l'app), la version doit être exactement celle du socle appelé. Avec
`--porte` (porte d'organisation et vérification du deployer, docs/prerequis-plateforme.md : le
socle le plus récent contrôle des apps posées à des versions encore admises), toute version entre
le minimum et celle du socle est admise.

Appelant : `.github/workflows/` de l'app ne contient que `controles.yml`, identique octet pour
octet à l'appelant publié par le socle pour la version annoncée. Une PR qui le remplace (faux
workflow, autre version) ou qui ajoute un workflow est refusée.

Succès (code 0) : lignes `stack=…` et `version=…` sur la sortie standard ; avec `--deploy` (stack
python), aussi `nom=…` et une ligne `variable=…` par variable déclarée dans deploy.json. Les noms
admis et les noms réservés à la plateforme viennent de la source unique du socle,
`<socle>/python/.squelette/variables_reservees.toml` (version 1 : motif, noms, préfixes, et
sous-chaînes réservées « contient », comme CLIENT_SECRET), que socle_check (S22), le Makefile
de l'app et socle.reglages lisent aussi : ce script n'a aucune liste à lui. Fichier absent, mal
formé ou d'une autre version : erreur interne (code 2), jamais une liste vide.
Échec : constats au format du §7.1, code 1 ; erreur d'usage ou interne : code 2.
Bibliothèque standard seulement : ce script ne lit l'app que comme des données.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

STACKS = ("amorce", "python")
# Forme publiée seulement (publier.py, tags vX.Y.Z) : pas de zéro de tête, « 00.1.00 » n'est pas
# « 0.1.0 ».
MOTIF_VERSION = re.compile(r"(?:0|[1-9][0-9]{0,3})\.(?:0|[1-9][0-9]{0,3})\.(?:0|[1-9][0-9]{0,3})")
# Plus ancienne version du socle encore admise. Le relever retire les versions antérieures : la
# porte d'organisation et le deployer refusent alors une app restée (ou ramenée) en dessous.
VERSION_MINIMALE = "0.1.0"
DOSSIER_WORKFLOWS = ".github/workflows"
APPELANT = f"{DOSSIER_WORKFLOWS}/controles.yml"
# Modèle de l'appelant de chaque stack, dans le dépôt socle (zone socle de l'app).
MODELES_APPELANT = {
    "amorce": "amorce/.github/workflows/controles.yml",
    "python": "python/.github/workflows/controles.yml",
}
MOTIF_REFERENCE = re.compile(
    r"(/socle/\.github/(?:workflows/[\w-]+\.yml|actions/[\w-]+)@v)[0-9]+\.[0-9]+\.[0-9]+"
)
MOTIF_NOM_APP = re.compile(r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
# Source unique des noms de variables (motif admis, noms, préfixes et sous-chaînes réservés à la
# plateforme, au système, à l'interpréteur et aux outils), dans le dépôt socle qui contrôle.
SOURCE_VARIABLES = "python/.squelette/variables_reservees.toml"
# Seule version du format lue ici : une autre (clé ajoutée, sens changé) est une erreur interne,
# jamais un format lu à moitié.
VERSION_VARIABLES = 1
MOTIF_MORCEAU = re.compile(r"[A-Z][A-Z0-9_]*")
# Ce qu'une amorce ne contient jamais : sa présence trahit une app qui se dirait « amorce »
# pour échapper aux tests et à la boîte noire.
INTERDITS_AMORCE = (
    "Dockerfile",
    "pyproject.toml",
    "uv.lock",
    "deploy.json",
    "alembic.ini",
    "app",
    "socle",
    "tests",
    "migrations",
)
TAILLE_MAX = 64 * 1024


@dataclass(frozen=True, slots=True)
class Constat:
    code: str
    niveau: str
    chemin: str
    ligne: int
    message: str
    phrase: str


class Refus(Exception):
    """Fichier de l'app illisible ou suspect (lien symbolique, trop gros, mal encodé)."""


class SocleInvalide(Exception):
    """Fichier du socle absent ou mal formé : erreur interne (code 2), jamais un refus de l'app."""


@dataclass(frozen=True, slots=True)
class Variables:
    """Règle des noms de variables de deploy.json, lue dans la source unique du socle."""

    motif: re.Pattern[str]
    noms: frozenset[str]
    prefixes: tuple[str, ...]
    contient: tuple[str, ...] = ()  # sous-chaînes réservées n'importe où dans le nom

    def reservee(self, nom: str) -> bool:
        return (
            nom in self.noms
            or nom.startswith(self.prefixes)
            or any(morceau in nom for morceau in self.contient)
        )


def lire_variables(socle: Path) -> Variables:
    """Motif, noms, préfixes et sous-chaînes réservés, lus dans SOURCE_VARIABLES du socle (aucune
    liste ici). « contient » est facultatif en version 1, comme pour socle_check ; présent, il
    est lu."""
    chemin = socle / SOURCE_VARIABLES
    try:
        donnees = tomllib.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise SocleInvalide(f"{SOURCE_VARIABLES} illisible : {exc}") from exc
    version = donnees.get("version")
    if version != VERSION_VARIABLES or isinstance(version, bool):
        raise SocleInvalide(
            f"{SOURCE_VARIABLES} : version {nettoyer(repr(version))}, seule la version "
            f"{VERSION_VARIABLES} est lue ici"
        )
    motif, noms, prefixes = (donnees.get(cle) for cle in ("motif", "noms", "prefixes"))
    contient = donnees.get("contient", [])
    if not (
        isinstance(motif, str)
        and isinstance(noms, list)
        and isinstance(prefixes, list)
        and isinstance(contient, list)
        and noms
        and prefixes
        and all(isinstance(v, str) and v for v in [*noms, *prefixes])
        and all(isinstance(v, str) and MOTIF_MORCEAU.fullmatch(v) for v in contient)
    ):
        raise SocleInvalide(
            f"{SOURCE_VARIABLES} : « motif » (texte), « noms » et « prefixes » (listes de textes "
            "non vides), « contient » (liste de morceaux en majuscules) attendus"
        )
    try:
        motif_compile = re.compile(motif)
    except re.error as exc:
        raise SocleInvalide(f"{SOURCE_VARIABLES} : motif invalide ({exc})") from exc
    return Variables(motif_compile, frozenset(noms), tuple(prefixes), tuple(contient))


def nettoyer(texte: str, limite: int = 200) -> str:
    """Rend affichable sur une ligne une valeur venue de l'app."""
    propre = "".join(c if c.isprintable() else "?" for c in texte)
    return propre if len(propre) <= limite else propre[:limite] + "…"


def lire_texte(racine: Path, relatif: str) -> str:
    """Lit un fichier de l'app sans suivre de lien symbolique."""
    chemin = racine
    for partie in Path(relatif).parts:
        chemin = chemin / partie
        if chemin.is_symlink():
            raise Refus(f"{relatif} passe par un lien symbolique")
    if not chemin.is_file():
        raise Refus(f"{relatif} est absent")
    try:
        if chemin.stat().st_size > TAILLE_MAX:
            raise Refus(f"{relatif} dépasse {TAILLE_MAX} octets")
        return chemin.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise Refus(f"{relatif} n'est pas en UTF-8") from exc
    except OSError as exc:
        raise Refus(f"{relatif} illisible ({exc.strerror})") from exc


# Fichier de l'app illisible : refus de lire_texte, JSON ou TOML mal formé (ValueError, dont
# JSONDecodeError et TOMLDecodeError), ou imbriqué au point d'épuiser la pile de Python
# (RecursionError : « [[[…]]] » sur 20 000 niveaux tient dans 64 Ko). Toujours un constat, jamais
# une trace.
ILLISIBLE = (Refus, ValueError, RecursionError)


def raison_illisible(exc: BaseException) -> str:
    if isinstance(exc, RecursionError):
        return "trop imbriqué (trop de niveaux de listes ou d'objets les uns dans les autres)"
    return nettoyer(str(exc))


def lire_stack(app: Path) -> tuple[str | None, list[Constat]]:
    relatif = ".squelette/stack.toml"
    phrase = "Le fichier qui dit de quel type est l'app manque ou est abîmé ; un dev le répare."
    try:
        donnees = tomllib.loads(lire_texte(app, relatif))
    except ILLISIBLE as exc:
        message = (
            f"{relatif} illisible : {raison_illisible(exc)}. "
            "Ce fichier vient du socle : ne le modifie pas."
        )
        return None, [Constat("C01", "bloquant", relatif, 1, message, phrase)]
    stack = donnees.get("stack")
    if not isinstance(stack, str) or stack not in STACKS:
        valeur = nettoyer(repr(stack))
        message = f"{relatif} : stack = {valeur}, attendu l'une de {', '.join(STACKS)}."
        return None, [Constat("C01", "bloquant", relatif, 1, message, phrase)]
    return stack, []


def en_tuple(version: str) -> tuple[int, int, int]:
    majeure, mineure, correctif = (int(partie) for partie in version.split("."))
    return majeure, mineure, correctif


def lire_version(
    app: Path, version_socle: str, *, porte: bool = False
) -> tuple[str | None, list[Constat]]:
    relatif = ".squelette/version"
    phrase = "L'app n'est pas à la version du socle attendue ; un dev met le socle à jour."

    def refus(message: str) -> tuple[None, list[Constat]]:
        return None, [Constat("C02", "bloquant", relatif, 1, message, phrase)]

    try:
        version = lire_texte(app, relatif).strip()
    except Refus as exc:
        return refus(f"{nettoyer(str(exc))}. Ce fichier vient du socle : ne le modifie pas.")
    if not MOTIF_VERSION.fullmatch(version):
        return refus(f"{relatif} : version « {nettoyer(version)} » mal formée (attendu X.Y.Z).")
    mise_a_jour = (
        "La mise à jour du socle (scripts/poser_socle.py --mise-a-jour) et celle de l'appelant "
        "se font ensemble, par un dev."
    )
    if en_tuple(version) < en_tuple(VERSION_MINIMALE):
        return refus(
            f"{relatif} annonce le socle {version}, retiré : le socle n'admet plus de version "
            f"antérieure à {VERSION_MINIMALE}. {mise_a_jour}"
        )
    if en_tuple(version) > en_tuple(version_socle):
        return refus(
            f"{relatif} annonce le socle {version}, plus récent que le socle {version_socle} qui "
            "contrôle cette app. Ce fichier vient du socle : ne le modifie pas."
        )
    if not porte and version != version_socle:
        return refus(
            f"{relatif} annonce le socle {version}, mais la CI appelée est celle du socle "
            f"{version_socle}. {mise_a_jour}"
        )
    return version, []


def appelant_attendu(socle: Path, stack: str, version: str) -> bytes:
    """Appelant publié pour `version` : le modèle du socle, références ramenées à cette version."""
    modele = (socle / MODELES_APPELANT[stack]).read_text(encoding="utf-8")
    if not MOTIF_REFERENCE.search(modele):
        raise ValueError(f"{MODELES_APPELANT[stack]} : aucune référence au socle")
    return MOTIF_REFERENCE.sub(lambda trouve: trouve.group(1) + version, modele).encode("utf-8")


def ecart_appelant(app: Path, attendu: bytes) -> str | None:
    """Ce qui distingue `.github/workflows/` de l'app de l'appelant publié (None : identique)."""
    dossier = app / DOSSIER_WORKFLOWS
    if any(c.is_symlink() or not c.is_dir() for c in (app / ".github", dossier)):
        return f"{DOSSIER_WORKFLOWS}/ absent ou lien symbolique."
    presents = sorted(entree.name for entree in dossier.iterdir())
    if presents != ["controles.yml"]:
        autres = ", ".join(nettoyer(nom, 60) for nom in presents if nom != "controles.yml")
        detail = f" ; en trop : {autres}." if autres else " ; il manque."
        return f"{DOSSIER_WORKFLOWS}/ ne doit contenir que controles.yml{detail}"
    fichier = app / APPELANT
    if fichier.is_symlink() or not fichier.is_file():
        return f"{APPELANT} n'est pas un fichier ordinaire."
    try:
        identique = fichier.stat().st_size <= TAILLE_MAX and fichier.read_bytes() == attendu
    except OSError as exc:
        return f"{APPELANT} illisible ({nettoyer(str(exc.strerror))})."
    return None if identique else f"{APPELANT} diffère de l'appelant publié par le socle."


def verifier_appelant(app: Path, attendu: bytes) -> list[Constat]:
    """Seul workflow admis : l'appelant publié, à l'octet près."""
    ecart = ecart_appelant(app, attendu)
    if ecart is None:
        return []
    message = (
        f"{ecart} Ce fichier vient du socle : ne le modifie pas (un dev le remet avec "
        "scripts/poser_socle.py --mise-a-jour)."
    )
    phrase = (
        "Le fichier qui déclenche les contrôles de l'app a été modifié ; un dev le remet en état."
    )
    return [Constat("C05", "bloquant", APPELANT, 1, message, phrase)]


def verifier_amorce(app: Path) -> list[Constat]:
    presents = [nom for nom in INTERDITS_AMORCE if (app / nom).exists() or (app / nom).is_symlink()]
    if not presents:
        return []
    message = (
        "Une amorce ne contient que docs/ et les fichiers du socle ; présents ici : "
        f"{', '.join(presents)}. Si l'app a du code, .squelette/stack.toml doit dire « python » "
        "(socle posé par un dev)."
    )
    phrase = "Le dépôt se présente comme vide de code alors qu'il en contient ; un dev vérifie."
    return [Constat("C03", "bloquant", ".squelette/stack.toml", 1, message, phrase)]


def lire_deploy(
    app: Path, regle: Variables
) -> tuple[tuple[str, list[str]] | None, list[Constat]]:
    """Nom de l'app et noms des variables déclarées, pour lancer l'app en CI."""
    relatif = "deploy.json"
    phrase = "La fiche de mise en ligne de l'app est incomplète ; Claude la corrige."

    def refus(message: str) -> tuple[None, list[Constat]]:
        return None, [Constat("C04", "bloquant", relatif, 1, message, phrase)]

    try:
        donnees = json.loads(lire_texte(app, relatif))
    except ILLISIBLE as exc:
        return refus(f"deploy.json illisible : {raison_illisible(exc)}.")
    if not isinstance(donnees, dict):
        return refus("deploy.json doit être un objet JSON.")
    nom = donnees.get("nom")
    if not isinstance(nom, str) or not MOTIF_NOM_APP.fullmatch(nom):
        return refus(f"deploy.json : nom {nettoyer(repr(nom))} invalide (attendu [a-z][a-z0-9-]*).")
    declarees = donnees.get("variables", [])
    if not isinstance(declarees, list):
        return refus("deploy.json : « variables » doit être une liste.")
    noms: list[str] = []
    for entree in declarees:
        nom_variable = entree.get("nom") if isinstance(entree, dict) else None
        if not isinstance(nom_variable, str) or not regle.motif.fullmatch(nom_variable):
            return refus(
                f"deploy.json : variable {nettoyer(repr(nom_variable))} invalide (attendu "
                f"{nettoyer(regle.motif.pattern)})."
            )
        if regle.reservee(nom_variable):
            return refus(
                f"deploy.json : la variable {nom_variable} est réservée à la plateforme ; "
                "choisis un autre nom."
            )
        noms.append(nom_variable)
    return (nom, noms), []


def echapper_donnee(texte: str) -> str:
    return texte.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def echapper_propriete(texte: str) -> str:
    return echapper_donnee(texte).replace(":", "%3A").replace(",", "%2C")


def formater(constats: list[Constat], format_sortie: str) -> str:
    """Constats au format du §7.1 (une ligne chacun, ou un objet JSON)."""
    if format_sortie == "json":
        bloquant = any(c.niveau == "bloquant" for c in constats)
        return json.dumps(
            {"constats": [asdict(c) for c in constats], "bloquant": bloquant}, ensure_ascii=False
        )
    lignes = []
    for c in constats:
        if format_sortie == "github":
            commande = "error" if c.niveau == "bloquant" else "warning"
            proprietes = f"title={echapper_propriete(c.code)}"
            if c.ligne > 0:
                proprietes = (
                    f"file={echapper_propriete(c.chemin)},line={c.ligne},{proprietes}"
                )
            message = f"{c.message} — Pour la personne : {c.phrase}"
            lignes.append(f"::{commande} {proprietes}::{echapper_donnee(message)}")
        else:
            lignes.append(
                f"{c.chemin}:{c.ligne}: {c.code} [{c.niveau}] {c.message} "
                f"— Pour la personne : {c.phrase}"
            )
    return "\n".join(lignes)


def analyser_arguments(arguments: list[str] | None) -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(description="Cadrage d'une app pour la CI du socle.")
    analyseur.add_argument("--socle", required=True, type=Path, help="racine du dépôt socle")
    analyseur.add_argument("--app", required=True, type=Path, help="racine de l'app")
    analyseur.add_argument("--deploy", action="store_true", help="lit aussi deploy.json")
    analyseur.add_argument(
        "--porte",
        action="store_true",
        help="porte d'organisation ou deployer : admet toute version entre le minimum et le socle",
    )
    analyseur.add_argument("--format", choices=("texte", "github", "json"), default="texte")
    return analyseur.parse_args(arguments)


def principal(arguments: list[str] | None = None) -> int:
    options = analyser_arguments(arguments)
    try:
        version_socle = (options.socle / "VERSION").read_text(encoding="utf-8").strip()
    except OSError as exc:
        print(f"VERSION du socle illisible : {exc}", file=sys.stderr)
        return 2
    if not MOTIF_VERSION.fullmatch(version_socle):
        print(
            f"VERSION du socle non canonique ({nettoyer(version_socle)!r}) : X.Y.Z sans zéro de "
            "tête.",
            file=sys.stderr,
        )
        return 2
    if not options.app.is_dir():
        print("App introuvable : vérifie le chemin passé.", file=sys.stderr)
        return 2

    stack, constats = lire_stack(options.app)
    version, constats_version = lire_version(options.app, version_socle, porte=options.porte)
    constats += constats_version
    if stack is not None and version is not None:
        try:
            attendu = appelant_attendu(options.socle, stack, version)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            print(f"Modèle d'appelant du socle illisible : {exc}", file=sys.stderr)
            return 2
        constats += verifier_appelant(options.app, attendu)
    deploy: tuple[str, list[str]] | None = None
    if stack == "amorce":
        constats += verifier_amorce(options.app)
    elif stack == "python" and options.deploy:
        try:
            regle = lire_variables(options.socle)
        except SocleInvalide as exc:
            print(f"Socle invalide : {exc}", file=sys.stderr)
            return 2
        deploy, constats_deploy = lire_deploy(options.app, regle)
        constats += constats_deploy
    if constats or stack is None or version is None:
        print(formater(constats, options.format))
        return 1

    print(f"stack={stack}")
    print(f"version={version}")
    if deploy is not None:
        nom, variables = deploy
        print(f"nom={nom}")
        for variable in variables:
            print(f"variable={variable}")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
