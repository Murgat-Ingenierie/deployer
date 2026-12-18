"""Règles sur le code Python métier, par l'AST : S10 à S15, S17, S18, S19, S23, S27 sur app/ ;
liste blanche (S11, regles_code) sur app/, les tests métier, les données fictives et les
migrations.
"""

import ast
import re
from collections import Counter
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field

from .analyse import Analyse
from .constats import Constat, ErreurSocleCheck
from .liste_blanche import APP, MIGRATIONS, ListeBlanche, cible_de
from .messages import (
    METHODE_DE_ROUTE,
    REGLE_D_ACCES_HORS_DEPOT,
    constat,
    constat_forme,
    constat_propre,
)
from .messages import ROUTEUR as MESSAGE_ROUTEUR
from .regles_code import (
    BUILTINS,
    CLASSE,
    FONCTION,
    PROTEGES_CONNUS,
    classes_sans_motif_etranger,
    compter_liaisons,
    controler,
    noms_lies,
    type_d_annotated,
)
from .regles_migrations import ENVIRONNEMENT as _ENVIRONNEMENT
from .regles_migrations import morceaux as _morceaux
from .regles_migrations import nom_appele as _nom_appele
from .regles_migrations import regles_migration
from .structure import METIER, SOCLE

# S10 : accès brut à la requête, à l'environnement, aux surcharges de dépendances. « client »
# n'en fait pas partie : c'est aussi le client d'une commande, et Request n'est jamais importable.
_ATTRIBUTS_BRUTS = frozenset({"headers", "cookies", "scope", "state", "_bruts", "app"})
_IMPORTS_BRUTS = frozenset({"Request", "HTTPConnection", "WebSocket", "Header", "Cookie"})
_CHAINES_BRUTES = re.compile(r"x[-_]auth[-_]request|x[-_]forwarded|remote[-_]user", re.IGNORECASE)

# S12 : caches et état partagé.
_CACHES = frozenset({"lru_cache", "cache", "cached_property"})
# Méthodes qui modifient une liste, un dictionnaire, un ensemble ou une file.
_MUTATEURS = frozenset(
    {
        "append", "extend", "insert", "update", "setdefault", "add", "discard", "remove", "pop",
        "popitem", "clear", "appendleft", "extendleft", "popleft", "sort", "reverse", "rotate",
    }
)
_FORME_MODULE = (
    "au niveau du module, seuls sont admis la docstring, les imports, def, class, "
    "« if TYPE_CHECKING: » suivi d'imports et l'affectation à un nom d'une valeur immuable ou "
    "d'un appel admis ([etat].appels) ; global et nonlocal sont interdits"
)
_FORME_CLASSE = (
    "dans le corps d'une classe, seuls sont admis la docstring, def, class, pass, « ... » et "
    "l'affectation à un nom d'une valeur immuable ou d'un appel admis ([etat].appels)"
)
_CONSTRUCTEURS_MUTABLES = frozenset(
    {"list", "dict", "set", "defaultdict", "OrderedDict", "Counter", "deque", "bytearray"}
)
# Décorateur de route : seul cas où une liste écrite est admise en argument, dependencies=[…] de
# exiger(…) ou Depends(…) (FastAPI la recopie dans la route ; tuple accepté aussi).
_VERBES_DE_ROUTE = frozenset({"get", "post", "put", "patch", "delete"})
# Reconnus comme des routes (le routeur reste confiné), mais refusés : seuls GET et POST passent le
# démarrage (socle.app, « méthodes non admises sur … ») ; le refus vient dès la lecture.
_VERBES_REFUSES = frozenset({"put", "patch", "delete"})
_DEPENDANCES = frozenset({"socle.identite.exiger", "fastapi.Depends"})
DEPENDS = "fastapi.Depends"
DEPOT = "socle.objets.Depot"
ROUTEUR = "socle.app.Routeur"
# Champs de FastAPI et de pydantic dont « examples » est typé list : dans les métadonnées d'un
# alias de type de module (EnvoiCsv = Annotated[UploadFile, File(examples=[EXEMPLE_CSV])]), une
# liste écrite de valeurs admises y est admise, comme dans la signature d'une route
# : l'objet du champ n'est atteint par aucun nom de l'app.
_CHAMPS_A_EXEMPLES = frozenset(
    {"fastapi.File", "fastapi.Form", "fastapi.Query", "fastapi.Path", "pydantic.Field"}
)
_ANNOTATED = frozenset({"typing.Annotated", "typing_extensions.Annotated"})
# Règles d'accès d'un dépôt (D1) : un rôle ou un tuple de rôles, en toutes lettres.
_REGLES_D_ACCES = frozenset({"voir_tout", "ecrire_commun"})
FORME_REGLES_D_ACCES = (
    "voir_tout et ecrire_commun s'écrivent en toutes lettres dans le corps du dépôt : un rôle "
    "(voir_tout = \"valideur\") ou un tuple de rôles (voir_tout = (\"valideur\", \"compta\")), "
    "jamais une liste, un ensemble, un nom ni un calcul ; chaque dépôt d'un même modèle déclare "
    "la même règle"
)
FORME_EXEMPLES = (
    "Annotated[UploadFile, File(examples=[EXEMPLE_CSV])] (dans la signature de la route ou en "
    "alias de module : EnvoiCsv = Annotated[UploadFile, File(examples=[EXEMPLE_CSV])])"
)
# Un fichier envoyé vient du formulaire de la requête, jamais d'un UploadFile construit par l'app :
# le socle retient chaque fichier rendu par lire_envoi comme envoyé dans la requête, et un objet
# commun ne garde que ceux-là dans une requête qui lit des objets privés.
_ENVOIS = frozenset(
    {"fastapi.UploadFile", "fastapi.datastructures.UploadFile",
     "starlette.datastructures.UploadFile"}
)
FORME_ENVOI = (
    "« UploadFile( » interdit : un fichier envoyé est un paramètre de la route "
    "(Annotated[UploadFile, File(examples=[EXEMPLE_PDF])]), jamais construit par l'app ; un "
    "fichier calculé se rend par vue.telecharger(Fichier(…))"
)
# Routeur(…) du socle : un seul argument, prefix= (socle.app.Routeur).
FORME_ROUTEUR = (
    "Routeur(…) ne prend que prefix= : routeur = Routeur(prefix=\"/validations\"). Le rôle se "
    "pose sur chaque route : @routeur.get(\"\", dependencies=[exiger(\"valideur\")])"
)
# Valeurs non mutables dont les arguments sont à regarder (un dict dans MappingProxyType, une liste
# dans un tuple restent mutables). Noms qualifiés, comme [etat].appels.
_ENVELOPPES = frozenset({"types.MappingProxyType", "builtins.tuple", "builtins.frozenset"})
# Décorateur de route : arguments nommés admis (liste blanche). Ni response_model (FastAPI
# validerait la valeur rendue par TypeAdapter(from_attributes=True), lisant un objet par les noms
# des champs), ni tags, responses, callbacks, openapi_extra (listes et dictionnaires gardés).
_CLES_DE_ROUTE = frozenset(
    {"dependencies", "status_code", "summary", "description", "name", "include_in_schema",
     "deprecated", "response_class"}
)
# Ce qu'une page rend (annotation de retour d'une route) : une réponse, ou rien d'annoté. Une
# seule classe : FastAPI 0.168.1 refuse à l'import toute union (HTMLResponse | RedirectResponse,
# Response | None…) et suggère response_model=None, que S12 refuse.
_REPONSES = frozenset(
    {"fastapi.responses.HTMLResponse", "fastapi.responses.RedirectResponse",
     "fastapi.responses.Response", "fastapi.Response"}
)
RETOUR_DE_PAGE = (
    "Une page s'annote d'une seule réponse : -> HTMLResponse (vue.page), -> RedirectResponse "
    "(vue.rediriger), et une page qui rend tantôt une page, tantôt une redirection s'annote "
    "-> Response (from fastapi.responses import Response), jamais une union (FastAPI la refuse "
    "au démarrage) ni response_model=None."
)
# Appels où une classe de l'app peut figurer en valeur : (nom qualifié, rang admis ou None pour
# tous, mots-clés admis). Ailleurs, une classe ne se passe pas comme une valeur (S12) : reçue par
# une fonction, elle serait modifiée à travers un paramètre (self, protocole, cast).
_CLASSE_EN_ARGUMENT: dict[str, tuple[int | None, frozenset[str]]] = {
    "builtins.isinstance": (1, frozenset()),
    "builtins.issubclass": (None, frozenset()),
    "builtins.list": (0, frozenset()),
    "builtins.tuple": (0, frozenset()),
    "builtins.sorted": (0, frozenset()),
    "builtins.len": (0, frozenset()),
    "builtins.frozenset": (0, frozenset()),
    "builtins.set": (0, frozenset()),
    "builtins.iter": (0, frozenset()),
    "builtins.reversed": (0, frozenset()),
    "builtins.enumerate": (0, frozenset()),
    # map(Niveau, textes) construit un membre par texte ; dict.fromkeys(Statut, 0) parcourt les
    # membres : la classe n'est ni gardée ni modifiée.
    "builtins.map": (0, frozenset()),
    "builtins.dict.fromkeys": (0, frozenset()),
    "typing.cast": (0, frozenset()),
    "typing.TypeVar": (-1, frozenset({"bound"})),
    "typing.NewType": (1, frozenset()),
    "fastapi.Depends": (0, frozenset({"dependency"})),
    "dataclasses.field": (-1, frozenset({"default_factory"})),
    "pydantic.Field": (-1, frozenset({"default_factory"})),
    "sqlalchemy.Enum": (0, frozenset()),
    "sqlalchemy.orm.relationship": (0, frozenset()),
}
_FORMES_DE_CLASSE = (
    "Classe(…), Classe.attribut, isinstance(x, Classe), list(Classe), for x in Classe, "
    "map(Classe, textes), dict.fromkeys(Classe, 0), assert isinstance(x, Classe) (plutôt que "
    "cast(Classe, x), refusé pour une classe de l'app), Depends(Classe), un indice "
    "de type (list[Classe]) ou une annotation, et « modele = Classe » dans le corps d'un dépôt "
    "(app/depots/)"
)
# Bases d'une énumération : ses membres sont des objets uniques, partagés par toutes les requêtes.
_ENUMERATIONS = frozenset(
    {"enum.Enum", "enum.StrEnum", "enum.IntEnum", "enum.Flag", "enum.IntFlag"}
)
# Noms posés dans une classe par la déclaration elle-même (modèles SQLAlchemy).
_DECLARATIONS_DE_CLASSE = frozenset({"__table_args__"})
FORMULAIRE = "socle.formulaires.Formulaire"

# S13 : reconnaissance de la CI ou des essais. « essais » ne compte qu'en attribut
# (reglages().essais) : une variable « essais » (tentatives) est légitime.
_CHAINES_CI = re.compile(
    r"\.invalid|\binvalid\b|headlesschrome|socle_|github_|user[-_ ]?agent|pytest|testclient"
    r"|testserver|exemple\.fr|webdriver",
    re.IGNORECASE,
)
_NOMS_CI = re.compile(r"pytest|testclient|testserver|user_?agent", re.IGNORECASE)
_ATTRIBUTS_CI = re.compile(r"pytest|testclient|testserver|user_?agent|^essais$", re.IGNORECASE)

# S14 : base hors dépôts. text() et literal_column() sont refusés partout, dépôts compris : un
# texte SQL dans un where() échappe aux parenthèses, donc à la portée de la personne.
_FONCTIONS_SQL = frozenset({"select", "insert", "update", "delete", "union", "union_all"})
_SQL_BRUT = frozenset({"text", "literal_column", "column_property", "query_expression"})
_ATTRIBUTS_SQL = frozenset(
    {"execute", "scalars", "scalar", "subquery", "add_columns", "with_only_columns", "moteurs"}
)
# Partout dans app/, dépôts compris : la connexion, la session, les événements, le SQL écrit en
# texte et les tables, colonnes et mappers Core (sans la portée, qui ne vit que sur l'ORM).
_ATTRIBUTS_SQL_PARTOUT = frozenset(
    {
        "session", "_session", "connection", "get_bind", "bind", "engine", "sync_engine",
        "sync_session", "exec_driver_sql", "raw_connection", "dispatch", "listen", "listens_for",
        "execution_options", "op", "bool_op", "prefix_with", "suffix_with", "with_hint",
        "with_statement_hint", "collate", "literal_column", "quoted_name",
        "c", "columns", "metadata", "registry", "property", "prop", "local_table",
        "persist_selectable", "mapper", "table", "tables", "sorted_tables", "expression",
        "comparator", "class_", "selectable", "base_columns", "proxy_set", "local_columns",
        "remote_side", "secondary", "froms", "get_final_froms", "columns_clause_froms",
        "selected_columns", "exported_columns", "column_attrs", "attrs", "all_orm_descriptors",
        "iterate_properties", "get_property", "parent", "entity", "impl", "primary_key",
        # Requête neuve construite hors de self.requete() (func.count().select()…).
        "select", "table_valued", "column_valued", "cte", "lateral", "union_all", "except_",
        "except_all", "intersect", "intersect_all",
    }
)
# Appels Core par nom (table("demandes"), column("x")) : aucune table ni colonne hors du modèle.
_APPELS_CORE = frozenset({"table", "column"})
# Miroir statique des refus de la portée à l'exécution (python/socle/portee.py) : Claude reçoit
# l'erreur au contrôle, avec la forme admise, et non par un 500. FONCTIONS_ADMISES est la recopie
# de socle.portee.FONCTIONS_ADMISES (test d'égalité dans tests/test_socle_check.py).
FONCTIONS_ADMISES = frozenset(
    {"count", "sum", "total", "avg", "min", "max"}
    | {"coalesce", "ifnull", "nullif", "concat"}
    | {"lower", "upper", "length", "substr", "trim", "ltrim", "rtrim", "instr", "round"}
    | {"date", "datetime", "time", "julianday", "strftime"}
    | {"now", "current_date", "current_time", "current_timestamp", "random"}
)
# Opérateurs refusés par la portée, appelés sur une colonne (Modele.champ.match(…)).
_OPERATEURS_REFUSES = frozenset(
    {"match", "regexp_match", "regexp_replace", "bitwise_and", "bitwise_or", "bitwise_xor",
     "bitwise_not", "bitwise_lshift", "bitwise_rshift"}
)
_EXECUTIONS = frozenset({"execute", "scalars", "scalar"})
_FORMES_DE_LA_PORTEE = (
    f"fonctions SQL admises : func.{', func.'.join(sorted(FONCTIONS_ADMISES))} ; conditions par "
    "==, !=, <, >, in_, is_, between, like, contains, startswith, endswith (texte fixe) ; les "
    "valeurs s'écrivent dans la condition (Modele.champ == valeur), jamais par .params() ni "
    "par des paramètres d'exécution"
)
_IMPORTS_SQL = frozenset(
    {
        "Session", "sessionmaker", "scoped_session", "create_engine", "SessionDep", "session",
        "creer_moteurs", "Moteurs", "UniteDeTravail",
    }
)

# S15, S17, S18. Mots de connexion : segments entiers d'un chemin (« /sessions/… » de formation
# passe, « /session » non) ; mots de secrets : mots entiers d'un nom de colonne (« secretaire »
# passe, « mot_de_passe » et « password_hash » non).
_BALISE = re.compile(r"</?[A-Za-z][A-Za-z0-9:-]*(?:\s[^<>]*)?/?>")
_MOTS_CONNEXION = re.compile(
    r"login|logout|signin|signout|oauth2?|auth|token|session|sso|saml|openid", re.IGNORECASE
)
_SEPARATEURS_CHEMIN = re.compile(r"[/_.{}:-]+")
_MOTS_SECRETS = re.compile(
    r"(?:^|_)(password|passwd|pwd|mot_?de_?passe|motdepasse|mdp|hash(?:ed)?|token|secret)s?"
    r"(?=_|$)",
    re.IGNORECASE,
)
_CHAINES_COOKIES = re.compile(r"set-cookie|access-control-", re.IGNORECASE)
_NOMS_COOKIES = frozenset({"set_cookie", "delete_cookie", "CORSMiddleware", "SessionMiddleware"})

