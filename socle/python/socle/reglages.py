"""Réglages de l'app : environnement fourni par la plateforme et deploy.json.

Seul module du socle et de l'app qui lit os.environ. Toute incohérence fait échouer le
démarrage (RuntimeError) : mieux vaut une app arrêtée qu'une app mal branchée.
"""

import functools
import json
import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from urllib.parse import urlsplit

from socle.figer import figer

RACINE = Path(__file__).resolve().parent.parent
ROLE_ADMIN_DEFAUT = "admin-apps"
DOSSIER_DONNEES_DEFAUT = "/data"
PORT_DEFAUT = 8080
PORT_MAX = 65535
MEMOIRE_MAX = 4096

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_NOM_APP = re.compile(_LABEL)
_HOTE = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
_FICHIER_BASE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")
_NOM_VARIABLE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_ROLE_ADMIN = re.compile(r"[^\s,]{1,100}")


@dataclass(frozen=True, slots=True)
class Reglages:
    app_url: str
    origine: str
    nom_app: str
    role_admin: str
    dossier_donnees: Path
    url_base: str
    version_socle: str
    sorties_reseau: tuple[str, ...]
    variables: Mapping[str, str]
    essais: bool


def _refuser(message: str) -> RuntimeError:
    return RuntimeError(f"Réglages refusés : {message}")


def _lire_deploiement(chemin: Path) -> dict[str, object]:
    try:
        contenu = json.loads(chemin.read_text(encoding="utf-8"))
    except FileNotFoundError as erreur:
        raise _refuser(f"{chemin} est introuvable") from erreur
    except (OSError, ValueError) as erreur:
        raise _refuser(f"{chemin} est illisible ({erreur})") from erreur
    if not isinstance(contenu, dict):
        raise _refuser("deploy.json doit contenir un objet JSON")
    return {str(cle): valeur for cle, valeur in contenu.items()}


def _analyser_app_url(brute: str) -> tuple[str, str]:
    """Renvoie (origine, hôte) d'APP_URL, ou lève RuntimeError."""
    if not brute:
        raise _refuser("APP_URL est absente")
    try:
        morceaux = urlsplit(brute)
        port = morceaux.port
    except ValueError as erreur:
        raise _refuser(f"APP_URL est invalide ({erreur})") from erreur
    schema = morceaux.scheme.lower()
    hote = (morceaux.hostname or "").lower()
    if morceaux.username is not None or morceaux.password is not None:
        raise _refuser("APP_URL ne doit pas contenir d'identifiants")
    if morceaux.path not in ("", "/") or morceaux.query or morceaux.fragment:
        raise _refuser("APP_URL doit être de la forme schéma://hôte[:port]")
    if not _HOTE.fullmatch(hote):
        raise _refuser(f"hôte d'APP_URL invalide : {hote!r}")
    if schema == "http" and not hote.endswith(".localhost"):
        raise _refuser("APP_URL en http:// n'est admise que pour *.localhost")
    if schema not in ("https", "http"):
        raise _refuser("APP_URL doit commencer par https://")
    port_defaut = 443 if schema == "https" else 80
    netloc = hote if port in (None, port_defaut) else f"{hote}:{port}"
    return f"{schema}://{netloc}", hote


def _nom(deploiement: Mapping[str, object]) -> str:
    nom = deploiement.get("nom")
    if not isinstance(nom, str) or not _NOM_APP.fullmatch(nom):
        raise _refuser("deploy.json : « nom » doit être un nom d'app en minuscules")
    return nom


def _verifier_deploiement(deploiement: Mapping[str, object]) -> None:
    if deploiement.get("donnees") is not True:
        raise _refuser("deploy.json : « donnees » doit valoir true")
    if deploiement.get("recharger_base"):
        raise _refuser("deploy.json : « recharger_base » est refusé")
    if deploiement.get("base_initiale", []) != []:
        raise _refuser("deploy.json : « base_initiale » doit rester vide")
    memoire = deploiement.get("memoire", 512)
    if isinstance(memoire, bool) or not isinstance(memoire, int) or not 1 <= memoire <= MEMOIRE_MAX:
        raise _refuser(f"deploy.json : « memoire » doit être un entier entre 1 et {MEMOIRE_MAX}")


