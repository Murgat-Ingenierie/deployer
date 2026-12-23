"""Liste blanche du code Python métier (configs/imports.toml, ARCHITECTURE.md §7.4) : S11.

Vaut pour app/**, les tests métier (tests/pages, tests/services, tests/depots), les données
fictives et les migrations. Contrôles, tous statiques :
- imports : seuls les modules et noms listés pour le fichier ; un module importé en entier ne
  s'emploie que par « x.nom », nom de la liste (jamais comme objet, jamais un sous-module) ;
- lecture d'un attribut par son nom, quelle que soit la syntaxe (x.nom, motif de classe
  « case C(nom=…) », hasattr, alias pydantic) : une seule règle. Noms « __x__ » : ni lus (sauf
  [dunders.lus]), ni définis (sauf [dunders.definis]), ni posés (sauf [dunders.affectes]), ni écrits
  dans un texte ; membres privés « x._y » : seulement sur self ou cls ; getattr, setattr, delattr,
  vars, dir refusés ; format() seulement sur un texte littéral sans « . » ni « [ » dans un champ ;
- un nom importé (ou son alias) n'est jamais modifié : ni « nom.attr = … », ni « nom[…] = … », ni
  del ; aucune modification par type(…) ou super() ;
- classes du socle : seules celles de [[heritage]] s'héritent, sans redéfinir les noms figés ni
  toucher à un membre privé ; aucune métaclasse ni argument de classe ;
- annotations écrites en texte (évaluées par FastAPI, pydantic et SQLAlchemy) et textes de
  relationship() : mêmes contrôles, sans appel ;
- fonctions et méthodes qui accepteraient un chemin de fichier : seulement avec un tampon BytesIO
  ou StringIO, et seulement en appel direct (jamais mises de côté : variable, argument, retour) ;
- sous-classe d'une classe de app/depots, app/modeles ou app/formulaires : mêmes règles
  [[heritage]] que dans son dossier, et rangée dans ce dossier ; toute classe de ces dossiers
  suit leurs règles, et une classe qui hérite du socle n'a pour autres bases que des classes qui
  en héritent (pas de mélange) ; dans ces dossiers, aucune classe ne définit de membre « _x » ;
  ailleurs dans app/, une classe ne définit aucun nom de l'intérieur du socle (PROTEGES_CONNUS,
  plus ceux lus dans socle/ de l'app, et tout nom qui commence par PREFIXES_PROTEGES) ;
- arguments dépliés : « f(**x) » jamais, « f(*x) » seulement vers une courte liste de fonctions
  sans règle sur leurs arguments ; noms de Python (builtins) jamais réaffectés, captures de
  « match » comprises (ruff A001 à A006 pour le reste) ; motif positionnel « case C(x) »
  seulement sur un type de base ou une classe de l'app ;
- méthodes qui appellent une autre méthode d'après un texte (pandas agg, apply, transform…) :
  une réduction de la liste, une fonction écrite ou nommée, jamais un texte calculé.
Les refus qui relèvent d'une règle plus précise gardent son code : S10 (requête brute), S12 (état
partagé), S14 (SQL hors dépôts).
"""

import ast
import builtins
import re
import string
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from .constats import Constat
from .liste_blanche import APP, DONNEES, MIGRATIONS, TESTS, Heritage, ListeBlanche, ModuleAdmis
from .messages import (
    COLONNE_HORS_LISTE,
    FORME_FICHIER_ENVOYE,
    REPONSE_DANS_UN_TEST,
    REQUETE_DANS_UN_DEPOT,
    constat,
    constat_forme,
    constat_propre,
)

# Paquets internes que chaque cible peut importer sans passer par la liste (leur code est contrôlé).
_INTERNES: dict[str, tuple[str, ...]] = {
    APP: ("app",),
    TESTS: ("app", "tests.pages", "tests.services", "tests.depots", "tests.donnees_fictives"),
    DONNEES: ("app", "tests.donnees_fictives"),
    MIGRATIONS: (),
}
_IMPORTS_BRUTS = frozenset({"Request", "HTTPConnection", "WebSocket", "Header", "Cookie"})
# Modules du réseau : dans un test, leur import n'a rien à voir avec socle.http.
_MODULES_RESEAU = frozenset({"httpx", "httpx2", "requests", "urllib", "urllib3", "http", "aiohttp"})
# Où vaut une entrée de imports.toml sans dossiers, pour le dire dans un message.
_LIEUX = {
    APP: "app/", TESTS: "les tests (tests/pages, tests/services, tests/depots)",
    DONNEES: "tests/donnees_fictives/", MIGRATIONS: "migrations/versions/",
}
# Types binaires de sqlalchemy : un fichier envoyé a sa forme du socle (D3).
_TYPES_BINAIRES = frozenset({"LargeBinary", "BLOB", "BINARY", "VARBINARY", "PickleType"})
_DUNDER = re.compile(r"__\w+__")
# Alias de type (_type_ecrit) : racines génériques de Python, et noms de classes en CamelCase.
_GENERIQUES_DE_PYTHON = frozenset({"list", "dict", "set", "frozenset", "tuple", "type"})
_TYPES_FONCTIONNELS = frozenset({"NamedTuple", "TypedDict"})
_NOM_DE_TYPE = re.compile(r"[A-Z](?:[a-z0-9]\w*)?")
# Racine d'un alias écrite par un nom inconnu : CamelCase d'au moins deux caractères (une
# majuscule seule, T ou X, n'est un type que si elle désigne un import ou une classe du fichier).
_NOM_DE_CLASSE = re.compile(r"[A-Z][a-z0-9]\w*")
# Attributs d'introspection sans « __ » : cadres, code, générateurs.
_INTROSPECTION = frozenset(
    {
        "f_globals", "f_locals", "f_back", "f_builtins", "f_code", "gi_frame", "gi_code",
        "cr_frame", "cr_code", "ag_frame", "ag_code", "tb_frame", "tb_next", "co_code",
        "co_consts", "func_globals", "gi_yieldfrom", "cr_await", "ag_await", "cr_origin",
        "f_trace", "co_names", "co_varnames", "co_freevars", "co_cellvars", "cell_contents",
    }
)
_TEXTE_INTERDIT = re.compile(r"__\w+__|\b(" + "|".join(sorted(_INTROSPECTION)) + r")\b")
# Champ de format qui lit un membre privé : "{0._session}".format(depot).
_FORMAT_PRIVE = re.compile(r"\{[^{}]*\._[A-Za-z0-9]")
# Méthodes publiques de namedtuple, nommées avec « _ » pour ne pas gêner les champs.
_PRIVES_PUBLICS = frozenset({"_replace", "_asdict", "_fields", "_make", "_field_defaults"})
_SOI = frozenset({"self", "cls"})
# Noms de Python (builtins, plus ceux que pose site) : jamais réaffectés dans le code métier.
BUILTINS = frozenset(n for n in dir(builtins) if not n.startswith("_")) | frozenset(
    {"exit", "quit", "help", "copyright", "credits", "license"}
)
# Seule exception, en paramètre seulement (def fiche(id: int) d'une route « /{id} ») : id() ne
# sert qu'au débogage, et aucune règle du socle ne s'appuie sur lui (ni « case id(…) », ni appel
# admis, ni « * ») ; ruff a la même exception (flake8-builtins.ignorelist), socle_check refuse
# encore « id » partout ailleurs (variable, boucle, import…).
PARAMETRES_BUILTINS_ADMIS = frozenset({"id"})
# Fonctions intégrées dont un argument est contrôlé (type à trois arguments, hasattr à nom
# littéral) : seulement en appel direct, jamais mises de côté (map, partial, alias).
_INTEGREES_APPEL_DIRECT = frozenset({"type", "hasattr"})
# « f(*x) » : admis seulement vers des fonctions dont les arguments positionnels ne sont soumis à
# aucune règle. « f(**x) » : jamais (chaque argument nommé s'écrit, pour être contrôlé).
_ETOILE_INTEGREES = frozenset({"zip", "max", "min"})
_ETOILE_IMPORTEES = frozenset(
    {"itertools.chain", "itertools.product", "sqlalchemy.and_", "sqlalchemy.or_"}
)
_ETOILE_METHODES = frozenset({"where", "order_by", "group_by", "having"})
_ETOILE_FORMES = (
    "zip(*…), max(*…), min(*…), chain(*…), product(*…), and_(*…), or_(*…), .where(*…), "
    ".order_by(*…), .group_by(*…), .having(*…)"
)
# Dans un test : la fixture s'écrit connecte(email, *roles), mais un appel ne
# déplie pas de rôles.
_ROLES_DANS_UN_TEST = (
    "Dans un test, les rôles se passent un par un (connecte(email, \"chef\", \"direction\")), ou "
    "en ensemble écrit pour une personne construite (Personne(email=email, "
    "roles_app=frozenset(roles), admin=False, _bruts=frozenset())) ; jamais f(*roles)."
)
# Fonctions intégrées qui exécutent du texte, touchent au système ou contournent les contrôles.
_INTEGREES_INTERDITES = frozenset(
    {
        "eval", "exec", "compile", "open", "globals", "locals", "getattr", "setattr", "delattr",
        "vars", "dir", "breakpoint", "input", "help", "exit", "quit",
    }
)
# Annotation écrite en texte : une expression de types, sans appel ni opérateur autre que « | ».
_NOEUDS_ANNOTATION = (
    ast.Expression, ast.Name, ast.Attribute, ast.Subscript, ast.Tuple, ast.List, ast.Constant,
    ast.BinOp, ast.BitOr, ast.Load,
)
_JOINTURES_MANUELLES = frozenset({"primaryjoin", "secondaryjoin"})
_TEXTE_RELATION = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?|[a-z, -]+")
# Chemin de fichier : arguments nommés qui l'acceptent, méthodes qui écrivent ou lisent un fichier.
_CLES_FICHIER = frozenset(
    {
        "filename", "path", "fp", "file", "filepath_or_buffer", "io", "path_or_buf",
        "excel_writer", "buf", "fichier", "fname",
    }
)
_METHODES_FICHIER = frozenset(
    {
        "save", "to_csv", "to_excel", "to_json", "to_html", "to_xml", "to_latex", "to_markdown",
        "to_string", "tofile", "savefig", "dump", "drawImage", "drawInlineImage",
    }
)
# Fonctions à tampon (imports.toml, tampon = […]) et méthodes de fichier : le fichier est le
# premier argument positionnel, un tampon ; les arguments nommés admis sont une liste blanche par
# fonction (un mot-clé inconnu peut nommer un chemin : path_or_buffer, image, stylesheet, fid…).
# Une fonction absente de cette table n'admet aucun argument nommé.
_PANDAS_ECRITURE = frozenset(
    {"sep", "na_rep", "float_format", "columns", "header", "index", "index_label", "encoding",
     "decimal", "date_format"}
)
_PANDAS_LECTURE = frozenset(
    {"sep", "delimiter", "header", "names", "index_col", "usecols", "dtype", "skiprows", "nrows",
     "na_values", "keep_default_na", "skip_blank_lines", "parse_dates", "date_format", "dayfirst",
     "thousands", "decimal", "quotechar", "encoding", "skipinitialspace", "true_values",
     "false_values", "sheet_name"}
)
_IMAGE = frozenset(
    {"x", "y", "width", "height", "mask", "preserveAspectRatio", "anchor", "anchorAtXY",
     "showBoundary"}
)
MOTS_CLES_TAMPON: dict[str, frozenset[str]] = {
    "load_workbook": frozenset({"read_only", "data_only", "keep_links", "rich_text"}),
    "Canvas": frozenset({"pagesize", "bottomup", "pageCompression", "invariant", "verbosity"}),
    "SimpleDocTemplate": frozenset(
        {"pagesize", "leftMargin", "rightMargin", "topMargin", "bottomMargin", "title", "author",
         "subject", "creator", "invariant", "pageCompression", "showBoundary", "allowSplitting"}
    ),
    "read_csv": _PANDAS_LECTURE - {"sheet_name"},
    "read_excel": _PANDAS_LECTURE - {"sep", "delimiter", "quotechar", "encoding", "dayfirst",
                                      "skip_blank_lines", "skipinitialspace"},
    "to_csv": _PANDAS_ECRITURE | {"quoting", "quotechar", "lineterminator"},
    "to_excel": _PANDAS_ECRITURE - {"sep", "encoding", "decimal", "date_format"}
    | {"sheet_name", "startrow", "startcol", "merge_cells", "freeze_panes"},
    "to_json": frozenset({"orient", "date_format", "double_precision", "force_ascii",
                          "date_unit", "lines", "index", "indent"}),
    "to_html": frozenset({"columns", "header", "index", "na_rep", "float_format", "decimal",
                          "border", "classes", "max_rows"}),
    "to_xml": frozenset({"index", "root_name", "row_name", "na_rep", "attr_cols", "elem_cols",
                         "encoding", "xml_declaration", "pretty_print"}),
    "to_latex": frozenset({"columns", "header", "index", "na_rep", "float_format", "caption",
                           "label", "position"}),
    "to_markdown": frozenset({"index"}),
    "to_string": frozenset({"columns", "header", "index", "na_rep", "float_format", "max_rows",
                            "max_cols", "justify"}),
    "drawImage": _IMAGE,
    "drawInlineImage": _IMAGE,
}
_METHODES_INTERDITES = frozenset(
    {
        "to_pickle", "to_parquet", "to_feather", "to_hdf", "to_sql", "to_stata", "to_orc",
        "to_clipboard", "read_pickle", "read_clipboard",
    }
)
# pandas et numpy : attributs refusés sur tout receveur, lus ou appelés. style (Styler :
# from_custom_template rend un fichier de l'app avec un Jinja hors bac à sable, to_html(chemin)),
# plot, hist, boxplot (tracés : backend= importe un module par son nom, savefig écrit un fichier),
# ctypes (adresse mémoire brute d'un tableau numpy).
ATTRIBUTS_PANDAS_REFUSES = frozenset(
    {"style", "plot", "hist", "boxplot", "ctypes", "from_custom_template", "plotting"}
)
# Méthodes « to_* » admises (pandas, numpy) : to_dict, to_list, to_numpy, et to_csv, to_excel vers
# un tampon ; plus les conversions de dates et de structures, calcul pur sans fichier ni gabarit
# (Series.dt.to_period, to_timestamp, Timestamp.to_pydatetime, to_datetime64, Timedelta.
# to_pytimedelta, Series.to_frame, Index.to_series, MultiIndex.to_flat_index). Toute autre
# « .to_x » est refusée sur un objet (to_html, to_json, to_latex, to_markdown, to_string, to_xml,
# to_typst, to_iceberg… : formats qui écrivent un fichier ou passent par un gabarit) ; une
# fonction de module de la liste blanche (pd.to_datetime) reste admise par la liste de son module.
TO_ADMIS = frozenset({"to_dict", "to_list", "to_numpy", "to_csv", "to_excel"})
TO_CONVERSIONS = frozenset(
    {"to_period", "to_timestamp", "to_pydatetime", "to_datetime64", "to_pytimedelta", "to_frame",
     "to_series", "to_flat_index"}
)
# Méthodes « to_ » de Decimal (montants) : calcul pur, admises aussi.
_TO_DECIMAL = frozenset(
    {"to_integral", "to_integral_value", "to_integral_exact", "to_eng_string"}
)
# Méthodes qui évaluent un texte comme du code (pandas eval et query lisent des attributs par
# leur nom, « @x.__class__ ») : refusées sous toute forme.
_METHODES_EVALUEES = frozenset({"eval", "query"})
# Méthodes qui appellent une méthode de l'objet d'après un texte (pandas : getattr(tableau, nom),
# donc to_csv, to_pickle, query…) : le texte est une réduction de cette liste ; une fonction
# s'écrit (lambda) ou se nomme (def du fichier, fonction importée d'une bibliothèque, builtin).
_METHODES_PAR_NOM = frozenset({"apply", "agg", "aggregate", "transform", "pipe", "map", "applymap"})
_FONCTIONS_PAR_NOM = frozenset({"func", "aggfunc", "arg"})  # mots-clés qui portent la fonction
# pivot_table : aggfunc s'écrit en mot-clé (contrôlé) ; arguments positionnels au plus : 3 pour la
# méthode (values, index, columns), 4 pour pd.pivot_table (data en plus).
_PIVOT_POSITIONNELS = {"methode": 3, "fonction": 4}
_MOTS_CLES_SANS_FONCTION = frozenset(
    {"axis", "raw", "result_type", "na_action", "args", "by_row", "convert_dtype", "dropna"}
)
REDUCTIONS = frozenset(
    {"sum", "mean", "min", "max", "count", "median", "std", "first", "last", "nunique"}
)
_TAMPONS = frozenset({"BytesIO", "StringIO"})
# Noms qui ne s'emploient qu'en appel direct, « x.nom(…) » : mis de côté (variable, argument,
# partial, retour, motif de classe), ils échapperaient aux contrôles de l'appel.
# Méthodes qui choisissent une méthode par un texte (agg, apply…) et pivot_table : mises de côté
# (variable, map, starmap, partial, retour), leur argument ne serait plus contrôlé.
_APPEL_DIRECT_SEUL = (
    _METHODES_FICHIER | _METHODES_INTERDITES | _METHODES_PAR_NOM
    | frozenset({"format", "format_map", "pivot_table"})
)
# Fonctions de module (pd.pivot_table, from pandas import pivot_table) : appel direct seulement.
_FONCTIONS_APPEL_DIRECT = frozenset({"pivot_table"})
# Lus dans un gabarit (x.nom, x["nom"]) : refusés comme en Python (regles_gabarits).
ATTRIBUTS_REFUSES = (
    _INTROSPECTION | _METHODES_EVALUEES | _METHODES_FICHIER | _METHODES_INTERDITES
    | ATTRIBUTS_PANDAS_REFUSES | frozenset({"mro", "format", "format_map"})
)
# pydantic : construction d'un formulaire par un dictionnaire, seulement sur une classe Formulaire
# de l'app (FormDemande.model_validate({…})) ; model_construct (sans validation) jamais.
_VALIDATIONS = frozenset({"model_validate", "model_validate_json", "model_validate_strings"})
_SANS_VALIDATION = frozenset({"model_construct"})
# Membres « _x » des classes du socle qu'une classe de l'app pourrait croiser (héritage, objet
# passé) : une classe de l'app ne définit aucun de ces noms. Lus dans socle/ de l'app quand il est
# là (regles_python.noms_proteges_du_socle) ; cette liste sert à défaut et s'y ajoute.
PROTEGES_CONNUS = frozenset(
    {
        "_bruts", "_compter", "_conclure", "_fabrique", "_fils_de_validation", "_limiteur",
        "_moi", "_moteur", "_personne", "_portee", "_portee_du_modele", "_preparer", "_refus",
        "_restreindre", "_session", "_verifier_requete", "_voit_tout",
    }
)
PREFIXES_PROTEGES = ("_sa_", "_abc_", "_pydantic", "_portee", "_session", "_socle")
# Motif positionnel « case C(x) » : il lit les attributs de C.__match_args__, que la classe choisit
# (une dataclass y met aussi ses champs privés). Admis seulement sur les types de base, où il
# désigne l'objet lui-même.
_CLASSES_A_MOTIF = frozenset(
    {"bool", "bytearray", "bytes", "dict", "float", "frozenset", "int", "list", "set", "str",
     "tuple"}
)
# pydantic : noms d'attributs lus ou écrits par un formulaire.
_ALIAS = frozenset({"alias", "validation_alias", "serialization_alias"})
_NOM_ALIAS = re.compile(r"[a-z][a-z0-9_]*")
# Attributs posés par le socle (noms figés de [[heritage]] et réglages d'un dépôt) : jamais
# affectés ni supprimés hors de la déclaration de la classe.
_REGLAGES_DE_DEPOT = frozenset({"modele", "voir_tout", "ecrire_commun"})
FORMULAIRE = "socle.formulaires.Formulaire"


