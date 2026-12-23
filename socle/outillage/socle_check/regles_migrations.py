"""Règles propres aux migrations (migrations/versions/*.py) : S10 et S11, en plus de la liste
blanche (regles_code).

Une migration tourne à chaque démarrage, en production, avec tous les droits sur la base : hors
de la portée des personnes et du contrôle des recopies. Elle ne touche donc que le schéma et des
valeurs écrites, dans la base de l'app et dans la transaction d'alembic :
- SQL : un texte littéral écrit d'un bloc, une seule instruction listée (sql_refuse), ou une
  construction SQLAlchemy qui ne porte que sur une table ; ni autre fichier, ni extension, ni
  réglage, ni fin de transaction ;
- aucune lecture de lignes : ni SELECT, ni FROM (hors DELETE FROM), ni select(), from_select(),
  sous-requête ou jointure ; un INSERT nomme ses colonnes et écrit ses VALUES. Une migration ne
  recopie donc jamais une donnée d'une table dans une autre ;
- colonnes de portée (proprietaire, cree_par) : nommées seulement en position de nom dans la
  création de leur table (op.create_table), de leurs index et de leurs contraintes d'unicité ;
  jamais écrites, lues, renommées ni supprimées. Seule exception, les données de départ d'une
  table commune : « cree_par » clé d'une ligne écrite de op.bulk_insert (valeur : un texte
  écrit), ou colonne nommée d'un INSERT INTO t (…) VALUES (…) ;
- une opération d'alembic (op.x, lot.x, sauf op.f) est une instruction seule sur sa ligne (ou
  « t = op.create_table(…) ») : jamais l'argument ou la valeur d'une autre ;
- noms de tables, de colonnes et d'index en toutes lettres (texte littéral, ou nom lié une seule
  fois à un texte littéral) : ce contrôle lit ce qui sera exécuté ;
- op.batch_alter_table seulement en « with op.batch_alter_table(…) as lot », et « lot » ne sert
  qu'à ses opérations de schéma (ni get_bind, ni impl, ni contexte) ; aucun objet modifié ;
- aucun code Python qu'SQLAlchemy ou alembic appelleraient pendant l'exécution, avec la connexion
  (contexte d'exécution d'une valeur par défaut, événement d'une table, type) : une migration ne
  définit que upgrade() et downgrade(), au niveau du module, sans paramètre ni décorateur (ni
  autre fonction, ni lambda, ni classe) ; default=, onupdate= sont des valeurs écrites ; ni
  listeners=, ni callable_=, ni values_callable= ; et aucun nom n'y mène à la connexion ou ne
  l'emploie hors de la barrière (connection, driver_connection, set_authorizer, executescript,
  cursor, create_function… : ACCES_A_LA_CONNEXION) ;
- sa.CheckConstraint(…) nommée (name=) : la convention de nommage du socle l'exige ;
- règles croisées (regle_portee_des_migrations) : une table créée avec proprietaire ne se renomme
  pas (noms lus en position ou en mot-clé, littéraux ou liés une seule fois à un littéral), et le
  modèle qui la mappe hérite de ModeleProprietaire.
Une reprise de données (recopie, changement de propriétaire ou de portée) passe par un dev.
Seconde couche : à l'exécution, la barrière des migrations (socle/barriere_migrations.py, posée
par migrations/env.py) juge chaque instruction SQL envoyée à SQLite, quelle que soit la forme du
code ; ce contrôle-ci donne tôt un message précis.
"""

import ast
import re
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace

from .analyse import Analyse, lister_fichiers
from .constats import Constat
from .messages import constat
from .regles_code import compter_liaisons
from .structure import METIER

ENVIRONNEMENT = frozenset({"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"})
# SQL qui sortirait de la base de l'app (autre fichier, extension, réglage) ou de la transaction
# d'alembic. Partout dans une migration (textes et noms) : mots entiers.
_SQL_HORS_BASE = re.compile(
    r"\b(attach|detach|load_extension|pragma|vacuum|readfile|writefile)\b", re.IGNORECASE
)
_NOMS_HORS_BASE = re.compile(
    r"attach|detach|load_extension|pragma|vacuum|readfile|writefile", re.IGNORECASE
)
# Texte SQL passé à op.execute, sa.text ou une contrainte : liste blanche. Une seule instruction,
# sans commentaire ni « ; » interne ; une instruction commence par l'un de ces débuts ; aucun de
# ces mots nulle part, casse et blancs ignorés (« VAC UUM », « COM/**/MIT » compris).
DEBUTS_SQL = (
    "CREATE TABLE", "CREATE INDEX", "CREATE UNIQUE INDEX", "ALTER TABLE", "DROP TABLE",
    "DROP INDEX", "INSERT INTO", "UPDATE", "DELETE FROM",
)
_DEBUT_SQL = re.compile(
    r"\s*(" + "|".join(r"\s+".join(d.split()) for d in DEBUTS_SQL) + r")\b", re.IGNORECASE
)
MOTS_SQL_INTERDITS = (
    "attach", "detach", "pragma", "vacuum", "commit", "begin", "rollback", "savepoint", "release",
    "load_extension", "readfile", "writefile", "into",
)
# Mots entiers refusés aussi (trop courts pour la recherche sans blancs) : END et ABORT finissent
# la transaction d'alembic en SQLite. END n'est admis que pour fermer un CASE.
_MOTS_DE_TRANSACTION = re.compile(r"\b(end|abort|transaction)\b", re.IGNORECASE)
_CASE = re.compile(r"\bcase\b", re.IGNORECASE)


def _mots(*mots: str) -> re.Pattern[str]:
    """Mots SQL entiers. Une lettre, un chiffre, « _ » ou « $ » (et, pour Python, tout caractère
    de mot Unicode, que SQLite range aussi dans les noms) ne les borne pas."""
    return re.compile(r"(?<![\w$])(" + "|".join(mots) + r")(?![\w$])", re.IGNORECASE)


