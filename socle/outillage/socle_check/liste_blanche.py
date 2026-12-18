"""Liste blanche du code métier (configs/imports.toml) : imports admis, classes du socle héritables,
noms « __x__ » admis, appels admis pour une valeur de module (S12).

Le fichier est validé à la lecture : une entrée mal formée est une erreur (code 2), jamais une
liste vide qui laisserait tout passer.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from .constats import ErreurSocleCheck

APP, TESTS, DONNEES, MIGRATIONS = "app", "tests", "donnees", "migrations"
CIBLES = frozenset({APP, TESTS, DONNEES, MIGRATIONS})
_MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*")
_NOM = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DUNDER = re.compile(r"__[a-z][a-z0-9_]*__")
_CODES_HERITAGE = frozenset({"S11", "S14"})


def cible_de(chemin: str) -> str | None:
    """Cible d'un fichier métier Python, ou None s'il n'est pas contrôlé par la liste blanche."""
    if not chemin.endswith(".py"):
        return None
    if chemin.startswith("app/"):
        return APP
    if chemin.startswith("migrations/versions/"):
        return MIGRATIONS
    if chemin.startswith("tests/donnees_fictives/"):
        return DONNEES
    if chemin.startswith(("tests/pages/", "tests/services/", "tests/depots/")):
        return TESTS
    return None


@dataclass(frozen=True, slots=True)
class Admis:
    module: str
    noms: frozenset[str]
    module_admis: bool
    cibles: frozenset[str]
    dossiers: tuple[str, ...]
    tampon: frozenset[str]
    raison: str

    def vaut_pour(self, chemin: str, cible: str) -> bool:
        if cible not in self.cibles:
            return False
        return not self.dossiers or chemin.startswith(self.dossiers)


@dataclass(frozen=True, slots=True)
class Heritage:
    classe: str  # nom qualifié : socle.objets.Depot
    dossier: str
    code: str
    figes: frozenset[str]
    raison: str


@dataclass(frozen=True, slots=True)
class ModuleAdmis:
    """Ce qu'un fichier peut tirer d'un module (union des entrées qui valent pour lui)."""

    noms: frozenset[str]
    module_admis: bool
    tampon: frozenset[str]


@dataclass(frozen=True, slots=True)
class ListeBlanche:
    admis: tuple[Admis, ...]
    heritages: tuple[Heritage, ...]
    dunders_lus: frozenset[str]
    dunders_definis: frozenset[str]
    dunders_affectes: frozenset[str]
    appels_etat: frozenset[str]  # noms qualifiés (dataclasses.field, builtins.str…)
    decorateurs_nus: frozenset[str] = frozenset()  # @dataclass, @property…
    decorateurs_appeles: frozenset[str] = frozenset()  # @dataclass(…), @field_validator(…)…
    _vues: dict[tuple[str, str], dict[str, ModuleAdmis]] = field(
        default_factory=dict, compare=False, repr=False
    )

    def modules(self, chemin: str, cible: str) -> dict[str, ModuleAdmis]:
        """Modules admis pour ce fichier : module → noms, import du module, fonctions à tampon."""
        cle = (cible, chemin)
        if cle not in self._vues:
            fusion: dict[str, ModuleAdmis] = {}
            for entree in self.admis:
                if not entree.vaut_pour(chemin, cible):
                    continue
                avant = fusion.get(entree.module, ModuleAdmis(frozenset(), False, frozenset()))
                fusion[entree.module] = ModuleAdmis(
                    avant.noms | entree.noms,
                    avant.module_admis or entree.module_admis,
                    avant.tampon | entree.tampon,
                )
            self._vues[cle] = fusion
        return self._vues[cle]

    def heritage(self, classe: str) -> Heritage | None:
        return next((h for h in self.heritages if h.classe == classe), None)

    def heritages_du_dossier(self, chemin: str) -> tuple[Heritage, ...]:
        return tuple(h for h in self.heritages if chemin.startswith(h.dossier))


def lire_liste_blanche(donnees: Mapping[str, object], origine: str) -> ListeBlanche:
    if donnees.get("version") != 1:
        raise ErreurSocleCheck(f"{origine} : version 1 attendue")
    admis = tuple(_admis(e, origine) for e in _tables(donnees, "admis", origine))
    if not admis:
        raise ErreurSocleCheck(f"{origine} : aucune entrée [[admis]]")
    heritages = tuple(_heritage(e, origine) for e in _tables(donnees, "heritage", origine))
    dunders = _table(donnees, "dunders", origine)
    etat = _table(donnees, "etat", origine)
    return ListeBlanche(
        admis=admis,
        heritages=heritages,
        dunders_lus=_dunders(dunders, "lus", origine),
        dunders_definis=_dunders(dunders, "definis", origine),
        dunders_affectes=_dunders(dunders, "affectes", origine),
        appels_etat=_qualifies(etat.get("appels"), f"{origine} : [etat].appels"),
        decorateurs_nus=_qualifies(
            etat.get("decorateurs_nus"), f"{origine} : [etat].decorateurs_nus"
        ),
        decorateurs_appeles=_qualifies(
            etat.get("decorateurs_appeles"), f"{origine} : [etat].decorateurs_appeles"
        ),
    )