@dataclass(frozen=True, slots=True)
class _Lien:
    """Ce qu'un nom local désigne après un import (ou un alias de nom importé)."""

    module: str
    nom: str | None  # None : le module lui-même
    interne: bool
    admis: ModuleAdmis | None  # module externe employé par « x.nom » : noms lisibles

    @property
    def qualifie(self) -> str:
        return f"{self.module}.{self.nom}" if self.nom else self.module


CLASSE, FONCTION = "classe", "fonction"
# Module de l'app (app.services.x) → noms qu'il définit au niveau du module (def, class), liés une
# seule fois : nom → CLASSE ou FONCTION.
DefinitionsDe = Callable[[str], dict[str, str]]


def controler(
    chemin: str,
    cible: str,
    arbre: ast.Module,
    liste: ListeBlanche,
    docstrings: frozenset[int],
    definitions_de: DefinitionsDe | None = None,
    proteges: frozenset[str] = PROTEGES_CONNUS,
) -> Iterator[Constat]:
    controle = _Controle(chemin, cible, arbre, liste, docstrings, definitions_de)
    controle.proteges = proteges | PROTEGES_CONNUS
    yield from controle.constats()


class _Controle:
    def __init__(
        self,
        chemin: str,
        cible: str,
        arbre: ast.Module,
        liste: ListeBlanche,
        docstrings: frozenset[int],
        definitions_de: DefinitionsDe | None = None,
    ) -> None:
        self.proteges = PROTEGES_CONNUS
        self.chemin = chemin
        self.cible = cible
        self.arbre = arbre
        self.liste = liste
        self.docstrings = docstrings
        self.definitions_de = definitions_de
        self.modules = liste.modules(chemin, cible)
        self.liens: dict[str, _Lien] = {}
        self.parents: dict[int, ast.AST] = {}
        # Tampons, portée par portée : id(portée) → noms tampons ; id(nœud) → sa portée ;
        # id(portée) → portée qui résout ses noms libres (None pour le module).
        self.tampons: dict[int, frozenset[str]] = {}
        self.lies: dict[int, frozenset[str]] = {}
        self.portee_de: dict[int, ast.AST] = {}
        self.englobante: dict[int, ast.AST | None] = {}
        self.liaisons = compter_liaisons(arbre)
        self.importes: dict[str, tuple[str, str]] = {}  # from m import n [as x] : x → (m, n)
        self.classes_locales = frozenset(
            n.name for n in arbre.body if isinstance(n, ast.ClassDef)
        )
        self.fonctions_locales = frozenset(
            n.name for n in ast.walk(arbre) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        )
        self.classes_a_motif = classes_sans_motif_etranger(arbre)

    def constat(self, code: str, noeud: ast.AST | int, detail: str) -> Constat:
        ligne = noeud if isinstance(noeud, int) else getattr(noeud, "lineno", 0)
        return constat(code, self.chemin, ligne, detail)

    def forme(self, code: str, noeud: ast.AST | int, detail: str) -> Constat:
        """Constat dont le détail donne déjà la forme admise, sans rapport avec un import : le
        remède général de la règle (liste blanche des modules) n'y est pas ajouté."""
        ligne = noeud if isinstance(noeud, int) else getattr(noeud, "lineno", 0)
        return constat_forme(code, self.chemin, ligne, detail)

    def constats(self) -> Iterator[Constat]:
        yield from self._imports()
        self._alias()
        self._noter_parents(self.arbre)
        self._noter_tampons()
        for noeud in ast.walk(self.arbre):
            yield from self._noeud(noeud, getattr(noeud, "lineno", 0))
        yield from self._builtins_reaffectes()
        yield from self._classes()
        yield from self._annotations()

    # --- Imports ----------------------------------------------------------------------------

    def _imports(self) -> Iterator[Constat]:
        for noeud in ast.walk(self.arbre):
            if isinstance(noeud, ast.Import):
                for alias in noeud.names:
                    yield from self._import(noeud, alias)
            elif isinstance(noeud, ast.ImportFrom):
                module = self._absolu(noeud)
                if module is None:
                    yield self.constat("S11", noeud, "Import relatif qui sort du paquet refusé.")
                    continue
                for alias in noeud.names:
                    yield from self._import_de(noeud, module, alias)

    def _absolu(self, noeud: ast.ImportFrom) -> str | None:
        if noeud.level == 0:
            return noeud.module
        paquet = self.chemin.split("/")[:-1]
        if self.cible == MIGRATIONS or noeud.level > len(paquet):
            return None
        base = paquet[: len(paquet) - noeud.level + 1]
        return ".".join([*base, *([noeud.module] if noeud.module else [])])

    def _interne(self, module: str) -> bool:
        return any(module == r or module.startswith(r + ".") for r in _INTERNES[self.cible])

    def _import(self, noeud: ast.Import, alias: ast.alias) -> Iterator[Constat]:
        module = alias.name
        local = alias.asname or module.split(".")[0]
        if "." in module and alias.asname is None:
            detail = f"« import {module} » : écris « from {module.rsplit('.', 1)[0]} import … »."
            yield self.constat("S11", noeud, detail)
        if self._interne(module):
            self.liens[local] = _Lien(module, None, True, None)
            return
        admis = self.modules.get(module)
        if admis is None or not admis.module_admis:
            yield self._refus(noeud, module, None)
        self.liens[local] = _Lien(module, None, False, admis)

    def _import_de(self, noeud: ast.ImportFrom, module: str, alias: ast.alias) -> Iterator[Constat]:
        nom = alias.name
        local = alias.asname or nom
        if nom == "*":
            detail = f"« from {module} import * » refusé : nomme chaque nom."
            yield self.constat("S11", noeud, detail)
            return
        self.importes[local] = (module, nom)
        if self._interne(module):
            self.liens[local] = _Lien(module, nom, True, None)
            return
        admis = self.modules.get(module)
        if admis is None or nom not in admis.noms:
            yield self._refus(noeud, module, nom)
        # « from alembic import op » : un module de la liste, employé par « op.nom ».
        sous_module = self.modules.get(f"{module}.{nom}")
        self.liens[local] = _Lien(module, nom, False, sous_module)

    def _refus(self, noeud: ast.AST, module: str, nom: str | None) -> Constat:
        quoi = f"{module}.{nom}" if nom else module
        detail = (
            f"Import de « {quoi} » refusé ici : hors de la liste blanche du socle "
            f"(configs/imports.toml) pour {self.chemin}."
        )
        if nom in _IMPORTS_BRUTS:
            return self.constat("S10", noeud, detail)
        racine = module.split(".", 1)[0]
        if racine in _MODULES_RESEAU and self.cible == TESTS:
            return self.forme("S11", noeud, f"{detail} {REPONSE_DANS_UN_TEST}")
        ailleurs = self._ailleurs(module, nom)
        if racine == "sqlalchemy" and self.cible == APP:
            return self._refus_sqlalchemy(noeud, module, nom, f"{detail} {ailleurs}".strip())
        if ailleurs:
            return self.forme("S11", noeud, f"{detail} {ailleurs}")
        return self.constat("S11", noeud, detail)

    def _ailleurs(self, module: str, nom: str | None) -> str:
        """Où s'importe un nom refusé : d'un autre module du
        même paquet, admis pour ce fichier (Interdit de socle.identite et non de socle.erreurs,
        Mapped de sqlalchemy.orm), ou de ce module, dans d'autres dossiers (lire_envoi :
        app/pages/). Texte vide sinon."""
        if nom is None:
            return ""
        paquet = module.split(".", 1)[0]
        autres = sorted(
            m for m, admis in self.modules.items()
            if m != module and m.split(".", 1)[0] == paquet and nom in admis.noms
        )
        if autres:
            return f"« {nom} » s'importe de {autres[0]} : from {autres[0]} import {nom}."
        lieux: list[str] = []
        for entree in self.liste.admis:
            if entree.module == module and nom in entree.noms:
                for lieu in entree.dossiers or tuple(_LIEUX[c] for c in sorted(entree.cibles)):
                    if lieu not in lieux:
                        lieux.append(lieu)
        if lieux:
            return f"« {nom} » de {module} n'est admis que dans {', '.join(lieux)}."
        return ""

    def _refus_sqlalchemy(
        self, noeud: ast.AST, module: str, nom: str | None, detail: str
    ) -> Constat:
        """Import de sqlalchemy refusé dans app/ : S14. Dans un modèle, un type de colonne hors
        liste a son message (D3) ; dans un modèle ou un dépôt, « import sqlalchemy as sa »
        reçoit les noms admis à importer un par un ; dans un dépôt, le message dit
        qu'une requête part de self.requete() et comment partager une condition,
        au lieu du remède général (« écris la requête dans un dépôt »)."""
        ligne = getattr(noeud, "lineno", 0)
        modele = self.chemin.startswith("app/modeles/")
        depot = self.chemin.startswith("app/depots/")
        if nom is None and (modele or depot):
            formes = " ; ".join(
                f"from {m} import {', '.join(sorted(admis.noms))}"
                for m, admis in sorted(self.modules.items())
                if m.split(".", 1)[0] == "sqlalchemy" and admis.noms
            )
            qui = "un modèle" if modele else "un dépôt"
            detail = (
                f"Import de « {module} » refusé dans {self.chemin} : {qui} importe ses noms un "
                f"par un, parmi ceux admis ici : {formes or 'aucun'}."
            )
            message = COLONNE_HORS_LISTE if modele else REQUETE_DANS_UN_DEPOT
            return constat_propre("S14", self.chemin, ligne, detail, message)
        if modele:
            if nom and nom[:1].isupper() and " s'importe de " not in detail:
                return self._type_de_colonne(ligne, f"{module}.{nom}", nom, importe=True)
            return constat_propre("S14", self.chemin, ligne, detail, COLONNE_HORS_LISTE)
        if depot:
            return constat_propre("S14", self.chemin, ligne, detail, REQUETE_DANS_UN_DEPOT)
        return self.constat("S14", noeud, detail)

    def _type_de_colonne(self, ligne: int, quoi: str, nom: str, *, importe: bool) -> Constat:
        """Type de colonne hors liste dans un modèle (D3) : le message donne les types admis et,
        pour un type binaire, la forme du socle pour un fichier envoyé. Importé (from sqlalchemy
        import LargeBinary) ou lu sur le module (sa.LargeBinary)."""
        admis = self.modules.get("sqlalchemy")
        noms = sorted(n for n in (admis.noms if admis else ()) if n[:1].isupper())
        debut = f"Import de « {quoi} » refusé" if importe else f"« {quoi} » refusé"
        detail = (
            f"{debut} dans {self.chemin} : type de colonne hors liste ; noms de sqlalchemy "
            f"admis dans un modèle : {', '.join(noms)}."
        )
        if nom in _TYPES_BINAIRES:
            detail += f" {FORME_FICHIER_ENVOYE[:1].upper()}{FORME_FICHIER_ENVOYE[1:]}."
        return constat_propre("S14", self.chemin, ligne, detail, COLONNE_HORS_LISTE)

    def _alias(self) -> None:
        """Un nom qui peut désigner un nom importé devient intouchable : x = Nom, x = Nom.attr,
        x = [Nom][0], x = A if c else B, for x in (Nom,), with Nom as x, x := Nom, et toute
        capture d'un motif « match Nom: case x » ou « case C(a=x) ». Un appel coupe la chaîne
        (Nom(…) est une instance) : f(Nom) qui rendrait Nom n'est pas suivi. « x = module.nom »
        lie x au nom lui-même (module, nom), pour que ses règles (tampon) le suivent."""
        for _ in range(3):
            for noeud in ast.walk(self.arbre):
                for valeur, cibles in _affectations(noeud):
                    lien = self._lien_de_valeur(valeur)
                    if lien is None:
                        continue
                    for cible in cibles:
                        for nom in _noms_cibles(cible):
                            if nom not in self.liens:
                                self.liens[nom] = _Lien(lien.module, lien.nom, lien.interne, None)

    def _lien_de_valeur(self, valeur: ast.expr) -> _Lien | None:
        if isinstance(valeur, ast.Attribute) and isinstance(valeur.value, ast.Name):
            module = self.liens.get(valeur.value.id)
            if module is not None and module.nom is None:
                return _Lien(module.module, valeur.attr, module.interne, None)
            if module is not None and module.interne:  # from app.depots import demandes
                return _Lien(module.qualifie, valeur.attr, True, None)
        return next((self.liens[n] for n in _noms_designes(valeur) if n in self.liens), None)

    # --- Parcours ---------------------------------------------------------------------------

    def _noter_parents(self, arbre: ast.AST) -> None:
        for parent in ast.walk(arbre):
            for enfant in ast.iter_child_nodes(parent):
                self.parents[id(enfant)] = parent

    def _noter_tampons(self) -> None:
        """Portée par portée (module, fonction, lambda, classe ; une compréhension compte dans
        la portée qui l'écrit) : un nom est un tampon dans une portée si toutes ses liaisons y
        sont « x = BytesIO(…) », « x: BytesIO = BytesIO(…) » ou « with BytesIO() as x ». Un
        paramètre, une cible de for ou de compréhension, un :=, un except … as, une capture de
        match, un import, un def, un global ou un del font du nom un autre objet. Un nom libre
        se résout dans les fonctions englobantes (jamais dans le corps d'une classe), puis dans
        le module, comme en Python."""
        pile: list[tuple[ast.AST, ast.AST | None]] = [(self.arbre, None)]
        while pile:
            portee, englobante = pile.pop()
            self.englobante[id(portee)] = englobante
            liaisons: dict[str, list[bool]] = {}
            # Les noms libres d'une portée imbriquée se résolvent ici, sauf dans une classe.
            resolveur = englobante if isinstance(portee, ast.ClassDef) else portee
            for noeud, interne in _noeuds_de_la_portee(portee):
                self.portee_de[id(noeud)] = portee
                if interne is not None:
                    pile.append((interne, resolveur))
                for nom, tampon in self._liaisons_du_noeud(noeud):
                    liaisons.setdefault(nom, []).append(tampon)
            self.lies[id(portee)] = frozenset(liaisons)
            self.tampons[id(portee)] = frozenset(n for n, v in liaisons.items() if all(v))

    def _liaisons_du_noeud(self, noeud: ast.AST) -> list[tuple[str, bool]]:
        """(nom, lié à un tampon neuf) pour chaque nom que l'instruction lie : les cibles sont
        lues ici, par leur instruction (jamais par le nœud Name lui-même)."""
        neuf = False
        cibles: list[ast.expr]
        if isinstance(noeud, ast.Assign | ast.AnnAssign):
            if noeud.value is None:
                return []
            cibles = list(noeud.targets) if isinstance(noeud, ast.Assign) else [noeud.target]
            neuf = self._tampon_neuf(noeud.value)
        elif isinstance(noeud, ast.withitem):
            if noeud.optional_vars is None:
                return []
            cibles = [noeud.optional_vars]
            neuf = self._tampon_neuf(noeud.context_expr)
        elif isinstance(noeud, ast.AugAssign | ast.NamedExpr | ast.TypeAlias):
            cibles = [noeud.target] if not isinstance(noeud, ast.TypeAlias) else [noeud.name]
        elif isinstance(noeud, ast.For | ast.AsyncFor | ast.comprehension):
            cibles = [noeud.target]
        elif isinstance(noeud, ast.Delete):
            cibles = list(noeud.targets)
        elif isinstance(noeud, ast.Name):
            return []  # cible déjà lue par son instruction
        else:
            return [(nom, False) for nom in _noms_lies(noeud)]
        return [
            (nom, neuf and isinstance(cible, ast.Name))
            for cible in cibles
            for nom in _noms_cibles(cible)
        ]

    def _tampon_neuf(self, valeur: ast.expr) -> bool:
        if not isinstance(valeur, ast.Call):
            return False
        lien = self._lien_appele(valeur.func)
        return lien is not None and lien.module == "io" and lien.nom in _TAMPONS

    def _est_tampon(self, valeur: ast.expr) -> bool:
        """Tampon neuf (BytesIO()) ou nom qui, dans la portée où il est lu, désigne un tampon."""
        if not isinstance(valeur, ast.Name):
            return self._tampon_neuf(valeur)
        portee: ast.AST | None = self.portee_de.get(id(valeur))
        while portee is not None:
            if valeur.id in self.lies.get(id(portee), frozenset()):
                return valeur.id in self.tampons.get(id(portee), frozenset())
            portee = self.englobante.get(id(portee))
        return False

    def _lien_appele(self, fonction: ast.expr) -> _Lien | None:
        """Lien d'un nom importé appelé directement (Nom(…)) ou par son module (m.Nom(…))."""
        if isinstance(fonction, ast.Name):
            return self.liens.get(fonction.id)
        if isinstance(fonction, ast.Attribute) and isinstance(fonction.value, ast.Name):
            module = self.liens.get(fonction.value.id)
            if module is not None and module.nom is None:
                return _Lien(module.module, fonction.attr, module.interne, None)
        return None

    def _noeud(self, noeud: ast.AST, ligne: int) -> Iterator[Constat]:
        if isinstance(noeud, ast.Name):
            yield from self._nom(noeud, ligne)
        elif isinstance(noeud, ast.Attribute):
            yield from self._attribut(noeud, ligne)
        elif isinstance(noeud, ast.Constant) and isinstance(noeud.value, str | bytes):
            yield from self._texte(noeud, ligne)
        elif isinstance(noeud, ast.Call):
            yield from self._appel(noeud, ligne)
        elif isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
            yield from self._definition(noeud)
        elif isinstance(noeud, ast.ClassDef) and noeud.keywords:
            detail = f"Classe « {noeud.name} » : métaclasse ou argument de classe refusé."
            yield self.constat("S11", noeud, detail)
        elif isinstance(noeud, ast.Subscript) and self.cible == APP:
            yield from self._indice(noeud, ligne)
        elif isinstance(noeud, ast.keyword) and noeud.arg and self._argument_refuse(noeud.arg):
            detail = (
                f"Argument « {noeud.arg}= » refusé : un nom « _x » ou « __x__ » touche à "
                "l'intérieur d'un objet."
            )
            yield self.constat("S11", ligne, detail)
        elif isinstance(noeud, ast.MatchClass):
            yield from self._motif_de_classe(noeud, ligne)
        if isinstance(noeud, ast.Assign | ast.AugAssign | ast.AnnAssign | ast.Delete):
            yield from self._modifications(noeud)
        elif isinstance(noeud, ast.For | ast.AsyncFor | ast.comprehension):
            yield from self._modification(noeud.target, noeud.target)
        elif isinstance(noeud, ast.withitem) and noeud.optional_vars is not None:
            yield from self._modification(noeud.optional_vars, noeud.context_expr)

    def _argument_refuse(self, nom: str) -> bool:
        """« f(__x__=…) » partout ; « f(_x=…) » hors des tests métier, qui construisent des objets
        du socle pour l'essai (Personne(…, _bruts=frozenset()))."""
        if _DUNDER.fullmatch(nom):
            return True
        return nom.startswith("_") and self.cible != TESTS

    def _nom(self, noeud: ast.Name, ligne: int) -> Iterator[Constat]:
        if _DUNDER.fullmatch(noeud.id):
            pose = isinstance(noeud.ctx, ast.Store) and noeud.id in self.liste.dunders_affectes
            if not pose:
                yield self.constat("S11", ligne, f"Nom « {noeud.id} » refusé (introspection).")
            return
        lien = self.liens.get(noeud.id)
        if lien is None and noeud.id in _INTEGREES_INTERDITES:
            detail = f"« {noeud.id} » interdit (code dynamique, système ou introspection)."
            yield self.constat("S11", ligne, detail)
        if (
            lien is None
            and noeud.id in _INTEGREES_APPEL_DIRECT
            and isinstance(noeud.ctx, ast.Load)
            and not self._appele(noeud)
            and not self._annotation_type(noeud)
        ):
            detail = (
                f"« {noeud.id} » ne s'emploie qu'en appel direct (« {noeud.id}(x) ») : mis de "
                "côté (variable, map, partial, argument), il échapperait aux contrôles de l'appel."
            )
            yield self.forme("S11", ligne, detail)
        if (
            lien is not None
            and isinstance(noeud.ctx, ast.Load)
            and (self._a_tampon(lien) or lien.nom in _FONCTIONS_APPEL_DIRECT)
            and not self._appele(noeud)
        ):
            yield self.forme("S11", ligne, _mis_de_cote(noeud.id))
        # Module importé en entier (ou « from alembic import op ») : « x.nom » de la liste.
        if lien is None or lien.interne or lien.admis is None:
            return
        parent = self.parents.get(id(noeud))
        if not isinstance(parent, ast.Attribute) or parent.value is not noeud:
            detail = (
                f"Module « {lien.module} » employé comme objet (« {noeud.id} ») : écris "
                f"« {noeud.id}.nom » avec un nom de la liste blanche."
            )
            yield self.constat("S11", ligne, detail)
        elif parent.attr not in lien.admis.noms:
            quoi = f"{lien.qualifie}.{parent.attr}"
            sqlalchemy = lien.module.startswith("sqlalchemy") and self.cible == APP
            if sqlalchemy and self.chemin.startswith("app/modeles/") and parent.attr[:1].isupper():
                yield self._type_de_colonne(ligne, quoi, parent.attr, importe=False)
                return
            detail = f"« {quoi} » hors de la liste blanche (configs/imports.toml)."
            yield self.constat("S14" if sqlalchemy else "S11", ligne, detail)

    def _attribut(self, noeud: ast.Attribute, ligne: int) -> Iterator[Constat]:
        soi = isinstance(noeud.value, ast.Name) and noeud.value.id in _SOI
        appele = self._appele(noeud)
        tampon = self._tampon_de_module(noeud)
        if (tampon or (tampon is False and noeud.attr in _FONCTIONS_APPEL_DIRECT)) and not appele:
            yield self.forme("S11", ligne, _mis_de_cote(ast.unparse(noeud)))
        if tampon is None:  # attribut d'un objet (pas d'un module de la liste blanche)
            yield from self._attribut_pandas(noeud.attr, ligne)
        # Attribut d'un module : sa liste blanche s'applique (_nom) ; d'un objet : la règle des
        # méthodes à appel direct.
        yield from self._lecture(
            noeud.attr, ligne, soi=soi, sur_super=_est_super(noeud.value),
            appele=appele or tampon is not None,
        )

    def _attribut_pandas(self, nom: str, ligne: int) -> Iterator[Constat]:
        """pandas, numpy : style, plot, hist, boxplot, ctypes… et « .to_x » hors TO_ADMIS, sur
        tout receveur (le type n'est pas connu : une méthode de l'app de ce nom est refusée
        aussi)."""
        if nom in ATTRIBUTS_PANDAS_REFUSES:
            detail = (
                f"« .{nom} » refusé : mise en forme par gabarit, tracé ou mémoire brute "
                "(pandas, numpy) ; produis le tableau dans un gabarit de app/templates, ou un "
                "classeur Excel dans un tampon (to_excel(BytesIO()))."
            )
            yield self.forme("S11", ligne, detail)
        elif nom.startswith("to_") and nom not in TO_ADMIS | TO_CONVERSIONS | _TO_DECIMAL:
            detail = (
                f"« .{nom} » refusé : seules {', '.join(sorted(TO_ADMIS))} sont admises (to_csv "
                "et to_excel vers un tampon BytesIO ou StringIO), plus les conversions "
                f"{', '.join(sorted(TO_CONVERSIONS))} et to_integral_value et voisines de "
                "Decimal. Autres formes : un texte par str(x), f\"{x}\" ou "
                "serie.dt.strftime(\"%Y-%m\") ; un tableau HTML par to_dict(\"records\") rendu "
                "dans un gabarit ; un fichier par to_csv ou to_excel vers un tampon. Pour une "
                "méthode de l'app, choisis un nom sans « to_ » (en_ligne, vers_texte…)."
            )
            yield self.forme("S11", ligne, detail)

    def _appele(self, noeud: ast.expr) -> bool:
        parent = self.parents.get(id(noeud))
        return isinstance(parent, ast.Call) and parent.func is noeud

    def _annotation_type(self, noeud: ast.Name) -> bool:
        """« type[X] » : le nom type employé dans une annotation."""
        parent = self.parents.get(id(noeud))
        return noeud.id == "type" and isinstance(parent, ast.Subscript) and parent.value is noeud

    def _tampon_de_module(self, noeud: ast.Attribute) -> bool | None:
        """« module.nom » où nom est une fonction à tampon : True ; autre attribut de module :
        False ; attribut d'un objet : None."""
        if not isinstance(noeud.value, ast.Name):
            return None
        module = self.liens.get(noeud.value.id)
        if module is None or module.nom is not None:
            return None
        return self._a_tampon(_Lien(module.module, noeud.attr, module.interne, None))

    def _lecture(
        self, nom: str, ligne: int, *, soi: bool = False, sur_super: bool = False,
        appele: bool = True,
    ) -> Iterator[Constat]:
        """Lecture d'un attribut par son nom, quelle que soit la syntaxe (x.nom, motif de classe,
        hasattr, alias pydantic) : une seule règle."""
        if _DUNDER.fullmatch(nom):
            appel_parent = sur_super and nom in self.liste.dunders_definis
            if nom not in self.liste.dunders_lus and not appel_parent:
                yield self.constat("S11", ligne, f"Introspection « .{nom} » interdite.")
        elif nom in _INTROSPECTION:
            yield self.constat("S11", ligne, f"Introspection « .{nom} » interdite.")
        elif nom in _METHODES_EVALUEES:
            detail = (
                f"« .{nom} » refusé : évalue un texte comme du code ou du SQL ; écris le calcul "
                "ou le filtre en Python."
            )
            yield self.constat("S11", ligne, detail)
        elif nom.startswith("_") and nom not in _PRIVES_PUBLICS and not soi:
            detail = (
                f"« .{nom} » : membre privé d'un autre objet (du socle ou d'une "
                "bibliothèque) ; passe par ses noms publics."
            )
            yield self.constat("S11", ligne, detail)
        elif nom in _APPEL_DIRECT_SEUL and not appele:
            yield self.forme("S11", ligne, _mis_de_cote(f".{nom}"))

    def _motif_de_classe(self, noeud: ast.MatchClass, ligne: int) -> Iterator[Constat]:
        """« case C(nom=x) » lit l'attribut « nom » (mêmes contrôles que « objet.nom », et la
        valeur est mise de côté) ; « case C(x, …) » lit les attributs de C.__match_args__."""
        for nom in noeud.kwd_attrs:
            yield from self._lecture(nom, ligne, appele=False)
        if noeud.patterns and not self._classe_a_motif(noeud.cls):
            detail = (
                "Motif positionnel « case C(x, …) » refusé : il lit les attributs que la classe "
                "choisit (__match_args__). Admis seulement sur un type de base jamais réaffecté "
                "(str, int…) ou sur une classe de l'app, définie dans le fichier ou importée de "
                "app.* par son nom ; ailleurs, nomme les champs : « case C(champ=x) »."
            )
            yield self.forme("S11", ligne, detail)

    def _classe_a_motif(self, classe: ast.expr) -> bool:
        """Nom lié une seule fois : type de base jamais réaffecté, classe définie au niveau du
        module, ou classe importée (from app.x import C) que son module définit."""
        if not isinstance(classe, ast.Name):
            return False
        nom = classe.id
        if nom in _CLASSES_A_MOTIF:
            return self.liaisons[nom] == 0
        if self.liaisons[nom] != 1:
            return False
        return nom in self.classes_a_motif or self._definition_importee(nom) == CLASSE

    def _definition_importee(self, nom: str) -> str | None:
        """CLASSE ou FONCTION pour un nom importé de app.* (from app.x import nom), lié une seule
        fois ici, que son module définit lui-même ; None sinon."""
        origine = self.importes.get(nom)
        if origine is None or self.definitions_de is None or self.liaisons[nom] != 1:
            return None
        module, nom_d_origine = origine
        if module != "app" and not module.startswith("app."):
            return None
        return self.definitions_de(module).get(nom_d_origine)

    def _texte(self, noeud: ast.Constant, ligne: int) -> Iterator[Constat]:
        if id(noeud) in self.docstrings:
            return
        valeur = noeud.value
        texte = valeur.decode("latin-1") if isinstance(valeur, bytes) else str(valeur)
        prive = _FORMAT_PRIVE.search(texte)
        if prive:
            detail = f"Texte « {prive.group()}… » refusé : un format qui lit un membre privé."
            yield self.constat("S11", ligne, detail)
        if texte == "from_attributes":
            detail = "Texte « from_attributes » refusé : un formulaire ne lit pas un objet."
            yield self.forme("S11", ligne, detail)
        trouve = _TEXTE_INTERDIT.search(texte)
        if trouve:
            detail = (
                f"Texte « {trouve.group()} » refusé : un nom d'introspection dans une chaîne "
                "(format, type(…), annotation) contourne les contrôles."
            )
            yield self.constat("S11", ligne, detail)

    def _appel(self, noeud: ast.Call, ligne: int) -> Iterator[Constat]:
        fonction = noeud.func
        if isinstance(fonction, ast.Name) and fonction.id == "type" and len(noeud.args) > 1:
            detail = "type(nom, bases, attributs) refusé : écris la classe."
            yield self.forme("S11", ligne, detail)
        lien = self._lien_appele(fonction)
        tampon = lien is not None and self._a_tampon(lien)
        methode = isinstance(fonction, ast.Attribute) and lien is None
        nom = fonction.attr if isinstance(fonction, ast.Attribute) else ""
        if methode and nom in _METHODES_INTERDITES:
            yield self.constat("S11", ligne, f"« .{nom}( » refusé : lit ou écrit hors de la base.")
        if tampon or (methode and nom in _METHODES_FICHIER):
            yield from self._exiger_tampon(noeud, ligne, lien.nom if tampon and lien else nom)
        yield from self._deplies(noeud, ligne)
        yield from self._appel_par_nom(noeud, ligne, nom if methode else "")
        yield from self._pivot(noeud, ligne, lien)
        if self.cible == APP:
            yield from self._super_et_validation(noeud, ligne)
        if lien is not None and lien.qualifie == "sqlalchemy.orm.relationship":
            yield from self._relation(noeud, ligne)
        if isinstance(fonction, ast.Attribute) and fonction.attr in {"format", "format_map"}:
            yield from self._format(fonction.value, ligne)
        if isinstance(fonction, ast.Name) and fonction.id == "hasattr" and lien is None:
            yield from self._hasattr(noeud, ligne)
        yield from self._pydantic(noeud, ligne)

    def _format(self, modele: ast.expr, ligne: int) -> Iterator[Constat]:
        """« modele.format(x) » lit les attributs nommés dans le modèle : texte littéral seulement,
        sans « . » ni « [ » dans un champ (format imbriqué compris)."""
        if not (isinstance(modele, ast.Constant) and isinstance(modele.value, str)):
            detail = (
                "format() ou format_map() sur un texte calculé refusé : écris une f-string "
                "(f\"{x}\") ou un texte littéral."
            )
            yield self.forme("S11", ligne, detail)
            return
        try:
            champs = list(_champs_de_format(modele.value))
        except ValueError:
            yield self.forme("S11", ligne, "Texte de format illisible : écris une f-string.")
            return
        for champ in champs:
            if "." in champ or "[" in champ:
                detail = (
                    f"Champ de format « {{{champ}}} » refusé : il lit un attribut ou un élément ; "
                    "écris une f-string avec la valeur déjà calculée."
                )
                yield self.forme("S11", ligne, detail)

    def _hasattr(self, appel: ast.Call, ligne: int) -> Iterator[Constat]:
        nom = appel.args[1] if len(appel.args) == 2 and not appel.keywords else None
        if not (isinstance(nom, ast.Constant) and isinstance(nom.value, str)):
            detail = (
                "hasattr(objet, nom) : le nom s'écrit en texte littéral (« hasattr(x, \"y\") »)."
            )
            yield self.forme("S11", ligne, detail)
            return
        objet = appel.args[0]
        soi = isinstance(objet, ast.Name) and objet.id in _SOI
        yield from self._lecture(nom.value, ligne, soi=soi)

    def _pydantic(self, appel: ast.Call, ligne: int) -> Iterator[Constat]:
        """from_attributes lit les attributs d'un objet par les noms des champs ; un alias nomme
        l'attribut lu : même règle que « objet.alias »."""
        for cle in appel.keywords:
            if cle.arg == "from_attributes":
                detail = (
                    "from_attributes refusé : un formulaire se remplit depuis un dictionnaire "
                    "écrit champ par champ, jamais en lisant les attributs d'un objet."
                )
                yield self.forme("S11", ligne, detail)
            elif cle.arg in _ALIAS:
                valeur = cle.value
                texte = valeur.value if isinstance(valeur, ast.Constant) else None
                if not (isinstance(texte, str) and _NOM_ALIAS.fullmatch(texte)):
                    detail = (
                        f"{cle.arg}= refusé : un alias est un nom littéral en minuscules "
                        "([a-z][a-z0-9_]*), ni « _x », ni AliasPath, ni AliasChoices."
                    )
                    yield self.forme("S11", ligne, detail)

    def _a_tampon(self, lien: _Lien) -> bool:
        admis = self.modules.get(lien.module)
        return admis is not None and lien.nom is not None and lien.nom in admis.tampon

    def _exiger_tampon(
        self, appel: ast.Call, ligne: int, fonction: str | None
    ) -> Iterator[Constat]:
        """Le fichier est le premier argument positionnel, un tampon ; les arguments nommés sont
        ceux de MOTS_CLES_TAMPON pour cette fonction (liste blanche)."""
        if appel.args and not self._est_tampon(appel.args[0]):
            detail = (
                "Fichier du disque refusé : passe un tampon en mémoire, BytesIO() ou "
                "StringIO() (from io import BytesIO), affecté à une variable, en premier argument."
            )
            yield self.forme("S11", ligne, detail)
        admis = MOTS_CLES_TAMPON.get(fonction or "", frozenset())
        for cle in appel.keywords:
            if cle.arg is None or cle.arg in admis:
                continue
            liste = ", ".join(sorted(admis)) or "aucun"
            detail = (
                f"Argument « {cle.arg}= » refusé dans « {fonction}(…) » : il pourrait nommer un "
                f"fichier. Le fichier est un tampon (BytesIO) passé en premier argument ; "
                f"arguments nommés admis : {liste}."
            )
            yield self.forme("S11", ligne, detail)

    def _deplies(self, appel: ast.Call, ligne: int) -> Iterator[Constat]:
        """« f(**x) » cache les noms des arguments (from_attributes, path_or_buf…) : jamais.
        « f(*x) » cache leur place : seulement vers une fonction sans règle sur ses arguments."""
        if any(cle.arg is None for cle in appel.keywords):
            detail = (
                "« f(**…) » refusé : écris chaque argument nommé (f(a=…, b=…)), pour que ses "
                "règles s'appliquent ; un dictionnaire se déplie dans un dictionnaire ({**a}), "
                "jamais dans un appel."
            )
            yield self.forme("S11", ligne, detail)
        if any(isinstance(a, ast.Starred) for a in appel.args) and not self._etoile_admise(
            appel.func
        ):
            detail = (
                "« f(*…) » refusé ici : écris chaque argument, pour que ses règles s'appliquent. "
                f"« * » n'est admis que dans {_ETOILE_FORMES}."
            )
            if self.cible == TESTS:  # la règle vaut aussi pour les tests
                detail += f" {_ROLES_DANS_UN_TEST}"
            yield self.forme("S11", ligne, detail)

    def _etoile_admise(self, fonction: ast.expr) -> bool:
        lien = self._lien_appele(fonction)
        if lien is not None:
            return lien.qualifie in _ETOILE_IMPORTEES
        if isinstance(fonction, ast.Name):
            return fonction.id in _ETOILE_INTEGREES and self.liaisons[fonction.id] == 0
        return isinstance(fonction, ast.Attribute) and fonction.attr in _ETOILE_METHODES

    def _appel_par_nom(self, appel: ast.Call, ligne: int, methode: str) -> Iterator[Constat]:
        """pandas apply, agg, transform… : un texte y désigne une méthode de l'objet
        (getattr) ; seule une réduction de REDUCTIONS, ou une fonction écrite ou nommée. La
        méthode s'appelle sur l'objet (tableau.agg(…)), jamais par sa classe (DataFrame.agg(t,
        …)) ; un argument nommé dont la valeur est une constante autre qu'un texte
        (numeric_only=True) ne désigne pas de fonction."""
        valeurs: list[tuple[str | None, ast.expr, bool]] = []  # (mot-clé, valeur, table admise)
        correspondance = methode in {"map", "applymap"}
        if methode in _METHODES_PAR_NOM:
            if self._receveur_importe(appel.func):
                detail = (
                    f"« {ast.unparse(appel.func)}(…) » refusé : la méthode s'appelle sur l'objet "
                    f"lui-même (tableau.{methode}(…)), pas par sa classe ou son module."
                )
                yield self.forme("S11", ligne, detail)
                return
            valeurs += [(None, a, correspondance) for a in appel.args[:1]]
            for cle in appel.keywords:
                if cle.arg in _MOTS_CLES_SANS_FONCTION or cle.arg is None:
                    continue
                valeur = cle.value
                if cle.arg not in _FONCTIONS_PAR_NOM and _constante_sans_texte(valeur):
                    continue  # numeric_only=True, skipna=False, min_count=1
                if cle.arg not in _FONCTIONS_PAR_NOM and isinstance(valeur, ast.Tuple):
                    # Agrégation nommée : total=("colonne", "sum").
                    valeurs += [(cle.arg, v, False) for v in valeur.elts[1:2]]
                    if len(valeur.elts) == 2:
                        continue
                valeurs.append((cle.arg, valeur, correspondance))
        else:
            valeurs += [(c.arg, c.value, False) for c in appel.keywords if c.arg == "aggfunc"]
        for nom_cle, valeur, table in valeurs:
            if not self._fonction_sure(valeur, table=table):
                ou = f"l'argument nommé « {nom_cle}= »" if nom_cle else "le premier argument"
                detail = (
                    f"« {ast.unparse(valeur)[:40]} » refusé dans {ou} de "
                    f"« .{methode or 'pivot_table'}(…) » : un texte y désigne une méthode de "
                    "l'objet (to_csv, query…). Écris une réduction en texte littéral ("
                    f"{', '.join(sorted(REDUCTIONS))}), une lambda ou le nom d'une fonction "
                    "(def du fichier, fonction d'une bibliothèque) ; une option s'écrit avec "
                    "une constante (numeric_only=True)."
                )
                yield self.forme("S11", ligne, detail)

    def _receveur_importe(self, fonction: ast.expr) -> bool:
        """« X.methode » où X est un nom importé ou un attribut de module (pd.DataFrame), sans
        appel ni indice : la méthode est prise sur la classe, non sur un objet."""
        if not isinstance(fonction, ast.Attribute):
            return False
        receveur = fonction.value
        while isinstance(receveur, ast.Attribute):
            receveur = receveur.value
        return isinstance(receveur, ast.Name) and receveur.id in self.liens

    def _pivot(self, appel: ast.Call, ligne: int, lien: _Lien | None) -> Iterator[Constat]:
        """pivot_table : aggfunc en mot-clé (contrôlé par _appel_par_nom), jamais en position."""
        if lien is not None and lien.nom == "pivot_table":
            maximum = _PIVOT_POSITIONNELS["fonction"]
        elif lien is None and _nom_simple(appel.func) == "pivot_table":
            maximum = _PIVOT_POSITIONNELS[
                "methode" if isinstance(appel.func, ast.Attribute) else "fonction"
            ]
        else:
            return
        if len(appel.args) > maximum:
            detail = (
                f"pivot_table(…) avec plus de {maximum} arguments positionnels refusé : écris "
                "aggfunc= en argument nommé (aggfunc=\"sum\"), pour qu'il soit contrôlé."
            )
            yield self.forme("S11", ligne, detail)

    def _super_et_validation(self, appel: ast.Call, ligne: int) -> Iterator[Constat]:
        """super() sans argument seulement (super(Formulaire, cls) contournerait la classe de
        l'app) ; model_validate…() seulement sur une classe Formulaire de l'app ;
        model_construct() jamais (aucune validation)."""
        fonction = appel.func
        if isinstance(fonction, ast.Name) and fonction.id == "super" and (
            appel.args or appel.keywords
        ):
            detail = "super(…) avec arguments refusé : écris super() dans la méthode."
            yield self.forme("S11", ligne, detail)
        if not isinstance(fonction, ast.Attribute):
            return
        if fonction.attr in _SANS_VALIDATION:
            detail = (
                f"« .{fonction.attr}(…) » refusé : il crée un formulaire sans validation ; "
                "écris FormX.model_validate({…}) ou FormX(champ=…)."
            )
            yield self.forme("S11", ligne, detail)
        elif fonction.attr in _VALIDATIONS and not self._formulaire_de_l_app(fonction.value):
            detail = (
                f"« {ast.unparse(fonction)[:40]}(…) » refusé : {fonction.attr} ne s'appelle que "
                "sur une classe Formulaire de l'app, par son nom (FormDemande.model_validate"
                "({…})), jamais par super(), une variable ou une autre classe."
            )
            yield self.forme("S11", ligne, detail)

    def _formulaire_de_l_app(self, receveur: ast.expr) -> bool:
        """Nom d'une classe Formulaire de l'app, lié une seule fois : définie dans le fichier
        (base qui se qualifie en Formulaire, ou classe du fichier qui en hérite), ou importée
        d'un module de app/formulaires/."""
        if not isinstance(receveur, ast.Name) or self.liaisons[receveur.id] != 1:
            return False
        origine = self.importes.get(receveur.id)
        if origine is not None:
            module = origine[0]
            return module == "app.formulaires" or module.startswith("app.formulaires.")
        return receveur.id in self._formulaires_locaux()

    def _formulaires_locaux(self) -> frozenset[str]:
        noms: set[str] = set()
        for _ in range(4):
            for classe in self.arbre.body:
                if not isinstance(classe, ast.ClassDef):
                    continue
                for base in classe.bases:
                    if self._qualifier(base) == FORMULAIRE or (
                        isinstance(base, ast.Name) and base.id in noms
                    ):
                        noms.add(classe.name)
        return frozenset(noms)

    def _fonction_sure(self, valeur: ast.expr, *, table: bool = False) -> bool:
        if isinstance(valeur, ast.Constant):
            return isinstance(valeur.value, str) and valeur.value in REDUCTIONS
        if isinstance(valeur, ast.Lambda):
            return True
        if isinstance(valeur, ast.List | ast.Tuple):
            return all(self._fonction_sure(e) for e in valeur.elts)
        if isinstance(valeur, ast.Dict):
            return table or all(self._fonction_sure(v) for v in valeur.values)
        racine = valeur
        while isinstance(racine, ast.Attribute):
            racine = racine.value
        if not isinstance(racine, ast.Name):
            return False
        nom = racine.id
        lien = self.liens.get(nom)
        if lien is not None:
            return not lien.interne or (
                racine is valeur and self._definition_importee(nom) == FONCTION
            )
        if racine is valeur and nom in self.fonctions_locales:
            return self.liaisons[nom] == 1
        if racine is not valeur and nom in self.classes_locales:
            return self.liaisons[nom] == 1
        return nom in BUILTINS and self.liaisons[nom] == 0

    def _relation(self, appel: ast.Call, ligne: int) -> Iterator[Constat]:
        """relationship("Classe", back_populates="x") : SQLAlchemy évalue ses textes, et une
        jointure écrite à la main (primaryjoin, secondaryjoin) charge des lignes sans la portée."""
        for cle in appel.keywords:
            if cle.arg in _JOINTURES_MANUELLES:
                detail = (
                    f"relationship({cle.arg}=…) refusé : une jointure écrite à la main charge des "
                    "lignes hors de la portée de la personne ; relie par clé étrangère."
                )
                yield self.constat("S14", ligne, detail)
            elif cle.arg == "secondary":
                detail = (
                    "relationship(secondary=…) refusé : la table de liaison pourrait être celle "
                    "d'un modèle à propriétaire, lue sans sa portée ; relie par un modèle "
                    "d'association (deux clés étrangères) et deux relations."
                )
                yield self.constat("S14", ligne, detail)
        valeurs = [*appel.args, *(k.value for k in appel.keywords)]
        for valeur in valeurs:
            if not (isinstance(valeur, ast.Constant) and isinstance(valeur.value, str)):
                continue
            if not _TEXTE_RELATION.fullmatch(valeur.value):
                detail = (
                    f"relationship() : texte « {valeur.value} » refusé (SQLAlchemy l'évalue) ; "
                    "nomme seulement la classe, la relation ou les options de cascade."
                )
                yield self.forme("S11", ligne, detail)

    def _definition(self, noeud: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[Constat]:
        if _DUNDER.fullmatch(noeud.name) and noeud.name not in self.liste.dunders_definis:
            detail = f"Méthode spéciale « {noeud.name} » refusée (elle change le langage)."
            yield self.constat("S11", noeud, detail)

    def _indice(self, noeud: ast.Subscript, ligne: int) -> Iterator[Constat]:
        cle = noeud.slice
        if isinstance(cle, ast.Constant) and isinstance(cle.value, str) and cle.value.lower() in {
            "headers", "cookies", "scope", "state", "environ", "client"
        }:
            yield self.constat("S10", ligne, f"Accès brut « [\"{cle.value}\"] » interdit.")

    def _builtins_reaffectes(self) -> Iterator[Constat]:
        """Un nom de Python (str, type, list…) n'est jamais lié dans le code métier, hors attribut
        de classe : « str = type(p) » ferait de « case str(…) » une lecture des attributs d'une
        autre classe. ruff (A001 à A004, A006) en voit la plupart ; ici aussi les captures de
        « match », que ruff ne voit pas."""
        de_classe = _liaisons_de_classe(self.arbre)
        for noeud in ast.walk(self.arbre):
            if id(noeud) in de_classe:
                continue
            for nom in _noms_lies(noeud):
                if isinstance(noeud, ast.arg) and nom in PARAMETRES_BUILTINS_ADMIS:
                    continue
                if nom in BUILTINS:
                    detail = (
                        f"« {nom} » est un nom de Python (builtin) : ne le réaffecte pas "
                        "(variable, paramètre, boucle, with, capture de match, import, def, "
                        "class) ; choisis un autre nom."
                    )
                    yield self.forme("S11", getattr(noeud, "lineno", 0), detail)

    # --- Modifications ----------------------------------------------------------------------

    def _modifications(
        self, noeud: ast.Assign | ast.AugAssign | ast.AnnAssign | ast.Delete
    ) -> Iterator[Constat]:
        if isinstance(noeud, ast.Assign):
            cibles: list[ast.expr] = list(noeud.targets)
        elif isinstance(noeud, ast.Delete):
            cibles = list(noeud.targets)
        else:
            cibles = [noeud.target]
        for cible in cibles:
            yield from self._modification(cible, noeud)

    def _modification(self, cible: ast.expr, noeud: ast.AST) -> Iterator[Constat]:
        if isinstance(cible, ast.Tuple | ast.List):
            for element in cible.elts:
                yield from self._modification(element, noeud)
            return
        if isinstance(cible, ast.Starred):
            yield from self._modification(cible.value, noeud)
            return
        if not isinstance(cible, ast.Attribute | ast.Subscript):
            return
        racine = _racine(cible)
        socle = self._attributs_du_socle()
        if (
            self.cible == APP
            and isinstance(cible, ast.Attribute)
            and cible.attr in socle
            and not (isinstance(cible.value, ast.Name) and cible.value.id in _SOI)
        ):
            detail = (
                f"« {ast.unparse(cible)} » : « {cible.attr} » est posé par le socle (clé, "
                "propriétaire, dates, portée, méthodes d'un dépôt) ; il ne s'affecte ni ne se "
                "supprime."
            )
            yield self.constat("S11", noeud, detail)
        if isinstance(racine, ast.Name) and racine.id in self.liens:
            lien = self.liens[racine.id]
            detail = (
                f"« {ast.unparse(cible)} » modifie « {lien.qualifie} », importé : un nom importé "
                "ne se modifie jamais (ni attribut, ni élément, ni del)."
            )
            yield self.constat("S11", noeud, detail)
        elif isinstance(racine, ast.Call) and _nom_simple(racine.func) in {"type", "super"}:
            detail = f"« {ast.unparse(cible)} » : modification par type(…) ou super() refusée."
            yield self.constat("S11", noeud, detail)

    def _attributs_du_socle(self) -> frozenset[str]:
        noms = {n for h in self.liste.heritages for n in h.figes if not _DUNDER.fullmatch(n)}
        return frozenset(noms | _REGLAGES_DE_DEPOT)

    # --- Classes ----------------------------------------------------------------------------

    def _classes(self) -> Iterator[Constat]:
        """[[heritage]] : classes du socle héritables, noms figés, intérieur intouchable. Toute
        classe rangée dans un dossier de [[heritage]] (app/depots…) en suit les règles, qu'elle
        en hérite ou non ; une classe qui hérite du socle n'a pour autres bases que des classes
        qui en suivent les règles (un mélange redéfinirait _voit_tout ou requete) ; ailleurs dans
        app/, une classe peut avoir ses membres « _x », sauf les noms de l'intérieur du socle
        (PROTEGES_CONNUS et ceux lus dans socle/, PREFIXES_PROTEGES : _membres_proteges)."""
        regles_locales: dict[str, frozenset[str]] = {}  # classe du fichier → classes du socle
        for classe in ast.walk(self.arbre):
            if not isinstance(classe, ast.ClassDef):
                continue
            herites: set[str] = set()
            melanges: list[str] = []
            for base in classe.bases:
                qualifie = self._qualifier(base)
                if qualifie is not None and qualifie.startswith("socle."):
                    if self.liste.heritage(qualifie) is None:
                        detail = f"Classe « {classe.name} » : « {qualifie} » ne s'hérite pas."
                        yield self.constat("S11", classe, detail)
                    else:
                        herites.add(qualifie)
                elif isinstance(base, ast.Name) and base.id in regles_locales:
                    herites |= regles_locales[base.id]
                    if not regles_locales[base.id]:
                        melanges.append(ast.unparse(base))
                elif qualifie is not None and self._lien_interne(base):
                    # Classe d'un autre module de l'app : les règles de son dossier la suivent,
                    # où que la sous-classe soit définie (un dépôt hérité hors de app/depots/).
                    du_dossier = self.liste.heritages_du_dossier(qualifie.replace(".", "/"))
                    herites |= {h.classe for h in du_dossier}
                    yield from self._hors_dossier(classe, qualifie, du_dossier)
                    if not du_dossier:
                        melanges.append(ast.unparse(base))
                else:
                    melanges.append(ast.unparse(base))
            heritages = [h for h in self.liste.heritages if h.classe in herites]
            if herites and self.cible == APP:
                yield from self._melanges(classe, melanges, heritages)
            if not heritages and self.cible == APP:
                heritages = list(self.liste.heritages_du_dossier(self.chemin))
            regles_locales[classe.name] = frozenset(h.classe for h in heritages)
            for heritage in heritages:
                yield from self._heritage(classe, heritage.code, heritage.figes, heritage.classe)
            if any(h.classe == FORMULAIRE for h in heritages):
                yield from self._champs_de_formulaire(classe)
            if not heritages and self.cible == APP:
                yield from self._membres_proteges(classe)

    def _melanges(
        self, classe: ast.ClassDef, melanges: list[str], heritages: list[Heritage]
    ) -> Iterator[Constat]:
        origine = heritages[0] if heritages else None
        for base in melanges:
            detail = (
                f"Classe « {classe.name} » : elle hérite de "
                f"{origine.classe if origine else 'une classe du socle'} et de « {base} », qui "
                "n'en suit pas les règles. Pas de mélange : une autre base serait une classe du "
                "même dossier qui en hérite (elle pourrait sinon redéfinir _voit_tout, requete…)."
            )
            yield self.constat(origine.code if origine else "S11", classe, detail)

    def _champs_de_formulaire(self, classe: ast.ClassDef) -> Iterator[Constat]:
        """Les noms des champs d'un formulaire sont des noms d'attributs que pydantic lit : même
        règle que « objet.nom »."""
        for instruction in classe.body:
            if isinstance(instruction, ast.AnnAssign | ast.Assign):
                for nom in _noms_definis(instruction):
                    yield from self._lecture(nom, instruction.lineno, appele=False)

    def _membres_proteges(self, classe: ast.ClassDef) -> Iterator[Constat]:
        """Une classe de l'app (hors dossiers de [[heritage]], qui refusent tout « _x ») peut avoir
        ses méthodes et attributs « _x » (def _verifier(self)), sauf les noms de l'intérieur du
        socle : mêlée à une classe du socle, ou passée à son code, elle le masquerait."""
        for instruction in classe.body:
            for nom in _noms_definis(instruction):
                if nom in self.proteges or nom.startswith(PREFIXES_PROTEGES):
                    detail = (
                        f"« {classe.name}.{nom} » : « {nom} » est un nom de l'intérieur du socle "
                        "(_voit_tout, _portee_du_modele, _session…) ; une classe de l'app ne le "
                        "définit pas. Choisis un autre nom (_verifier_saisie, _total…)."
                    )
                    yield self.forme("S11", instruction, detail)

    def _qualifier(self, base: ast.expr) -> str | None:
        """Nom qualifié d'une base importée (socle.objets.Depot, app.depots.x.Depot), None si
        inconnue."""
        if isinstance(base, ast.Subscript):  # Depot[Demande]
            base = base.value
        attributs: list[str] = []
        while isinstance(base, ast.Attribute):
            attributs.insert(0, base.attr)
            base = base.value
        if not isinstance(base, ast.Name):
            return None
        lien = self.liens.get(base.id)
        return ".".join([lien.qualifie, *attributs]) if lien else None

    def _hors_dossier(
        self, classe: ast.ClassDef, qualifie: str, heritages: tuple[Heritage, ...]
    ) -> Iterator[Constat]:
        if self.cible != APP or not heritages:
            return
        if any(self.chemin.startswith(h.dossier) for h in heritages):
            return
        dossier = heritages[0].dossier
        detail = (
            f"Classe « {classe.name} » : elle hérite de « {qualifie} », classe de {dossier} ; "
            f"une sous-classe se range dans {dossier}, où les règles du socle la suivent."
        )
        yield self.constat(heritages[0].code, classe, detail)

    def _lien_interne(self, base: ast.expr) -> bool:
        if isinstance(base, ast.Subscript):
            base = base.value
        racine = _racine(base)
        lien = self.liens.get(racine.id) if isinstance(racine, ast.Name) else None
        return lien is not None and lien.interne

    def _heritage(
        self, classe: ast.ClassDef, code: str, figes: frozenset[str], origine: str
    ) -> Iterator[Constat]:
        for noeud in ast.walk(classe):
            for cible in _cibles_ecrites(noeud):
                if (
                    isinstance(cible, ast.Attribute)
                    and isinstance(cible.value, ast.Name)
                    and cible.value.id in _SOI
                    and (cible.attr in figes or cible.attr in _REGLAGES_DE_DEPOT)
                ):
                    detail = (
                        f"« {ast.unparse(cible)} » : un nom posé par {origine} ne se change pas "
                        "après la déclaration de la classe."
                    )
                    yield self.constat(code, cible, detail)
        for instruction in classe.body:
            for nom in _noms_definis(instruction):
                if nom in figes:
                    detail = (
                        f"« {classe.name}.{nom} » redéfinit un nom figé de {origine} : le socle "
                        "le règle (portée, clés, configuration)."
                    )
                    yield self.constat(code, instruction, detail)
                elif nom.startswith("_") and not _DUNDER.fullmatch(nom):
                    detail = (
                        f"« {classe.name}.{nom} » : membre privé défini dans une classe qui hérite "
                        f"de {origine} (il masquerait l'intérieur du socle) ; nomme-le sans « _ »."
                    )
                    yield self.constat(code, instruction, detail)
        for noeud in ast.walk(classe):
            if not isinstance(noeud, ast.Attribute) or not noeud.attr.startswith("_"):
                continue
            if _DUNDER.fullmatch(noeud.attr):
                continue
            if (isinstance(noeud.value, ast.Name) and noeud.value.id in _SOI) or _est_super(
                noeud.value
            ):
                detail = (
                    f"« {ast.unparse(noeud)} » : l'intérieur de {origine} ne se touche pas ; "
                    "passe par ses méthodes publiques (requete(), lister()…)."
                )
                yield self.constat(code, noeud, detail)

    # --- Annotations en texte ---------------------------------------------------------------

    def _annotations(self) -> Iterator[Constat]:
        """Textes d'une annotation lus comme des types (références en avant), sauf les valeurs
        d'un Literal[…], qui restent des textes (Literal["id", "titre"]), et les métadonnées
        d'Annotated[T, …] : seul T est un type ; Field(description="…"), File(examples=[…])
        sont des valeurs, que les règles ordinaires des expressions lisent déjà."""
        for annotation in self._expressions_de_types():
            pile: list[ast.AST] = [annotation]
            while pile:
                noeud = pile.pop()
                if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str):
                    yield from self._annotation_texte(noeud)
                elif isinstance(noeud, ast.Subscript) and _nom_simple(noeud.value) == "Literal":
                    pile.append(noeud.value)
                elif isinstance(noeud, ast.Subscript) and _nom_simple(noeud.value) == "Annotated":
                    pile.extend(type_d_annotated(noeud))
                else:
                    pile.extend(ast.iter_child_nodes(noeud))

    def _expressions_de_types(self) -> Iterator[ast.expr]:
        """Expressions lues comme des types, où un texte est une référence en avant que
        pydantic, FastAPI ou SQLAlchemy évaluent (eval) : annotations, alias de type (valeur
        d'une affectation, « type X = … », X[…] de type écrit ailleurs : base de classe,
        argument), paramètres de type, TypeVar, cast, NewType, NamedTuple et TypedDict écrits en
        appel. Chaque nœud n'est rendu qu'une fois."""
        vus: set[int] = set()
        for expression in self._expressions_de_types_brutes():
            if id(expression) in vus:
                continue
            vus.update(id(n) for n in ast.walk(expression))
            yield expression

    def _expressions_de_types_brutes(self) -> Iterator[ast.expr]:
        for noeud in ast.walk(self.arbre):
            if isinstance(noeud, ast.arg) and noeud.annotation is not None:
                yield noeud.annotation
            elif isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef) and noeud.returns:
                yield noeud.returns
            elif isinstance(noeud, ast.AnnAssign):
                yield noeud.annotation
                if noeud.value is not None and _nom_simple(noeud.annotation) == "TypeAlias":
                    yield noeud.value
            elif isinstance(noeud, ast.TypeAlias):
                yield noeud.value  # type Nom = "…"
            elif isinstance(noeud, ast.TypeVar | ast.ParamSpec | ast.TypeVarTuple):
                # Paramètres de type (class C[T: "…"], def f[T = "…"]).
                bornes = (getattr(noeud, "bound", None), getattr(noeud, "default_value", None))
                yield from (e for e in bornes if isinstance(e, ast.expr))
            elif isinstance(noeud, ast.Call) and _nom_simple(noeud.func) in {"TypeVar", "cast"}:
                yield from (k.value for k in noeud.keywords if k.arg in {"bound", "default"})
                if _nom_simple(noeud.func) == "cast":
                    yield from noeud.args[:1]
                else:
                    yield from noeud.args[1:]  # contraintes : TypeVar("T", "str", "int")
            elif isinstance(noeud, ast.Call) and _nom_simple(noeud.func) == "NewType":
                yield from noeud.args[1:2]
            elif isinstance(noeud, ast.Call) and _nom_simple(noeud.func) in _TYPES_FONCTIONNELS:
                yield from _types_d_une_declaration(noeud)
        # Puis les types écrits hors d'une annotation : alias (Nom = Annotated["…", Field()],
        # Lignes = list["Ligne"] | None), base de classe, argument.
        for noeud in ast.walk(self.arbre):
            if isinstance(noeud, ast.Subscript | ast.BinOp) and self._type_ecrit(noeud):
                yield noeud

    def _type_ecrit(self, valeur: ast.expr) -> bool:
        """Valeur d'une affectation qui est une expression de type (alias) : X[…] dont la racine
        est un type générique de Python (list, dict…), un nom en CamelCase (Annotated, Optional,
        Mapped, Demande), un attribut en CamelCase d'un module importé ou d'une classe du fichier
        (typing.Annotated, sa.orm.Mapped), ou leur union « A | B ». Un texte y est une référence
        en avant, évaluée (eval) par pydantic, FastAPI ou SQLAlchemy quand l'alias sert dans une
        annotation. N'en sont pas : une table de constantes (LIBELLES["x"]), l'attribut
        d'une variable ou d'un paramètre (tableau.T["Total TTC"], transposée pandas),
        une majuscule seule qui n'est ni importée ni une classe du fichier. mypy refuse en plus
        tout alias dont le texte n'est pas un type, et toute variable employée comme type."""
        if isinstance(valeur, ast.BinOp) and isinstance(valeur.op, ast.BitOr):
            return self._type_ecrit(valeur.left) or self._type_ecrit(valeur.right)
        if not isinstance(valeur, ast.Subscript):
            return False
        racine = valeur.value
        if isinstance(racine, ast.Name):
            nom = racine.id
            if nom in _GENERIQUES_DE_PYTHON:
                return self.liaisons[nom] == 0
            return bool(_NOM_DE_CLASSE.fullmatch(nom)) or (
                bool(_NOM_DE_TYPE.fullmatch(nom)) and self._espace_de_types(nom)
            )
        if not isinstance(racine, ast.Attribute):
            return False
        base = racine.value
        while isinstance(base, ast.Attribute):
            base = base.value
        return (
            isinstance(base, ast.Name)
            and self._espace_de_types(base.id)
            and bool(_NOM_DE_TYPE.fullmatch(racine.attr))
        )

    def _espace_de_types(self, nom: str) -> bool:
        """Nom importé (ou alias d'un import), ou classe définie au niveau du module : ce qu'il
        porte peut être un type. Une variable ou un paramètre n'en est pas un."""
        return nom in self.liens or nom in self.classes_locales

    def _annotation_texte(self, noeud: ast.Constant) -> Iterator[Constat]:
        ligne = noeud.lineno
        try:
            expression = ast.parse(str(noeud.value).strip(), mode="eval")
        except SyntaxError:
            yield self.forme("S11", ligne, "Annotation en texte illisible : écris le type.")
            return
        for sous in ast.walk(expression):
            if not isinstance(sous, _NOEUDS_ANNOTATION):
                detail = "Annotation en texte refusée : un type s'écrit sans appel ni expression."
                yield self.forme("S11", ligne, detail)
                return
        self._noter_parents(expression)
        for sous in ast.walk(expression):
            if isinstance(sous, ast.Name) and sous.id in _IMPORTS_BRUTS:
                yield self.constat("S10", ligne, f"Usage de « {sous.id} » interdit.")
            if isinstance(sous, ast.Attribute) and sous.attr in _IMPORTS_BRUTS:
                yield self.constat("S10", ligne, f"Usage de « {sous.attr} » interdit.")
            if isinstance(sous, ast.Name | ast.Attribute | ast.Constant):
                yield from self._noeud(sous, ligne)