# Lecture de lignes : SELECT n'importe où, FROM ailleurs qu'au début « DELETE FROM » (UPDATE …
# FROM lit une autre table). Recherche sur tout le texte, valeurs entre apostrophes comprises.
_LECTURE_SQL = _mots("select", "from")
_RENOMMAGE_DE_TABLE = re.compile(r"(?<![\w$])rename\s+to(?![\w$])", re.IGNORECASE)
_INSERT_ADMIS = re.compile(
    r"\s*insert\s+into\s+(?:\"[^\"]*\"|`[^`]*`|\[[^\]]*\]|[\w$]+)\s*\((?P<colonnes>[^()]*)\)"
    r"\s*values\s*\(",
    re.IGNORECASE,
)
# Colonnes de portée posées par le socle (socle/base.py) : la personne qui possède l'objet, ou
# qui a créé l'objet commun. Un nom entier : « ix_demandes_proprietaire » n'en est pas un.
COLONNES_DE_PORTEE = ("proprietaire", "cree_par")
_PORTEE = _mots(*COLONNES_DE_PORTEE)
_PROPRIETAIRE = _mots("proprietaire")
CREE_PAR = "cree_par"
# Création d'une table, de ses index, de ses contraintes d'unicité : une colonne de portée s'y
# nomme, mais seulement en position de nom (_noms_de_creation), comme l'écrit « make
# migration ». Ni valeur (server_default, comment, info), ni argument d'une autre opération, ni
# clé étrangère (une cascade réécrirait la colonne). Les noms d'index et de contrainte
# (« ix_t_proprietaire », « uq_t_proprietaire_titre ») ne sont pas des mots entiers : rien à y
# exempter.
_CREATIONS = frozenset({"create_table", "create_index", "create_unique_constraint"})
# Rang de la liste de colonnes : op.create_index(nom, table, colonnes), lot.create_index(nom,
# colonnes) ; de même pour create_unique_constraint.
_RANG_DES_COLONNES = {"op": 2, "lot": 1}
# Éléments de op.create_table(…) qui nomment des colonnes : leur premier argument (sa.Column) ou
# tous leurs arguments en position (contraintes et index de la table, hors leur nom).
_COLONNE_NOMMEE = frozenset({"sqlalchemy.Column", "sqlalchemy.column"})
_CONTRAINTES_NOMMANT = frozenset(
    {"sqlalchemy.UniqueConstraint", "sqlalchemy.PrimaryKeyConstraint", "sqlalchemy.Index"}
)
# Opérations d'alembic qui ne sont pas des instructions : op.f("nom") marque un nom.
_NOMS_D_OPERATION = frozenset({"f"})
_TABLES_DE_LIGNES = frozenset({"sqlalchemy.table", "sqlalchemy.Table"})
_REPRISE = (
    "Une reprise de données (recopie d'une table dans une autre, changement de propriétaire ou "
    "de portée) passe par un dev (make demande-dev)."
)
# Où un text() est admis. Argument direct de op.execute (instruction), ou valeur directe d'un de
# ces mots-clés, ou argument SQL d'une contrainte (expression).
_CLES_DE_TEXTE = frozenset({"server_default", "sqltext", "condition"})
_RANG_DE_TEXTE = {"CheckConstraint": 0, "create_check_constraint": 2}
# Méthodes qui ajoutent du SQL brut à une construction, ou transforment un text(). Plus, en
# attribut seulement (op est aussi le module d'alembic), l'opérateur écrit en texte.
_METHODES_SQL_BRUT = frozenset(
    {"prefix_with", "suffix_with", "with_hint", "with_statement_hint", "bindparams", "columns",
     "execution_options", "compile", "literal_column", "DDL"}
)
_OPERATEURS_EN_TEXTE = frozenset({"op", "bool_op"})
# Méthodes qui lisent des lignes (requête, sous-requête, jointure) ou choisissent une colonne
# d'après un texte calculé (ordered_values) : une migration n'en a pas besoin.
_LECTURES = frozenset(
    {
        "select", "from_select", "subquery", "scalar_subquery", "exists", "cte", "join",
        "outerjoin", "alias", "lateral", "tablesample", "table_valued", "column_valued", "union",
        "union_all", "intersect", "intersect_all", "except_", "except_all", "ordered_values",
        "any_", "all_",
    }
)
# Arguments nommés qui écriraient un nom tel quel dans le SQL (sans guillemets), ou du SQL brut
# dans la définition d'une table ; plus tout argument « _x » (colonne rattachée à une autre table).
_CLES_REFUSEES = frozenset({"is_literal", "quote", "quote_schema", "literal_binds"})
_PREFIXE_REFUSE = "sqlite_on_conflict"
# Appels qui exécutent des lignes : leur construction ne porte que sur une table.
_EXECUTIONS = frozenset({"execute", "bulk_insert"})
# Appels de sqlalchemy dont le premier argument est un nom (table ou colonne) : en toutes lettres.
_NOMMES = frozenset(
    {"sqlalchemy.column", "sqlalchemy.Column", "sqlalchemy.table", "sqlalchemy.Table"}
)
_TABLES = frozenset({"sqlalchemy.table", "sqlalchemy.Table", "alembic.op.create_table"})
# Opérations d'un lot (with op.batch_alter_table(…) as lot) : schéma et SQL contrôlé seulement.
METHODES_DE_LOT = frozenset(
    {
        "add_column", "alter_column", "create_check_constraint", "create_foreign_key",
        "create_index", "create_primary_key", "create_unique_constraint", "drop_column",
        "drop_constraint", "drop_index", "execute", "f",
    }
)
_CLES_DE_LOT = frozenset({"schema", "recreate"})
# Appels dont l'argument SQL est un texte littéral (ou, pour execute et une contrainte, une
# construction SQLAlchemy) : position de l'argument et noms de mot-clé.
_SQL_LITTERAL = {
    "text": (0, ("text",)),
    "execute": (0, ("sqltext",)),
    "create_check_constraint": (2, ("condition", "sqltext")),
    "CheckConstraint": (0, ("sqltext",)),
}
_CONSTRUCTION_ADMISE = frozenset({"execute", "create_check_constraint", "CheckConstraint"})
# Seules fonctions d'une migration, appelées sans argument par alembic.
_FONCTIONS_DE_MIGRATION = frozenset({"upgrade", "downgrade"})
_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
# Valeurs par défaut d'une colonne : écrites, jamais calculées (une fonction recevrait le contexte
# d'exécution, donc la connexion). Arguments qui feraient appeler une fonction par SQLAlchemy.
_VALEURS_PAR_DEFAUT = frozenset({"default", "onupdate", "insert_default", "default_factory"})
_CLES_D_APPEL = frozenset({"listeners", "callable_", "values_callable"})
# Attributs qui mènent à la connexion (SQLAlchemy, alembic, sqlite3) ou l'emploient hors de la
# barrière des migrations : autorisation, exécution sans jugement, fonctions SQL en Python,
# lecture ou écriture sans instruction SQL, fin de la transaction.
ACCES_A_LA_CONNEXION = frozenset(
    {
        "connection", "driver_connection", "dbapi_connection", "raw_connection", "get_bind",
        "bind", "engine", "dialect", "dbapi", "dispatch", "exec_driver_sql", "get_context",
        "migration_context", "impl", "context", "invoke", "implementation_for",
        "register_operation", "cursor", "set_authorizer", "set_trace_callback",
        "set_progress_handler", "create_function", "create_aggregate", "create_window_function",
        "create_collation", "executescript", "executemany", "iterdump", "backup", "serialize",
        "deserialize", "enable_load_extension", "blobopen", "commit", "rollback", "interrupt",
        "setlimit", "setconfig", "isolation_level", "autocommit", "in_transaction",
        "row_factory", "text_factory", "total_changes",
    }
)


def nom_appele(fonction: ast.expr) -> str:
    if isinstance(fonction, ast.Name):
        return fonction.id
    if isinstance(fonction, ast.Attribute):
        return fonction.attr
    return ""


def morceaux(noeud: ast.expr, vus: set[int]) -> list[str | None] | None:
    """Morceaux d'un texte assemblé (None : valeur calculée) ; None si ce n'est pas un texte."""
    if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str | bytes):
        valeur = noeud.value
        return [valeur.decode("latin-1") if isinstance(valeur, bytes) else valeur]
    if isinstance(noeud, ast.JoinedStr):
        vus.add(id(noeud))
        return [str(v.value) if isinstance(v, ast.Constant) else None for v in noeud.values]
    if isinstance(noeud, ast.BinOp) and isinstance(noeud.op, ast.Add):
        vus.add(id(noeud))
        gauche, droite = morceaux(noeud.left, vus), morceaux(noeud.right, vus)
        if gauche is None and droite is None:
            return None
        return [*(gauche or [None]), *(droite or [None])]
    return None


@dataclass(frozen=True, slots=True)
class _Migration:
    chemin: str
    arbre: ast.Module
    docstrings: frozenset[int]
    importes: dict[str, str]
    liaisons: Counter[str]
    parents: dict[int, ast.AST] = field(default_factory=dict)
    valeurs: dict[str, list[ast.expr | None]] = field(default_factory=dict)
    constructions: frozenset[str] = frozenset()
    lots: frozenset[str] = frozenset()  # noms liés par « with op.batch_alter_table(…) as lot »
    lots_places: frozenset[int] = frozenset()  # appels op.batch_alter_table bien placés
    tables: frozenset[str] = frozenset()  # noms liés seulement à sa.table, sa.Table…
    constantes: frozenset[str] = frozenset()  # noms liés seulement à un littéral
    # Textes qui peuvent nommer une colonne de portée : positions de nom d'une création,
    # « cree_par » des données de départ (op.bulk_insert).
    noms_de_portee: frozenset[int] = frozenset()

    def qualifier(self, expression: ast.expr) -> str | None:
        """Nom qualifié d'un nom importé (lié une seule fois) ou d'un de ses attributs."""
        attributs: list[str] = []
        while isinstance(expression, ast.Attribute):
            attributs.insert(0, expression.attr)
            expression = expression.value
        if not isinstance(expression, ast.Name):
            return None
        base = self.importes.get(expression.id)
        if base is None or self.liaisons[expression.id] != 1:
            return None
        return ".".join([base, *attributs])

    def operation(self, appel: ast.Call) -> str | None:
        """Nom de l'opération d'alembic appelée (op.x(…) ou lot.x(…)), None sinon."""
        fonction = appel.func
        if not (isinstance(fonction, ast.Attribute) and isinstance(fonction.value, ast.Name)):
            return None
        if fonction.value.id in self.lots or self.qualifier(fonction.value) == "alembic.op":
            return fonction.attr
        return None

    def importe(self, nom: str) -> bool:
        return nom in self.importes and self.liaisons[nom] == 1


