"""Référentiel : dossier qui contient structure.toml, seuils.toml, stack.toml,
variables_reservees.toml, manifeste.json et configs/ (ARCHITECTURE.md §7.1). En CI, produit par
scripts/referentiel.py ; en session, c'est .squelette/ de l'app (les configurations y sont sous
outils/configs/).
"""

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .constats import ErreurSocleCheck
from .liste_blanche import ListeBlanche, lire_liste_blanche
from .structure import Structure, charger_structure

STACKS = ("python", "amorce")
_EMPREINTE = re.compile(r"[0-9a-f]{64}")
VARIABLES_RESERVEES = "variables_reservees.toml"
# Copie de référence dans le dépôt socle (outillage/socle_check → python/.squelette) : lue quand
# un référentiel produit par une version de scripts/referentiel.py qui ne copiait pas encore ce
# fichier ne l'a pas. Jamais une liste à part : le même fichier.
_VARIABLES_DU_SOCLE = (
    Path(__file__).resolve().parents[2] / "python" / ".squelette" / VARIABLES_RESERVEES
)
_PREFIXE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")


@dataclass(frozen=True, slots=True)
class Seuils:
    valeurs: dict[str, dict[str, float]]

    def __call__(self, section: str, cle: str) -> float:
        try:
            return self.valeurs[section][cle]
        except KeyError:
            raise ErreurSocleCheck(f"seuils.toml : [{section}].{cle} manquant") from None

    @property
    def part(self) -> float:
        return self("avertissement", "part")


@dataclass(frozen=True, slots=True)
class Dependances:
    requires_python: str
    socle: dict[str, str]  # nom normalisé -> version exacte
    tests: dict[str, str]
    metier: dict[str, str]  # nom normalisé -> justification
    transitifs: dict[str, str]  # nom normalisé -> paquet qui le tire (uv.lock seulement)

    def verrouillables(self) -> frozenset[str]:
        """Noms admis dans uv.lock : paquets directs et leurs dépendances connues."""
        return frozenset(self.socle) | set(self.tests) | set(self.metier) | set(self.transitifs)


@dataclass(frozen=True, slots=True)
class VariablesReservees:
    """Noms de variables d'environnement que deploy.json ne déclare jamais (source unique :
    python/.squelette/variables_reservees.toml)."""

    motif: re.Pattern[str]
    noms: frozenset[str]
    prefixes: tuple[str, ...]
    contient: tuple[str, ...] = ()  # sous-chaînes réservées (CLIENT_SECRET)

    def refus(self, nom: str) -> str | None:
        """Raison du refus d'un nom, ou None s'il est admis."""
        if not self.motif.fullmatch(nom):
            return f"ne respecte pas le motif {self.motif.pattern}"
        if nom in self.noms:
            return "nom réservé"
        prefixe = next((p for p in self.prefixes if nom.startswith(p)), None)
        if prefixe is not None:
            return f"préfixe réservé « {prefixe} »"
        morceau = next((c for c in self.contient if c in nom), None)
        if morceau is not None:
            return f"contient « {morceau} », réservé"
        return None


@dataclass(slots=True)
class Referentiel:
    dossier: Path
    structure: Structure
    stack: str
    _seuils: Seuils | None = field(default=None, repr=False)
    _manifeste: dict[str, str] | None = field(default=None, repr=False)
    _dependances: Dependances | None = field(default=None, repr=False)
    _liste_blanche: ListeBlanche | None = field(default=None, repr=False)
    _variables: VariablesReservees | None = field(default=None, repr=False)

    def seuils(self) -> Seuils:
        if self._seuils is None:
            self._seuils = _lire_seuils(self.dossier / "seuils.toml")
        return self._seuils

    def manifeste(self) -> dict[str, str]:
        if self._manifeste is None:
            self._manifeste = _lire_manifeste(self.dossier / "manifeste.json")
        return self._manifeste

    def dependances(self) -> Dependances:
        if self._dependances is None:
            self._dependances = _lire_dependances(self.config("dependances.toml"))
        return self._dependances

    def liste_blanche(self) -> ListeBlanche:
        if self._liste_blanche is None:
            chemin = self.config("imports.toml")
            self._liste_blanche = lire_liste_blanche(lire_toml(chemin), str(chemin))
        return self._liste_blanche

    def variables_reservees(self) -> VariablesReservees:
        if self._variables is None:
            chemin = self.dossier / VARIABLES_RESERVEES
            if not chemin.is_file() and _VARIABLES_DU_SOCLE.is_file():
                chemin = _VARIABLES_DU_SOCLE
            self._variables = lire_variables_reservees(chemin)
        return self._variables

    def config(self, nom: str) -> Path:
        for dossier in (self.dossier / "configs", self.dossier / "outils" / "configs"):
            if (dossier / nom).is_file():
                return dossier / nom
        raise ErreurSocleCheck(f"référentiel {self.dossier} : configs/{nom} introuvable")


def charger_referentiel(dossier: Path) -> Referentiel:
    if not dossier.is_dir():
        raise ErreurSocleCheck(f"référentiel introuvable : {dossier}")
    structure = charger_structure(dossier / "structure.toml")
    return Referentiel(dossier=dossier, structure=structure, stack=_lire_stack(dossier))


def lire_toml(chemin: Path) -> dict[str, object]:
    try:
        return tomllib.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        raise ErreurSocleCheck(f"{chemin} illisible : {erreur}") from erreur