# S19.
_NOM_ROLE = re.compile(r"[a-z][a-z0-9-]{1,30}")
# Le tiret du motif est impossible dans un argument nommé (roles(chef-chantier=…)) : la forme
# admise ne le cite pas.
FORME_NOM_DE_ROLE = (
    "un rôle se nomme en minuscules et chiffres, de 2 à 31 caractères, en commençant par une "
    "lettre, sans « _ » ni accent, et jamais « admin » (réservé à la plateforme) : "
    "chefchantier=Role(\"Chef de chantier\"), et exiger(\"chefchantier\") sur la route"
)
# À quoi sert aussi= : le rôle de l'app se donne dans Keycloak sous son nom ;
# aussi= le donne en plus aux personnes qui ont déjà un rôle Keycloak d'ailleurs.
FORME_AUSSI = (
    "aussi= est facultatif : il donne ce rôle, en plus, aux personnes qui ont déjà un rôle "
    "Keycloak existant, écrit « role:<nom> » (compta=Role(\"Comptabilité\", "
    "aussi=frozenset({\"role:compta\"}))) ; ni e-mail, ni rôle par défaut de Keycloak "
    "(role:offline_access, role:uma_authorization, role:default-roles-…, role:account:…). Sans "
    "rôle Keycloak existant à reprendre, n'écris pas aussi= : chaque rôle de l'app se donne "
    "dans Keycloak sous son propre nom."
)
_ROLES_KEYCLOAK_REFUSES = re.compile(
    r"role:(default-roles-.*|offline_access|uma_authorization|account:.*)"
)


@dataclass(frozen=True, slots=True)
class _Fichier:
    chemin: str
    arbre: ast.Module
    docstrings: frozenset[int]
    liste: ListeBlanche
    importes: dict[str, str] = field(default_factory=dict)  # nom local → nom qualifié
    modules: frozenset[str] = frozenset()  # noms liés par « import x [as y] »
    attributs_importes: frozenset[str] = frozenset()  # attributs de classe des modules importés
    # Portée du module (et des corps de classe), hors corps et paramètres des fonctions : ce que
    # désigne un nom quand le module se charge (valeurs, décorateurs, défauts).
    importes_du_module: dict[str, str] = field(default_factory=dict)
    liaisons_du_module: Counter[str] = field(default_factory=Counter)
    liaisons: Counter[str] = field(default_factory=Counter)  # toutes portées confondues
    classes_importees: dict[str, frozenset[str]] = field(default_factory=dict)  # S12 ci-dessous
    classvars_importes: frozenset[str] = frozenset()

    @property
    def dans_depots(self) -> bool:
        return self.chemin.startswith("app/depots/")

    def qualifier(self, expression: ast.expr) -> str | None:
        """Nom qualifié d'un nom importé ou d'un de ses attributs (socle.formulaires.Formulaire)."""
        if isinstance(expression, ast.Name):
            return self.importes.get(expression.id)
        if isinstance(expression, ast.Attribute):
            base = self.qualifier(expression.value)
            return f"{base}.{expression.attr}" if base else None
        return None

    def au_chargement(self, expression: ast.expr) -> str | None:
        """Nom qualifié de ce que l'expression désigne au chargement du module : nom importé au
        niveau du module et lié une seule fois dans cette portée, ou attribut d'un tel nom
        (sa.String, datetime.date), ou nom de Python jamais lié (builtins.str). None pour tout
        le reste : nom défini ou relié dans le fichier, import relatif ou de l'app, expression.
        Les listes blanches de S12 comparent ce nom, jamais le seul dernier mot."""
        return self._resoudre(expression, self.importes_du_module, self.liaisons_du_module)

    def partout(self, expression: ast.expr) -> str | None:
        """Comme au_chargement, pour un nom lu dans une fonction : lié une seule fois dans tout
        le fichier (aucun paramètre ni variable du même nom)."""
        return self._resoudre(expression, self.importes_du_module, self.liaisons)

    @staticmethod
    def _resoudre(
        expression: ast.expr, importes: dict[str, str], liaisons: Counter[str]
    ) -> str | None:
        attributs: list[str] = []
        while isinstance(expression, ast.Attribute):
            attributs.insert(0, expression.attr)
            expression = expression.value
        if not isinstance(expression, ast.Name):
            return None
        nom = expression.id
        if nom in importes and liaisons[nom] == 1:
            base = importes[nom]
        elif nom in BUILTINS and liaisons[nom] == 0:
            base = f"builtins.{nom}"
        else:
            return None
        if base == "app" or base.startswith("app."):
            return None
        return ".".join([base, *attributs])


def _imports_qualifies(arbre: ast.Module) -> tuple[dict[str, str], frozenset[str]]:
    noms: dict[str, str] = {}
    modules: set[str] = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            for alias in noeud.names:
                local = alias.asname or alias.name.split(".")[0]
                noms[local] = alias.name if alias.asname else local
                modules.add(local)
        elif isinstance(noeud, ast.ImportFrom) and noeud.level == 0 and noeud.module:
            for alias in noeud.names:
                noms[alias.asname or alias.name] = f"{noeud.module}.{alias.name}"
    return noms, frozenset(modules)


def _portee_du_module(arbre: ast.Module) -> tuple[dict[str, str], Counter[str]]:
    """Imports (absolus) et liaisons de la portée du module et des corps de classe, hors corps et
    paramètres des fonctions et des lambdas."""
    importes: dict[str, str] = {}
    liaisons: Counter[str] = Counter()
    for noeud in _hors_fonctions(arbre):
        if isinstance(noeud, ast.arg):
            continue
        liaisons.update(noms_lies(noeud))
        if isinstance(noeud, ast.Import):
            for alias in noeud.names:
                local = alias.asname or alias.name.split(".")[0]
                importes[local] = alias.name if alias.asname else local
        elif isinstance(noeud, ast.ImportFrom) and noeud.level == 0 and noeud.module:
            for alias in noeud.names:
                importes[alias.asname or alias.name] = f"{noeud.module}.{alias.name}"
    return importes, liaisons