def regles_migration(
    chemin: str, arbre: ast.Module, docstrings: frozenset[int], importes: dict[str, str]
) -> Iterator[Constat]:
    """S10 et S11 propres à une migration (voir l'en-tête du module)."""
    base = _Migration(chemin, arbre, docstrings, importes, compter_liaisons(arbre))
    lots, places = _lots(base)
    m = replace(
        base,
        parents={id(e): p for p in ast.walk(arbre) for e in ast.iter_child_nodes(p)},
        valeurs=_valeurs_liees(arbre)[0],
        constructions=_constructions_sqlalchemy(arbre),
        lots=lots,
        lots_places=places,
        tables=_noms_lies_a(arbre, lambda v: _appel_de_table(base, v)),
        constantes=_noms_lies_a(arbre, lambda v: isinstance(v, ast.Constant)),
    )
    m = replace(m, noms_de_portee=_noms_de_creation(m) | _donnees_de_depart(m))
    vus: set[int] = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str):
            if id(noeud) not in docstrings:
                yield from _sql_hors_base(chemin, noeud.value, noeud.lineno)
                if id(noeud) not in m.noms_de_portee:
                    yield from _portee_du_texte(m, noeud)
        elif isinstance(noeud, ast.JoinedStr | ast.BinOp) and id(noeud) not in vus:
            parties = morceaux(noeud, vus)
            if parties is not None and sum(1 for p in parties if p is not None) > 1:
                texte = "".join("x" if p is None else p for p in parties)
                yield from _sql_hors_base(chemin, texte, noeud.lineno)
                yield from _portee(chemin, texte, noeud.lineno, _PORTEE)
        elif isinstance(noeud, ast.Name | ast.Attribute):
            yield from _nom(m, noeud)
        elif isinstance(noeud, ast.Subscript):
            yield from _indice(m, noeud)
        elif isinstance(noeud, ast.keyword):
            yield from _cle(m, noeud)
        elif isinstance(noeud, ast.withitem):
            yield from _with(m, noeud)
        elif isinstance(noeud, _DEFINITIONS):
            yield from _definition(m, noeud)
        elif isinstance(noeud, ast.MatchClass):  # case C(connection=c) lit un attribut
            for nom in set(noeud.kwd_attrs) & ACCES_A_LA_CONNEXION:
                yield constat("S11", m.chemin, noeud.lineno, _detail_connexion(nom))
        if isinstance(noeud, ast.Call):
            yield from _sql_de_migration(m, noeud)
            yield from _appel(m, noeud)


def _sql_hors_base(chemin: str, texte: str, ligne: int) -> Iterator[Constat]:
    trouve = _SQL_HORS_BASE.search(texte)
    if trouve:
        mot = trouve.group().strip("; \t\r\n")
        detail = (
            f"SQL « {mot} » refusé dans une migration : il sortirait de la base de l'app ou de "
            "la transaction d'alembic."
        )
        yield constat("S11", chemin, ligne, detail)


def _portee(chemin: str, texte: str, ligne: int, motif: re.Pattern[str]) -> Iterator[Constat]:
    trouve = motif.search(texte)
    if trouve:
        yield constat("S11", chemin, ligne, _detail_portee(trouve.group().lower()))


def _portee_du_texte(m: _Migration, noeud: ast.Constant) -> Iterator[Constat]:
    """Colonne de portée nommée dans un texte. Une instruction INSERT INTO t (…) VALUES (…)
    passée à execute peut nommer cree_par dans sa liste de colonnes (données de départ d'une
    table commune ; la barrière des migrations refuse cree_par écrit dans une table privée ou
    autrement que par des valeurs écrites) ; proprietaire, jamais."""
    texte = str(noeud.value)
    insertion = _INSERT_ADMIS.match(texte) if _texte_d_instruction(m, noeud) else None
    if insertion is None:
        yield from _portee(m.chemin, texte, noeud.lineno, _PORTEE)
        return
    debut, fin = insertion.span("colonnes")
    yield from _portee(m.chemin, texte[:debut] + texte[fin:], noeud.lineno, _PORTEE)
    yield from _portee(m.chemin, insertion.group("colonnes"), noeud.lineno, _PROPRIETAIRE)


def _texte_d_instruction(m: _Migration, noeud: ast.expr) -> bool:
    """Texte passé tel quel à op.execute (ou lot.execute), directement ou par sa.text(…)."""
    parent = m.parents.get(id(noeud))
    if isinstance(parent, ast.Call) and m.qualifier(parent.func) == "sqlalchemy.text":
        if parent.args[:1] != [noeud]:
            return False
        noeud, parent = parent, m.parents.get(id(parent))
    return (
        isinstance(parent, ast.Call)
        and m.operation(parent) == "execute"
        and parent.args[:1] == [noeud]
    )


def _detail_portee(nom: str) -> str:
    return (
        f"« {nom} » nommé dans une migration hors de la création de sa table : une colonne de "
        "portée (proprietaire, cree_par) ne s'écrit, ne se lit, ne se renomme ni ne se supprime "
        "par une migration (elle tourne avec tous les droits, sans la portée des personnes). "
        "Elle se nomme seulement à la création de sa table et de son index, comme les écrit "
        "« make migration » : op.create_table(\"t\", …, sa.Column(\"proprietaire\", "
        "sa.String(length=254), nullable=False), …) et op.create_index(op.f(\"ix_t_proprietaire"
        "\"), \"t\", [\"proprietaire\"]). Des données de départ d'une table commune s'écrivent "
        "par op.bulk_insert(t, [{\"libelle\": \"Transport\", \"cree_par\": \"migration\"}]) "
        "ou INSERT INTO t (libelle, cree_par) VALUES ('Transport', 'migration'). " + _REPRISE
    )


def sql_refuse(texte: str, *, instruction: bool) -> str | None:
    """Raison du refus d'un texte SQL de migration, None s'il est admis. instruction : texte
    exécuté tel quel (op.execute, sa.text passé à op.execute), qui commence par DEBUTS_SQL ;
    sinon une expression (contrainte CHECK, valeur par défaut). Les colonnes de portée sont
    contrôlées à part, sur tous les textes de la migration (_PORTEE)."""
    if "--" in texte or "/*" in texte:
        return "commentaire SQL (« -- » ou « /* »)"
    corps = texte.strip()
    corps = corps.removesuffix(";")
    if ";" in corps:
        return "plusieurs instructions (« ; » interne) : un appel par instruction"
    debut = _DEBUT_SQL.match(corps)
    if instruction and debut is None:
        return f"instruction qui ne commence pas par {', '.join(DEBUTS_SQL)}"
    compact = re.sub(r"\s+", "", corps).lower()
    premier = debut.group(1).lower() if debut is not None else ""
    if premier.startswith("insert"):
        compact = compact.removeprefix("insertinto")
    mot = next((m for m in MOTS_SQL_INTERDITS if m in compact), None)
    if mot is not None:
        return f"« {mot.upper()} » (refusé où qu'il soit, casse et blancs ignorés)"
    mots = [m.group(1).lower() for m in _MOTS_DE_TRANSACTION.finditer(corps)]
    fins = mots.count("end")
    if any(m != "end" for m in mots) or fins > len(_CASE.findall(corps)):
        mot = next(m for m in mots if m != "end") if any(m != "end" for m in mots) else "end"
        return (
            f"« {mot.upper()} » (fin ou contrôle de la transaction d'alembic ; END n'est admis "
            "que pour fermer un CASE)"
        )
    reste = corps[debut.end():] if debut is not None and premier.startswith("delete") else corps
    lecture = _LECTURE_SQL.search(reste)
    if lecture is not None:
        return (
            f"« {lecture.group().upper()} » : une migration ne lit aucune ligne (ni SELECT, ni "
            "FROM hors du début DELETE FROM, ni CREATE TABLE … AS), donc ne recopie rien d'une "
            "table dans une autre ; le mot est refusé même entre apostrophes. Remplis une colonne "
            "par une valeur écrite : UPDATE t SET c = 'valeur' WHERE …, ou sa.update(t).where(…)"
            f".values(c=\"valeur\"). {_REPRISE}"
        )
    if premier.startswith("insert") and not _INSERT_ADMIS.match(corps):
        return (
            "INSERT sans liste de colonnes ou sans VALUES : écris INSERT INTO t (a, b) VALUES "
            "('x', 1), ou op.bulk_insert(t, [{\"a\": \"x\", \"b\": 1}])"
        )
    if _RENOMMAGE_DE_TABLE.search(corps):
        return "renommage de table en texte : écris op.rename_table(\"ancien\", \"nouveau\")"
    return None