def _url_base(deploiement: Mapping[str, object], dossier: Path) -> str:
    base = deploiement.get("base")
    if not isinstance(base, str) or not base.startswith("sqlite:"):
        raise _refuser("deploy.json : « base » doit être de la forme « sqlite:app.db »")
    fichier = base.removeprefix("sqlite:")
    if not _FICHIER_BASE.fullmatch(fichier) or ".." in fichier:
        raise _refuser("deploy.json : le fichier de base doit être un simple nom (app.db)")
    return "sqlite:///" + str(dossier / fichier)


def _sorties_reseau(deploiement: Mapping[str, object]) -> tuple[str, ...]:
    sorties = deploiement.get("sorties_reseau", [])
    if not isinstance(sorties, list):
        raise _refuser("deploy.json : « sorties_reseau » doit être une liste")
    hotes: list[str] = []
    for sortie in sorties:
        if not isinstance(sortie, str) or not _HOTE.fullmatch(sortie):
            raise _refuser(f"deploy.json : sortie réseau invalide : {sortie!r}")
        hotes.append(sortie)
    return tuple(hotes)


@dataclass(frozen=True, slots=True)
class _Reservees:
    """Noms de variables qu'une app ne déclare jamais (source : SOURCE_DES_RESERVEES)."""

    motif: re.Pattern[str]
    noms: frozenset[str]
    prefixes: tuple[str, ...]
    contient: tuple[str, ...]

    def raison(self, nom: str) -> str | None:
        if not self.motif.search(nom):
            return f"ne respecte pas le motif {self.motif.pattern}"
        if nom in self.noms:
            return "nom réservé"
        if prefixe := next((p for p in self.prefixes if nom.startswith(p)), None):
            return f"préfixe réservé {prefixe}"
        if morceau := next((m for m in self.contient if m in nom), None):
            return f"contient {morceau}"
        return None


# Source unique des noms réservés (socle_check S22, outillage/cadrage.py, scripts/migrer.py, et ce
# module). Le Dockerfile la copie dans l'image, dont la construction échoue sans elle : le
# plancher ci-dessous ne s'applique seul que hors d'une app posée (socle copié ailleurs) ; quand
# la source est là, il s'y ajoute toujours.
SOURCE_DES_RESERVEES = Path(".squelette") / "variables_reservees.toml"
VERSION_DES_RESERVEES = 1
_PLANCHER = _Reservees(
    motif=re.compile(rf"^{_NOM_VARIABLE.pattern}$"),
    noms=frozenset(),
    prefixes=("KEYCLOAK_", "SOCLE_"),
    contient=("CLIENT_SECRET",),
)


def _liste_de_textes(donnees: Mapping[str, object], cle: str, *, facultative: bool) -> list[str]:
    valeur = donnees.get(cle, [] if facultative else None)
    if not isinstance(valeur, list) or not all(isinstance(v, str) and v for v in valeur):
        raise _refuser(f"{SOURCE_DES_RESERVEES} : « {cle} » doit être une liste de textes")
    return [str(v) for v in valeur]


def _reservees(racine: Path) -> _Reservees:
    """Source lue et vérifiée (version, clés, motif), plus le plancher ; absente : le plancher."""
    try:
        texte = (racine / SOURCE_DES_RESERVEES).read_text(encoding="utf-8")
    except FileNotFoundError:
        return _PLANCHER
    try:
        donnees = tomllib.loads(texte)
    except tomllib.TOMLDecodeError as erreur:
        raise _refuser(f"{SOURCE_DES_RESERVEES} illisible : {erreur}") from erreur
    if donnees.get("version") != VERSION_DES_RESERVEES:
        raise _refuser(f"{SOURCE_DES_RESERVEES} : version {VERSION_DES_RESERVEES} attendue")
    motif = donnees.get("motif")
    if not isinstance(motif, str):
        raise _refuser(f"{SOURCE_DES_RESERVEES} : « motif » doit être un texte")
    try:
        motif_lu = re.compile(motif)
    except re.error as erreur:
        raise _refuser(f"{SOURCE_DES_RESERVEES} : motif invalide : {erreur}") from erreur
    if not motif.startswith("^") or not motif.endswith("$"):
        raise _refuser(f"{SOURCE_DES_RESERVEES} : le motif s'ancre par ^ et $")
    return _Reservees(
        motif=motif_lu,
        noms=frozenset(_liste_de_textes(donnees, "noms", facultative=False)),
        prefixes=(*_PLANCHER.prefixes, *_liste_de_textes(donnees, "prefixes", facultative=False)),
        contient=(*_PLANCHER.contient, *_liste_de_textes(donnees, "contient", facultative=True)),
    )