def definitions_du_module(arbre: ast.Module) -> dict[str, str]:
    """Fonctions (FONCTION) et classes sans __match_args__ venu d'une autre base (CLASSE)
    définies au niveau du module, et liées une seule fois dans le fichier (pas réaffectées, pas
    importées sous le même nom)."""
    liaisons = compter_liaisons(arbre)
    a_motif = classes_sans_motif_etranger(arbre)
    definitions: dict[str, str] = {}
    for noeud in arbre.body:
        if isinstance(noeud, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            if liaisons[noeud.name] != 1:
                continue
            if not isinstance(noeud, ast.ClassDef):
                definitions[noeud.name] = FONCTION
            elif noeud.name in a_motif:  # autre classe : ni CLASSE ni FONCTION
                definitions[noeud.name] = CLASSE
    return definitions


class _ModulesDeLApp:
    """Modules de l'app lus sur le disque (même hors de --fichiers), pour ce qu'un fichier en
    importe : définitions (motif de classe, fonction passée par son nom) et attributs de classe."""

    def __init__(self, analyse: Analyse) -> None:
        self.analyse = analyse
        self.arbres: dict[str, tuple[str, ast.Module] | None] = {}
        self.definitions: dict[str, dict[str, str]] = {}

    def lire(self, module: str) -> tuple[str, ast.Module] | None:
        if module not in self.arbres:
            base = module.replace(".", "/")
            self.arbres[module] = None
            for chemin in (f"{base}.py", f"{base}/__init__.py"):
                if self.analyse.zone(chemin) == METIER and self.analyse.existe(chemin):
                    try:
                        self.arbres[module] = (chemin, self.analyse.arbre(chemin))
                    except ErreurSocleCheck:  # illisible : rien d'admis par ce chemin
                        pass
                    break
        return self.arbres[module]

    def definitions_de(self, module: str) -> dict[str, str]:
        if module not in self.definitions:
            lu = self.lire(module)
            self.definitions[module] = definitions_du_module(lu[1]) if lu else {}
        return self.definitions[module]

    def classes_de(self, module: str) -> dict[str, frozenset[str]]:
        """Classes définies au niveau du module (app.x), avec leurs méthodes d'instance."""
        lu = self.lire(module)
        return classes_et_methodes(lu[1]) if lu else {}

    def classvars_atteints(self, chemin: str, arbre: ast.Module) -> frozenset[str]:
        """Noms déclarés ClassVar dans les classes des modules de l'app que ce fichier importe,
        de proche en proche."""
        noms: set[str] = set()
        vus: set[str] = set()
        pile = _modules_importes(chemin, arbre)
        while pile:
            module = pile.pop()
            if module in vus:
                continue
            vus.add(module)
            lu = self.lire(module)
            if lu is not None:
                noms |= _classvars(lu[1])
                pile.extend(_modules_importes(lu[0], lu[1]))
        return frozenset(noms)

    def attributs_atteints(self, chemin: str, arbre: ast.Module) -> frozenset[str]:
        """Attributs de classe (ClassVar ou affectation dans le corps) des classes des modules
        de l'app que ce fichier importe, de proche en proche : une classe obtenue d'un autre
        module (par un appel, une liste…) ne se reconnaît qu'à ces noms."""
        noms: set[str] = set()
        vus: set[str] = set()
        pile = _modules_importes(chemin, arbre)
        while pile:
            module = pile.pop()
            if module in vus:
                continue
            vus.add(module)
            lu = self.lire(module)
            if lu is not None:
                noms |= _attributs_de_classe(lu[1])
                pile.extend(_modules_importes(lu[0], lu[1]))
        return frozenset(noms)


def _modules_importes(chemin: str, arbre: ast.Module) -> list[str]:
    """Modules app.* que le fichier importe (import app.x, from app.x import y : app.x et
    app.x.y, imports relatifs résolus)."""
    paquet = chemin.removesuffix(".py").split("/")[:-1]
    modules: list[str] = []
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            modules.extend(a.name for a in noeud.names)
        elif isinstance(noeud, ast.ImportFrom):
            base = noeud.module or ""
            if noeud.level:
                parents = paquet[: len(paquet) - noeud.level + 1] if noeud.level > 1 else paquet
                base = ".".join([*parents, *([base] if base else [])])
            modules.append(base)
            modules.extend(f"{base}.{a.name}" for a in noeud.names)
    return [m for m in modules if m == "app" or m.startswith("app.")]


def regles_app(analyse: Analyse) -> Iterator[Constat]:
    """S10 à S15, S17, S18, S23, S27 sur app/**/*.py ; liste blanche (S11) sur tout le code
    Python métier : app/, tests métier, données fictives, migrations."""
    liste = analyse.referentiel.liste_blanche()
    modules_de_l_app = _ModulesDeLApp(analyse)
    proteges = noms_proteges_du_socle(analyse)
    for chemin in analyse.metier(suffixe=".py"):
        cible = cible_de(chemin)
        if cible is None:
            continue
        arbre = analyse.arbre(chemin)
        importes, modules = _imports_qualifies(arbre)
        attributs = modules_de_l_app.attributs_atteints(chemin, arbre) if cible == APP else None
        importes_du_module, liaisons_du_module = _portee_du_module(arbre)
        fichier = _Fichier(
            chemin, arbre, _docstrings(arbre), liste, importes, modules, attributs or frozenset(),
            _avec_imports_relatifs(chemin, arbre, importes_du_module), liaisons_du_module,
            compter_liaisons(arbre),
            _classes_importees(chemin, arbre, modules_de_l_app) if cible == APP else {},
            modules_de_l_app.classvars_atteints(chemin, arbre) if cible == APP else frozenset(),
        )
        definitions_de = modules_de_l_app.definitions_de
        yield from controler(
            chemin, cible, arbre, liste, fichier.docstrings, definitions_de, proteges
        )
        if cible == MIGRATIONS:
            yield from regles_migration(chemin, arbre, fichier.docstrings, importes)
        if cible != APP:
            continue
        yield from _imports(fichier)
        yield from _reprises(fichier, modules_de_l_app)
        yield from _noeuds(fichier)
        yield from _concatenations(fichier)
        yield from _etat_de_module(fichier)
        yield from _etat_de_classe(fichier)
        yield from _definitions(fichier)
        yield from _etat_modifie(fichier)
        yield from _etat_par_fermeture(fichier)
        yield from _classes_en_valeur(fichier)
        yield from _routeurs_confines(fichier)
        yield from _types_et_conversions(fichier)
        yield from _miroir_de_la_portee(fichier)
        if chemin.startswith(("app/modeles/", "app/formulaires/")):
            yield from _colonnes(fichier)
        if chemin.startswith("app/pages/"):
            yield from _asynchrones(fichier)


# Modules du socle dont les classes croisent celles de l'app (héritage, objets passés) : leurs
# membres « _x » sont les noms protégés (regles_code._membres_proteges).
_MODULES_PROTEGES = ("socle/objets.py", "socle/base.py", "socle/formulaires.py",
                     "socle/identite.py", "socle/portee.py")


def noms_proteges_du_socle(analyse: Analyse) -> frozenset[str]:
    """Membres « _x » (méthodes, attributs de classe, self._x = …) des classes de ces modules,
    lus dans socle/ de l'app (zone socle, vérifiée par le manifeste), plus PROTEGES_CONNUS."""
    noms: set[str] = set(PROTEGES_CONNUS)
    for chemin in _MODULES_PROTEGES:
        if analyse.zone(chemin) != SOCLE or not analyse.existe(chemin):
            continue
        try:
            arbre = analyse.arbre(chemin)
        except ErreurSocleCheck:
            continue
        for classe in ast.walk(arbre):
            if not isinstance(classe, ast.ClassDef):
                continue
            for noeud in ast.walk(classe):
                nom = None
                if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
                    nom = noeud.name
                elif isinstance(noeud, ast.Attribute) and isinstance(noeud.ctx, ast.Store):
                    nom = noeud.attr
                elif isinstance(noeud, ast.AnnAssign | ast.Assign):
                    cibles = noeud.targets if isinstance(noeud, ast.Assign) else [noeud.target]
                    noms.update(
                        c.id for c in cibles if isinstance(c, ast.Name) and _prive(c.id)
                    )
                if nom is not None and _prive(nom):
                    noms.add(nom)
    return frozenset(noms)


def _prive(nom: str) -> bool:
    return nom.startswith("_") and not (nom.startswith("__") and nom.endswith("__"))


def _avec_imports_relatifs(
    chemin: str, arbre: ast.Module, importes: dict[str, str]
) -> dict[str, str]:
    """Imports relatifs du module résolus en app.… (la résolution les refuse ensuite comme tout
    nom de l'app, mais les classes importées se reconnaissent par leur module)."""
    paquet = chemin.removesuffix(".py").split("/")[:-1]
    resultat = dict(importes)
    for noeud in arbre.body:
        if isinstance(noeud, ast.ImportFrom) and noeud.level:
            if noeud.level > len(paquet):
                continue
            base = paquet[: len(paquet) - noeud.level + 1]
            module = ".".join([*base, *([noeud.module] if noeud.module else [])])
            for alias in noeud.names:
                resultat[alias.asname or alias.name] = f"{module}.{alias.name}"
    return resultat


def _docstrings(arbre: ast.Module) -> frozenset[int]:
    ids: set[int] = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            premier = noeud.body[0] if noeud.body else None
            if isinstance(premier, ast.Expr) and isinstance(premier.value, ast.Constant):
                ids.add(id(premier.value))
    return frozenset(ids)


def _imports(fichier: _Fichier) -> Iterator[Constat]:
    """Codes précis des noms importés (la liste blanche, elle, refuse tout import non listé)."""
    for noeud in ast.walk(fichier.arbre):
        if isinstance(noeud, ast.ImportFrom):
            for alias in noeud.names:
                yield from _nom_importe(fichier, alias.name, noeud.lineno)


def _reprises(fichier: _Fichier, modules: _ModulesDeLApp) -> Iterator[Constat]:
    """D'un module de l'app, on n'importe que ce qu'il définit (classe, fonction, constante,
    énumération) ou reprend de l'app : un nom qu'il a lui-même importé d'une bibliothèque ou du
    socle (from app.modeles.demandes import mapped_column, from app.services.x import envoyer)
    passerait outre la liste blanche du dossier qui l'emploie (sqlalchemy dans un formulaire,
    socle.http dans une page). Vaut pour « from app.x import nom », les imports relatifs et
    « module.nom » d'un module de l'app importé (import app.x as m, from app import x)."""
    paquet = fichier.chemin.removesuffix(".py").split("/")[:-1]
    sous_modules: dict[str, str] = {}  # nom local → module de l'app
    for noeud in ast.walk(fichier.arbre):
        if isinstance(noeud, ast.Import):
            for alias in noeud.names:
                if alias.asname and _de_l_app(alias.name):
                    sous_modules[alias.asname] = alias.name
            continue
        if not isinstance(noeud, ast.ImportFrom):
            continue
        module = _module_absolu(paquet, noeud)
        if module is None or not _de_l_app(module):
            continue
        for alias in noeud.names:
            if modules.lire(f"{module}.{alias.name}") is not None:
                sous_modules[alias.asname or alias.name] = f"{module}.{alias.name}"
                continue
            origine = _origine_importee(modules, module, alias.name)
            if origine is not None:
                yield _reprise(fichier, noeud.lineno, module, alias.name, origine)
    for noeud in ast.walk(fichier.arbre):
        if (
            isinstance(noeud, ast.Attribute)
            and isinstance(noeud.value, ast.Name)
            and noeud.value.id in sous_modules
            and fichier.liaisons[noeud.value.id] == 1
        ):
            module = sous_modules[noeud.value.id]
            origine = _origine_importee(modules, module, noeud.attr)
            if origine is not None:
                yield _reprise(fichier, noeud.lineno, module, noeud.attr, origine)


def _de_l_app(module: str) -> bool:
    return module == "app" or module.startswith("app.")


def _module_absolu(paquet: list[str], noeud: ast.ImportFrom) -> str | None:
    if not noeud.level:
        return noeud.module
    if noeud.level > len(paquet):
        return None
    base = paquet[: len(paquet) - noeud.level + 1]
    return ".".join([*base, *([noeud.module] if noeud.module else [])])


def _origine_importee(modules: _ModulesDeLApp, module: str, nom: str) -> str | None:
    """Module d'origine (hors de l'app) d'un nom que le module de l'app lie par un import, au
    niveau du module ; None si le nom y est défini, repris de l'app, ou inconnu."""
    lu = modules.lire(module)
    if lu is None:
        return None
    paquet = lu[0].removesuffix(".py").split("/")[:-1]
    for noeud in _hors_fonctions(lu[1]):
        if isinstance(noeud, ast.Import):
            for alias in noeud.names:
                local = alias.asname or alias.name.split(".")[0]
                if local == nom and not _de_l_app(alias.name):
                    return alias.name
        elif isinstance(noeud, ast.ImportFrom):
            source = _module_absolu(paquet, noeud)
            for alias in noeud.names:
                if (alias.asname or alias.name) == nom and not (source and _de_l_app(source)):
                    return f"{source or '?'}.{alias.name}"
    return None


def _reprise(fichier: _Fichier, ligne: int, module: str, nom: str, origine: str) -> Constat:
    detail = (
        f"« {nom} » pris de {module} refusé : ce module l'importe lui-même de « {origine} ». "
        "D'un module de l'app, importe seulement ce qu'il définit (classe, fonction, constante, "
        f"StrEnum) ; un nom d'une bibliothèque ou du socle s'importe de son module d'origine, là "
        f"où la liste blanche l'admet pour {fichier.chemin} (configs/imports.toml)."
    )
    return constat("S11", fichier.chemin, ligne, detail)


def _nom_importe(fichier: _Fichier, nom: str, ligne: int) -> Iterator[Constat]:
    chemin = fichier.chemin
    if nom in _IMPORTS_SQL and not fichier.dans_depots:
        yield constat("S14", chemin, ligne, f"Import de « {nom} » hors de app/depots/.")
    if nom in _SQL_BRUT:
        yield constat("S14", chemin, ligne, f"« {nom} » interdit : SQL écrit en texte.")
    if nom in _CACHES:
        yield constat("S12", chemin, ligne, f"Cache « {nom} » interdit.")
    if nom in _NOMS_COOKIES:
        yield constat("S18", chemin, ligne, f"« {nom} » interdit dans app/.")
    if _NOMS_CI.search(nom):
        yield constat("S13", chemin, ligne, f"Import de « {nom} » interdit dans app/.")


def _noeuds(fichier: _Fichier) -> Iterator[Constat]:
    for noeud in ast.walk(fichier.arbre):
        if isinstance(noeud, ast.Attribute):
            yield from _attribut(fichier, noeud)
        elif isinstance(noeud, ast.MatchClass):
            # « case C(nom=x) » lit l'attribut « nom » : mêmes règles que « objet.nom ».
            for nom in noeud.kwd_attrs:
                yield from _attribut(fichier, _lecture(nom, noeud.lineno))
        elif isinstance(noeud, ast.Name):
            yield from _nom(fichier, noeud)
        elif isinstance(noeud, ast.Call):
            yield from _appel(fichier, noeud)
        elif isinstance(noeud, ast.Global | ast.Nonlocal):
            mot = "global" if isinstance(noeud, ast.Global) else "nonlocal"
            yield constat("S12", fichier.chemin, noeud.lineno, f"Instruction « {mot} » interdite.")
        elif isinstance(noeud, ast.Constant) and id(noeud) not in fichier.docstrings:
            if isinstance(noeud.value, str | bytes):
                yield from _chaine(fichier, noeud)


def _lecture(nom: str, ligne: int) -> ast.Attribute:
    """Lecture d'un attribut par son nom (motif de classe, hasattr), vue comme « objet.nom »."""
    return ast.Attribute(value=ast.Name(id="objet", ctx=ast.Load()), attr=nom, lineno=ligne)


def _attribut(fichier: _Fichier, noeud: ast.Attribute) -> Iterator[Constat]:
    chemin, ligne, nom = fichier.chemin, noeud.lineno, noeud.attr
    if nom in _ATTRIBUTS_BRUTS or nom in _ENVIRONNEMENT or nom == "dependency_overrides":
        yield constat("S10", chemin, ligne, f"Accès brut « .{nom} » interdit.")
    if nom in _IMPORTS_BRUTS:
        yield constat("S10", chemin, ligne, f"Usage de « {nom} » interdit dans app/.")
    if nom in _CACHES:
        yield constat("S12", chemin, ligne, f"Cache « .{nom} » interdit.")
    if _ATTRIBUTS_CI.search(nom):
        detail = f"« .{nom} » : le code ne doit pas reconnaître les essais."
        yield constat("S13", chemin, ligne, detail)
    if nom in _ATTRIBUTS_SQL and not fichier.dans_depots:
        yield constat("S14", chemin, ligne, f"« .{nom} » hors de app/depots/.")
    if nom in _ATTRIBUTS_SQL_PARTOUT:
        detail = (
            f"« .{nom} » interdit dans app/, dépôts compris : connexion, session, événement, SQL "
            "en texte ou table, colonne, mapper Core, qui échappent à la portée. Une relation "
            "s'appelle autrement que « parent » ou « table » (par exemple « parente »), et un "
            "tableau pandas donne ses colonnes par list(tableau)."
        )
        yield constat("S14", chemin, ligne, detail)
    if nom in _NOMS_COOKIES:
        yield constat("S18", chemin, ligne, f"« {nom} » interdit dans app/.")


def _nom(fichier: _Fichier, noeud: ast.Name) -> Iterator[Constat]:
    chemin, ligne, nom = fichier.chemin, noeud.lineno, noeud.id
    if nom in _ENVIRONNEMENT or nom == "dependency_overrides":
        yield constat("S10", chemin, ligne, f"Accès brut « {nom} » interdit.")
    if nom in _CACHES:
        yield constat("S12", chemin, ligne, f"Cache « {nom} » interdit.")
    if _NOMS_CI.search(nom):
        detail = f"« {nom} » : le code ne doit pas reconnaître les essais."
        yield constat("S13", chemin, ligne, detail)
    if nom in _NOMS_COOKIES:
        yield constat("S18", chemin, ligne, f"« {nom} » interdit dans app/.")


def _appel(fichier: _Fichier, noeud: ast.Call) -> Iterator[Constat]:
    chemin, ligne = fichier.chemin, noeud.lineno
    nom = _nom_appele(noeud.func)
    if nom in ("Header", "Cookie"):
        yield constat("S10", chemin, ligne, f"« {nom}( » interdit : utilise Moi.")
    if fichier.qualifier(noeud.func) in _ENVOIS:
        yield constat("S10", chemin, ligne, FORME_ENVOI)
    # Par nom ou par attribut (sa.select) : hors dépôts, aucune requête ; nulle part du SQL texte.
    if (
        nom in _FONCTIONS_SQL
        and not fichier.dans_depots
        and _appel_sql(noeud.func)
        and not _est_route(fichier, noeud.func)  # @routeur.delete : refus propre (_decorateur)
    ):
        yield constat("S14", chemin, ligne, f"« {nom}( » hors de app/depots/.")
    fonction = noeud.func
    direct = isinstance(fonction, ast.Name) or (
        isinstance(fonction, ast.Attribute) and isinstance(fonction.value, ast.Name)
    )
    if nom in _SQL_BRUT and direct:
        yield constat("S14", chemin, ligne, f"« {nom}( » interdit : SQL écrit en texte.")
    if nom in _APPELS_CORE and isinstance(fonction, ast.Name):
        detail = f"« {nom}( » interdit : table ou colonne Core, hors du modèle et de sa portée."
        yield constat("S14", chemin, ligne, detail)
    if nom == "hasattr" and len(noeud.args) == 2:
        texte = noeud.args[1]
        if isinstance(texte, ast.Constant) and isinstance(texte.value, str):
            yield from _attribut(fichier, _lecture(texte.value, ligne))
    if nom in ("HTMLResponse", "Markup"):
        yield constat("S15", chemin, ligne, f"« {nom}( » interdit : le HTML vient des gabarits.")
    if nom in ("mapped_column", "Column") and _cle_etrangere_sans_index(noeud):
        yield constat("S23", chemin, ligne, "Clé étrangère sans index=True.")


def _miroir_de_la_portee(fichier: _Fichier) -> Iterator[Constat]:
    """S14 : ce que la portée refuserait à l'exécution (socle/portee.py), relevé à la lecture :
    .params(…), paramètres d'exécution, func.<nom> hors FONCTIONS_ADMISES, MATCH, REGEXP et
    opérateurs bit à bit sur une colonne, type_coerce."""
    for noeud in ast.walk(fichier.arbre):
        raison: str | None = None
        if isinstance(noeud, ast.Name | ast.Attribute):
            nom = noeud.id if isinstance(noeud, ast.Name) else noeud.attr
            if nom == "type_coerce":
                raison = "type_coerce change le type d'une colonne sans la convertir"
        if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Attribute):
            raison = _refus_de_la_portee(fichier, noeud, noeud.func)
        if raison is not None:
            detail = (
                f"« {ast.unparse(noeud)[:50]} » : {raison}, que la portée refuse à l'exécution "
                f"(erreur 500). Formes admises : {_FORMES_DE_LA_PORTEE}."
            )
            yield constat("S14", fichier.chemin, noeud.lineno, detail)


def _refus_de_la_portee(fichier: _Fichier, appel: ast.Call, fonction: ast.Attribute) -> str | None:
    nom = fonction.attr
    if nom == "params":
        return "valeurs de paramètres imposées par .params()"
    if nom in _EXECUTIONS and (len(appel.args) > 1 or appel.keywords):
        return "paramètres d'exécution passés avec la requête"
    qualifie = fichier.qualifier(fonction) or ""
    if qualifie.startswith("sqlalchemy.func."):
        fonction_sql = qualifie.removeprefix("sqlalchemy.func.")
        if "." in fonction_sql or fonction_sql.lower() not in FONCTIONS_ADMISES:
            return f"fonction SQL « {fonction_sql} » hors de la liste admise"
    if nom in _OPERATEURS_REFUSES and _colonne_de_modele(fichier, fonction.value):
        return f"opérateur SQL « {nom} » sur une colonne"
    return None


def _colonne_de_modele(fichier: _Fichier, expression: ast.expr) -> bool:
    """Modele.champ (classe importée de app.modeles) ou self.modele.champ."""
    attributs: list[str] = []
    while isinstance(expression, ast.Attribute):
        attributs.insert(0, expression.attr)
        expression = expression.value
    if not isinstance(expression, ast.Name) or not attributs:
        return False
    if expression.id in {"self", "cls"}:
        return attributs[0] == "modele" and len(attributs) > 1
    return fichier.importes.get(expression.id, "").startswith("app.modeles.")


def _appel_sql(fonction: ast.expr) -> bool:
    """select(…), sa.select(…) ; pas une méthode d'un objet (ensemble.union(…), d.update(…))."""
    if isinstance(fonction, ast.Name):
        return True
    return isinstance(fonction, ast.Attribute) and fonction.attr in {"select", "insert", "delete"}


def _cle_etrangere_sans_index(appel: ast.Call) -> bool:
    if not any(isinstance(a, ast.Call) and _nom_appele(a.func) == "ForeignKey" for a in appel.args):
        return False
    return not any(
        k.arg == "index" and isinstance(k.value, ast.Constant) and k.value.value is True
        for k in appel.keywords
    )


def _chaine(fichier: _Fichier, noeud: ast.Constant) -> Iterator[Constat]:
    valeur = noeud.value
    texte = valeur.decode("latin-1") if isinstance(valeur, bytes) else str(valeur)
    yield from _texte(fichier, texte, noeud.lineno)


def _concatenations(fichier: _Fichier) -> Iterator[Constat]:
    """Textes assemblés (f-string, « + ») : mêmes contrôles que sur un texte écrit d'un bloc."""
    vus: set[int] = set()
    for noeud in ast.walk(fichier.arbre):
        if id(noeud) in vus or not isinstance(noeud, ast.JoinedStr | ast.BinOp):
            continue
        morceaux = _morceaux(noeud, vus)
        if morceaux is not None and sum(1 for m in morceaux if m is not None) > 1:
            texte = "".join("x" if m is None else m for m in morceaux)
            yield from _texte(fichier, texte, noeud.lineno)


def _texte(fichier: _Fichier, texte: str, ligne: int) -> Iterator[Constat]:
    chemin = fichier.chemin
    if _CHAINES_BRUTES.search(texte):
        yield constat("S10", chemin, ligne, "Nom d'en-tête d'identité dans une chaîne.")
    trouve = _CHAINES_CI.search(texte)
    if trouve:
        detail = f"Chaîne « {trouve.group()} » : le code ne doit pas reconnaître la CI."
        yield constat("S13", chemin, ligne, detail)
    if len(_BALISE.findall(texte)) >= 2 or "text/html" in texte.lower():
        yield constat("S15", chemin, ligne, "HTML dans une chaîne Python.")
    if fichier.chemin.startswith("app/pages/") and texte.startswith("/"):
        segments = _SEPARATEURS_CHEMIN.split(texte)
        mot = next((s for s in segments if _MOTS_CONNEXION.fullmatch(s)), None)
        if mot:
            detail = f"Chemin « {texte} » : connexion maison (« {mot} »)."
            yield constat("S17", chemin, ligne, detail)
    if "grant_type" in texte.lower():
        yield constat("S17", chemin, ligne, "Chaîne « grant_type » : connexion maison.")
    if _CHAINES_COOKIES.search(texte):
        detail = "En-tête Set-Cookie ou Access-Control-* dans une chaîne."
        yield constat("S18", chemin, ligne, detail)


def _etat_de_module(fichier: _Fichier) -> Iterator[Constat]:
    """Liste blanche des instructions de niveau module (S12) : rien qui garde un état, rien qui
    s'exécute au chargement hors des déclarations."""
    for rang, noeud in enumerate(fichier.arbre.body):
        if rang == 0 and _est_docstring(noeud):
            continue
        if isinstance(noeud, (*_DECLARATIONS, ast.Import, ast.ImportFrom, ast.Global)):
            continue  # global : déjà refusé (_noeuds)
        if _bloc_de_typage(noeud):
            continue
        if fichier.chemin == "app/principal.py" and _est_creation(noeud):
            continue  # app = creer_app(…, routeurs=[…]) : forme exacte contrôlée par S19
        if isinstance(noeud, ast.Assign | ast.AnnAssign) and _routeur_mal_forme(fichier, noeud):
            detail = f"« {_debut(noeud)} » refusé : {FORME_ROUTEUR}."
            yield constat_propre("S12", fichier.chemin, noeud.lineno, detail, MESSAGE_ROUTEUR)
            continue
        if isinstance(noeud, ast.Assign | ast.AnnAssign):
            yield from _valeur_posee(
                fichier, noeud, "Valeur au niveau du module partagée entre requêtes", module=True
            )
            continue
        detail = f"Instruction « {_debut(noeud)} » refusée : {_FORME_MODULE}."
        yield constat("S12", fichier.chemin, noeud.lineno, detail)


_DECLARATIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.TypeAlias, ast.Pass)


def _routeur_mal_forme(fichier: _Fichier, noeud: ast.Assign | ast.AnnAssign) -> bool:
    """« routeur = Routeur(…) » avec autre chose que prefix= (dependencies, tags, un positionnel)
    : Routeur du socle n'a que ce paramètre."""
    valeur = noeud.value
    return (
        isinstance(valeur, ast.Call)
        and fichier.au_chargement(valeur.func) == ROUTEUR
        and (bool(valeur.args) or any(k.arg != "prefix" for k in valeur.keywords))
    )


def _est_docstring(noeud: ast.stmt) -> bool:
    return (
        isinstance(noeud, ast.Expr)
        and isinstance(noeud.value, ast.Constant)
        and isinstance(noeud.value.value, str)
    )


def _bloc_de_typage(noeud: ast.stmt) -> bool:
    """« if TYPE_CHECKING: » suivi d'imports seulement, sans else (S04 en dit plus)."""
    return (
        isinstance(noeud, ast.If)
        and isinstance(noeud.test, ast.Name)
        and noeud.test.id == "TYPE_CHECKING"
        and not noeud.orelse
        and all(isinstance(i, ast.Import | ast.ImportFrom) for i in noeud.body)
    )


def _debut(noeud: ast.stmt) -> str:
    texte = ast.unparse(noeud).splitlines()[0] if ast.unparse(noeud) else type(noeud).__name__
    return texte if len(texte) <= 50 else texte[:47] + "…"


def _valeur_posee(
    fichier: _Fichier, noeud: ast.Assign | ast.AnnAssign, quoi: str, *, module: bool = False
) -> Iterator[Constat]:
    cibles = noeud.targets if isinstance(noeud, ast.Assign) else [noeud.target]
    if not all(_cible_de_noms(c) for c in cibles):
        detail = (
            f"« {_debut(noeud)} » modifie un objet hors d'une fonction ; {quoi.lower()} : "
            "une affectation de niveau module ou de classe pose un nom, rien d'autre."
        )
        yield constat("S12", fichier.chemin, noeud.lineno, detail)
        return
    if noeud.value is None:
        return
    noms = [c.id for c in cibles if isinstance(c, ast.Name)]
    if noms == ["__all__"] and _liste_de_textes(noeud.value):
        return
    alias = _alias(fichier, noeud.value) if module else None
    if alias is not None:
        detail = (
            f"« {_debut(noeud)} » refusé : alias de la classe ou de la fonction « {alias} » au "
            "niveau du module (il échapperait aux règles qui suivent son nom : motif de classe, "
            "décorateur, état). Emploie le nom lui-même, ou écris « type Nom = … » pour un type."
        )
        yield constat("S12", fichier.chemin, noeud.lineno, detail)
        return
    raison = _raison_mutable(noeud.value, fichier)
    if raison:
        yield constat("S12", fichier.chemin, noeud.lineno, f"{quoi} : {raison}.")


def _alias(fichier: _Fichier, valeur: ast.expr) -> str | None:
    """Nom d'une classe ou d'une fonction (def, class ou import du fichier, ou attribut d'un
    module importé, ou méthode d'une classe du fichier) posé tel quel ; None sinon."""
    if isinstance(valeur, ast.Name):
        definis = {
            n.name
            for n in fichier.arbre.body
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        }
        importes = {
            (a.asname or a.name).split(".")[0]
            for n in ast.walk(fichier.arbre)
            if isinstance(n, ast.Import | ast.ImportFrom)
            for a in n.names
        }
        return valeur.id if valeur.id in definis | importes else None
    if not isinstance(valeur, ast.Attribute):
        return None
    racine: ast.expr = valeur
    while isinstance(racine, ast.Attribute):
        racine = racine.value
    if not isinstance(racine, ast.Name):
        return None
    if racine.id in fichier.modules:
        return ast.unparse(valeur)
    for classe in fichier.arbre.body:
        if isinstance(classe, ast.ClassDef) and classe.name == racine.id:
            methodes = {
                n.name
                for n in classe.body
                if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
            }
            if valeur.attr in methodes:
                return ast.unparse(valeur)
    return None


def _cible_de_noms(cible: ast.expr) -> bool:
    if isinstance(cible, ast.Name):
        return True
    return isinstance(cible, ast.Tuple | ast.List) and all(_cible_de_noms(e) for e in cible.elts)


def _etat_de_classe(fichier: _Fichier) -> Iterator[Constat]:
    """Corps de classe : liste blanche d'instructions ; un attribut de classe est partagé par toutes
    les instances, donc entre requêtes (S12).

    Seul un champ annoté (pas ClassVar) d'une classe qui hérite directement de Formulaire peut
    avoir une valeur par défaut mutable : pydantic la copie pour chaque instance. Ni le dossier
    (app/formulaires), ni un héritage indirect ne suffisent.
    """
    for classe in ast.walk(fichier.arbre):
        if not isinstance(classe, ast.ClassDef):
            continue
        formulaire = any(fichier.qualifier(b) == FORMULAIRE for b in classe.bases)
        yield from _protocole_ou_enumeration(fichier, classe)
        yield from _regles_d_acces(fichier, classe)
        for rang, noeud in enumerate(classe.body):
            if (rang == 0 and _est_docstring(noeud)) or isinstance(noeud, _DECLARATIONS):
                continue
            if _est_points(noeud):
                continue
            if not isinstance(noeud, ast.Assign | ast.AnnAssign):
                detail = (
                    f"Instruction « {_debut(noeud)} » dans la classe « {classe.name} » refusée : "
                    f"{_FORME_CLASSE}."
                )
                yield constat("S12", fichier.chemin, noeud.lineno, detail)
                continue
            noms = [c.id for c in _cibles(noeud) if isinstance(c, ast.Name)]
            if set(noms) & _DECLARATIONS_DE_CLASSE:
                continue
            if set(noms) & _REGLES_D_ACCES and fichier.chemin.startswith("app/depots/"):
                continue  # forme propre, plus étroite : _regles_d_acces
            if formulaire and _champ_de_formulaire(noeud):
                continue
            quoi = f"Attribut de la classe « {classe.name} », partagé"
            yield from _valeur_posee(fichier, noeud, quoi)


def _protocole_ou_enumeration(fichier: _Fichier, classe: ast.ClassDef) -> Iterator[Constat]:
    """Un Protocol de l'app ne déclare que des méthodes, une énumération aucune annotation sans
    valeur : un attribut déclaré là laisserait modifier, à travers le protocole (après cast ou
    par un paramètre) ou sur un membre partagé, un objet commun à toutes les requêtes."""
    bases = {fichier.au_chargement(b.value if isinstance(b, ast.Subscript) else b)
             for b in classe.bases}
    if "typing.Protocol" in bases:
        for noeud in classe.body:
            decorateurs = getattr(noeud, "decorator_list", [])
            if isinstance(noeud, ast.AnnAssign | ast.Assign) or any(
                not isinstance(d, ast.Name) or d.id != "abstractmethod" for d in decorateurs
            ):
                detail = (
                    f"« {_debut(noeud)} » dans le protocole « {classe.name} » refusé : un "
                    "Protocol de l'app ne déclare que des méthodes (def total(self) -> int: ...), "
                    "ni attribut ni @property ; un attribut déclaré laisserait modifier à travers "
                    "lui un objet partagé. Pour des données, écris une @dataclass et passe-la."
                )
                yield constat("S12", fichier.chemin, noeud.lineno, detail)
    elif bases & _ENUMERATIONS:
        for noeud in classe.body:
            if isinstance(noeud, ast.AnnAssign) and noeud.value is None:
                detail = (
                    f"« {_debut(noeud)} » dans l'énumération « {classe.name} » refusé : une "
                    "annotation sans valeur ferait poser cet attribut sur un membre, partagé "
                    "par toutes les requêtes. Une donnée par membre s'écrit dans sa valeur "
                    "(PRINCIPAL = \"principal\") ou se calcule par une méthode ou une "
                    "@property de l'énumération."
                )
                yield constat("S12", fichier.chemin, noeud.lineno, detail)


def _regles_d_acces(fichier: _Fichier, classe: ast.ClassDef) -> Iterator[Constat]:
    """voir_tout et ecrire_commun (D1) : dans le corps d'une classe de app/depots/, un rôle ou un
    tuple de rôles écrits en toutes lettres (voir_tout peut valoir None) ; le socle compare les
    règles de chaque dépôt d'un modèle, et un nom, une liste ou un calcul y échapperaient à la
    lecture. Hors d'un dépôt, ces noms ne se déclarent pas (ils n'auraient aucun effet), sauf
    un champ annoté bool d'une classe qui n'est pas un dépôt (case « voir toutes les demandes »
    d'un formulaire, @dataclass de droits) ; le socle refuserait d'ailleurs un booléen comme
    règle d'un dépôt (lire_roles)."""
    for noeud in classe.body:
        if not isinstance(noeud, ast.Assign | ast.AnnAssign):
            continue
        for nom in (c.id for c in _cibles(noeud) if isinstance(c, ast.Name)):
            if nom not in _REGLES_D_ACCES:
                continue
            if not fichier.chemin.startswith("app/depots/"):
                if _champ_booleen(noeud) and not _herite_d_un_depot(fichier, classe):
                    continue
                detail = (
                    f"« {classe.name}.{nom} » refusé : {nom} ne se déclare que dans le corps "
                    f"d'un dépôt (app/depots/). {FORME_REGLES_D_ACCES}."
                )
                yield constat_propre(
                    "S12", fichier.chemin, noeud.lineno, detail, REGLE_D_ACCES_HORS_DEPOT
                )
            elif noeud.value is not None and not _roles_ecrits(noeud.value, nom):
                detail = (
                    f"« {_debut(noeud)} » refusé dans le dépôt « {classe.name} » : "
                    f"{FORME_REGLES_D_ACCES}."
                )
                yield constat("S12", fichier.chemin, noeud.lineno, detail)


def _champ_booleen(noeud: ast.Assign | ast.AnnAssign) -> bool:
    """Champ annoté d'un type booléen (bool, bool | None, Optional[bool], Annotated[bool, …]),
    sans valeur ou d'une valeur qui n'a pas la forme d'une règle d'accès (None, un booléen,
    Field(…) ou field(…)) : un champ, pas une règle d'accès. Un texte, un tuple ou un nom en
    valeur restent refusés."""
    return (
        isinstance(noeud, ast.AnnAssign)
        and _type_booleen(noeud.annotation)
        and (
            noeud.value is None
            or isinstance(noeud.value, ast.Call)
            or (
                isinstance(noeud.value, ast.Constant)
                and (noeud.value.value is None or isinstance(noeud.value.value, bool))
            )
        )
    )


def _type_booleen(annotation: ast.expr) -> bool:
    """bool, bool | None, Optional[bool] ou Annotated[bool, …] (typing. admis devant)."""
    if isinstance(annotation, ast.Name):
        return annotation.id == "bool"
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        cotes = (annotation.left, annotation.right)
        sans_none = [c for c in cotes if not (isinstance(c, ast.Constant) and c.value is None)]
        return len(sans_none) == 1 and _type_booleen(sans_none[0])
    if isinstance(annotation, ast.Subscript):
        tete = annotation.value
        nom = tete.id if isinstance(tete, ast.Name) else getattr(tete, "attr", "")
        if nom == "Optional":
            return _type_booleen(annotation.slice)
        if nom == "Annotated" and isinstance(annotation.slice, ast.Tuple):
            return bool(annotation.slice.elts) and _type_booleen(annotation.slice.elts[0])
    return False


def _herite_d_un_depot(fichier: _Fichier, classe: ast.ClassDef) -> bool:
    return any(
        fichier.qualifier(b.value if isinstance(b, ast.Subscript) else b) == DEPOT
        for b in classe.bases
    )


def _roles_ecrits(valeur: ast.expr, nom: str) -> bool:
    """Un rôle ("valideur"), un tuple non vide de rôles (("valideur", "compta")), ou None pour
    voir_tout ; chacun en texte littéral."""
    if isinstance(valeur, ast.Constant):
        return isinstance(valeur.value, str) or (valeur.value is None and nom == "voir_tout")
    if not isinstance(valeur, ast.Tuple) or not valeur.elts:
        return False
    return all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in valeur.elts)


def _champ_de_formulaire(noeud: ast.Assign | ast.AnnAssign) -> bool:
    """Champ annoté (pas ClassVar) : pydantic copie sa valeur par défaut pour chaque instance."""
    return (
        isinstance(noeud, ast.AnnAssign)
        and isinstance(noeud.target, ast.Name)
        and not _classvar(noeud.annotation)
    )


def _cibles(noeud: ast.Assign | ast.AnnAssign) -> list[ast.expr]:
    return list(noeud.targets) if isinstance(noeud, ast.Assign) else [noeud.target]


def _est_points(noeud: ast.stmt) -> bool:
    return (
        isinstance(noeud, ast.Expr)
        and isinstance(noeud.value, ast.Constant)
        and noeud.value.value is Ellipsis
    )


def _definitions(fichier: _Fichier) -> Iterator[Constat]:
    """Ce qu'une définition évalue une fois pour toutes : décorateurs (liste blanche de noms
    qualifiés, [etat].decorateurs_nus et decorateurs_appeles, plus @routeur.get(…) d'un routeur
    du module ; jamais un nom de l'app : l'objet décoré, posé au niveau du module, garderait
    l'état du décorateur) et valeurs par défaut des paramètres (immuables), partagés entre les
    appels ; « := » hors d'une fonction."""
    de_l_app = _definis_par_l_app(fichier.arbre)
    accesseurs = _accesseurs_de_proprietes(fichier)
    for noeud in ast.walk(fichier.arbre):
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            for decorateur in noeud.decorator_list:
                if id(decorateur) not in accesseurs:
                    yield from _decorateur(fichier, decorateur, de_l_app)
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            arguments = noeud.args
            for defaut in [*arguments.defaults, *arguments.kw_defaults]:
                raison = _raison_mutable(defaut, fichier) if defaut is not None else None
                if raison and defaut is not None:
                    detail = (
                        f"Valeur par défaut d'un paramètre, partagée entre les appels : {raison}."
                    )
                    yield constat("S12", fichier.chemin, defaut.lineno, detail)
    for noeud in _hors_fonctions(fichier.arbre):
        if isinstance(noeud, ast.NamedExpr):
            detail = (
                "« := » hors d'une fonction refusé : il pose une valeur partagée entre requêtes."
            )
            yield constat("S12", fichier.chemin, noeud.lineno, detail)


_FORMES_DE_DECORATEUR = (
    "@dataclass, @dataclass(…), @total_ordering, @contextmanager, @unique, @overload, "
    "@abstractmethod, @staticmethod, @classmethod, @property (et son @x.setter, @x.deleter), "
    "@field_validator(…), @model_validator(…), @validates(…), "
    "@routeur.get(…) et @routeur.post(…)"
)
_ACCESSEURS = frozenset({"setter", "deleter"})


def _accesseurs_de_proprietes(fichier: _Fichier) -> frozenset[int]:
    """Décorateurs « @x.setter » et « @x.deleter » d'une méthode « x » écrite dans le corps d'une
    classe après « @property def x » (property de Python, nue) : ils complètent la propriété de
    la classe et ne gardent aucun état."""
    admis: set[int] = set()
    for classe in ast.walk(fichier.arbre):
        if not isinstance(classe, ast.ClassDef):
            continue
        proprietes: set[str] = set()
        for methode in classe.body:
            if not isinstance(methode, ast.FunctionDef):
                continue
            for decorateur in methode.decorator_list:
                if fichier.au_chargement(decorateur) == "builtins.property":
                    proprietes.add(methode.name)
                elif (
                    isinstance(decorateur, ast.Attribute)
                    and decorateur.attr in _ACCESSEURS
                    and isinstance(decorateur.value, ast.Name)
                    and decorateur.value.id == methode.name
                    and methode.name in proprietes
                    and len(methode.decorator_list) == 1
                ):
                    admis.add(id(decorateur))
    return frozenset(admis)