def _sql_de_migration(m: _Migration, appel: ast.Call) -> Iterator[Constat]:
    chemin = m.chemin
    nom = nom_appele(appel.func)
    if nom not in _SQL_LITTERAL:
        return
    parent = m.parents.get(id(appel))
    instruction = nom == "execute" or (
        nom == "text"
        and isinstance(parent, ast.Call)
        and nom_appele(parent.func) == "execute"
        and parent.args[:1] == [appel]
    )
    if nom == "text" and not instruction and not _texte_en_expression(appel, parent):
        detail = (
            "text(…) ne s'emploie dans une migration qu'en argument direct de "
            "op.execute(sa.text(\"…\")), ou en valeur directe de server_default=, sqltext=, "
            "condition= et de l'argument SQL d'une contrainte CHECK : ni méthode (.bindparams(), "
            ".columns()), ni variable, ni ailleurs dans une construction (écris la condition "
            "avec sa.column(…) ou l'instruction entière dans op.execute(\"…\"))."
        )
        yield constat("S11", chemin, appel.lineno, detail)
    rang, cles = _SQL_LITTERAL[nom]
    fonction = appel.func
    if (
        nom == "create_check_constraint"
        and isinstance(fonction, ast.Attribute)
        and isinstance(fonction.value, ast.Name)
        and fonction.value.id in m.lots
    ):
        rang = 1  # en lot, la table est celle du lot : batch_op.create_check_constraint(nom, sql)
    valeurs = appel.args[rang : rang + 1] + [k.value for k in appel.keywords if k.arg in cles]
    if nom == "execute" and appel.keywords:
        detail = "op.execute() prend un seul argument : le texte SQL ou la construction."
        yield constat("S11", chemin, appel.lineno, detail)
    if any(k.arg is None for k in appel.keywords) or any(
        isinstance(a, ast.Starred) for a in appel.args
    ):
        detail = f"« {nom}(*…, **…) » refusé dans une migration : écris chaque argument."
        yield constat("S11", chemin, appel.lineno, detail)
    for valeur in valeurs:
        litteral = isinstance(valeur, ast.Constant) and isinstance(valeur.value, str)
        if isinstance(valeur, ast.Constant) and isinstance(valeur.value, str):
            raison = sql_refuse(valeur.value, instruction=instruction)
            if raison is not None:
                detail = (
                    f"SQL refusé dans « {nom}(…) » : {raison}. Un texte SQL de migration est une "
                    "seule instruction, sans commentaire, qui commence par "
                    f"{', '.join(DEBUTS_SQL)} ; sinon, écris l'opération d'alembic (op.add_column, "
                    "op.create_index…)."
                )
                yield constat("S11", chemin, appel.lineno, detail)
        construction = nom in _CONSTRUCTION_ADMISE and _construction(valeur, m.constructions)
        if not (litteral or construction):
            detail = (
                f"« {nom}(…) » : le SQL est un texte littéral écrit d'un bloc"
                + (" ou une construction SQLAlchemy (sa.update(…), sa.text(\"…\"))"
                   if nom in _CONSTRUCTION_ADMISE else "")
                + " ; jamais un nom, une concaténation, une f-string ni un texte transformé."
            )
            yield constat("S11", chemin, appel.lineno, detail)


def _texte_en_expression(appel: ast.Call, parent: ast.AST | None) -> bool:
    """text() valeur directe de server_default=, sqltext=, condition=, ou argument SQL de
    CheckConstraint / op.create_check_constraint : une expression SQL, pas une instruction."""
    if isinstance(parent, ast.keyword):
        return parent.arg in _CLES_DE_TEXTE
    if isinstance(parent, ast.Call):
        rang = _RANG_DE_TEXTE.get(nom_appele(parent.func))
        return rang is not None and parent.args[rang : rang + 1] == [appel]
    return False


def _racine_appel(valeur: ast.expr) -> ast.expr:
    while isinstance(valeur, ast.Call | ast.Attribute | ast.Subscript):
        valeur = valeur.func if isinstance(valeur, ast.Call) else valeur.value
    return valeur


def _construction(valeur: ast.expr, constructions: frozenset[str]) -> bool:
    """Appel (ou chaîne d'appels) parti de sqlalchemy ou d'une table qui en vient."""
    if not isinstance(valeur, ast.Call):
        return False
    racine = _racine_appel(valeur)
    return isinstance(racine, ast.Name) and racine.id in constructions


def _valeurs_liees(arbre: ast.Module) -> tuple[dict[str, list[ast.expr | None]], set[str]]:
    """Valeurs de chaque nom lié (None : liaison autre que « nom = valeur »), et noms importés."""
    importes: set[str] = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import | ast.ImportFrom):
            importes.update((a.asname or a.name).split(".")[0] for a in noeud.names)
    valeurs: dict[str, list[ast.expr | None]] = {}
    simples: set[int] = set()  # cibles « nom = valeur » : la valeur est connue
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Assign | ast.AnnAssign) and noeud.value is not None:
            for cible in noeud.targets if isinstance(noeud, ast.Assign) else [noeud.target]:
                if isinstance(cible, ast.Name):
                    simples.add(id(cible))
                    valeurs.setdefault(cible.id, []).append(noeud.value)
    for noeud in ast.walk(arbre):
        if id(noeud) not in simples:
            for nom in _cibles_liees(noeud):
                valeurs.setdefault(nom, []).append(None)
    return valeurs, importes


def _noms_lies_a(arbre: ast.Module, forme: Callable[[ast.expr], bool]) -> frozenset[str]:
    """Noms dont chaque liaison est « nom = valeur » avec une valeur de cette forme."""
    valeurs, importes = _valeurs_liees(arbre)
    return frozenset(
        nom for nom, liste in valeurs.items()
        if nom not in importes and all(v is not None and forme(v) for v in liste)
    )


def _constructions_sqlalchemy(arbre: ast.Module) -> frozenset[str]:
    """Noms qui désignent sqlalchemy (import sqlalchemy as sa, from sqlalchemy import …) ou une
    construction faite par lui (t = sa.table(…)), et rien d'autre."""
    noms: set[str] = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            noms.update(
                a.asname or a.name for a in noeud.names if a.name.split(".")[0] == "sqlalchemy"
            )
        elif isinstance(noeud, ast.ImportFrom) and (noeud.module or "").startswith("sqlalchemy"):
            noms.update(a.asname or a.name for a in noeud.names)
    valeurs, _ = _valeurs_liees(arbre)
    importes = frozenset(noms)
    for _ in range(4):
        connus = frozenset(noms)
        for nom, liste in valeurs.items():
            if nom not in importes and all(
                v is not None and _construction(v, connus) for v in liste
            ):
                noms.add(nom)
    # Un nom importé de sqlalchemy puis réaffecté n'en est plus sûr.
    return frozenset(n for n in noms if n not in importes or n not in valeurs)