def _nom_de_variable(declaration: object, reservees: _Reservees) -> tuple[str, bool]:
    if not isinstance(declaration, dict):
        raise _refuser("deploy.json : chaque variable doit être un objet")
    nom = declaration.get("nom")
    obligatoire = declaration.get("obligatoire", False)
    if not isinstance(nom, str) or not _NOM_VARIABLE.fullmatch(nom):
        raise _refuser(f"deploy.json : nom de variable invalide : {nom!r}")
    if not isinstance(obligatoire, bool) or not isinstance(declaration.get("secret", False), bool):
        raise _refuser(f"deploy.json : « obligatoire » et « secret » ({nom}) sont des booléens")
    for source in (_PLANCHER, reservees):
        if raison := source.raison(nom):
            raise _refuser(f"deploy.json : la variable {nom} est réservée ({raison})")
    return nom, obligatoire


def _variables(
    deploiement: Mapping[str, object], env: Mapping[str, str], reservees: _Reservees
) -> Mapping[str, str]:
    declarations = deploiement.get("variables", [])
    if not isinstance(declarations, list):
        raise _refuser("deploy.json : « variables » doit être une liste")
    valeurs: dict[str, str] = {}
    for declaration in declarations:
        nom, obligatoire = _nom_de_variable(declaration, reservees)
        if nom in valeurs:
            raise _refuser(f"deploy.json : variable déclarée deux fois : {nom}")
        valeurs[nom] = env.get(nom, "")
        if obligatoire and not valeurs[nom]:
            raise _refuser(f"variable obligatoire absente de l'environnement : {nom}")
    return MappingProxyType(valeurs)


def _version_socle(racine: Path) -> str:
    try:
        version = (racine / ".squelette" / "version").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return "inconnue"
    return version or "inconnue"


def charger(racine: Path | None = None, environ: Mapping[str, str] | None = None) -> Reglages:
    racine = RACINE if racine is None else racine
    env: Mapping[str, str] = os.environ if environ is None else environ
    deploiement = _lire_deploiement(racine / "deploy.json")
    nom = _nom(deploiement)
    _verifier_deploiement(deploiement)
    app_url = env.get("APP_URL", "")
    origine, hote = _analyser_app_url(app_url)
    nom_app = hote.split(".", 1)[0]
    if nom_app != nom:
        raise _refuser(f"APP_URL désigne l'app « {nom_app} » mais deploy.json dit « {nom} »")
    role_admin = env.get("ROLE_ADMIN") or ROLE_ADMIN_DEFAUT
    if not _ROLE_ADMIN.fullmatch(role_admin):
        raise _refuser("ROLE_ADMIN est invalide")
    dossier = Path(env.get("DATA_DIR") or DOSSIER_DONNEES_DEFAUT)
    if not dossier.is_absolute():
        raise _refuser("DATA_DIR doit être un chemin absolu")
    return Reglages(
        app_url=app_url,
        origine=origine,
        nom_app=nom_app,
        role_admin=role_admin,
        dossier_donnees=dossier,
        url_base=_url_base(deploiement, dossier),
        version_socle=_version_socle(racine),
        sorties_reseau=_sorties_reseau(deploiement),
        variables=_variables(deploiement, env, _reservees(racine)),
        essais=env.get("SOCLE_ESSAIS") == "1" and hote.endswith(".invalid"),
    )


@functools.cache
def reglages() -> Reglages:
    """Réglages du processus, chargés au premier appel puis figés."""
    return charger()


def variable(nom: str) -> str:
    """Valeur d'une variable déclarée dans deploy.json (« » si absente de l'environnement)."""
    valeurs = reglages().variables
    if nom not in valeurs:
        raise KeyError(f"variable non déclarée dans deploy.json : {nom}")
    return valeurs[nom]


def port_ecoute(environ: Mapping[str, str] | None = None) -> int:
    """Port HTTP fourni par la plateforme (PORT), 8080 par défaut."""
    env: Mapping[str, str] = os.environ if environ is None else environ
    brut = env.get("PORT") or str(PORT_DEFAUT)
    if not brut.isdigit() or not 1 <= int(brut) <= PORT_MAX:
        raise _refuser("PORT doit être un numéro de port")
    return int(brut)


figer(__name__)
