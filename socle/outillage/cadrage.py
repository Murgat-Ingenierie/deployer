"""Cadrage d'une app pour les contrôles du socle (ARCHITECTURE.md §8.2, étape « cadrage »).

Lit `.squelette/stack.toml` et `.squelette/version` de l'app et les compare au socle qui contrôle
(celui du dépôt deployer, dossier socle/ : les apps n'appellent aucun workflow).

Usage :
    python3 cadrage.py --socle DIR --app DIR [--deploy] [--porte [--en-ligne STACK]]
                       [--format texte|github|json]

Version (C02) : une app annonce la version du socle posée chez elle ; elle doit être celle du
socle qui contrôle. Une version antérieure à VERSION_MINIMALE est dite retirée (correctif de
sécurité) ; toute autre version différente demande la mise à jour du socle de l'app
(scripts/poser_socle.py --mise-a-jour), que le deployer fait avant ces contrôles, si l'app n'y a rien
changé.

Technique (C03) : une app sans .squelette/ n'a pas encore son code de départ. À la porte, celui qui
est posé doit être celui que donnent les réponses de docs/cadrage.toml, par la règle de
scripts/choisir.py ; une réponse qui manque compte comme un doute. App déjà en ligne (`--en-ligne`,
la stack du commit en ligne ; vide : illisible, rien à comparer) : elle garde sa technique, quoi que
disent ses réponses.

Workflows (C05) : une app ne lance aucun workflow GitHub. Les contrôles tournent chez le deployer,
jamais dans le dépôt de l'app : `.github/workflows` présent dans l'app est refusé (une branche qui
en ajoute un, ou une app posée avant que l'appelant soit retiré, en attente de sa mise à jour).

Porte (`--porte`, deployer, docs/prerequis-plateforme.md) : en plus, la zone socle de l'app est
comparée au socle donné (S03 de socle_check, avec un référentiel produit depuis ce socle par
scripts/referentiel.py), sans exécuter aucun code de l'app. Avec `--deploy`, la porte juge aussi
les variables de deploy.json (C04). Elle se lance avant toute autre étape, sans réseau ni docker.

Succès (code 0) : lignes `stack=…` et `version=…` sur la sortie standard ; avec `--deploy`, aussi
`nom=…` et une ligne `variable=…` par variable déclarée dans deploy.json (Next.js : aucune). Les
noms admis et les noms réservés à la plateforme viennent de la source unique du socle,
`<socle>/commun/.squelette/variables_reservees.toml` (version 1 : motif, noms, préfixes, et
sous-chaînes réservées « contient », comme CLIENT_SECRET), que socle_check (S22), le Makefile
de l'app et socle.reglages lisent aussi : ce script n'a aucune liste à lui. Fichier absent, mal
formé ou d'une autre version : erreur interne (code 2), jamais une liste vide.
Échec : constats au format du §7.1, code 1 (chaque ligne : message pour Claude, puis « Pour la
personne : » et une phrase sans jargon) ; erreur d'usage ou interne : code 2.
Bibliothèque standard, plus la règle de choix du socle (scripts/) : ce script ne lit l'app que comme
des données (la porte lance scripts/referentiel.py et socle_check du socle donné, qui ne l'exécutent
pas non plus).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from choisir import CADRAGE, NOMS, autre_technique, choisir, lire_cadrage  # noqa: E402
from poser_socle import STACK_APP, STACKS  # noqa: E402

# Forme publiée seulement (publier.py, tags vX.Y.Z) : pas de zéro de tête, « 00.1.00 » n'est pas
# « 0.1.0 ».
MOTIF_VERSION = re.compile(r"(?:0|[1-9][0-9]{0,3})\.(?:0|[1-9][0-9]{0,3})\.(?:0|[1-9][0-9]{0,3})")
# Plus ancienne version du socle encore admise. Une app en dessous est dite « retirée » (correctif
# de sécurité) ; au-dessus, elle doit de toute façon être à la version du socle qui contrôle.
VERSION_MINIMALE = "0.1.0"
DOSSIER_WORKFLOWS = ".github/workflows"
# Porte : sous-processus du socle (référentiel, socle_check), bornés dans le temps.
DELAI_PORTE = 120
MOTIF_NOM_APP = re.compile(r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
# Source unique des noms de variables (motif admis, noms, préfixes et sous-chaînes réservés à la
# plateforme, au système, à l'interpréteur et aux outils), dans le dépôt socle qui contrôle.
SOURCE_VARIABLES = "commun/.squelette/variables_reservees.toml"
# Seule version du format lue ici : une autre (clé ajoutée, sens changé) est une erreur interne,
# jamais un format lu à moitié.
VERSION_VARIABLES = 1
MOTIF_MORCEAU = re.compile(r"[A-Z][A-Z0-9_]*")
TAILLE_MAX = 64 * 1024


@dataclass(frozen=True, slots=True)
class Constat:
    code: str
    niveau: str
    chemin: str
    ligne: int
    message: str
    phrase: str


SANS_CODE = Constat(
    "C03", "bloquant", ".squelette", 1,
    "Pas de code de départ (.squelette/ absent), donc rien à mettre en ligne. Jamais posé : suis "
    "CLAUDE.md (besoin, cinq réponses, puis la commande qui le pose). Retiré par erreur : reprends "
    "le dossier .squelette/ de la branche principale.",
    "L'app n'a pas encore son code de départ ; Claude finit de recueillir le besoin, puis le pose.",
)  # fmt: skip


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
    relatif = STACK_APP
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


def lire_version(app: Path, version_socle: str) -> tuple[str | None, list[Constat]]:
    relatif = ".squelette/version"
    phrase = "L'app n'est pas à la version du socle attendue ; la plateforme le met à jour."

    def refus(message: str) -> tuple[None, list[Constat]]:
        return None, [Constat("C02", "bloquant", relatif, 1, message, phrase)]

    try:
        version = lire_texte(app, relatif).strip()
    except Refus as exc:
        return refus(f"{nettoyer(str(exc))}. Ce fichier vient du socle : ne le modifie pas.")
    if not MOTIF_VERSION.fullmatch(version):
        return refus(f"{relatif} : version « {nettoyer(version)} » mal formée (attendu X.Y.Z).")
    mise_a_jour = (
        "La plateforme met le socle à jour elle-même, sauf s'il a été changé dans l'app : remets "
        "chaque fichier du socle changé, puis renvoie la branche (un commit vide suffit)."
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
    if version != version_socle:
        return refus(
            f"{relatif} annonce le socle {version}, mais la plateforme contrôle avec le socle "
            f"{version_socle}. {mise_a_jour}"
        )
    return version, []


def verifier_workflows(app: Path, stack: str | None) -> list[Constat]:
    """Une app ne lance aucun workflow GitHub : les contrôles tournent chez le deployer."""
    if not os.path.lexists(app / DOSSIER_WORKFLOWS):
        return []
    moyen = " avec « make remettre fichier=<chemin> » (un fichier ajouté en zone socle est retiré)"
    if stack == "nextjs":  # pas de make
        moyen = " avec « rm <chemin> »"
    message = (
        f"{DOSSIER_WORKFLOWS}/ présent : une app ne lance aucun workflow GitHub, ses contrôles "
        "tournent chez le deployer. .github/ est dans la zone socle : retire chaque "
        f"fichier{moyen} ; s'il vient d'un ancien socle, la plateforme "
        "met l'app à jour quand tu renvoies la branche."
    )
    phrase = (
        "L'app contient un fichier qui lancerait des programmes chez GitHub ; Claude le retire."
    )
    return [Constat("C05", "bloquant", DOSSIER_WORKFLOWS, 1, message, phrase)]


def lancer_socle(travail: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Un script du socle (référentiel, socle_check), en python -I depuis un dossier vide."""
    return subprocess.run(
        [sys.executable, "-I", "-B", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=DELAI_PORTE,
        check=False,
        cwd=travail,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )


def verifier_zone_socle(socle: Path, app: Path, stack: str) -> list[Constat]:
    """Porte : la zone socle de l'app est celle que pose le socle donné (S03, sans exécuter
    l'app). Référentiel ou socle_check en erreur : SocleInvalide (code 2), jamais un vert."""
    with tempfile.TemporaryDirectory(prefix="socle-porte-") as dossier:
        travail = Path(dossier)
        referentiel = travail / "referentiel"
        try:
            produit = lancer_socle(
                travail, str(socle / "scripts" / "referentiel.py"), "--stack", stack,
                "--sortie", str(referentiel),
            )  # fmt: skip
            if produit.returncode != 0:
                raise SocleInvalide(f"référentiel du socle : {produit.stderr.strip()[-400:]}")
            verifie = lancer_socle(
                travail, str(socle / "outillage" / "socle_check"), "manifeste",
                "--referentiel", str(referentiel), "--app", str(app), "--format", "json",
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SocleInvalide(f"porte : {type(exc).__name__} : {exc}") from exc
    if verifie.returncode not in (0, 1):
        raise SocleInvalide(f"socle_check manifeste : {verifie.stderr.strip()[-400:]}")
    try:
        rapport = json.loads(verifie.stdout)
        constats = [Constat(**donnees) for donnees in rapport["constats"]]
    except (ValueError, TypeError, KeyError) as exc:
        raise SocleInvalide(f"socle_check manifeste : sortie illisible ({exc})") from exc
    if verifie.returncode == 1 and not constats:
        raise SocleInvalide("socle_check manifeste : échec sans constat")
    return constats


def verifier_technique(app: Path, stack: str, en_ligne: str | None) -> list[Constat]:
    """Porte : la stack posée est celle de la version en ligne, sinon celle des réponses."""
    if en_ligne in ("", stack):
        return []
    if en_ligne is not None:
        message = (
            f"L'app est en ligne en {NOMS.get(en_ligne, nettoyer(en_ligne))} : sa technique ne "
            "change plus. Repars de la branche principale et refais-y ton changement."
        )
        phrase = "L'app est déjà en ligne : elle garde sa technique ; Claude reprend sa version."
        return [Constat("C03", "bloquant", STACK_APP, 1, message, phrase)]
    try:
        texte = lire_texte(app, CADRAGE) if os.path.lexists(app / CADRAGE) else ""
        choix = choisir(lire_cadrage(texte))
    except ILLISIBLE as exc:
        message = f"{CADRAGE} illisible : {raison_illisible(exc)}. Corrige-le."
        phrase = "Le fichier des cinq réponses sur le besoin est abîmé ; Claude le répare."
        return [Constat("C03", "bloquant", CADRAGE, 1, message, phrase)]
    if stack == choix.stack:
        return []
    message = autre_technique(stack, choix)
    phrase = "La technique de l'app ne correspond pas au besoin ; Claude revoit tes réponses."
    return [Constat("C03", "bloquant", CADRAGE, 1, message[0].upper() + message[1:], phrase)]


def lire_deploy(
    app: Path, regle: Variables, stack: str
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
    if declarees and stack == "nextjs":
        return refus("deploy.json : « variables » reste vide, une app Next.js n'en lit aucune.")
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
    analyseur = argparse.ArgumentParser(
        description="Cadrage d'une app pour les contrôles du socle."
    )
    analyseur.add_argument("--socle", required=True, type=Path, help="racine du dépôt socle")
    analyseur.add_argument("--app", required=True, type=Path, help="racine de l'app")
    analyseur.add_argument("--deploy", action="store_true", help="lit aussi deploy.json")
    analyseur.add_argument(
        "--porte",
        action="store_true",
        help="porte du deployer : vérifie aussi la zone socle de l'app contre ce socle (S03)",
    )
    analyseur.add_argument("--en-ligne", metavar="STACK", help="stack de la version déjà en ligne")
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

    if not os.path.lexists(options.app / ".squelette"):
        print(formater([SANS_CODE], options.format))
        return 1
    stack, constats = lire_stack(options.app)
    version, constats_version = lire_version(options.app, version_socle)
    constats += constats_version
    constats += verifier_workflows(options.app, stack)
    if options.porte and stack is not None and version is not None:
        try:
            constats += verifier_zone_socle(options.socle.resolve(), options.app.resolve(), stack)
        except SocleInvalide as exc:
            print(f"Socle invalide : {exc}", file=sys.stderr)
            return 2
        constats += verifier_technique(options.app, stack, options.en_ligne)
    deploy: tuple[str, list[str]] | None = None
    if stack is not None and options.deploy:
        try:
            regle = lire_variables(options.socle)
        except SocleInvalide as exc:
            print(f"Socle invalide : {exc}", file=sys.stderr)
            return 2
        deploy, constats_deploy = lire_deploy(options.app, regle, stack)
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