def _cibles_liees(noeud: ast.AST) -> list[str]:
    """Noms liés par une instruction (affectation, for, with, :=, paramètre, « except … as x »,
    motif de match : « case x », « x as y », « *x », « **x »…)."""
    if isinstance(noeud, ast.Name) and isinstance(noeud.ctx, ast.Store | ast.Del):
        return [noeud.id]
    if isinstance(noeud, ast.arg):
        return [noeud.arg]
    if isinstance(noeud, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and noeud.name:
        return [noeud.name]
    if isinstance(noeud, ast.MatchMapping) and noeud.rest:
        return [noeud.rest]
    return []


def _appel_de_table(m: _Migration, valeur: ast.expr) -> bool:
    """sa.table(\"t\", …), sa.Table(\"t\", …) ou op.create_table(\"t\", …)."""
    return isinstance(valeur, ast.Call) and m.qualifier(valeur.func) in _TABLES


def _lots(m: _Migration) -> tuple[frozenset[str], frozenset[int]]:
    """Noms liés par « with op.batch_alter_table(…) as lot » ; appels ainsi placés."""
    noms: set[str] = set()
    places: set[int] = set()
    for noeud in ast.walk(m.arbre):
        if not isinstance(noeud, ast.With):
            continue
        for element in noeud.items:
            appel = element.context_expr
            if isinstance(appel, ast.Call) and m.qualifier(appel.func) == (
                "alembic.op.batch_alter_table"
            ):
                places.add(id(appel))
                if isinstance(element.optional_vars, ast.Name):
                    noms.add(element.optional_vars.id)
    return frozenset(noms), frozenset(places)


def _textes(noeuds: list[ast.expr]) -> set[int]:
    return {id(n) for n in noeuds if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def _noms_de_creation(m: _Migration) -> frozenset[int]:
    """Textes en position de nom dans une création (_CREATIONS) : premier argument d'un
    sa.Column de op.create_table, colonnes d'un sa.UniqueConstraint, sa.PrimaryKeyConstraint ou
    sa.Index de la table, éléments de la liste de colonnes de create_index et de
    create_unique_constraint. Pas le reste du sous-arbre (valeurs, info=, comment=…)."""
    ids: set[int] = set()
    for appel in ast.walk(m.arbre):
        if not isinstance(appel, ast.Call) or m.operation(appel) not in _CREATIONS:
            continue
        if m.operation(appel) == "create_table":
            for element in appel.args[1:]:
                if isinstance(element, ast.Call):
                    qualifie = m.qualifier(element.func)
                    if qualifie in _COLONNE_NOMMEE:
                        ids |= _textes(element.args[:1])
                    elif qualifie in _CONTRAINTES_NOMMANT:
                        rang = 1 if qualifie.endswith("Index") else 0  # sa.Index(nom, *colonnes)
                        ids |= _textes(element.args[rang:])
            continue
        receveur = _racine_appel(appel)
        rang = _RANG_DES_COLONNES[
            "lot" if isinstance(receveur, ast.Name) and receveur.id in m.lots else "op"
        ]
        for liste in appel.args[rang : rang + 1] + [
            k.value for k in appel.keywords if k.arg == "columns"
        ]:
            if isinstance(liste, ast.List | ast.Tuple):
                ids |= _textes(liste.elts)
    return frozenset(ids)


def _donnees_de_depart(m: _Migration) -> frozenset[int]:
    """Textes « cree_par » des données de départ d'une table commune : clé d'une ligne écrite de
    op.bulk_insert(t, [{…}]) dont la valeur est un texte écrit, et premier argument du
    sa.column(\"cree_par\", …) de la table t (sa.table(…) dans l'appel, ou nom lié une seule
    fois). La barrière des migrations refuse cree_par écrit dans une table privée."""
    ids: set[int] = set()
    for appel in ast.walk(m.arbre):
        if isinstance(appel, ast.Call) and m.operation(appel) == "bulk_insert":
            arguments = dict(zip(("table", "rows"), appel.args, strict=False))
            arguments |= {k.arg: k.value for k in appel.keywords if k.arg in ("table", "rows")}
            ids |= _cles_de_depart(arguments.get("rows"))
            for definition in _definitions_de_table(m, arguments.get("table")):
                ids |= {
                    id(colonne.args[0])
                    for colonne in definition.args[1:]
                    if isinstance(colonne, ast.Call)
                    and m.qualifier(colonne.func) in _COLONNE_NOMMEE
                    and _est_cree_par(colonne.args[:1])
                }
    return frozenset(ids)


def _est_cree_par(noeuds: list[ast.expr]) -> bool:
    return [n.value for n in noeuds if isinstance(n, ast.Constant)] == [CREE_PAR]


def _cles_de_depart(lignes: ast.expr | None) -> set[int]:
    """Clés « cree_par » des lignes écrites ([{…}, …]) dont la valeur est un texte écrit."""
    return {
        id(cle)
        for ligne in (lignes.elts if isinstance(lignes, ast.List | ast.Tuple) else [])
        if isinstance(ligne, ast.Dict)
        for cle, valeur in zip(ligne.keys, ligne.values, strict=True)
        if cle is not None
        and _est_cree_par([cle])
        and isinstance(valeur, ast.Constant)
        and isinstance(valeur.value, str)
    }


def _definitions_de_table(m: _Migration, table: ast.expr | None) -> list[ast.Call]:
    """sa.table(…) / sa.Table(…) désignés par l'argument table de op.bulk_insert."""
    valeurs: list[ast.expr | None] = [table]
    if isinstance(table, ast.Name) and table.id in m.tables:
        valeurs = list(m.valeurs.get(table.id, []))
    return [
        v for v in valeurs
        if isinstance(v, ast.Call) and m.qualifier(v.func) in _TABLES_DE_LIGNES
    ]


def _nom(m: _Migration, noeud: ast.Name | ast.Attribute) -> Iterator[Constat]:
    chemin, ligne = m.chemin, noeud.lineno
    nom = noeud.id if isinstance(noeud, ast.Name) else noeud.attr
    if nom in ENVIRONNEMENT:
        detail = f"Accès « {nom} » interdit dans une migration."
        yield constat("S10", chemin, ligne, detail)
    elif nom in _METHODES_SQL_BRUT or (
        isinstance(noeud, ast.Attribute) and nom in _OPERATEURS_EN_TEXTE
    ):
        detail = (
            f"« {nom} » refusé dans une migration : il ajoute du SQL que ce contrôle ne "
            "lit pas (préfixe, suffixe, indication, opérateur écrit en texte) ou transforme un "
            "text(). Écris l'instruction entière dans op.execute(\"…\"), ou la construction "
            "SQLAlchemy sans texte (sa.update(t).where(t.c.x == 1).values(…))."
        )
        yield constat("S11", chemin, ligne, detail)
    elif isinstance(noeud, ast.Attribute) and nom in _LECTURES:
        detail = (
            f"« .{nom} » refusé dans une migration : elle ne lit aucune ligne (ni select, ni "
            "from_select, ni sous-requête, ni jointure), donc ne recopie rien d'une table dans "
            "une autre. Remplis une colonne par une valeur écrite : "
            "op.execute(sa.update(t).where(t.c.statut == \"x\").values(statut=\"y\")). "
            + _REPRISE
        )
        yield constat("S11", chemin, ligne, detail)
    elif _NOMS_HORS_BASE.fullmatch(nom):
        yield from _sql_hors_base(chemin, nom, ligne)
    elif isinstance(noeud, ast.Attribute) and nom in ACCES_A_LA_CONNEXION:
        yield constat("S11", chemin, ligne, _detail_connexion(nom))
    elif nom in _SQL_LITTERAL and isinstance(noeud.ctx, ast.Load):
        parent = m.parents.get(id(noeud))
        if not (isinstance(parent, ast.Call) and parent.func is noeud):
            detail = (
                f"« {nom} » ne s'emploie qu'en appel direct dans une migration "
                f"(« op.{nom}(…) », « sa.{nom}(…) »)."
            )
            yield constat("S11", chemin, ligne, detail)
    if nom.lower() in COLONNES_DE_PORTEE:
        yield constat("S11", chemin, ligne, _detail_portee(nom.lower()))
    if isinstance(noeud, ast.Attribute) and isinstance(noeud.ctx, ast.Store | ast.Del):
        yield constat("S11", chemin, ligne, _detail_modification(nom))
    if isinstance(noeud, ast.Name) and noeud.id in m.lots and isinstance(noeud.ctx, ast.Load):
        yield from _emploi_de_lot(m, noeud)


def _detail_connexion(nom: str) -> str:
    return (
        f"« .{nom} » refusé dans une migration : il mène à la connexion de la base, ou l'emploie "
        "hors de la barrière des migrations du socle (autorisation, exécution sans jugement, "
        "fonction SQL écrite en Python, fin de la transaction). Une migration n'emploie que les "
        "opérations d'alembic (op.add_column(…), op.execute(\"…\"), op.bulk_insert(t, [{…}])…) : "
        "la connexion reste à alembic."
    )


def _definition(
    m: _Migration, noeud: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda | ast.ClassDef
) -> Iterator[Constat]:
    """Une migration ne définit que upgrade() et downgrade(), au niveau du module, sans
    paramètre ni décorateur : toute autre fonction, lambda ou classe serait du code que
    SQLAlchemy ou alembic pourraient appeler pendant l'exécution, avec la connexion (contexte
    d'une valeur par défaut, événement d'une table, type), là où ce contrôle ne lit plus rien."""
    if isinstance(noeud, ast.FunctionDef):
        arguments = noeud.args
        if (
            noeud.name in _FONCTIONS_DE_MIGRATION
            and m.parents.get(id(noeud)) is m.arbre
            and not noeud.decorator_list
            and not (
                arguments.posonlyargs or arguments.args or arguments.vararg
                or arguments.kwonlyargs or arguments.kwarg
            )
        ):
            return
    nom = "lambda" if isinstance(noeud, ast.Lambda) else noeud.name
    detail = (
        f"« {nom} » refusé dans une migration : elle ne définit que upgrade() et downgrade(), au "
        "niveau du module, sans paramètre ni décorateur ; aucune autre fonction, lambda ni "
        "classe. SQLAlchemy et alembic appelleraient ce code pendant l'exécution, avec la "
        "connexion de la base (valeur par défaut, événement, type), hors de ce contrôle. Écris "
        "les opérations dans upgrade() et downgrade() ; une valeur par défaut de la base s'écrit "
        "server_default=sa.text(\"'valeur'\"), une valeur de départ dans op.bulk_insert(t, "
        "[{…}])."
    )
    yield constat("S11", m.chemin, noeud.lineno, detail)


def _detail_modification(nom: str) -> str:
    return (
        f"« ….{nom} = … » refusé dans une migration : elle ne modifie aucun objet. Écris la "
        "valeur dans l'appel (sa.column(\"x\", sa.String), .values(x=…))."
    )


def _emploi_de_lot(m: _Migration, noeud: ast.Name) -> Iterator[Constat]:
    parent = m.parents.get(id(noeud))
    appel = m.parents.get(id(parent)) if parent is not None else None
    if (
        isinstance(parent, ast.Attribute)
        and parent.attr in METHODES_DE_LOT
        and isinstance(appel, ast.Call)
        and appel.func is parent
    ):
        return
    detail = (
        f"« {noeud.id} » (with op.batch_alter_table(…) as {noeud.id}) ne sert qu'à appeler ses "
        f"opérations de schéma : {noeud.id}.add_column(…), .alter_column(…), .drop_column(…), "
        ".create_index(…), .execute(\"…\")… Ni get_bind, ni impl, ni contexte (la connexion "
        "reste à alembic), ni variable, ni argument."
    )
    yield constat("S11", m.chemin, noeud.lineno, detail)


def _indice(m: _Migration, noeud: ast.Subscript) -> Iterator[Constat]:
    if isinstance(noeud.ctx, ast.Store | ast.Del):
        yield constat("S11", m.chemin, noeud.lineno, _detail_modification("[…]"))
    if isinstance(noeud.value, ast.Attribute) and noeud.value.attr == "c":
        yield constat("S11", m.chemin, noeud.lineno, _detail_colonne_calculee())


def _detail_colonne_calculee() -> str:
    return (
        "Colonne choisie par un texte (t.c[…], t.c.get(…)) refusée dans une migration : écris "
        "la colonne en toutes lettres (t.c.statut), pour que ce contrôle lise ce qui sera "
        "exécuté."
    )


def _cle(m: _Migration, noeud: ast.keyword) -> Iterator[Constat]:
    cle = noeud.arg
    if cle is None:
        return
    if cle in _CLES_REFUSEES or cle.startswith(("_", _PREFIXE_REFUSE)):
        detail = (
            f"Argument « {cle}= » refusé dans une migration : il écrirait un nom ou du SQL tel "
            "quel (sans guillemets), ou rattacherait une colonne à une autre table. Écris le nom "
            "en toutes lettres, sans cet argument."
        )
        yield constat("S11", m.chemin, noeud.value.lineno, detail)
    if cle.lower() in COLONNES_DE_PORTEE:
        yield constat("S11", m.chemin, noeud.value.lineno, _detail_portee(cle.lower()))
    if cle in _VALEURS_PAR_DEFAUT and not _valeur_ecrite(m, noeud.value):
        detail = (
            f"« {cle}= » d'une migration : une valeur écrite seulement ({cle}=0, {cle}=\"x\") ; "
            "jamais une fonction, une lambda ni une valeur calculée : SQLAlchemy l'appellerait "
            "pendant l'instruction, avec la connexion de la base. Une valeur par défaut de la base "
            "s'écrit server_default=sa.text(\"'valeur'\") ; une valeur de départ, dans chaque "
            "ligne de op.bulk_insert(t, [{…}]) ou par UPDATE t SET c = 'valeur'."
        )
        yield constat("S11", m.chemin, noeud.value.lineno, detail)
    if cle in _CLES_D_APPEL:
        detail = (
            f"Argument « {cle}= » refusé dans une migration : SQLAlchemy appellerait cette "
            "fonction pendant l'exécution (événement, paramètre ou choix calculés), avec la "
            "connexion de la base. Écris les valeurs en toutes lettres, sans cet argument."
        )
        yield constat("S11", m.chemin, noeud.value.lineno, detail)


def _valeur_ecrite(m: _Migration, valeur: ast.expr) -> bool:
    """Littéral (signé ou non), ou nom lié une seule fois à un littéral."""
    if isinstance(valeur, ast.UnaryOp):
        valeur = valeur.operand
    return isinstance(valeur, ast.Constant) or (
        isinstance(valeur, ast.Name) and valeur.id in m.constantes
    )


def _with(m: _Migration, element: ast.withitem) -> Iterator[Constat]:
    appel = element.context_expr
    if id(appel) not in m.lots_places:
        return
    assert isinstance(appel, ast.Call)
    cles = {k.arg for k in appel.keywords}
    variable = element.optional_vars
    if not cles <= _CLES_DE_LOT or not (variable is None or isinstance(variable, ast.Name)):
        yield constat("S11", m.chemin, appel.lineno, _detail_lot())


def _detail_lot() -> str:
    return (
        "op.batch_alter_table s'emploie seulement en « with op.batch_alter_table(\"t\", "
        "schema=None) as lot: », comme l'écrit « make migration » (arguments admis : schema, "
        "recreate) : ni copy_from, ni reflect_args, ni table_args."
    )


def _appel(m: _Migration, appel: ast.Call) -> Iterator[Constat]:
    chemin, ligne = m.chemin, appel.lineno
    qualifie = m.qualifier(appel.func)
    operation = m.operation(appel)
    if qualifie == "alembic.op.batch_alter_table" and id(appel) not in m.lots_places:
        yield constat("S11", chemin, ligne, _detail_lot())
    elif operation is not None and operation not in _NOMS_D_OPERATION:
        yield from _operation_seule(m, appel, operation)
    if operation is not None:
        yield from _arguments_d_operation(m, appel, operation)
    if qualifie in _NOMMES:
        yield from _appel_nomme(m, appel, qualifie)
    if qualifie == "sqlalchemy.CheckConstraint" and not _contrainte_nommee(appel):
        detail = (
            "sa.CheckConstraint(…) sans name= dans une migration : la convention de nommage du "
            "socle (ck_<table>_<nom>) exige un nom, sinon alembic s'arrête (« Naming convention "
            "including %(constraint_name)s token requires that constraint is explicitly "
            "named »). Écris sa.CheckConstraint(sa.text(\"montant >= 0\"), "
            "name=\"montant_positif\") dans op.create_table(…) : la contrainte s'appelle alors "
            "ck_<table>_montant_positif."
        )
        yield constat("S11", chemin, ligne, detail)
    fonction = appel.func
    if isinstance(fonction, ast.Attribute):
        receveur = fonction.value
        if isinstance(receveur, ast.Attribute) and receveur.attr == "c":
            yield constat("S11", chemin, ligne, _detail_colonne_calculee())
        if fonction.attr == "values" and operation is None:
            yield from _valeurs(m, appel)
    if operation in _EXECUTIONS:
        yield from _une_seule_table(m, appel, operation)


def _contrainte_nommee(appel: ast.Call) -> bool:
    """sa.CheckConstraint(texte, nom) ou sa.CheckConstraint(texte, name=nom), nom non nul."""
    noms = appel.args[1:2] + [k.value for k in appel.keywords if k.arg == "name"]
    return any(not (isinstance(n, ast.Constant) and n.value is None) for n in noms)


def _operation_seule(m: _Migration, appel: ast.Call, operation: str) -> Iterator[Constat]:
    """Une opération d'alembic est une instruction : seule sur sa ligne (ast.Expr), ou valeur de
    « t = op.create_table(…) », ou le batch_alter_table d'un « with … as lot » bien placé. En
    argument ou en valeur d'une autre (info=op.execute(…) dans op.create_table), elle tournerait
    là où ce contrôle lit des noms, pas des instructions."""
    parent = m.parents.get(id(appel))
    if isinstance(parent, ast.Expr) or (
        isinstance(parent, ast.withitem) and id(appel) in m.lots_places
    ):
        return
    if (
        operation == "create_table"
        and isinstance(parent, ast.Assign | ast.AnnAssign)
        and parent.value is appel
        and all(isinstance(c, ast.Name) for c in _cibles(parent))
        and len(_cibles(parent)) == 1
    ):
        return
    receveur = _racine_appel(appel)
    nom = f"{receveur.id if isinstance(receveur, ast.Name) else 'op'}.{operation}"
    detail = (
        f"« {nom}(…) » s'écrit seul sur sa ligne, jamais en argument ou en valeur d'une autre "
        "opération (op.create_table, op.create_index…), d'une construction ou d'une expression : "
        "chaque opération d'alembic est une instruction, que ce contrôle lit à sa place. Seule "
        "forme liée : « t = op.create_table(…) », pour op.bulk_insert(t, […])."
    )
    yield constat("S11", m.chemin, appel.lineno, detail)


def _cibles(affectation: ast.Assign | ast.AnnAssign) -> list[ast.expr]:
    return affectation.targets if isinstance(affectation, ast.Assign) else [affectation.target]


def _arguments_d_operation(m: _Migration, appel: ast.Call, operation: str) -> Iterator[Constat]:
    receveur = _racine_appel(appel)
    nom = f"{receveur.id if isinstance(receveur, ast.Name) else 'op'}.{operation}"
    if operation == "f":
        if not (len(appel.args) == 1 and not appel.keywords and _texte_ecrit(m, appel.args[0])):
            detail = (
                f"{nom}(…) prend un seul nom, écrit en toutes lettres : {nom}(\"ix_t_statut\")."
            )
            yield constat("S11", m.chemin, appel.lineno, detail)
        return
    for valeur in [*appel.args, *(k.value for k in appel.keywords)]:
        if not _forme_admise(m, valeur):
            detail = (
                f"Argument de « {nom}(…) » refusé : dans une migration, les noms de "
                "table, de colonne et d'index s'écrivent en toutes lettres (\"demandes\", "
                "op.f(\"ix_demandes_statut\"), [\"statut\"]), et les autres arguments sont des "
                "valeurs écrites ou des constructions SQLAlchemy (sa.Column(…), sa.String(…), "
                "t.update()…) ; ni concaténation, ni f-string, ni variable calculée, ni fonction "
                "de Python (str(), \"\".join())."
            )
            yield constat("S11", m.chemin, valeur.lineno, detail)


def _texte_ecrit(m: _Migration, valeur: ast.expr) -> bool:
    """Texte littéral, ou nom lié une seule fois à un littéral."""
    if isinstance(valeur, ast.Constant):
        return isinstance(valeur.value, str)
    return isinstance(valeur, ast.Name) and valeur.id in m.constantes


def _forme_admise(m: _Migration, valeur: ast.expr) -> bool:
    """Argument d'une opération d'alembic : valeur écrite, nom de table ou de constante, liste ou
    dictionnaire de ces formes (clés écrites), construction partie d'un nom importé ou d'une
    table. Jamais un texte calculé."""
    if isinstance(valeur, ast.Constant):
        return True
    if isinstance(valeur, ast.UnaryOp):
        return _forme_admise(m, valeur.operand)
    if isinstance(valeur, ast.List | ast.Tuple | ast.Set):
        return all(_forme_admise(m, e) for e in valeur.elts)
    if isinstance(valeur, ast.Dict):
        return all(isinstance(k, ast.Constant) for k in valeur.keys) and all(
            _forme_admise(m, v) for v in valeur.values
        )
    if isinstance(valeur, ast.Compare | ast.BoolOp):
        operandes = (
            [valeur.left, *valeur.comparators] if isinstance(valeur, ast.Compare) else valeur.values
        )
        return all(_forme_admise(m, o) for o in operandes)
    if isinstance(valeur, ast.Name):
        return valeur.id in m.tables or valeur.id in m.constantes or m.importe(valeur.id) or (
            valeur.id in m.constructions
        )
    if isinstance(valeur, ast.Call) and m.operation(valeur) == "f":
        return True  # op.f(…) / lot.f(…) : son argument est contrôlé à part
    if isinstance(valeur, ast.Attribute | ast.Call):
        racine = _racine_appel(valeur)
        return isinstance(racine, ast.Name) and (
            m.importe(racine.id) or racine.id in m.tables or racine.id in m.constructions
        )
    return False


def _appel_nomme(m: _Migration, appel: ast.Call, qualifie: str) -> Iterator[Constat]:
    """sa.column(\"x\", …), sa.Column(\"x\", …), sa.table(\"t\", sa.column(…)…), sa.Table(…) :
    le nom en toutes lettres, et pour une table des colonnes écrites dans l'appel."""
    premier, *autres = appel.args or [None]
    admis = premier is not None and _texte_ecrit(m, premier)
    if qualifie.endswith(("table", "Table")):
        admis = admis and all(
            isinstance(a, ast.Call) and (m.qualifier(a.func) or "").startswith("sqlalchemy.")
            or isinstance(a, ast.Name) and a.id in m.constructions
            for a in autres
        )
    if not admis:
        court = qualifie.removeprefix("sqlalchemy.")
        detail = (
            f"« sa.{court}(…) » dans une migration : le nom s'écrit en toutes lettres en premier "
            "argument (sa.column(\"statut\", sa.String), sa.table(\"demandes\", "
            "sa.column(\"statut\", sa.String))), et une table reçoit ses colonnes écrites dans "
            "l'appel."
        )
        yield constat("S11", m.chemin, appel.lineno, detail)


def _valeurs(m: _Migration, appel: ast.Call) -> Iterator[Constat]:
    """.values(…) d'une construction : par nom, ou par un dictionnaire écrit dont les clés sont
    des textes ou des colonnes écrites (t.c.statut)."""
    for argument in appel.args:
        dictionnaires = argument.elts if isinstance(argument, ast.List | ast.Tuple) else [argument]
        if not all(
            isinstance(d, ast.Dict)
            and all(isinstance(k, ast.Constant | ast.Attribute) for k in d.keys)
            for d in dictionnaires
        ):
            detail = (
                "« .values(…) » dans une migration : donne les valeurs par nom (.values(statut="
                "\"x\")) ou par un dictionnaire écrit dont les clés sont des textes ou des "
                "colonnes écrites (t.c.statut) ; ni variable, ni appel, ni clé calculée."
            )
            yield constat("S11", m.chemin, appel.lineno, detail)


def _une_seule_table(m: _Migration, appel: ast.Call, operation: str) -> Iterator[Constat]:
    """op.execute(construction), op.bulk_insert(t, lignes) : une seule table, et rien d'autre
    que des noms importés, des valeurs écrites et des constructions qui en viennent."""
    tables: set[str] = set()
    refuses: set[str] = set()
    for argument in [*appel.args, *(k.value for k in appel.keywords)]:
        _parcourir_construction(m, argument, tables, refuses, set())
    if refuses:
        noms = ", ".join(sorted(refuses))
        detail = (
            f"« op.{operation}(…) » : « {noms} » ne désigne ni une table (t = sa.table(\"t\", …), "
            "liée une seule fois), ni un nom importé, ni une valeur écrite. Écris la construction "
            "dans l'appel, à partir d'une seule table : op.execute(t.update().where(t.c.statut == "
            "\"x\").values(statut=\"y\"))."
        )
        yield constat("S11", m.chemin, appel.lineno, detail)
    if len(tables) > 1:
        noms = ", ".join(sorted(t.removeprefix("@") for t in tables))
        detail = (
            f"« op.{operation}(…) » porte sur plusieurs tables ({noms}) : une migration ne "
            "recopie pas de données d'une table dans une autre, et une construction ne porte "
            f"que sur la table qu'elle modifie. {_REPRISE}"
        )
        yield constat("S11", m.chemin, appel.lineno, detail)


def _parcourir_construction(
    m: _Migration, noeud: ast.AST, tables: set[str], refuses: set[str], vus: set[str]
) -> None:
    for element in ast.walk(noeud):
        if isinstance(element, ast.Call) and _appel_de_table(m, element):
            tables.add(f"@{element.lineno}:{element.col_offset}")
        if not (isinstance(element, ast.Name) and isinstance(element.ctx, ast.Load)):
            continue
        nom = element.id
        if nom in m.tables:
            tables.add(nom)
        elif m.importe(nom) or nom in m.constantes:
            continue
        elif nom in m.constructions and nom not in vus:
            vus.add(nom)
            for valeur in m.valeurs.get(nom, []):
                if valeur is not None:
                    _parcourir_construction(m, valeur, tables, refuses, vus)
        elif nom not in vus:
            refuses.add(nom)


# --- Règles croisées : migrations et modèles ---------------------------------------------------


def regle_portee_des_migrations(analyse: Analyse) -> Iterator[Constat]:
    """S11 croisé. Une table créée avec la colonne proprietaire par une migration (et jamais
    supprimée par un upgrade) reste mappée par une sous-classe de ModeleProprietaire ; une table
    qui porte proprietaire (créée ainsi, ou mappée par un ModeleProprietaire) ne se renomme pas.
    Ainsi une table privée ne devient pas commune par une migration."""
    migrations = _fichiers(analyse, "migrations/versions/")
    modeles = _fichiers(analyse, "app/modeles/")
    creees: dict[str, str] = {}  # table créée avec proprietaire → migration
    supprimees: set[str] = set()
    for chemin in migrations:
        arbre = analyse.arbre(chemin)
        _tables_de_migration(arbre, chemin, creees, supprimees)
    classes = _classes_de_modeles(analyse, modeles)
    privees = set(creees) | {t for t, (_, _, prive) in classes.items() if prive}
    for chemin in migrations:
        arbre = analyse.arbre(chemin)
        for appel in _appels(arbre, "rename_table"):
            noms = _noms_ecrits(arbre, appel, ("old_table_name", "new_table_name"))
            touchees = sorted(n for n in noms if n in privees)
            if touchees:
                detail = (
                    f"op.rename_table(…) refusé : la table « {touchees[0]} » porte la colonne "
                    "proprietaire (données privées) ; elle ne se renomme pas par une migration, "
                    f"qui la ferait mapper par un autre modèle. {_REPRISE}"
                )
                yield constat("S11", chemin, appel.lineno, detail)
    for table, (chemin, ligne, prive) in classes.items():
        if table in creees and table not in supprimees and not prive:
            detail = (
                f"Le modèle de la table « {table} » doit hériter de ModeleProprietaire : "
                f"{creees[table]} la crée avec la colonne proprietaire (données privées), et une "
                "table privée ne devient pas commune par un changement de modèle. Une donnée "
                "partagée va dans une nouvelle table (class X(ModeleCommun), puis « make "
                f"migration »). {_REPRISE}"
            )
            yield constat("S11", chemin, ligne, detail)


def _fichiers(analyse: Analyse, prefixe: str) -> list[str]:
    """Fichiers Python métier sous ce préfixe, qu'ils soient visés ou non (--fichiers)."""
    tous = lister_fichiers(analyse.app) if analyse.mode_fichiers else analyse.cibles
    return [
        c for c in tous
        if c.startswith(prefixe) and c.endswith(".py") and analyse.existe(c)
        and analyse.zone(c) == METIER
    ]


def _appels(arbre: ast.Module, operation: str) -> Iterator[ast.Call]:
    """Appels « op.<operation>(…) » (op importé d'alembic : from alembic import op [as x], ou
    import alembic.op as x)."""
    ops = {
        a.asname or a.name
        for n in ast.walk(arbre)
        if isinstance(n, ast.ImportFrom) and n.module == "alembic"
        for a in n.names
        if a.name == "op"
    } | {
        a.asname
        for n in ast.walk(arbre)
        if isinstance(n, ast.Import)
        for a in n.names
        if a.name == "alembic.op" and a.asname
    }
    for noeud in ast.walk(arbre):
        fonction = noeud.func if isinstance(noeud, ast.Call) else None
        if (
            isinstance(noeud, ast.Call)
            and isinstance(fonction, ast.Attribute)
            and fonction.attr == operation
            and isinstance(fonction.value, ast.Name)
            and fonction.value.id in ops
        ):
            yield noeud


def _noms_ecrits(arbre: ast.Module, appel: ast.Call, cles: tuple[str, ...]) -> set[str]:
    """Noms de table d'un appel, en position (autant que de cles) ou en mot-clé : textes
    littéraux, ou noms liés à des textes littéraux (chaque valeur possible)."""
    valeurs, _ = _valeurs_liees(arbre)
    noeuds = appel.args[: len(cles)] + [k.value for k in appel.keywords if k.arg in cles]
    noms: set[str] = set()
    for noeud in noeuds:
        possibles = valeurs.get(noeud.id, []) if isinstance(noeud, ast.Name) else [noeud]
        noms.update(
            v.value for v in possibles if isinstance(v, ast.Constant) and isinstance(v.value, str)
        )
    return noms


def _tables_de_migration(
    arbre: ast.Module, chemin: str, creees: dict[str, str], supprimees: set[str]
) -> None:
    for appel in _appels(arbre, "create_table"):
        privee = any(
            isinstance(colonne, ast.Call)
            and nom_appele(colonne.func) == "Column"
            and colonne.args
            and isinstance(colonne.args[0], ast.Constant)
            and str(colonne.args[0].value).lower() == "proprietaire"
            for colonne in appel.args[1:]
        )
        for table in _noms_ecrits(arbre, appel, ("table_name",)) if privee else ():
            creees.setdefault(table, chemin)
    dans_upgrade = {
        id(n)
        for fonction in arbre.body
        if isinstance(fonction, ast.FunctionDef) and fonction.name == "upgrade"
        for n in ast.walk(fonction)
    }
    for appel in _appels(arbre, "drop_table"):
        if id(appel) in dans_upgrade:
            supprimees.update(_noms_ecrits(arbre, appel, ("table_name",)))


def _classes_de_modeles(analyse: Analyse, modeles: list[str]) -> dict[str, tuple[str, int, bool]]:
    """__tablename__ → (fichier, ligne, hérite de ModeleProprietaire), d'après les bases écrites
    (noms simples, suivis de classe en classe dans app/modeles)."""
    bases: dict[str, list[str]] = {}
    tables: dict[str, tuple[str, int, str]] = {}
    for chemin in modeles:
        for classe in ast.walk(analyse.arbre(chemin)):
            if not isinstance(classe, ast.ClassDef):
                continue
            bases[classe.name] = [nom_appele(b) for b in classe.bases]
            for instruction in classe.body:
                cibles = (
                    instruction.targets if isinstance(instruction, ast.Assign)
                    else [instruction.target] if isinstance(instruction, ast.AnnAssign) else []
                )
                valeur = getattr(instruction, "value", None)
                if (
                    any(isinstance(c, ast.Name) and c.id == "__tablename__" for c in cibles)
                    and isinstance(valeur, ast.Constant)
                    and isinstance(valeur.value, str)
                ):
                    tables[valeur.value] = (chemin, classe.lineno, classe.name)

    def privee(nom: str, vus: frozenset[str]) -> bool:
        if nom == "ModeleProprietaire":
            return True
        return nom not in vus and any(privee(b, vus | {nom}) for b in bases.get(nom, []))

    return {
        table: (chemin, ligne, privee(classe, frozenset()))
        for table, (chemin, ligne, classe) in tables.items()
    }