def _decorateur(
    fichier: _Fichier, decorateur: ast.expr, de_l_app: frozenset[str]
) -> Iterator[Constat]:
    """Un décorateur est évalué une fois, au chargement : seulement un décorateur de la liste
    blanche (nom qualifié, résolu par les imports du fichier : @defaultdict, @functools.cache ou
    une fonction de l'app nommée « dataclass » sont refusés), ou la route d'un routeur du module,
    avec des arguments admis (_raison_mutable) sans nom de l'app (sauf la fonction d'un
    Depends(…))."""
    texte = ast.unparse(decorateur)[:40]
    appele = isinstance(decorateur, ast.Call)
    fonction = decorateur.func if isinstance(decorateur, ast.Call) else decorateur
    route = appele and _est_route(fichier, fonction)
    if route and isinstance(fonction, ast.Attribute) and fonction.attr in _VERBES_REFUSES:
        detail = (
            f"Route « @{texte} » refusée : méthode {fonction.attr.upper()} ; le socle n'admet "
            "que GET (lire) et POST (écrire)."
        )
        yield constat_propre("S12", fichier.chemin, decorateur.lineno, detail, METHODE_DE_ROUTE)
        return
    raison: str | None = None
    if not route:
        qualifie = (
            fichier.au_chargement(fonction)
            if isinstance(fonction, ast.Name | ast.Attribute)
            else None
        )
        admis = fichier.liste.decorateurs_appeles if appele else fichier.liste.decorateurs_nus
        if qualifie is None or qualifie not in admis:
            racine = _racine_de_decorateur(decorateur)
            origine = (
                f"« {racine} » vient de l'app (l'objet décoré garderait son état d'une requête "
                "à l'autre ; appelle la fonction de l'app directement)"
                if racine in de_l_app
                else f"« {qualifie or texte} » n'est pas un décorateur admis"
            )
            raison = f"{origine} ; décorateurs admis : {_FORMES_DE_DECORATEUR}"
    if raison is None and (nom := _nom_de_l_app(fichier, decorateur, de_l_app)) is not None:
        raison = (
            f"« {nom} » vient de l'app : passé au décorateur, il est lié une fois pour toutes "
            "(seule la fonction d'un Depends(…) est admise) ; écris la valeur elle-même "
            "(exiger(\"valideur\"))"
        )
    if raison is None and isinstance(decorateur, ast.Call):
        raison = _arguments_de_decorateur(fichier, decorateur, route=route)
    if raison is not None:
        detail = (
            f"Décorateur « @{texte} » refusé : {raison}. Un décorateur vient du socle ou d'une "
            "bibliothèque (@dataclass(frozen=True), @routeur.get(\"/x\")), avec des valeurs "
            "immuables."
        )
        yield constat("S12", fichier.chemin, decorateur.lineno, detail)


def _est_route(fichier: _Fichier, fonction: ast.expr) -> bool:
    """« routeur.get » (post, put, patch, delete) d'un nom posé au niveau du module par
    Routeur(…) du socle."""
    return (
        isinstance(fonction, ast.Attribute)
        and fonction.attr in _VERBES_DE_ROUTE
        and isinstance(fonction.value, ast.Name)
        and fonction.value.id in _routeurs(fichier)
    )


def _nom_de_l_app(
    fichier: _Fichier, expression: ast.expr, de_l_app: frozenset[str]
) -> str | None:
    """Premier nom de l'app lu dans l'expression, hors de la fonction d'un Depends(…) : seul un
    nom (ou un attribut) passé en premier argument ou en dependency= de fastapi.Depends est
    admis ; tout autre argument (Depends(field()), Depends(f, use_cache=X)) est lu."""
    pile: list[ast.AST] = [expression]
    while pile:
        noeud = pile.pop()
        if isinstance(noeud, ast.Call) and fichier.au_chargement(noeud.func) == DEPENDS:
            dependances = [*noeud.args[:1], *(k.value for k in noeud.keywords
                                             if k.arg == "dependency")]
            pile.extend(
                d for d in dependances if not isinstance(d, ast.Name | ast.Attribute)
            )
            pile.extend(noeud.args[1:])
            pile.extend(k.value for k in noeud.keywords if k.arg != "dependency")
            continue
        if isinstance(noeud, ast.Name) and noeud.id in de_l_app:
            return noeud.id
        pile.extend(ast.iter_child_nodes(noeud))
    return None


def _arguments_de_decorateur(
    fichier: _Fichier, decorateur: ast.Call, *, route: bool
) -> str | None:
    valeurs: list[ast.expr] = list(decorateur.args)
    for cle in decorateur.keywords:
        if route and cle.arg not in _CLES_DE_ROUTE:
            return (
                f"argument « {cle.arg}= » refusé sur une route (response_model, tags, "
                "responses… : la page rend une réponse de la vue, sans modèle de réponse) ; "
                f"admis : {', '.join(sorted(_CLES_DE_ROUTE))}. {RETOUR_DE_PAGE}"
            )
        dependances = route and cle.arg == "dependencies" and isinstance(cle.value, ast.List)
        if dependances and isinstance(cle.value, ast.List):
            for element in cle.value.elts:
                admis = (
                    isinstance(element, ast.Call)
                    and fichier.au_chargement(element.func) in _DEPENDANCES
                )
                if not admis:
                    return "dependencies=[…] ne contient que des exiger(…) ou Depends(…)"
                valeurs.append(element)
        elif route and cle.arg == "response_class":
            if fichier.au_chargement(cle.value) not in _REPONSES:
                return "response_class= vaut HTMLResponse, RedirectResponse ou Response"
        else:
            valeurs.append(cle.value)
    return next((r for v in valeurs if (r := _raison_mutable(v, fichier))), None)


def _routeurs(fichier: _Fichier) -> frozenset[str]:
    """Noms posés au niveau du module par « nom = Routeur(…) » (socle.app.Routeur, résolu par
    les imports), liés une seule fois dans le fichier."""
    return frozenset(
        cible.id
        for noeud in fichier.arbre.body
        if isinstance(noeud, ast.Assign)
        and isinstance(noeud.value, ast.Call)
        and fichier.au_chargement(noeud.value.func) == ROUTEUR
        for cible in noeud.targets
        if isinstance(cible, ast.Name) and fichier.liaisons[cible.id] == 1
    )


def _racine_de_decorateur(decorateur: ast.expr) -> str | None:
    """Nom à la racine d'un décorateur simple (nom, attribut ou appel), sinon None."""
    if isinstance(decorateur, ast.Call):
        decorateur = decorateur.func
    while isinstance(decorateur, ast.Attribute):
        decorateur = decorateur.value
    return decorateur.id if isinstance(decorateur, ast.Name) else None


def _definis_par_l_app(arbre: ast.AST) -> frozenset[str]:
    """Fonctions et classes du fichier, et noms importés de l'app (app.*, import relatif)."""
    noms: set[str] = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            noms.add(noeud.name)
        elif isinstance(noeud, ast.ImportFrom):
            if noeud.level or (noeud.module or "").split(".")[0] == "app":
                noms.update(a.asname or a.name for a in noeud.names)
        elif isinstance(noeud, ast.Import):
            for alias in noeud.names:
                if alias.name.split(".")[0] == "app":
                    noms.add(alias.asname or "app")
    return frozenset(noms)


def _hors_fonctions(arbre: ast.AST) -> Iterator[ast.AST]:
    """Nœuds évalués hors du corps d'une fonction (module, classes, décorateurs, défauts)."""
    pile: list[ast.AST] = [arbre]
    while pile:
        noeud = pile.pop()
        yield noeud
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
            pile.extend(noeud.decorator_list)
            pile.append(noeud.args)
        elif isinstance(noeud, ast.Lambda):
            pile.append(noeud.args)
        else:
            pile.extend(ast.iter_child_nodes(noeud))