_PORTEES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def _noeuds_de_la_portee(portee: ast.AST) -> Iterator[tuple[ast.AST, ast.AST | None]]:
    """Nœuds évalués dans la portée, avec la portée imbriquée qu'ils ouvrent (ou None) : le
    nom, les décorateurs, les valeurs par défaut, les annotations et les bases d'une définition
    imbriquée sont de la portée qui l'écrit ; ses paramètres et son corps, de la sienne."""
    if isinstance(portee, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
        arguments = portee.args
        parametres = [
            *arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs,
            *(a for a in (arguments.vararg, arguments.kwarg) if a is not None),
        ]
        depart: list[ast.AST] = [*parametres]
        depart += [portee.body] if isinstance(portee, ast.Lambda) else list(portee.body)
    elif isinstance(portee, ast.ClassDef | ast.Module):
        depart = list(portee.body)
    else:
        depart = []
    pile = list(reversed(depart))
    while pile:
        noeud = pile.pop()
        if isinstance(noeud, ast.arg):  # paramètre : son annotation est de la portée englobante
            yield noeud, None
            continue
        if isinstance(noeud, _PORTEES):
            yield noeud, noeud
            exterieur: list[ast.AST] = list(noeud.decorator_list) if not isinstance(
                noeud, ast.Lambda
            ) else []
            if isinstance(noeud, ast.ClassDef):
                exterieur += [*noeud.bases, *noeud.keywords]
            else:
                arguments = noeud.args
                exterieur += [d for d in (*arguments.defaults, *arguments.kw_defaults) if d]
                if not isinstance(noeud, ast.Lambda):
                    exterieur += [
                        a.annotation
                        for a in (
                            *arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs,
                            *(x for x in (arguments.vararg, arguments.kwarg) if x is not None),
                        )
                        if a.annotation is not None
                    ]
                    if noeud.returns is not None:
                        exterieur.append(noeud.returns)
            pile.extend(reversed(exterieur))
            continue
        yield noeud, None
        pile.extend(reversed(list(ast.iter_child_nodes(noeud))))


def _noms_lies(noeud: ast.AST) -> list[str]:
    """Noms qu'un nœud lie (affectation, paramètre, def, class, import, capture, except…)."""
    if isinstance(noeud, ast.Name):
        return [noeud.id] if isinstance(noeud.ctx, ast.Store) else []
    if isinstance(noeud, ast.arg):
        return [noeud.arg]
    if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [noeud.name]
    if isinstance(noeud, ast.Import | ast.ImportFrom):
        return [(a.asname or a.name).split(".")[0] for a in noeud.names if a.name != "*"]
    if isinstance(noeud, ast.MatchAs | ast.MatchStar):
        return [noeud.name] if noeud.name else []
    if isinstance(noeud, ast.MatchMapping):
        return [noeud.rest] if noeud.rest else []
    if isinstance(noeud, ast.ExceptHandler):
        return [noeud.name] if noeud.name else []
    if isinstance(noeud, ast.Global | ast.Nonlocal):
        return list(noeud.names)
    if isinstance(noeud, ast.TypeVar | ast.ParamSpec | ast.TypeVarTuple):
        return [noeud.name]
    return []


noms_lies = _noms_lies  # employé aussi par regles_python (portée du module)


# Bases qui ne posent pas de __match_args__ : une classe de l'app qui n'hérite que d'elles (ou
# d'une classe du fichier qui en fait autant) choisit seule ses champs positionnels.
_BASES_SANS_MOTIF = frozenset(
    {"object", "NamedTuple", "Enum", "StrEnum", "IntEnum", "Flag", "IntFlag", "Exception",
     "ValueError", "Generic", "Protocol", "Depot", "ModeleProprietaire", "ModeleCommun",
     "Formulaire"}
)


def classes_sans_motif_etranger(arbre: ast.Module) -> frozenset[str]:
    """Classes du module dont « case C(x, …) » ne lit que les champs que l'app a écrits : bases
    prises dans _BASES_SANS_MOTIF ou parmi ces classes du fichier, sans métaclasse."""
    admises: set[str] = set()
    for classe in arbre.body:
        if not isinstance(classe, ast.ClassDef) or classe.keywords:
            continue
        bases = [b.value if isinstance(b, ast.Subscript) else b for b in classe.bases]
        noms = [
            b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else None
            for b in bases
        ]
        if all(n is not None and (n in _BASES_SANS_MOTIF or n in admises) for n in noms):
            admises.add(classe.name)
    return frozenset(admises)


def compter_liaisons(arbre: ast.AST) -> Counter[str]:
    """Nombre de liaisons de chaque nom dans tout le fichier (toutes portées confondues)."""
    return Counter(nom for noeud in ast.walk(arbre) for nom in _noms_lies(noeud))


def _liaisons_de_classe(arbre: ast.AST) -> frozenset[int]:
    """Nœuds qui lient un attribut de classe (def, class, nom affecté dans le corps)."""
    ids: set[int] = set()
    for classe in ast.walk(arbre):
        if not isinstance(classe, ast.ClassDef):
            continue
        for instruction in classe.body:
            if isinstance(instruction, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                ids.add(id(instruction))
            elif isinstance(instruction, ast.Assign | ast.AnnAssign | ast.AugAssign):
                cibles = (
                    instruction.targets
                    if isinstance(instruction, ast.Assign)
                    else [instruction.target]
                )
                ids.update(id(c) for c in cibles if isinstance(c, ast.Name))
    return frozenset(ids)


def _affectations(noeud: ast.AST) -> list[tuple[ast.expr, list[ast.expr]]]:
    """(valeur, cibles) des liaisons de noms d'un nœud : affectations, for, with, :=."""
    if isinstance(noeud, ast.Assign):
        return [(noeud.value, list(noeud.targets))]
    if isinstance(noeud, ast.AnnAssign | ast.NamedExpr) and noeud.value is not None:
        return [(noeud.value, [noeud.target])]
    if isinstance(noeud, ast.For | ast.AsyncFor | ast.comprehension):
        return [(noeud.iter, [noeud.target])]
    if isinstance(noeud, ast.With | ast.AsyncWith):
        return [(item.context_expr, [item.optional_vars]) for item in noeud.items
                if item.optional_vars is not None]
    if isinstance(noeud, ast.Match):
        # Toute capture d'un motif désigne le sujet ou l'un de ses attributs.
        cibles: list[ast.expr] = [
            ast.Name(id=nom, ctx=ast.Store())
            for cas in noeud.cases
            for nom in _captures(cas.pattern)
        ]
        return [(noeud.subject, cibles)] if cibles else []
    return []


def _captures(motif: ast.pattern) -> list[str]:
    noms: list[str] = []
    for sous in ast.walk(motif):
        if isinstance(sous, ast.MatchAs | ast.MatchStar) and sous.name:
            noms.append(sous.name)
        elif isinstance(sous, ast.MatchMapping) and sous.rest:
            noms.append(sous.rest)
    return noms


def _cibles_ecrites(noeud: ast.AST) -> list[ast.expr]:
    """Cibles affectées ou supprimées par une instruction (tuples dépliés)."""
    if isinstance(noeud, ast.Assign | ast.Delete):
        cibles: list[ast.expr] = list(noeud.targets)
    elif isinstance(noeud, ast.AugAssign | ast.AnnAssign):
        cibles = [noeud.target]
    else:
        return []
    resultat: list[ast.expr] = []
    while cibles:
        cible = cibles.pop()
        if isinstance(cible, ast.Tuple | ast.List):
            cibles.extend(cible.elts)
        elif isinstance(cible, ast.Starred):
            cibles.append(cible.value)
        else:
            resultat.append(cible)
    return resultat


def _noms_designes(valeur: ast.expr) -> list[str]:
    """Noms que la valeur peut rendre tels quels (ou un de leurs attributs ou éléments)."""
    if isinstance(valeur, ast.Name):
        return [valeur.id]
    if isinstance(valeur, ast.Attribute | ast.Subscript | ast.Starred | ast.NamedExpr):
        return _noms_designes(valeur.value)
    if isinstance(valeur, ast.Tuple | ast.List | ast.Set):
        return [n for e in valeur.elts for n in _noms_designes(e)]
    if isinstance(valeur, ast.Dict):
        return [n for e in valeur.values for n in _noms_designes(e)]
    if isinstance(valeur, ast.IfExp):
        return _noms_designes(valeur.body) + _noms_designes(valeur.orelse)
    if isinstance(valeur, ast.BoolOp):
        return [n for e in valeur.values for n in _noms_designes(e)]
    return []


def _noms_cibles(cible: ast.expr) -> list[str]:
    if isinstance(cible, ast.Name):
        return [cible.id]
    if isinstance(cible, ast.Starred):
        return _noms_cibles(cible.value)
    if isinstance(cible, ast.Tuple | ast.List):
        return [n for e in cible.elts for n in _noms_cibles(e)]
    return []


def _racine(expression: ast.expr) -> ast.expr:
    while isinstance(expression, ast.Attribute | ast.Subscript | ast.Starred):
        expression = expression.value
    return expression


def _types_d_une_declaration(appel: ast.Call) -> list[ast.expr]:
    """Types de NamedTuple("P", [("x", int)], y=int) et TypedDict("P", {"x": int}) écrits en
    appel : évalués comme des annotations."""
    types: list[ast.expr] = [k.value for k in appel.keywords if k.arg is not None]
    for champs in appel.args[1:2]:
        if isinstance(champs, ast.Dict):
            types.extend(champs.values)
        elif isinstance(champs, ast.List | ast.Tuple):
            for champ in champs.elts:
                if isinstance(champ, ast.Tuple) and len(champ.elts) == 2:
                    types.append(champ.elts[1])
                else:
                    types.append(champ)
        else:
            types.append(champs)
    return types


def type_d_annotated(indice: ast.Subscript) -> list[ast.expr]:
    """Ce qui est un type dans Annotated[T, *métadonnées] : le nom Annotated et T, jamais les
    métadonnées (valeurs évaluées, jamais lues comme des types)."""
    if not isinstance(indice.slice, ast.Tuple):
        return [indice.value, indice.slice]
    return [indice.value, *indice.slice.elts[:1]]


def _nom_simple(fonction: ast.expr) -> str:
    if isinstance(fonction, ast.Name):
        return fonction.id
    if isinstance(fonction, ast.Attribute):
        return fonction.attr
    return ""


def _est_super(valeur: ast.expr) -> bool:
    return isinstance(valeur, ast.Call) and _nom_simple(valeur.func) == "super"


def _noms_definis(instruction: ast.stmt) -> list[str]:
    if isinstance(instruction, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [instruction.name]
    if isinstance(instruction, ast.Assign):
        return [c.id for c in instruction.targets if isinstance(c, ast.Name)]
    if isinstance(instruction, ast.AnnAssign | ast.AugAssign) and isinstance(
        instruction.target, ast.Name
    ):
        return [instruction.target.id]
    return []


def _constante_sans_texte(valeur: ast.expr) -> bool:
    """True, 3, None, -1 : une constante qui n'est pas un texte (ne désigne aucune méthode)."""
    if isinstance(valeur, ast.UnaryOp) and isinstance(valeur.op, ast.USub | ast.UAdd):
        valeur = valeur.operand
    return isinstance(valeur, ast.Constant) and not isinstance(valeur.value, str | bytes)


def _mis_de_cote(nom: str) -> str:
    return (
        f"« {nom} » ne s'emploie qu'en appel direct (« {nom}(…) ») : mis de côté (variable, "
        "argument, partial, retour, motif de classe), il échapperait aux contrôles de l'appel "
        "(tampon en mémoire, format littéral)."
    )


def _champs_de_format(texte: str, profondeur: int = 0) -> Iterator[str]:
    """Champs d'un texte de format, y compris ceux d'une spécification imbriquée ({0:{1}})."""
    for _litteral, champ, specification, _conversion in string.Formatter().parse(texte):
        if champ is not None:
            yield champ
        if specification and "{" in specification:
            if profondeur >= 1:
                raise ValueError("format imbriqué trop profond")
            yield from _champs_de_format(specification, profondeur + 1)