def _qualifies(valeur: object, ou: str) -> frozenset[str]:
    """Liste non vide de noms qualifiés (module.nom, builtins.str) : un nom seul serait comparé
    au dernier mot d'un appel, et une fonction de l'app du même nom passerait."""
    noms = _noms(valeur, ou, _MODULE)
    if not noms or any("." not in n for n in noms):
        raise ErreurSocleCheck(f"{ou} : liste non vide de noms qualifiés (module.nom) attendue")
    return noms


def _table(donnees: Mapping[str, object], cle: str, origine: str) -> Mapping[str, object]:
    valeur = donnees.get(cle)
    if not isinstance(valeur, dict):
        raise ErreurSocleCheck(f"{origine} : table [{cle}] attendue")
    return valeur


def _tables(donnees: Mapping[str, object], cle: str, origine: str) -> list[Mapping[str, object]]:
    valeur = donnees.get(cle, [])
    if not isinstance(valeur, list) or not all(isinstance(e, dict) for e in valeur):
        raise ErreurSocleCheck(f"{origine} : [[{cle}]] doit être une liste de tables")
    return list(valeur)


def _texte(entree: Mapping[str, object], cle: str, ou: str) -> str:
    valeur = entree.get(cle)
    if not isinstance(valeur, str) or not valeur.strip():
        raise ErreurSocleCheck(f"{ou} : « {cle} » doit être un texte non vide")
    return valeur


def _noms(valeur: object, ou: str, motif: re.Pattern[str] = _NOM) -> frozenset[str]:
    if not isinstance(valeur, list) or not all(
        isinstance(v, str) and motif.fullmatch(v) for v in valeur
    ):
        raise ErreurSocleCheck(f"{ou} : liste de noms attendue")
    return frozenset(str(v) for v in valeur)


def _admis(entree: Mapping[str, object], origine: str) -> Admis:
    module = _texte(entree, "module", f"{origine} [[admis]]")
    ou = f"{origine} [[admis]] {module}"
    if not _MODULE.fullmatch(module):
        raise ErreurSocleCheck(f"{ou} : nom de module invalide")
    cibles = _noms(entree.get("cibles"), f"{ou} : cibles")
    if not cibles or not cibles <= CIBLES:
        raise ErreurSocleCheck(f"{ou} : cibles parmi {sorted(CIBLES)}")
    dossiers = entree.get("dossiers", [])
    if not isinstance(dossiers, list) or not all(
        isinstance(d, str) and d.startswith(("app/", "tests/", "migrations/")) for d in dossiers
    ):
        raise ErreurSocleCheck(f"{ou} : dossiers = liste de débuts de chemins")
    module_admis = entree.get("module_admis", False)
    if not isinstance(module_admis, bool):
        raise ErreurSocleCheck(f"{ou} : module_admis = true ou false")
    noms = _noms(entree.get("noms"), f"{ou} : noms")
    tampon = _noms(entree.get("tampon", []), f"{ou} : tampon")
    if not tampon <= noms:
        raise ErreurSocleCheck(f"{ou} : tampon doit citer des noms de « noms »")
    return Admis(
        module=module,
        noms=noms,
        module_admis=module_admis,
        cibles=cibles,
        dossiers=tuple(str(d) for d in dossiers),
        tampon=tampon,
        raison=_texte(entree, "raison", ou),
    )


def _heritage(entree: Mapping[str, object], origine: str) -> Heritage:
    classe = _texte(entree, "classe", f"{origine} [[heritage]]")
    ou = f"{origine} [[heritage]] {classe}"
    if not _MODULE.fullmatch(classe) or not classe.startswith("socle."):
        raise ErreurSocleCheck(f"{ou} : nom qualifié d'une classe du socle attendu")
    code = _texte(entree, "code", ou)
    if code not in _CODES_HERITAGE:
        raise ErreurSocleCheck(f"{ou} : code parmi {sorted(_CODES_HERITAGE)}")
    dossier = _texte(entree, "dossier", ou)
    if not dossier.startswith("app/") or not dossier.endswith("/"):
        raise ErreurSocleCheck(f"{ou} : dossier = « app/…/ »")
    return Heritage(
        classe=classe,
        dossier=dossier,
        code=code,
        figes=_noms(entree.get("figes"), f"{ou} : figes"),
        raison=_texte(entree, "raison", ou),
    )


def _dunders(table: Mapping[str, object], cle: str, origine: str) -> frozenset[str]:
    valeur = table.get(cle)
    ou = f"{origine} : [dunders.{cle}]"
    if not isinstance(valeur, dict):
        raise ErreurSocleCheck(f"{ou} attendue")
    for nom, raison in valeur.items():
        if not _DUNDER.fullmatch(nom) or not isinstance(raison, str) or not raison.strip():
            raise ErreurSocleCheck(f"{ou} : « {nom} » = raison, pour un nom « __x__ »")
    return frozenset(valeur)