def _etat_modifie(fichier: _Fichier) -> Iterator[Constat]:
    """Une fonction qui modifie un objet du module (classe, constante, nom importé) ou une classe,
    par affectation, del, augmentation ou méthode qui modifie (append, update…), garde un état
    d'une requête à l'autre (S12). Une classe est atteinte par son nom, par un alias local
    (x = Nom, for x in (Nom,), with Nom as x, x := Nom), par cls, type(…), self.__class__,
    self.modele ou un paramètre annoté type[…] ; et, par le nom, un attribut de classe d'une
    classe du fichier ou des modules de l'app qu'il importe de proche en proche (ClassVar,
    affectation ou champ avec valeur dans son corps, hors colonnes et champs de formulaire) ne
    s'affecte que sur self. « self » n'est exempté que s'il est le premier paramètre, non annoté
    et jamais relié, d'une méthode écrite dans le corps de la classe (ni staticmethod, ni
    classmethod, ni méthode d'une énumération, dont les membres sont partagés) ; un ClassVar ne
    se modifie sur aucun receveur, self compris."""
    du_module = _noms_du_module(fichier.arbre)
    de_classe = _attributs_de_classe(fichier.arbre) | fichier.attributs_importes
    classvars = _classvars(fichier.arbre) | fichier.classvars_importes
    soi_par_fonction = _soi_des_methodes(fichier)
    parents = {id(e): p for p in ast.walk(fichier.arbre) for e in ast.iter_child_nodes(p)}
    # Hors des fonctions (module, classes, annotations, défauts) : un mutateur mis de côté.
    for noeud in _hors_fonctions(fichier.arbre):
        if (detail := _mutateur_mis_de_cote(noeud, parents, du_module)) is not None:
            yield constat("S12", fichier.chemin, getattr(noeud, "lineno", 0), detail)
    # Fonctions, et lambdas écrits hors d'une fonction (validateur d'un champ, défaut) : leur
    # corps s'exécute à chaque requête.
    lambdas = [n for n in _hors_fonctions(fichier.arbre) if isinstance(n, ast.Lambda)]
    fonctions = [n for n in ast.walk(fichier.arbre)
                 if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    for fonction in [*fonctions, *lambdas]:
        partages = _partages_de_la_fonction(fonction, du_module)
        soi, membre = soi_par_fonction.get(id(fonction), (None, None))
        for noeud in _portee_sans_fonctions(fonction):
            if (detail := _mutateur_mis_de_cote(noeud, parents, partages)) is not None:
                yield constat("S12", fichier.chemin, getattr(noeud, "lineno", 0), detail)
            for modifiee in _cibles_modifiees(noeud):
                if isinstance(modifiee, ast.Attribute) and isinstance(modifiee.value, ast.Call):
                    detail = (
                        f"« {ast.unparse(modifiee)[:40]} » refusé : l'objet modifié est rendu "
                        "par un appel, qui peut rendre une classe partagée. Mets d'abord l'objet "
                        "dans une variable (demande = depot.trouver(ident) ; demande.statut = …)."
                    )
                    yield constat("S12", fichier.chemin, modifiee.lineno, detail)
            mutes: list[tuple[ast.expr, ast.expr]] = [(c, c) for c in _cibles_modifiees(noeud)]
            mutes += [(c, c.value) for c in _objets_mutes(noeud)]
            for cible, objet in mutes:
                raison = _detail_d_etat(
                    cible, objet, partages, _Receveurs(de_classe, classvars, soi, membre)
                )
                if raison is not None:
                    yield constat("S12", fichier.chemin, cible.lineno, raison)


@dataclass(frozen=True, slots=True)
class _Receveurs:
    de_classe: frozenset[str]  # attributs de classe connus (fichier, modules importés)
    classvars: frozenset[str]  # déclarés ClassVar : jamais modifiés
    soi: str | None  # premier paramètre exempté d'une méthode, ou None
    membre: str | None  # premier paramètre d'une méthode d'énumération : un membre partagé


def _mutateur_mis_de_cote(
    noeud: ast.AST, parents: dict[int, ast.AST], partages: Collection[str]
) -> str | None:
    """« X.update », « X.append »… d'un objet partagé (nom du module, nom importé, classe) lu sans
    être appelé : passé (AfterValidator(Formulaire.model_config.update), map), rangé ou rendu,
    il modifierait l'objet plus tard sans que la lecture voie l'appel."""
    if not (
        isinstance(noeud, ast.Attribute)
        and noeud.attr in _MUTATEURS
        and isinstance(noeud.ctx, ast.Load)
    ):
        return None
    parent = parents.get(id(noeud))
    if isinstance(parent, ast.Call) and parent.func is noeud:
        return None
    quoi = _partage(noeud, frozenset(partages))
    if quoi is None:
        return None
    return (
        f"« {ast.unparse(noeud)[:50]} » mis de côté sans être appelé (passé, rangé ou rendu) : "
        f"appelé plus tard, il modifierait {quoi}, partagé par toutes les requêtes. Une méthode "
        "qui modifie (append, update…) s'appelle directement, sur un objet créé pour la requête."
    )


def _portee_sans_fonctions(
    fonction: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda,
) -> Iterator[ast.AST]:
    """Nœuds du corps de la fonction (ou du lambda) sans ceux des fonctions imbriquées
    (contrôlées pour leur compte, avec leur propre « self »)."""
    pile: list[ast.AST] = (
        [fonction.body] if isinstance(fonction, ast.Lambda) else list(reversed(fonction.body))
    )
    while pile:
        noeud = pile.pop()
        yield noeud
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        pile.extend(reversed(list(ast.iter_child_nodes(noeud))))


def _soi_des_methodes(fichier: _Fichier) -> dict[int, tuple[str | None, str | None]]:
    """id(méthode) → (nom de self exempté ou None, nom de self d'une méthode d'énumération ou
    None)."""
    resultat: dict[int, tuple[str | None, str | None]] = {}
    for classe in ast.walk(fichier.arbre):
        if not isinstance(classe, ast.ClassDef):
            continue
        enumeration = any(fichier.au_chargement(b) in _ENUMERATIONS for b in classe.bases)
        for methode in classe.body:
            if not isinstance(methode, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            decorateurs = {_nom_appele(d) for d in methode.decorator_list}
            positionnels = [*methode.args.posonlyargs, *methode.args.args]
            soi = positionnels[0] if positionnels else None
            exempte = (
                soi is not None
                and soi.annotation is None
                and not decorateurs & {"staticmethod", "classmethod"}
                and not enumeration
                and not any(
                    isinstance(n, ast.Name) and n.id == soi.arg and not isinstance(n.ctx, ast.Load)
                    for n in ast.walk(methode)
                )
            )
            membre = soi.arg if enumeration and soi is not None else None
            resultat[id(methode)] = (soi.arg if exempte and soi else None, membre)
    return resultat


def _detail_d_etat(
    cible: ast.expr, objet: ast.expr, partages: frozenset[str], receveurs: _Receveurs
) -> str | None:
    """Message S12 si la cible modifie un objet partagé (nom du module, classe), sinon None."""
    quoi = _partage(cible, partages)
    if quoi is not None:
        return (
            f"« {ast.unparse(cible)} » modifie {quoi}, partagé par toutes les requêtes. Garde les "
            "données en base (dépôt), ou dans un objet créé pour la requête."
        )
    if not isinstance(objet, ast.Attribute):
        return None
    receveur = objet.value.id if isinstance(objet.value, ast.Name) else None
    if objet.attr in receveurs.classvars:
        return (
            f"« {ast.unparse(cible)} » modifie « {objet.attr} », déclaré ClassVar dans une classe "
            "de l'app : un attribut de classe est partagé par toutes les requêtes et ne se "
            "modifie jamais, pas même par self. Garde la valeur dans l'objet (attribut "
            "d'instance posé dans __init__) ou en base."
        )
    if receveur is not None and receveur == receveurs.membre:
        return (
            f"« {ast.unparse(cible)} » : dans une énumération, self est un membre unique, "
            "partagé par toutes les requêtes ; une énumération ne garde aucune valeur."
        )
    if objet.attr in receveurs.de_classe and not (
        receveur is not None and receveur == receveurs.soi
    ):
        return (
            f"« {ast.unparse(cible)} » modifie « {objet.attr} », qui est aussi un attribut de "
            "classe (posé dans le corps d'une classe de l'app) : hors du self d'une méthode de "
            "la classe, l'affectation peut viser la classe elle-même, partagée par toutes les "
            "requêtes. Modifie-le par self dans une méthode de l'objet (self non annoté), crée "
            "un nouvel objet (Classe(…)), ou fais de la classe une @dataclass (ses champs sont "
            f"ceux de l'objet) ; si __init__ pose déjà la valeur, retire-la du corps de la "
            f"classe ({objet.attr}: int, sans « = »)."
        )
    return None


# Attributs qui portent une classe : celle de l'objet, celle du modèle d'un dépôt (self.modele).
_ATTRIBUTS_DE_CLASSE = frozenset({"__class__", "modele"})


def _partage(cible: ast.expr, partages: frozenset[str]) -> str | None:
    """Ce que la cible modifie de partagé (nom du module ou alias, classe), sinon None."""
    racine: ast.expr = cible
    attribut = isinstance(cible, ast.Attribute)
    while isinstance(racine, ast.Attribute | ast.Subscript):
        if isinstance(racine, ast.Attribute) and racine.attr in _ATTRIBUTS_DE_CLASSE:
            return f"la classe portée par « .{racine.attr} »"
        racine = racine.value
    if isinstance(racine, ast.Call) and _nom_appele(racine.func) == "type":
        return "la classe de l'objet (type(…))"
    if not isinstance(racine, ast.Name):
        return None
    if racine.id in partages or (racine.id == "cls" and attribut):
        return f"« {racine.id} »"
    return None


def _partages_de_la_fonction(
    fonction: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda, du_module: frozenset[str]
) -> frozenset[str]:
    """Noms qui, dans la fonction, désignent un objet du module ou une classe : noms du module non
    redéfinis, paramètres annotés type[…], et alias locaux de ces noms (ou de cls, type(…))."""
    arguments = fonction.args
    parametres = [
        *arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs,
        *(a for a in (arguments.vararg, arguments.kwarg) if a is not None),
    ]
    partages = {a.arg for a in parametres if a.annotation is not None and _type_de(a.annotation)}
    alias: dict[str, list[ast.expr]] = {}
    for noeud in ast.walk(fonction):
        for valeur, cibles in _liaisons_locales(noeud):
            for cible in cibles:
                for nom in _noms_des_cibles(cible):
                    alias.setdefault(nom, []).append(valeur)
    locaux = _noms_locaux(fonction)
    partages |= {n for n in du_module if n not in locaux}
    for _ in range(4):
        avant = len(partages)
        for nom, valeurs in alias.items():
            if any(_designe_partage(v, partages) for v in valeurs):
                partages.add(nom)
        if len(partages) == avant:
            break
    return frozenset(partages)


def _type_de(annotation: ast.expr) -> bool:
    """Annotation « type[…] » ou « type » (une classe passée en paramètre)."""
    if isinstance(annotation, ast.Subscript):
        annotation = annotation.value
    if isinstance(annotation, ast.BinOp):  # type[A] | None
        return _type_de(annotation.left) or _type_de(annotation.right)
    return _nom_appele(annotation) in {"type", "Type"}


def _designe_partage(valeur: ast.expr, partages: set[str]) -> bool:
    if isinstance(valeur, ast.Call):
        return _nom_appele(valeur.func) == "type"
    if isinstance(valeur, ast.Name):
        return valeur.id in partages or valeur.id == "cls"
    if isinstance(valeur, ast.Attribute):
        return valeur.attr in _ATTRIBUTS_DE_CLASSE or _designe_partage(valeur.value, partages)
    if isinstance(valeur, ast.Subscript | ast.Starred | ast.NamedExpr):
        return _designe_partage(valeur.value, partages)
    if isinstance(valeur, ast.Tuple | ast.List | ast.Set):
        return any(_designe_partage(e, partages) for e in valeur.elts)
    if isinstance(valeur, ast.IfExp):
        return _designe_partage(valeur.body, partages) or _designe_partage(valeur.orelse, partages)
    if isinstance(valeur, ast.BoolOp):
        return any(_designe_partage(e, partages) for e in valeur.values)
    return False


def _liaisons_locales(noeud: ast.AST) -> list[tuple[ast.expr, list[ast.expr]]]:
    """(valeur, cibles) des noms liés par une instruction : affectation, for, with, :=."""
    if isinstance(noeud, ast.Assign):
        return [(noeud.value, list(noeud.targets))]
    if isinstance(noeud, ast.AnnAssign | ast.NamedExpr) and noeud.value is not None:
        return [(noeud.value, [noeud.target])]
    if isinstance(noeud, ast.For | ast.AsyncFor | ast.comprehension):
        return [(noeud.iter, [noeud.target])]
    if isinstance(noeud, ast.With | ast.AsyncWith):
        return [
            (item.context_expr, [item.optional_vars])
            for item in noeud.items
            if item.optional_vars is not None
        ]
    return []


def _noms_des_cibles(cible: ast.expr) -> list[str]:
    if isinstance(cible, ast.Name):
        return [cible.id]
    if isinstance(cible, ast.Starred):
        return _noms_des_cibles(cible.value)
    if isinstance(cible, ast.Tuple | ast.List):
        return [n for e in cible.elts for n in _noms_des_cibles(e)]
    return []


# Bases dont les champs annotés sont ceux des instances (colonnes, champs de formulaire) : leur
# affectation sur un objet (demande.statut = …) est le cas ordinaire.
_BASES_A_CHAMPS = frozenset({"ModeleProprietaire", "ModeleCommun", "Formulaire"})


def _attributs_de_classe(arbre: ast.Module) -> frozenset[str]:
    """Attributs posés dans le corps d'une classe du fichier, donc présents sur la classe :
    ClassVar, affectation simple, et champ annoté avec une valeur (classe ordinaire), sauf les
    colonnes d'un modèle, les champs d'un formulaire et les champs d'une dataclass : leur valeur
    n'est qu'un défaut de l'instance (resultat.lignes.append(…), resultat.total += … visent
    l'objet), et une classe ne circule pas comme une valeur (_classes_en_valeur)."""
    noms: set[str] = set()
    for classe in ast.walk(arbre):
        if not isinstance(classe, ast.ClassDef):
            continue
        bases = {b.value if isinstance(b, ast.Subscript) else b for b in classe.bases}
        a_champs = any(_nom_appele(b) in _BASES_A_CHAMPS for b in bases) or any(
            _nom_appele(d.func if isinstance(d, ast.Call) else d) == "dataclass"
            for d in classe.decorator_list
        )
        for noeud in classe.body:
            if isinstance(noeud, ast.Assign):
                noms.update(c.id for c in noeud.targets if isinstance(c, ast.Name))
            elif isinstance(noeud, ast.AnnAssign) and isinstance(noeud.target, ast.Name):
                if _classvar(noeud.annotation) or (noeud.value is not None and not a_champs):
                    noms.add(noeud.target.id)
    return frozenset(n for n in noms if not n.startswith("__"))


def _objets_mutes(noeud: ast.AST) -> list[ast.Attribute]:
    """« x.append(…) », « x.update(…) »… : l'objet modifié (x)."""
    if (
        isinstance(noeud, ast.Call)
        and isinstance(noeud.func, ast.Attribute)
        and noeud.func.attr in _MUTATEURS
    ):
        return [noeud.func]
    return []


def _noms_du_module(arbre: ast.Module) -> frozenset[str]:
    noms: set[str] = set()
    for noeud in arbre.body:
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            noms.add(noeud.name)
        elif isinstance(noeud, ast.Import | ast.ImportFrom):
            noms.update((a.asname or a.name).split(".")[0] for a in noeud.names)
        elif (affectation := _affectation(noeud)) is not None:
            noms.update(affectation[0])
    return frozenset(noms)


def _noms_locaux(fonction: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> frozenset[str]:
    noms = set(_parametres(fonction))
    noms.update(
        n.id for n in ast.walk(fonction) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    )
    return frozenset(noms)


def _parametres(fonction: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> frozenset[str]:
    arguments = fonction.args
    return frozenset(
        a.arg
        for a in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
        + [a for a in (arguments.vararg, arguments.kwarg) if a is not None]
    )


_Fonction = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda


def _etat_par_fermeture(fichier: _Fichier) -> Iterator[Constat]:
    """Une fonction imbriquée (ou un lambda) qui modifie une variable de la fonction qui l'englobe
    la garde vivante d'un appel à l'autre : cache par décorateur, mémoire par fermeture (S12).
    Les paramètres de la fonction englobante comptent aussi : « fabrique({}) » appelée une fois
    au niveau du module (décorateur) donnerait un dictionnaire partagé. Seule exception : le self
    exempté d'une méthode (_soi_des_methodes), dont une fonction imbriquée modifie les attributs
    (self.lignes.append(…)) comme la méthode elle-même ; l'objet est celui de la requête."""
    soi_des_methodes = _soi_des_methodes(fichier)

    def parcourir(
        fonction: _Fonction, libres: frozenset[str], soi: frozenset[str]
    ) -> Iterator[Constat]:
        propres = _noms_lies(fonction)
        captures = libres - propres
        exemptes = soi - propres
        internes: list[_Fonction] = []
        for noeud in _portee_propre(fonction, internes):
            if not captures:
                continue
            for cible in [*_cibles_modifiees(noeud), *_objets_mutes(noeud)]:
                racine: ast.expr = cible
                while isinstance(racine, ast.Attribute | ast.Subscript):
                    racine = racine.value
                if not isinstance(racine, ast.Name):
                    continue
                if racine.id in exemptes and isinstance(cible, ast.Attribute | ast.Subscript):
                    continue
                if racine.id in captures:
                    detail = (
                        f"« {ast.unparse(cible)} » modifie « {racine.id} », variable de la "
                        "fonction englobante : la fermeture la garde d'un appel à l'autre (cache, "
                        "mémoire). Écris la boucle dans la fonction elle-même, ou passe l'objet "
                        "en argument et renvoie le résultat."
                    )
                    yield constat("S12", fichier.chemin, cible.lineno, detail)
        transmis = captures | propres
        soi_transmis = exemptes | frozenset(
            s for s in [soi_des_methodes.get(id(fonction), (None, None))[0]] if s is not None
        )
        for interne in internes:
            yield from parcourir(interne, transmis, soi_transmis)

    for fonction in _fonctions_de_premier_niveau(fichier.arbre):
        yield from parcourir(fonction, frozenset(), frozenset())


def _noms_lies(fonction: _Fonction) -> frozenset[str]:
    noms = set(_parametres(fonction))
    for noeud in _portee_propre(fonction, []):
        if isinstance(noeud, ast.Name) and isinstance(noeud.ctx, ast.Store):
            noms.add(noeud.id)
        elif isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            noms.add(noeud.name)
    return frozenset(noms)


def _portee_propre(fonction: _Fonction, internes: list[_Fonction]) -> Iterator[ast.AST]:
    """Nœuds de la portée de la fonction, sans entrer dans les fonctions imbriquées (notées dans
    internes, méthodes des classes imbriquées comprises)."""
    corps: list[ast.AST] = (
        [fonction.body] if isinstance(fonction, ast.Lambda) else list(fonction.body)
    )
    pile = list(reversed(corps))
    while pile:
        noeud = pile.pop()
        yield noeud
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            internes.append(noeud)
            continue
        if isinstance(noeud, ast.ClassDef):
            internes.extend(_fonctions_de_premier_niveau(noeud))
            continue
        pile.extend(reversed(list(ast.iter_child_nodes(noeud))))


def _fonctions_de_premier_niveau(arbre: ast.AST) -> Iterator[_Fonction]:
    """Fonctions et lambdas qu'aucune fonction n'englobe (module, corps de classe)."""
    pile: list[ast.AST] = [arbre]
    while pile:
        noeud = pile.pop()
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            yield noeud
            continue
        pile.extend(ast.iter_child_nodes(noeud))


def _cibles_modifiees(noeud: ast.AST) -> list[ast.Attribute | ast.Subscript]:
    if isinstance(noeud, ast.Assign | ast.Delete):
        cibles: list[ast.expr] = list(noeud.targets)
    elif isinstance(noeud, ast.AugAssign | ast.AnnAssign):
        cibles = [noeud.target]
    else:
        return []
    resultat: list[ast.Attribute | ast.Subscript] = []
    while cibles:
        cible = cibles.pop()
        if isinstance(cible, ast.Tuple | ast.List):
            cibles.extend(cible.elts)
        elif isinstance(cible, ast.Attribute | ast.Subscript):
            resultat.append(cible)
    return resultat


def _affectation(noeud: ast.stmt) -> tuple[list[str], ast.expr] | None:
    if isinstance(noeud, ast.Assign):
        cibles, valeur = noeud.targets, noeud.value
    elif isinstance(noeud, ast.AnnAssign | ast.AugAssign) and noeud.value is not None:
        cibles, valeur = [noeud.target], noeud.value
    else:
        return None
    return [c.id for c in cibles if isinstance(c, ast.Name)], valeur


def _classvar(annotation: ast.expr) -> bool:
    if isinstance(annotation, ast.Subscript):
        annotation = annotation.value
    return _nom_appele(annotation) == "ClassVar"


def _raison_mutable(valeur: ast.expr, fichier: _Fichier) -> str | None:
    """Pourquoi une valeur évaluée une fois pour toutes (module, classe, défaut de paramètre,
    argument de décorateur) garderait un état ou exécuterait du code ; None si elle est admise.

    Liste blanche : littéral immuable, nom, attribut sans appel, tuple, opérateurs, f-string,
    lambda (défauts compris), appel admis dont chaque argument est admis ; dans tuple(…),
    frozenset(…) et MappingProxyType(…), un ensemble, une liste ou un dictionnaire écrits dont
    chaque valeur est admise. Un appel est admis si la fonction, résolue par les imports du
    fichier, est dans [etat].appels (noms qualifiés : dataclasses.field, builtins.str…) : une
    fonction de l'app qui porterait le même nom (def field()) n'est pas l'appel admis. Ni valeur
    mutable, ni appel de méthode, ni rien d'autre.
    """
    if isinstance(valeur, ast.Constant | ast.Name):
        return None
    if isinstance(valeur, ast.List | ast.Dict | ast.Set):
        return "liste, dictionnaire ou ensemble mutable (tuple, frozenset, MappingProxyType)"
    if isinstance(valeur, ast.ListComp | ast.DictComp | ast.SetComp | ast.GeneratorExp):
        return "valeur construite mutable (tuple(…), frozenset(…))"
    if isinstance(valeur, ast.NamedExpr):
        return "affectation « := »"
    if isinstance(valeur, ast.Lambda):
        defauts = [d for d in [*valeur.args.defaults, *valeur.args.kw_defaults] if d is not None]
        return next((r for d in defauts if (r := _raison_mutable(d, fichier))), None)
    if isinstance(valeur, ast.Subscript):
        if fichier.au_chargement(valeur.value) in _ANNOTATED:
            return _raison_annotated(valeur, fichier)
        # Type paramétré (Callable[[str], str]) : la liste des paramètres n'est pas gardée.
        parametres = _elements_de_type(valeur.slice)
        return next(
            (r for e in [valeur.value, *parametres] if (r := _raison_mutable(e, fichier))),
            None,
        )
    sous = _sous_valeurs(valeur)
    if sous is not None:
        return next((r for e in sous if (r := _raison_mutable(e, fichier))), None)
    if not isinstance(valeur, ast.Call):
        return f"expression « {ast.unparse(valeur)[:30]} » refusée (valeur immuable attendue)"
    fonction = valeur.func
    if not isinstance(fonction, ast.Name | ast.Attribute):
        return "appel d'une expression refusé"
    nom = ast.unparse(fonction)[:30]
    qualifie = fichier.au_chargement(fonction)
    if qualifie is None:
        if isinstance(fonction, ast.Attribute) and not _racine_importee(fichier, fonction):
            return (
                f"appel de méthode « {nom}(…) » refusé : il s'exécuterait au chargement ; écris "
                "la valeur"
            )
        return (
            f"« {nom}(…) » ne désigne pas un appel admis : nom défini, relié ou importé dans "
            "l'app (ou par un import relatif) ; seuls les appels de [etat] importés de leur "
            "bibliothèque sont admis (from dataclasses import field, from datetime import date…)"
        )
    if qualifie not in fichier.liste.appels_etat:
        if _refuse_dans_un_modele(fichier, qualifie):
            return None  # S14 le refuse déjà, avec la forme admise
        if qualifie.rsplit(".", 1)[-1] in _CONSTRUCTEURS_MUTABLES:
            return f"« {nom}(…) » est mutable"
        return (
            f"objet construit par « {nom}(…) » ({qualifie}), qui peut garder un état (appels "
            "admis : [etat] de imports.toml)"
        )
    if qualifie == ROUTEUR and (valeur.args or any(k.arg != "prefix" for k in valeur.keywords)):
        return FORME_ROUTEUR
    arguments = [*valeur.args, *(k.value for k in valeur.keywords)]
    for rang, argument in enumerate(arguments):
        elements = (
            _elements_enveloppes(argument)
            if qualifie in _ENVELOPPES and rang == 0
            else [argument]
        )
        for element in elements:
            raison = _raison_mutable(element, fichier)
            if raison:
                suite = (
                    f" ; les exemples d'un champ s'écrivent {FORME_EXEMPLES}"
                    if qualifie in _CHAMPS_A_EXEMPLES
                    else ""
                )
                return f"« {nom}(…) » reçoit une valeur refusée : {raison}{suite}"
    return None


def _refuse_dans_un_modele(fichier: _Fichier, qualifie: str) -> bool:
    """Nom de sqlalchemy hors de la liste d'un modèle (sa.LargeBinary(), LargeBinary()) : S14
    le refuse déjà, avec les types admis et la forme du fichier envoyé ; un S12 « objet
    construit » en plus égarerait."""
    if not fichier.chemin.startswith("app/modeles/") or not qualifie.startswith("sqlalchemy."):
        return False
    module, nom = qualifie.rsplit(".", 1)
    admis = fichier.liste.modules(fichier.chemin, APP).get(module)
    return admis is None or nom not in admis.noms


def _raison_annotated(valeur: ast.Subscript, fichier: _Fichier) -> str | None:
    """Annotated[T, *métadonnées] gardé au niveau du module ou d'une classe : T suit la règle des
    types ; chaque métadonnée, celle des valeurs, sauf « examples=[…] » d'un champ
    (_CHAMPS_A_EXEMPLES), liste écrite de valeurs admises."""
    elements = valeur.slice.elts if isinstance(valeur.slice, ast.Tuple) else [valeur.slice]
    for rang, element in enumerate(elements):
        if rang == 0:
            raison = next(
                (r for e in _elements_de_type(element) if (r := _raison_mutable(e, fichier))),
                None,
            )
        elif (
            isinstance(element, ast.Call)
            and fichier.au_chargement(element.func) in _CHAMPS_A_EXEMPLES
        ):
            exemples = [k.value for k in element.keywords if k.arg == "examples"]
            sans_exemples = ast.Call(
                element.func, element.args, [k for k in element.keywords if k.arg != "examples"]
            )
            valeurs = [
                e
                for x in exemples
                for e in (x.elts if isinstance(x, ast.List) else [x])
            ]
            raison = next(
                (r for e in [sans_exemples, *valeurs] if (r := _raison_mutable(e, fichier))),
                None,
            )
        else:
            raison = _raison_mutable(element, fichier)
        if raison:
            return raison
    return None


def _racine_importee(fichier: _Fichier, fonction: ast.Attribute) -> bool:
    """« m.f » dont la racine m est un nom importé (même de l'app) : un appel de module, pas une
    méthode d'un objet."""
    racine: ast.expr = fonction
    while isinstance(racine, ast.Attribute):
        racine = racine.value
    return isinstance(racine, ast.Name) and racine.id in fichier.importes_du_module


def _sous_valeurs(valeur: ast.expr) -> list[ast.expr] | None:
    """Valeurs dont dépend le résultat (tuple, opérateurs, attribut ou élément d'une valeur) ;
    None pour une valeur à juger elle-même."""
    if isinstance(valeur, ast.Tuple):
        return list(valeur.elts)
    if isinstance(valeur, ast.IfExp):
        return [valeur.body, valeur.orelse]
    if isinstance(valeur, ast.BoolOp):
        return list(valeur.values)
    if isinstance(valeur, ast.BinOp):
        return [valeur.left, valeur.right]
    if isinstance(valeur, ast.UnaryOp):
        return [valeur.operand]
    if isinstance(valeur, ast.Compare):
        return [valeur.left, *valeur.comparators]
    if isinstance(valeur, ast.Attribute | ast.Starred):
        return [valeur.value]
    if isinstance(valeur, ast.Subscript):
        return [valeur.value, valeur.slice]
    if isinstance(valeur, ast.Slice):
        return [v for v in (valeur.lower, valeur.upper, valeur.step) if v is not None]
    if isinstance(valeur, ast.JoinedStr):
        return list(valeur.values)
    if isinstance(valeur, ast.FormattedValue):
        return [valeur.value, *([valeur.format_spec] if valeur.format_spec else [])]
    return None


def _elements_de_type(parametres: ast.expr) -> list[ast.expr]:
    """Paramètres d'un indice (X[a, [b, c]]) : les listes écrites y sont dépliées."""
    if isinstance(parametres, ast.Tuple | ast.List):
        return [e for p in parametres.elts for e in _elements_de_type(p)]
    return [parametres]


def _elements_enveloppes(argument: ast.expr) -> list[ast.expr]:
    """Ce que tuple(), frozenset() ou MappingProxyType() gardent de leur argument écrit (pour une
    compréhension : chaque élément produit, chaque source et chaque condition)."""
    if isinstance(argument, ast.Dict):
        return [*(k for k in argument.keys if k is not None), *argument.values]
    if isinstance(argument, ast.List | ast.Set | ast.Tuple):
        return list(argument.elts)
    if isinstance(argument, ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp):
        produits = (
            [argument.key, argument.value]
            if isinstance(argument, ast.DictComp)
            else [argument.elt]
        )
        sources = [e for g in argument.generators for e in (g.iter, *g.ifs)]
        return [*produits, *sources]
    return [argument]


def _liste_de_textes(valeur: ast.expr) -> bool:
    return isinstance(valeur, ast.List | ast.Tuple) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in valeur.elts
    )


def _classvars(arbre: ast.Module) -> frozenset[str]:
    """Noms déclarés ClassVar dans le corps d'une classe du fichier."""
    return frozenset(
        noeud.target.id
        for classe in ast.walk(arbre)
        if isinstance(classe, ast.ClassDef)
        for noeud in classe.body
        if isinstance(noeud, ast.AnnAssign)
        and isinstance(noeud.target, ast.Name)
        and _classvar(noeud.annotation)
    )


# Décorateurs qui font d'une fonction du corps d'une classe autre chose qu'une méthode d'instance.
_PAS_D_INSTANCE = frozenset({"staticmethod", "classmethod", "property", "cached_property"})


def classes_et_methodes(arbre: ast.Module) -> dict[str, frozenset[str]]:
    """Classes définies au niveau du module → leurs méthodes d'instance (def du corps, ni
    staticmethod, ni classmethod, ni property), héritées des classes du même module comprises."""
    propres: dict[str, set[str]] = {}
    bases: dict[str, list[str]] = {}
    for classe in arbre.body:
        if not isinstance(classe, ast.ClassDef):
            continue
        propres[classe.name] = {
            n.name
            for n in classe.body
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
            and not {_nom_appele(d) for d in n.decorator_list} & _PAS_D_INSTANCE
        }
        bases[classe.name] = [
            b.id for b in classe.bases if isinstance(b, ast.Name)
        ]
    for _ in range(4):
        for nom, de_base in bases.items():
            for base in de_base:
                propres[nom] |= propres.get(base, set())
    return {nom: frozenset(methodes) for nom, methodes in propres.items()}


def _classes_importees(
    chemin: str, arbre: ast.Module, modules: _ModulesDeLApp
) -> dict[str, frozenset[str]]:
    """Classes des modules de l'app que le fichier importe, par nom qualifié
    (app.services.registre.Registre) → méthodes d'instance."""
    resultat: dict[str, frozenset[str]] = {}
    for module in set(_modules_importes(chemin, arbre)):
        for classe, methodes in modules.classes_de(module).items():
            resultat[f"{module}.{classe}"] = methodes
    return resultat


def _classe_designee(
    fichier: _Fichier, expression: ast.expr, locales: dict[str, frozenset[str]]
) -> frozenset[str] | None:
    """Méthodes d'instance de la classe de l'app que désigne l'expression (nom d'une classe du
    module, nom importé de l'app, attribut d'un module de l'app), ou None."""
    if isinstance(expression, ast.Name) and expression.id in locales:
        return locales[expression.id]
    if not isinstance(expression, ast.Name | ast.Attribute):
        return None
    attributs: list[str] = []
    racine: ast.expr = expression
    while isinstance(racine, ast.Attribute):
        attributs.insert(0, racine.attr)
        racine = racine.value
    if not isinstance(racine, ast.Name) or racine.id not in fichier.importes_du_module:
        return None
    qualifie = ".".join([fichier.importes_du_module[racine.id], *attributs])
    return fichier.classes_importees.get(qualifie)


def _classes_en_valeur(fichier: _Fichier) -> Iterator[Constat]:
    """Une classe de l'app ne se manipule pas comme une valeur (S12) : passée à une fonction,
    rangée dans une liste, rendue ou mise dans une variable, elle serait modifiée à travers un
    paramètre (self d'une méthode appelée par la classe, protocole, cast) et garderait un état
    d'une requête à l'autre. Admis : Classe(…), Classe.attribut (pas une méthode d'instance :
    Classe.methode(x) appellerait la méthode avec x pour self), indice et annotation de type,
    base, except, motif de classe, comparaison, for x in Classe, attribut du corps d'une classe
    (modele = Demande) et les appels de _CLASSE_EN_ARGUMENT (isinstance, list, cast…). type(x)
    ne sert qu'à type(x).__name__ ou à une comparaison."""
    parents = {id(e): p for p in ast.walk(fichier.arbre) for e in ast.iter_child_nodes(p)}
    locales = classes_et_methodes(fichier.arbre)
    for noeud in ast.walk(fichier.arbre):
        if isinstance(noeud, ast.Call) and _appel_de_type(noeud):
            parent = parents.get(id(noeud))
            nom_lu = isinstance(parent, ast.Attribute) and parent.attr == "__name__"
            if not (nom_lu or isinstance(parent, ast.Compare)):
                detail = (
                    "type(x) refusé ici : il rend la classe de l'objet, qui ne se manipule pas "
                    "comme une valeur ; écris isinstance(x, Classe), ou type(x).__name__ pour un "
                    "message."
                )
                yield constat("S12", fichier.chemin, noeud.lineno, detail)
            continue
        if not isinstance(noeud, ast.Name | ast.Attribute) or not isinstance(noeud.ctx, ast.Load):
            continue
        parent = parents.get(id(noeud))
        if isinstance(parent, ast.Attribute) and parent.value is noeud:
            methodes = _classe_designee(fichier, noeud, locales)
            if methodes is not None and parent.attr in methodes:
                detail = (
                    f"« {ast.unparse(parent)} » refusé : une méthode d'instance lue sur la classe "
                    "s'appellerait avec n'importe quel objet pour self (la classe elle-même, "
                    "partagée). Appelle-la sur un objet (objet.methode(…)), ou écris une "
                    "classmethod ou une fonction de module."
                )
                yield constat("S12", fichier.chemin, noeud.lineno, detail)
            continue
        if _classe_designee(fichier, noeud, locales) is None:
            continue
        if _position_de_classe_admise(fichier, noeud, parents):
            continue
        nom = ast.unparse(noeud)
        detail = (
            f"Classe « {nom} » employée comme une valeur : passée, rangée ou rendue, elle serait "
            "modifiée ailleurs (par self, un protocole ou cast) et garderait un état d'une "
            f"requête à l'autre. Formes admises : {_FORMES_DE_CLASSE}. Pour donner les membres "
            f"d'une énumération à un gabarit ou à une fonction, passe list({nom}) "
            f"(vue.page(…, statuts=list({nom})))."
        )
        yield constat("S12", fichier.chemin, noeud.lineno, detail)


def _appel_de_type(appel: ast.Call) -> bool:
    return (
        isinstance(appel.func, ast.Name)
        and appel.func.id == "type"
        and len(appel.args) == 1
        and not appel.keywords
    )


def _position_de_classe_admise(
    fichier: _Fichier, noeud: ast.expr, parents: dict[int, ast.AST]
) -> bool:
    """La classe est-elle employée comme un type, un constructeur ou par un appel admis ?"""
    enfant: ast.AST = noeud
    parent = parents.get(id(noeud))
    groupe = False  # passée par un tuple, une liste ou une union (A | B)
    while isinstance(parent, ast.Tuple | ast.List | ast.BinOp | ast.Subscript):
        if isinstance(parent, ast.Subscript):
            # list[Classe], dict[str, Classe], Classe[…] ; jamais [Classe][0].
            return parent.slice is enfant or parent.value is noeud or (
                isinstance(parent.slice, ast.Tuple) and enfant in parent.slice.elts
            )
        if isinstance(parent, ast.BinOp) and not isinstance(parent.op, ast.BitOr):
            return False
        groupe = True
        enfant, parent = parent, parents.get(id(parent))
    if isinstance(parent, ast.arg):
        return True  # annotation
    if isinstance(parent, ast.FunctionDef | ast.AsyncFunctionDef):
        return parent.returns is enfant
    if isinstance(parent, ast.AnnAssign):
        if parent.annotation is enfant:
            return True
        return not groupe and _corps_de_classe_admis(fichier, parent, parents)
    if isinstance(parent, ast.ExceptHandler | ast.Compare | ast.TypeAlias):
        return True  # except, comparaison, alias de type
    if isinstance(parent, ast.Call):
        if parent.func is enfant:
            return not groupe  # Classe(…)
        if groupe:
            nom = fichier.partout(parent.func)
            return nom in {"builtins.isinstance", "builtins.issubclass"} and _argument_admis(
                fichier, parent, enfant
            )
        return _argument_admis(fichier, parent, enfant)
    if groupe:
        return False
    if isinstance(parent, ast.keyword):
        appel = parents.get(id(parent))
        return isinstance(appel, ast.Call) and _argument_admis(fichier, appel, parent)
    if isinstance(parent, ast.ClassDef):
        return enfant in parent.bases  # base (pas un décorateur ni un mot-clé)
    if isinstance(parent, ast.MatchClass | ast.Raise):
        return True  # motif de classe, raise Erreur
    if isinstance(parent, ast.For | ast.AsyncFor | ast.comprehension):
        return parent.iter is enfant  # for x in Classe : les membres d'une énumération
    if isinstance(parent, ast.Assign):
        return _corps_de_classe_admis(fichier, parent, parents)  # modele = Demande
    return False


def _corps_de_classe_admis(
    fichier: _Fichier, instruction: ast.AST, parents: dict[int, ast.AST]
) -> bool:
    """Attribut du corps d'une classe de dépôt (modele = Demande, dans app/depots/) : ailleurs,
    la classe deviendrait une valeur lue par self.x, passée à cast(Protocole, …) puis modifiée ;
    dans une énumération, la valeur d'un membre partagé."""
    classe = parents.get(id(instruction))
    return (
        isinstance(classe, ast.ClassDef)
        and fichier.chemin.startswith("app/depots/")
        and not any(fichier.au_chargement(b) in _ENUMERATIONS for b in classe.bases)
    )


def _argument_admis(fichier: _Fichier, appel: ast.Call, argument: ast.AST) -> bool:
    regle = _CLASSE_EN_ARGUMENT.get(fichier.partout(appel.func) or "")
    if regle is None:
        return False
    rang, cles = regle
    if isinstance(argument, ast.keyword):
        return argument.arg in cles
    if argument not in appel.args:
        return False
    return rang is None or appel.args.index(argument) == rang


def _routeurs_confines(fichier: _Fichier) -> Iterator[Constat]:
    """Un routeur du module (nom = Routeur(…)) ne s'emploie qu'en racine d'une route,
    @routeur.get(…) : ses listes (tags, routes, dependencies) sont partagées par toutes les
    requêtes, et une lecture (routeur.tags) ou un passage en argument (garder(routeur.tags, …))
    permettrait de les modifier ailleurs. app/principal.py le reçoit par page.routeur (S19)."""
    routeurs = _routeurs(fichier)
    if not routeurs:
        return
    parents = {id(e): p for p in ast.walk(fichier.arbre) for e in ast.iter_child_nodes(p)}
    decorateurs = {
        id(d)
        for n in ast.walk(fichier.arbre)
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        for d in n.decorator_list
    }
    for noeud in ast.walk(fichier.arbre):
        if not (isinstance(noeud, ast.Name) and noeud.id in routeurs):
            continue
        if isinstance(noeud.ctx, ast.Store) and isinstance(parents.get(id(noeud)), ast.Assign):
            continue  # routeur = Routeur(…)
        attribut = parents.get(id(noeud))
        appel = parents.get(id(attribut)) if attribut is not None else None
        if (
            isinstance(attribut, ast.Attribute)
            and attribut.attr in _VERBES_DE_ROUTE
            and isinstance(appel, ast.Call)
            and appel.func is attribut
            and id(appel) in decorateurs
        ):
            continue
        detail = (
            f"« {noeud.id} » (Routeur) ne s'emploie qu'en décorateur de route "
            f"(@{noeud.id}.get(\"/x\")) : ses listes sont partagées par toutes les requêtes ; "
            "ni lecture (routeur.tags, routeur.dependencies), ni passage en argument, ni alias."
        )
        yield constat("S12", fichier.chemin, noeud.lineno, detail)


def _types_et_conversions(fichier: _Fichier) -> Iterator[Constat]:
    """type[…] dans une annotation de l'app (S12 : une classe ne se passe ni ne se rend) ;
    cast(type[…], x) et cast(Mapped[…], x) (S11 : cast réécrirait un attribut de classe ou une
    colonne sans que mypy le voie) ; annotation de retour d'une route autre qu'une réponse
    (S11 : FastAPI validerait la valeur rendue, objet compris, par TypeAdapter
    from_attributes)."""
    for noeud in ast.walk(fichier.arbre):
        annotations: list[ast.expr] = []
        if isinstance(noeud, ast.arg) and noeud.annotation is not None:
            annotations.append(noeud.annotation)
        elif isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
            if noeud.returns is not None:
                annotations.append(noeud.returns)
            yield from _retour_de_route(fichier, noeud)
        elif isinstance(noeud, ast.AnnAssign):
            annotations.append(noeud.annotation)
        elif isinstance(noeud, ast.Call) and fichier.partout(noeud.func) == "typing.cast":
            if noeud.args and _mentionne(noeud.args[0], {"type", "Type", "Mapped"}):
                detail = (
                    f"« {ast.unparse(noeud)[:50]} » refusé : cast vers type[…] ou Mapped[…] "
                    "ferait passer à mypy la réécriture d'une classe ou d'une colonne ; écris "
                    "la valeur avec son vrai type."
                )
                yield constat_forme("S11", fichier.chemin, noeud.lineno, detail)
            elif noeud.args and (classe := _classe_de_l_app(fichier, noeud.args[0])):
                detail = (
                    f"« {ast.unparse(noeud)[:50]} » refusé : cast vers « {classe} », classe de "
                    "l'app, ferait modifier à travers elle un objet partagé (module, classe, "
                    "fonction, champ) sans que mypy le voie. Pour vérifier le type d'un objet, "
                    f"écris « if isinstance(x, {classe}): » ; sinon passe un objet créé pour la "
                    f"requête ({classe}(…))."
                )
                yield constat("S12", fichier.chemin, noeud.lineno, detail)
        for annotation in annotations:
            if _mentionne(annotation, {"type", "Type"}):
                detail = (
                    f"Annotation « {ast.unparse(annotation)[:40]} » refusée : une classe ne se "
                    "passe ni ne se rend (elle serait modifiée ailleurs, partagée entre les "
                    "requêtes) ; crée l'objet (Classe(…)), ou écris une classmethod."
                )
                yield constat("S12", fichier.chemin, annotation.lineno, detail)


def _classe_de_l_app(fichier: _Fichier, cible: ast.expr) -> str | None:
    """Nom d'une classe de l'app visée par cast(…) (définie dans le fichier ou importée de app),
    écrite telle quelle ou en texte ("Classe"), None sinon."""
    if isinstance(cible, ast.Constant) and isinstance(cible.value, str):
        try:
            cible = ast.parse(cible.value, mode="eval").body
        except SyntaxError:
            return None
    while isinstance(cible, ast.Subscript):  # Classe[T]
        cible = cible.value
    if not isinstance(cible, ast.Name | ast.Attribute):
        return None
    racine = cible
    while isinstance(racine, ast.Attribute):
        racine = racine.value
    if not isinstance(racine, ast.Name):
        return None
    locales = {n.name for n in ast.walk(fichier.arbre) if isinstance(n, ast.ClassDef)}
    if (
        (isinstance(cible, ast.Name) and cible.id in locales)
        or fichier.importes.get(racine.id, "").startswith("app.")
    ):
        return ast.unparse(cible)
    return None


def _mentionne(expression: ast.expr, noms: set[str]) -> bool:
    """L'expression de type (ou son texte, référence en avant « "Ligne" ») contient-elle l'un des
    noms (type, Mapped…) ? Les valeurs d'un Literal[…] et les métadonnées d'Annotated[T, …] ne
    sont pas des types."""
    pile: list[ast.AST] = [expression]
    while pile:
        sous = pile.pop()
        if isinstance(sous, ast.Constant) and isinstance(sous.value, str):
            try:
                pile.append(ast.parse(sous.value.strip(), mode="eval").body)
            except SyntaxError:
                return True
            continue
        if isinstance(sous, ast.Name) and sous.id in noms:
            return True
        if isinstance(sous, ast.Attribute) and sous.attr in noms:
            return True
        if isinstance(sous, ast.Subscript) and _nom_appele(sous.value) == "Literal":
            continue
        if isinstance(sous, ast.Subscript) and _nom_appele(sous.value) == "Annotated":
            pile.extend(type_d_annotated(sous))  # métadonnées : des valeurs, pas des types
            continue
        pile.extend(ast.iter_child_nodes(sous))
    return False


def _retour_de_route(
    fichier: _Fichier, fonction: ast.FunctionDef | ast.AsyncFunctionDef
) -> Iterator[Constat]:
    route = any(
        isinstance(d, ast.Call) and _est_route(fichier, d.func) for d in fonction.decorator_list
    )
    if not route or fonction.returns is None:
        return
    elements = _union(fonction.returns)
    if len(elements) == 1 and (
        (isinstance(elements[0], ast.Constant) and elements[0].value is None)
        or fichier.partout(elements[0]) in _REPONSES
    ):
        return
    raison = (
        "FastAPI refuse une union au démarrage"
        if len(elements) > 1
        else "FastAPI validerait sinon la valeur rendue, en lisant un objet par les noms des "
        "champs"
    )
    detail = (
        f"Route « {fonction.name} » annotée « -> {ast.unparse(fonction.returns)[:40]} » : "
        f"{raison}. {RETOUR_DE_PAGE}"
    )
    yield constat_forme("S11", fichier.chemin, fonction.lineno, detail)


def _union(annotation: ast.expr) -> list[ast.expr]:
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        return [*_union(annotation.left), *_union(annotation.right)]
    return [annotation]


def _colonnes(fichier: _Fichier) -> Iterator[Constat]:
    """Noms de colonnes ou de champs qui trahissent une connexion maison (S17)."""
    for classe in ast.walk(fichier.arbre):
        if not isinstance(classe, ast.ClassDef):
            continue
        for noeud in classe.body:
            noms: list[str] = []
            if isinstance(noeud, ast.AnnAssign) and isinstance(noeud.target, ast.Name):
                noms.append(noeud.target.id)
            elif isinstance(noeud, ast.Assign):
                noms.extend(c.id for c in noeud.targets if isinstance(c, ast.Name))
            valeur = getattr(noeud, "value", None)
            if isinstance(valeur, ast.Call) and valeur.args:
                premier = valeur.args[0]
                if isinstance(premier, ast.Constant) and isinstance(premier.value, str):
                    noms.append(premier.value)
            for nom in noms:
                mot = None if nom.startswith("__") else _MOTS_SECRETS.search(nom)
                if mot:
                    detail = f"Colonne « {nom} » : « {mot.group()} » interdit."
                    yield constat("S17", fichier.chemin, noeud.lineno, detail)


def _asynchrones(fichier: _Fichier) -> Iterator[Constat]:
    for noeud in ast.walk(fichier.arbre):
        if isinstance(noeud, ast.AsyncFunctionDef):
            detail = f"« async def {noeud.name} » dans app/pages."
            yield constat("S27", fichier.chemin, noeud.lineno, detail)


def regle_s19(analyse: Analyse) -> Iterator[Constat]:
    """Forme imposée de app/acces.py (les rôles) et de app/principal.py (la création de l'app)."""
    yield from _acces(analyse)
    yield from _principal(analyse)


def _principal(analyse: Analyse) -> Iterator[Constat]:
    """app/principal.py : imports des pages, des rôles et de creer_app, puis app = creer_app(…).

    Rien d'autre : une instruction de plus (app.router…, app.include_router, middleware) changerait
    l'app après les contrôles du socle.
    """
    chemin = "app/principal.py"
    if chemin not in analyse.cibles or not analyse.existe(chemin):
        return
    arbre = analyse.arbre(chemin)
    pages: set[str] = set()
    creations = 0
    for rang, noeud in enumerate(arbre.body):
        if rang == 0 and isinstance(noeud, ast.Expr) and isinstance(noeud.value, ast.Constant):
            continue
        if isinstance(noeud, ast.ImportFrom) and _import_principal(noeud):
            if noeud.module == "app.pages":
                pages.update(a.name for a in noeud.names)
            continue
        if _est_creation(noeud):
            creations += 1
            assert isinstance(noeud, ast.Assign) and isinstance(noeud.value, ast.Call)
            yield from _verifier_creation(chemin, noeud.value, pages)
            continue
        detail = (
            "app/principal.py ne contient que les imports (app.acces, app.pages, socle.app) et "
            "« app = creer_app(…) » ; cette instruction est refusée."
        )
        yield constat("S19", chemin, noeud.lineno, detail)
    if creations != 1:
        detail = "app/principal.py doit contenir exactement une affectation app = creer_app(…)."
        yield constat("S19", chemin, 0, detail)


def _import_principal(noeud: ast.ImportFrom) -> bool:
    if noeud.level != 0 or any(a.asname for a in noeud.names):
        return False
    noms = {a.name for a in noeud.names}
    if noeud.module == "app.acces":
        return noms == {"ROLES"}
    if noeud.module == "socle.app":
        return noms == {"creer_app"}
    return noeud.module == "app.pages" and "*" not in noms


def _est_creation(noeud: ast.stmt) -> bool:
    return (
        isinstance(noeud, ast.Assign)
        and len(noeud.targets) == 1
        and isinstance(noeud.targets[0], ast.Name)
        and noeud.targets[0].id == "app"
        and isinstance(noeud.value, ast.Call)
        and _appel_de(noeud.value, "creer_app")
    )


def _verifier_creation(chemin: str, appel: ast.Call, pages: set[str]) -> Iterator[Constat]:
    ligne = appel.lineno
    arguments = {k.arg: k.value for k in appel.keywords}
    if appel.args or None in arguments or set(arguments) != {"titre", "routeurs", "roles"}:
        detail = "creer_app() prend exactement titre=, routeurs= et roles=, nommés."
        yield constat("S19", chemin, ligne, detail)
    titre = arguments.get("titre")
    if not (isinstance(titre, ast.Constant) and isinstance(titre.value, str)):
        yield constat("S19", chemin, ligne, "titre= est un texte littéral.")
    roles = arguments.get("roles")
    if not (isinstance(roles, ast.Name) and roles.id == "ROLES"):
        yield constat("S19", chemin, ligne, "roles= vaut ROLES (importé de app.acces).")
    routeurs = arguments.get("routeurs")
    elements = routeurs.elts if isinstance(routeurs, ast.List | ast.Tuple) else None
    if elements is None or not all(_routeur_de_page(e, pages) for e in elements):
        detail = "routeurs= est la liste [page.routeur, …] des pages importées de app.pages."
        yield constat("S19", chemin, ligne, detail)


def _routeur_de_page(element: ast.expr, pages: set[str]) -> bool:
    return (
        isinstance(element, ast.Attribute)
        and element.attr == "routeur"
        and isinstance(element.value, ast.Name)
        and element.value.id in pages
    )


def _acces(analyse: Analyse) -> Iterator[Constat]:
    chemin = "app/acces.py"
    if chemin not in analyse.cibles or not analyse.existe(chemin):
        return
    texte = analyse.texte(chemin)
    for numero, ligne in enumerate(texte.splitlines(), start=1):
        if "@" in ligne:
            yield constat("S19", chemin, numero, "« @ » interdit dans app/acces.py (pas d'e-mail).")
    arbre = analyse.arbre(chemin)
    affectations = 0
    for rang, noeud in enumerate(arbre.body):
        if rang == 0 and isinstance(noeud, ast.Expr) and isinstance(noeud.value, ast.Constant):
            continue
        if isinstance(noeud, ast.ImportFrom) and noeud.module == "socle.roles" and noeud.level == 0:
            if all(a.name in ("Role", "roles") and a.asname is None for a in noeud.names):
                continue
        if _est_affectation_roles(noeud):
            affectations += 1
            assert isinstance(noeud, ast.Assign) and isinstance(noeud.value, ast.Call)
            yield from _verifier_roles(chemin, noeud.value)
            continue
        detail = "Seuls l'import de socle.roles et ROLES = roles(…) sont admis."
        yield constat("S19", chemin, noeud.lineno, detail)
    if affectations != 1:
        detail = "app/acces.py doit contenir exactement une affectation ROLES."
        yield constat("S19", chemin, 0, detail)


def _est_affectation_roles(noeud: ast.stmt) -> bool:
    return (
        isinstance(noeud, ast.Assign)
        and len(noeud.targets) == 1
        and isinstance(noeud.targets[0], ast.Name)
        and noeud.targets[0].id == "ROLES"
        and isinstance(noeud.value, ast.Call)
        and isinstance(noeud.value.func, ast.Name)
        and noeud.value.func.id == "roles"
    )


def _verifier_roles(chemin: str, appel: ast.Call) -> Iterator[Constat]:
    if appel.args:
        yield constat("S19", chemin, appel.lineno, "roles() ne prend que des arguments nommés.")
    for argument in appel.keywords:
        ligne = argument.value.lineno
        if argument.arg is None:
            yield constat("S19", chemin, ligne, "roles(**…) interdit : nomme chaque rôle.")
            continue
        if not _NOM_ROLE.fullmatch(argument.arg) or argument.arg == "admin":
            detail = f"Nom de rôle refusé : « {argument.arg} » : {FORME_NOM_DE_ROLE}."
            yield constat("S19", chemin, ligne, detail)
        yield from _verifier_role(chemin, argument.value)


def _verifier_role(chemin: str, valeur: ast.expr) -> Iterator[Constat]:
    ligne = valeur.lineno
    if not (isinstance(valeur, ast.Call) and _appel_de(valeur, "Role")):
        yield constat("S19", chemin, ligne, "Chaque rôle s'écrit Role(\"description\", aussi=…).")
        return
    textes = [a for a in valeur.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    if len(valeur.args) != 1 or len(textes) != 1:
        yield constat("S19", chemin, ligne, "Role() prend une description littérale.")
    for mot_cle in valeur.keywords:
        if mot_cle.arg != "aussi":
            yield constat("S19", chemin, ligne, f"Argument « {mot_cle.arg} » refusé dans Role().")
            continue
        yield from _verifier_aussi(chemin, mot_cle.value)


def _appel_de(appel: ast.Call, nom: str) -> bool:
    return isinstance(appel.func, ast.Name) and appel.func.id == nom


def _elements_frozenset(valeur: ast.expr) -> list[ast.expr] | None:
    """Éléments de frozenset(), frozenset({…}) ou frozenset([…]) ; None pour toute autre forme."""
    if not isinstance(valeur, ast.Call) or not _appel_de(valeur, "frozenset"):
        return None
    if valeur.keywords or len(valeur.args) > 1:
        return None
    if not valeur.args:
        return []
    contenu = valeur.args[0]
    return list(contenu.elts) if isinstance(contenu, ast.Set | ast.List | ast.Tuple) else None


def _verifier_aussi(chemin: str, valeur: ast.expr) -> Iterator[Constat]:
    ligne = valeur.lineno
    elements = _elements_frozenset(valeur)
    if elements is None:
        detail = f"aussi= s'écrit frozenset({{\"role:…\", …}}). {FORME_AUSSI}"
        yield constat("S19", chemin, ligne, detail)
        return
    for element in elements:
        if not (isinstance(element, ast.Constant) and isinstance(element.value, str)):
            detail = f"aussi= ne contient que des chaînes littérales. {FORME_AUSSI}"
            yield constat("S19", chemin, ligne, detail)
            continue
        role = element.value
        if not role.startswith("role:") or "@" in role or _ROLES_KEYCLOAK_REFUSES.fullmatch(role):
            detail = f"Rôle Keycloak refusé dans aussi= : « {role} ». {FORME_AUSSI}"
            yield constat("S19", chemin, ligne, detail)