def lire_variables_reservees(chemin: Path) -> VariablesReservees:
    """Lit et valide le fichier : une entrée mal formée est une erreur (code 2), jamais une liste
    vide qui laisserait tout passer."""
    if not chemin.is_file():
        raise ErreurSocleCheck(f"{chemin} introuvable : noms de variables réservés inconnus")
    donnees = lire_toml(chemin)
    motif, noms, prefixes = donnees.get("motif"), donnees.get("noms"), donnees.get("prefixes")
    if donnees.get("version") != 1 or not isinstance(motif, str):
        raise ErreurSocleCheck(f"{chemin} : version 1 et motif attendus")
    try:
        motif_compile = re.compile(motif)
    except re.error as erreur:
        raise ErreurSocleCheck(f"{chemin} : motif invalide : {erreur}") from erreur
    if not isinstance(noms, list) or not noms or not all(
        isinstance(n, str) and motif_compile.fullmatch(n) for n in noms
    ):
        raise ErreurSocleCheck(f"{chemin} : « noms » = liste non vide de noms qui suivent le motif")
    if not isinstance(prefixes, list) or not prefixes or not all(
        isinstance(p, str) and _PREFIXE.fullmatch(p) for p in prefixes
    ):
        raise ErreurSocleCheck(
            f"{chemin} : « prefixes » = liste non vide de préfixes en majuscules"
        )
    # « contient » : clé facultative (version 1), mais lue par chaque lecteur quand elle est là.
    contient = donnees.get("contient", [])
    if not isinstance(contient, list) or not all(
        isinstance(c, str) and _PREFIXE.fullmatch(c) for c in contient
    ):
        raise ErreurSocleCheck(
            f"{chemin} : « contient » = liste de sous-chaînes en majuscules"
        )
    return VariablesReservees(
        motif_compile, frozenset(noms), tuple(prefixes), tuple(contient)
    )


def _lire_stack(dossier: Path) -> str:
    """stack.toml du référentiel, sinon la clé « stack » de manifeste.json ; les deux concordent."""
    trouvees: list[str] = []
    if (dossier / "stack.toml").is_file():
        trouvees.append(str(lire_toml(dossier / "stack.toml").get("stack")))
    if (dossier / "manifeste.json").is_file():
        brut = _lire_json(dossier / "manifeste.json")
        if isinstance(brut, dict) and "stack" in brut:
            trouvees.append(str(brut["stack"]))
    if not trouvees:
        raise ErreurSocleCheck(f"référentiel {dossier} : stack.toml et manifeste.json absents")
    if len(set(trouvees)) != 1 or trouvees[0] not in STACKS:
        raise ErreurSocleCheck(f"référentiel {dossier} : stack incohérente ou inconnue {trouvees}")
    return trouvees[0]


def _lire_json(chemin: Path) -> object:
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erreur:
        raise ErreurSocleCheck(f"{chemin} illisible : {erreur}") from erreur


def _lire_seuils(chemin: Path) -> Seuils:
    donnees = lire_toml(chemin)
    if donnees.get("version") != 1:
        raise ErreurSocleCheck(f"{chemin} : version 1 attendue")
    valeurs: dict[str, dict[str, float]] = {}
    for section, table in donnees.items():
        if section == "version":
            continue
        if not isinstance(table, dict):
            raise ErreurSocleCheck(f"{chemin} : [{section}] doit être une table")
        for cle, valeur in table.items():
            if isinstance(valeur, bool) or not isinstance(valeur, int | float) or valeur <= 0:
                raise ErreurSocleCheck(f"{chemin} : [{section}].{cle} doit être un nombre positif")
            valeurs.setdefault(section, {})[cle] = float(valeur)
    part = valeurs.get("avertissement", {}).get("part", 0.8)
    if not 0 < part < 1:
        raise ErreurSocleCheck(f"{chemin} : [avertissement].part doit être entre 0 et 1")
    return Seuils(valeurs)


def _lire_manifeste(chemin: Path) -> dict[str, str]:
    brut = _lire_json(chemin)
    fichiers = brut.get("fichiers") if isinstance(brut, dict) else None
    if not isinstance(fichiers, dict):
        raise ErreurSocleCheck(f"{chemin} : objet {{\"fichiers\": {{chemin: sha256}}}} attendu")
    manifeste: dict[str, str] = {}
    for cle, valeur in fichiers.items():
        if not isinstance(valeur, str) or not _EMPREINTE.fullmatch(valeur):
            raise ErreurSocleCheck(f"{chemin} : empreinte sha256 invalide pour {cle}")
        manifeste[str(cle)] = valeur
    return manifeste


def normaliser_paquet(nom: str) -> str:
    return re.sub(r"[-_.]+", "-", nom).lower()


def _lire_dependances(chemin: Path) -> Dependances:
    donnees = lire_toml(chemin)
    requires = donnees.get("requires_python")
    if donnees.get("version") != 1 or not isinstance(requires, str):
        raise ErreurSocleCheck(f"{chemin} : version 1 et requires_python attendus")
    tables: dict[str, dict[str, str]] = {}
    for nom_table in ("socle", "tests", "metier", "transitifs"):
        table = donnees.get(nom_table, {})
        if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
            raise ErreurSocleCheck(f"{chemin} : [{nom_table}] doit associer des noms à du texte")
        tables[nom_table] = {normaliser_paquet(str(k)): str(v) for k, v in table.items()}
    return Dependances(
        requires, tables["socle"], tables["tests"], tables["metier"], tables["transitifs"]
    )
