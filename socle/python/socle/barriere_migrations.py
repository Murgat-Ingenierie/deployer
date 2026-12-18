"""Barrière d'exécution des migrations (zone socle), posée par migrations/env.py.

Une migration tourne à chaque démarrage, avec tous les droits sur la base et hors de la portée des
personnes. socle_check lit son code (S11) ; cette barrière juge en plus chaque instruction SQL
qu'alembic envoie à SQLite (upgrade, downgrade, check, revision), quelle que soit la forme du code
qui l'a produite. SQLite appelle sqlite3.Connection.set_authorizer pour chaque action d'une
instruction (lecture d'une colonne, écriture d'une table, création, fonction…) pendant qu'il la
prépare ; l'événement before_cursor_execute de SQLAlchemy en donne le texte.

Refusé (fermé par défaut : une action qui n'est pas admise ci-dessous est refusée) :
- lire une table privée (colonne proprietaire : dans la base au départ, dans un modèle, ou créée
  depuis) dans une instruction qui contient un SELECT, écrit une autre table, ajoute des lignes ou
  rend des lignes (RETURNING) ;
- écrire la colonne proprietaire, ou ajouter des lignes à une table privée ;
- écrire cree_par, sauf par INSERT … VALUES (sans SELECT ni REPLACE) dans une table commune :
  données de départ, op.bulk_insert compris ;
- renommer une table privée ; nommer proprietaire ou cree_par dans un ALTER TABLE ; leur donner
  une valeur par défaut, une expression calculée ou une clé étrangère ;
- CREATE TABLE … AS SELECT, tables temporaires, vues, déclencheurs, tables virtuelles et tables
  inconnues du schéma (sqlite_dbpage…), ATTACH, contrôle de la transaction, PRAGMA autres que la
  lecture du schéma, fonctions qui sortiraient de la base ;
- toute instruction passée hors de SQLAlchemy (connexion brute) ;
- une construction dont une colonne a une valeur par défaut calculée en Python (default= ou
  onupdate= appelable) : env.py la relève avant qu'SQLAlchemy n'appelle ce code (code_python).
Seule exception : la recopie d'alembic en mode batch, reconnue strictement : « INSERT INTO
_alembic_tmp_t (c, …) SELECT t.c, …, CAST(t.c AS type) … FROM t », colonnes de portée recopiées
telles quelles, puis « ALTER TABLE _alembic_tmp_t RENAME TO t ».
Admis : création, modification et suppression de tables, de colonnes et d'index (alembic, mode
batch compris), remplissage par des valeurs écrites (UPDATE t SET c = 'x' WHERE …), suppression
de lignes, données de départ d'une table commune, lecture du schéma par alembic.

Un refus arrête la migration (MigrationRefusee) et ne se rattrape pas : toute instruction suivante
est refusée, et env.py relève le refus à la fin même si le code de la migration l'a intercepté.
De même pour une erreur SQL rattrapée par le code de la migration : elle servirait d'indice sur
des lignes privées (une contrainte échoue ou non selon leur contenu). La transaction d'alembic est
alors annulée : rien n'est écrit.

Connexion brute. La barrière juge ce qui passe par SQLAlchemy ; du code Python qui atteindrait la
connexion sqlite3 elle-même pourrait retirer l'autorisation (set_authorizer(None)), exécuter du SQL
hors de tout jugement (executescript) et valider la transaction. La fermeture est à la lecture
(socle_check, S11) : une migration ne définit que upgrade() et downgrade(), sans paramètre (ni
autre fonction, ni lambda, ni classe : SQLAlchemy ou alembic appelleraient ce code avec la
connexion, par une valeur par défaut, un événement ou un type) ; une valeur par défaut y est
écrite, jamais calculée ; aucun nom n'y mène à la connexion (get_bind, connection,
driver_connection, set_authorizer, executescript, cursor…). En plus, à l'exécution, avant chaque
instruction et à la fin (etat_hors_de_sqlalchemy) : l'autorisation doit être encore la sienne
(sonde), puis elle est reposée ; ni le schéma (schema_version), ni la transaction d'alembic, ni
les fonctions et collations SQL écrites en Python (create_function, que l'autorisation ne voit
pas) ne doivent avoir changé depuis l'instruction précédente. Une instruction passée par la
connexion brute, l'autorisation en place, est refusée ; l'autorisation retirée, la sonde le voit.
Tout écart refuse la migration, sur base vide (CI) comme pleine. Aucune instruction n'appelle
une fonction SQL qui n'est pas intégrée à SQLite (regexp et floor, écrites en Python par
SQLAlchemy ; fonctions d'extension) : une fonction remplacée sous le même nom et le même nombre
d'arguments ne change pas l'état relevé, mais son appel est refusé. Reste hors de portée de
l'exécution, donc à la seule lecture : ce qu'un tel code a fait avant d'être vu (executescript
valide d'abord la transaction d'alembic : ce qui précède le refus reste écrit) ; une collation
qui en remplace une de même nom (NOCASE, RTRIM, BINARY ou une collation de l'app), puisque
l'autorisation de SQLite ne dit pas quelle collation une instruction emploie ; et ce qui passe
par la connexion sans instruction SQL (blobopen, backup, deserialize) et ne laisse aucune trace
que la barrière puisse relever à peu de frais.
"""

import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Self

from socle.figer import figer

PROPRIETAIRE = "proprietaire"
CREE_PAR = "cree_par"
COLONNES_DE_PORTEE = frozenset({PROPRIETAIRE, CREE_PAR})
# Table de travail du mode batch d'alembic (alembic.operations.batch) : _alembic_tmp_<table>.
PREFIXE_DE_LOT = "_alembic_tmp_"
# Lecture du schéma (réflexion d'alembic et de SQLAlchemy) ; quick_check : SQLite le lance
# lui-même pendant un ALTER TABLE … ADD COLUMN sur une table à contrainte CHECK.
PRAGMAS_ADMIS = frozenset(
    {
        "table_info",
        "table_xinfo",
        "table_list",
        "index_list",
        "index_info",
        "index_xinfo",
        "foreign_key_list",
        "quick_check",
    }
)
# Tables du schéma de SQLite : lues et écrites par SQLite lui-même pendant un CREATE, un ALTER ou
# un DROP, lues par la réflexion d'alembic (et les PRAGMA admis, en fonctions de table). Aucune
# donnée d'une personne n'y est.
TABLES_DU_SYSTEME = frozenset(
    {
        "sqlite_master",
        "sqlite_schema",
        "sqlite_temp_master",
        "sqlite_temp_schema",
        "sqlite_sequence",
        "sqlite_stat1",
        "sqlite_stat2",
        "sqlite_stat3",
        "sqlite_stat4",
    }
    | {f"pragma_{nom}" for nom in PRAGMAS_ADMIS}
)
# Fonctions SQL qui sortiraient de la base (fichiers, extensions, pointeurs).
FONCTIONS_REFUSEES = frozenset(
    {
        "load_extension",
        "fts3_tokenizer",
        "readfile",
        "writefile",
        "edit",
        "zipfile",
        "sqlar_compress",
        "sqlar_uncompress",
    }
)
# Premier mot d'une instruction admise ; ni BEGIN, COMMIT, END, SAVEPOINT (transaction
# d'alembic), ni ATTACH, VACUUM, ANALYZE, REINDEX, EXPLAIN, WITH.
DEBUTS_ADMIS = frozenset(
    {"SELECT", "INSERT", "REPLACE", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "PRAGMA"}
)
_ACTIONS_REFUSEES = {
    sqlite3.SQLITE_CREATE_TEMP_INDEX: "création d'une table ou d'un index temporaire",
    sqlite3.SQLITE_CREATE_TEMP_TABLE: "création d'une table ou d'un index temporaire",
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER: "création d'un déclencheur (trigger)",
    sqlite3.SQLITE_CREATE_TRIGGER: "création d'un déclencheur (trigger)",
    sqlite3.SQLITE_CREATE_TEMP_VIEW: "création d'une vue",
    sqlite3.SQLITE_CREATE_VIEW: "création d'une vue",
    sqlite3.SQLITE_CREATE_VTABLE: "table virtuelle",
    sqlite3.SQLITE_DROP_VTABLE: "table virtuelle",
    sqlite3.SQLITE_ATTACH: "ATTACH ou DETACH (autre fichier de base)",
    sqlite3.SQLITE_DETACH: "ATTACH ou DETACH (autre fichier de base)",
    sqlite3.SQLITE_TRANSACTION: "contrôle de la transaction (elle appartient à alembic)",
    sqlite3.SQLITE_SAVEPOINT: "contrôle de la transaction (elle appartient à alembic)",
    sqlite3.SQLITE_RECURSIVE: "requête récursive (WITH RECURSIVE)",
    sqlite3.SQLITE_ANALYZE: "ANALYZE",
}
# Actions admises sans autre jugement : le schéma est relu après toute instruction qui l'a changé
# (schema_version, apres).
_ACTIONS_DE_SCHEMA = frozenset(
    {
        sqlite3.SQLITE_DROP_TABLE,
        sqlite3.SQLITE_CREATE_INDEX,
        sqlite3.SQLITE_DROP_INDEX,
        sqlite3.SQLITE_REINDEX,
        sqlite3.SQLITE_DROP_TRIGGER,
        sqlite3.SQLITE_DROP_VIEW,
        sqlite3.SQLITE_DROP_TEMP_INDEX,
        sqlite3.SQLITE_DROP_TEMP_TABLE,
        sqlite3.SQLITE_DROP_TEMP_TRIGGER,
        sqlite3.SQLITE_DROP_TEMP_VIEW,
    }
)
_RAISON = (
    "une migration tourne à chaque démarrage, avec tous les droits sur la base et hors de la "
    "portée des personnes : elle ne change que le schéma et des valeurs écrites dans "
    "l'instruction ; elle ne recopie, ne réattribue ni ne rend aucune ligne privée"
)
_VOIE = (
    "Des données de départ s'écrivent dans une table commune par op.bulk_insert(t, [{…}]) ou "
    "INSERT INTO t (…) VALUES (…), ou passent par une page de l'app ; une reprise de données "
    "(recopie d'une table dans une autre, changement de propriétaire ou de portée) passe par un "
    "dev (make demande-dev)."
)
_LONGUEUR_CITEE = 300
# Longueurs de suites de jetons : « t . c », « FROM t », « RENAME TO nouveau ».
_NOM_QUALIFIE = 3
_FIN_DE_RECOPIE = 2
_RENOMMAGE = 3
# set_authorizer donne quatre noms avec chaque action.
_NOMS_D_ACTION = 4
# Sonde de l'autorisation : SQLite n'appelle l'autorisation qu'en préparant une instruction, et
# sqlite3 garde les instructions préparées. Reposer l'autorisation (set_authorizer) les périme
# toutes : la sonde, toujours suivie de ce geste, est donc préparée à nouveau à chaque emploi.
_SONDE = "SELECT 1"
_FONCTIONS_EN_PYTHON = (
    "SELECT 'fonction ' || name || '/' || narg FROM pragma_function_list WHERE builtin = 0 "
    "UNION ALL SELECT 'collation ' || name FROM pragma_collation_list"
)
# Fonctions SQL qui ne sont pas intégrées à SQLite, déjà là à l'ouverture : écrites en Python
# (regexp et floor, posées par SQLAlchemy) ou par une extension (fts, rtree). Une migration ne
# les appelle pas : une fonction écrite en Python, remplacée sous le même nom et le même nombre
# d'arguments (create_function), laisserait _FONCTIONS_EN_PYTHON inchangé et lirait chaque ligne.
_FONCTIONS_HORS_DE_SQLITE = (
    "SELECT DISTINCT lower(name) FROM pragma_function_list WHERE builtin = 0"
)

# Jetons SQL, comme les découpe SQLite (tokenize.c) : blancs et commentaires, identifiant entre
# délimiteurs, texte, mot (lettre, « _ » ou tout caractère non ASCII, puis aussi chiffres et
# « $ »), nombre, signe. Un commentaire /* non fermé va jusqu'à la fin, comme pour SQLite.
_JETON = re.compile(
    r"(?P<blanc>[ \t\n\f\r]+|--[^\n]*|/\*.*?(?:\*/|\Z))"
    r"|(?P<nom>\"(?:[^\"]|\"\")*\"|`(?:[^`]|``)*`|\[[^\]]*\])"
    r"|(?P<texte>'(?:[^']|'')*')"
    r"|(?P<mot>[A-Za-z_\u0080-\U0010ffff][A-Za-z0-9_$\u0080-\U0010ffff]*)"
    r"|(?P<nombre>[0-9][A-Za-z0-9_.]*)"
    r"|(?P<signe>.)",
    re.DOTALL,
)


class MigrationRefusee(RuntimeError):
    """Instruction refusée par la barrière : la migration s'arrête, rien n'est validé."""


@dataclass(frozen=True, slots=True)
class _Jeton:
    genre: str  # mot, nom (identifiant entre délimiteurs), texte, nombre, signe
    valeur: str  # sans délimiteurs pour un nom ou un texte

    def mot(self, *mots: str) -> bool:
        return self.genre == "mot" and self.valeur.upper() in mots

    @property
    def nomme(self) -> str | None:
        """Nom désigné (mot, identifiant entre délimiteurs ou texte), en minuscules."""
        return self.valeur.lower() if self.genre in ("mot", "nom", "texte") else None


def jetons(texte: str) -> list[_Jeton]:
    """Jetons d'une instruction SQL, sans les blancs ni les commentaires."""
    resultat: list[_Jeton] = []
    for trouve in _JETON.finditer(texte):
        genre = trouve.lastgroup or "signe"
        valeur = trouve.group()
        if genre == "blanc":
            continue
        if genre in ("nom", "texte"):
            fin = {"[": "]"}.get(valeur[0], valeur[0])
            valeur = valeur[1:-1].replace(fin * 2, fin) if valeur[0] != "[" else valeur[1:-1]
        resultat.append(_Jeton(genre, valeur))
    return resultat


@dataclass(frozen=True, slots=True)
class _Copie:
    """Recopie d'alembic en mode batch : INSERT INTO cible (…) SELECT … FROM source."""

    cible: str
    source: str


@dataclass(frozen=True, slots=True)
class _Modification:
    """ALTER TABLE reconnu : table modifiée, et nouveau nom pour un RENAME TO."""

    table: str
    nouveau_nom: str | None


@dataclass(slots=True)
class _Instruction:
    """Instruction en cours : son texte jugé, puis ses actions relevées par l'autorisation."""

    texte: str
    copie: _Copie | None = None
    valeurs: bool = False  # INSERT … VALUES
    modification: _Modification | None = None
    renvoie: bool = False  # RETURNING
    lues: set[str] = field(default_factory=set)  # tables privées lues
    ecrites: set[str] = field(default_factory=set)
    ajouts: set[str] = field(default_factory=set)
    select: bool = False
    creation: bool = False
    creees: set[str] = field(default_factory=set)  # tables créées par l'instruction


@dataclass(frozen=True, slots=True)
class _Etat:
    """État de la connexion après une instruction jugée. Entre deux instructions, rien ne le
    change, sauf un code qui a atteint la connexion sqlite3 hors de SQLAlchemy. (Pas
    total_changes : une instruction qui rend des lignes ne compte les siennes qu'une fois lues,
    après after_cursor_execute.)"""

    schema: int  # PRAGMA schema_version : chaque changement du schéma l'augmente
    transaction: bool  # transaction d'alembic ouverte
    fonctions: frozenset[str]  # fonctions et collations SQL écrites en Python (create_function…)


def _signe(jeton: _Jeton, valeur: str) -> bool:
    return jeton.genre == "signe" and jeton.valeur == valeur


def _noms_entre_parentheses(suite: list[_Jeton]) -> tuple[list[str], list[_Jeton]] | None:
    """« ( a, b, … ) » en tête de suite : les noms, et le reste ; None sinon."""
    if not suite or not _signe(suite[0], "("):
        return None
    noms: list[str] = []
    reste = suite[1:]
    while reste and reste[0].genre in ("mot", "nom"):
        noms.append(reste[0].valeur.lower())
        separateur, reste = reste[1:2], reste[2:]
        if separateur and _signe(separateur[0], ")"):
            return noms, reste
        if not (separateur and _signe(separateur[0], ",")):
            return None
    return None


def _colonne_de(suite: list[_Jeton], source: str) -> tuple[str, list[_Jeton]] | None:
    """« source.c » en tête de suite : (c, reste)."""
    tete = suite[:_NOM_QUALIFIE]
    if len(tete) != _NOM_QUALIFIE or tete[0].nomme != source or not _signe(tete[1], "."):
        return None
    if tete[2].genre not in ("mot", "nom"):
        return None
    return tete[2].valeur.lower(), suite[_NOM_QUALIFIE:]


def _type_de_cast(suite: list[_Jeton]) -> list[_Jeton] | None:
    """« type[(n[, n])] ) [AS c] » après « CAST(t.c AS » : le reste après la conversion."""
    reste = list(suite)
    if not reste or reste[0].genre != "mot":
        return None
    while reste and reste[0].genre == "mot":
        reste = reste[1:]
    if reste and _signe(reste[0], "("):
        reste = reste[1:]
        while reste and (reste[0].genre == "nombre" or _signe(reste[0], ",")):
            reste = reste[1:]
        if not reste or not _signe(reste[0], ")"):
            return None
        reste = reste[1:]
    if not reste or not _signe(reste[0], ")"):
        return None
    reste = reste[1:]
    if reste[:1] and reste[0].mot("AS") and reste[1:2] and reste[1].genre in ("mot", "nom"):
        reste = reste[2:]
    return reste


def _colonne_recopiee(suite: list[_Jeton], source: str) -> tuple[str, bool, list[_Jeton]] | None:
    """« source.c » ou « CAST(source.c AS type) [AS c] » : (c, telle quelle, reste)."""
    nue = _colonne_de(suite, source)
    if nue is not None:
        return nue[0], True, nue[1]
    if not (suite[:1] and suite[0].mot("CAST") and suite[1:2] and _signe(suite[1], "(")):
        return None
    interieur = _colonne_de(suite[2:], source)
    if interieur is None or not interieur[1] or not interieur[1][0].mot("AS"):
        return None
    reste = _type_de_cast(interieur[1][1:])
    return None if reste is None else (interieur[0], False, reste)


def _entete_de_recopie(suite: list[_Jeton]) -> tuple[str, list[str], list[_Jeton]] | None:
    """« INSERT INTO _alembic_tmp_t (c, …) SELECT » : (table de travail, colonnes, reste)."""
    if not (suite[:1] and suite[0].mot("INSERT") and suite[1:2] and suite[1].mot("INTO")):
        return None
    cible = suite[2].nomme if suite[2:3] else None
    entete = _noms_entre_parentheses(suite[3:])
    if cible is None or not cible.startswith(PREFIXE_DE_LOT) or entete is None:
        return None
    cibles, reste = entete
    if len(set(cibles)) != len(cibles) or not reste or not reste[0].mot("SELECT"):
        return None
    return cible, cibles, reste[1:]


def _liste_recopiee(
    suite: list[_Jeton], source: str, nombre: int
) -> tuple[list[tuple[str, bool]], list[_Jeton]] | None:
    """nombre colonnes de source séparées par des virgules : [(c, telle quelle)], reste."""
    colonnes: list[tuple[str, bool]] = []
    reste = suite
    for rang in range(nombre):
        if rang and not (reste and _signe(reste[0], ",")):
            return None
        lue = _colonne_recopiee(reste[1:] if rang else reste, source)
        if lue is None:
            return None
        colonnes.append((lue[0], lue[1]))
        reste = lue[2]
    return colonnes, reste


def recopie_de_lot(texte: str) -> tuple[_Copie, list[tuple[str, str, bool]]] | None:
    """Recopie d'alembic en mode batch, lue strictement : (copie, [(colonne cible, colonne
    source, recopiée telle quelle)]) ; None si le texte n'a pas exactement cette forme :
    « INSERT INTO _alembic_tmp_t (c, …) SELECT t.c, …, CAST(t.c AS type) [AS c] FROM t »."""
    entete = _entete_de_recopie([j for j in jetons(texte) if not _signe(j, ";")])
    if entete is None:
        return None
    cible, cibles, suite = entete
    source = cible.removeprefix(PREFIXE_DE_LOT)
    lues = _liste_recopiee(suite, source, len(cibles))
    if lues is None:
        return None
    sources, reste = lues
    fin = [j.nomme if j.genre == "mot" else None for j in reste]
    if len(fin) != _FIN_DE_RECOPIE or fin[0] != "from" or reste[1].nomme != source:
        return None
    paires = [(c, s, nue) for c, (s, nue) in zip(cibles, sources, strict=True)]
    return _Copie(cible, source), paires


def _insertion_par_valeurs(suite: list[_Jeton]) -> bool:
    """INSERT [OR IGNORE…] INTO t [(…)] VALUES (…) ou DEFAULT VALUES, sans SELECT ni REPLACE
    (qui remplacerait une ligne existante, cree_par compris)."""
    if any(j.mot("SELECT", "REPLACE") for j in suite):
        return False
    reste = list(suite)
    if not (reste[:1] and reste[0].mot("INSERT")):
        return False
    reste = reste[1:]
    if reste[:1] and reste[0].mot("OR"):
        reste = reste[2:]
    if not (reste[:1] and reste[0].mot("INTO") and reste[1:2]):
        return False
    reste = reste[2:]
    if reste[:1] and _signe(reste[0], "."):
        reste = reste[2:]
    colonnes = _noms_entre_parentheses(reste)
    if colonnes is not None:
        reste = colonnes[1]
    if reste[:1] and reste[0].mot("DEFAULT"):
        reste = reste[1:]
    return bool(reste) and reste[0].mot("VALUES")


def modification_de_table(suite: list[_Jeton]) -> _Modification | str:
    """ALTER TABLE lu (suite : ses jetons) : la modification, ou la raison du refus."""
    reste = [j for j in suite[2:] if not _signe(j, ";")]
    if reste[1:2] and _signe(reste[1], "."):
        if reste[0].nomme != "main":
            return "ALTER TABLE sur une autre base que celle de l'app"
        reste = reste[2:]
    table = reste[0].nomme if reste else None
    reste = reste[1:]
    if table is None or not reste or not suite[1].mot("TABLE"):
        return "ALTER TABLE illisible"
    portee = [j.nomme for j in suite if j.nomme in COLONNES_DE_PORTEE]
    if portee:
        return (
            f"colonne de portée « {portee[0]} » nommée dans un ALTER TABLE : elle ne s'ajoute, ne "
            "se renomme ni ne se supprime par une migration"
        )
    if [j.valeur.upper() for j in reste[:2]] == ["RENAME", "TO"]:
        nouveau = reste[2].nomme if len(reste) == _RENOMMAGE else None
        return _Modification(table, nouveau) if nouveau else "ALTER TABLE illisible"
    if reste[0].mot("RENAME", "ADD", "DROP"):
        return _Modification(table, None)
    return "ALTER TABLE illisible"


def _avec_extrait(raison: str, texte: str) -> str:
    extrait = " ".join(texte.split())
    if len(extrait) > _LONGUEUR_CITEE:
        extrait = extrait[:_LONGUEUR_CITEE] + "…"
    return f"{raison} (instruction : « {extrait} »)" if extrait else raison


@dataclass(frozen=True, slots=True)
class _Noms:
    """Noms que SQLite donne avec une action (leur sens dépend de l'action), en minuscules ;
    source : déclencheur, vue ou requête nommée d'où vient l'action (None au premier niveau)."""

    premier: str
    second: str
    troisieme: str
    source: str | None

    @classmethod
    def de(cls, noms: tuple[str | None, ...]) -> Self:
        premier, second, troisieme, source = (*noms, None, None, None, None)[:_NOMS_D_ACTION]
        return cls(
            (premier or "").lower(), (second or "").lower(), (troisieme or "").lower(), source
        )


class BarriereDesMigrations:
    """Juge chaque instruction d'une connexion SQLite pendant les migrations (voir l'en-tête).

    privees : tables privées d'après les modèles (colonne proprietaire dans Modele.metadata).
    Ordre d'emploi : ouvrir(), puis avant(texte) et apres(…) autour de chaque exécution
    (SQLAlchemy), echec() sur une erreur, fermer() ; lever_si_refusee() relève un refus.
    code_python(…) avant l'exécution d'une construction (before_execute).
    """

    def __init__(self, connexion: sqlite3.Connection, privees: Iterable[str]) -> None:
        self._connexion = connexion
        self._privees: set[str] = {nom.lower() for nom in privees}
        self._colonnes: dict[str, frozenset[str]] = {}
        self._copies: dict[str, str] = {}
        self._courante: _Instruction | None = None
        self._refus: str | None = None
        self._erreur: str | None = None  # erreur SQL d'une instruction : refus si rattrapée
        self._interne = False
        self._ouverte = False
        self._sonde_vue = False  # la sonde a appelé l'autorisation de la barrière
        self._vu = _Etat(0, transaction=False, fonctions=frozenset())
        self._hors_de_sqlite: frozenset[str] = frozenset()
        self._actions: dict[int, Callable[[_Instruction, _Noms], str | None]] = {
            sqlite3.SQLITE_READ: self._lecture,
            sqlite3.SQLITE_INSERT: self._ajout,
            sqlite3.SQLITE_UPDATE: self._mise_a_jour,
            sqlite3.SQLITE_DELETE: self._suppression,
            sqlite3.SQLITE_SELECT: self._selection,
            sqlite3.SQLITE_CREATE_TABLE: self._creation,
            sqlite3.SQLITE_ALTER_TABLE: self._modification,
            sqlite3.SQLITE_PRAGMA: self._pragma,
            sqlite3.SQLITE_FUNCTION: self._fonction,
        }

    @property
    def refus(self) -> str | None:
        return self._refus

    def ouvrir(self) -> None:
        """Relève le schéma de départ (tables privées comprises), pose l'autorisation et relève
        l'état de la connexion."""
        self._ouverte = True
        raison = self._relire_le_schema()
        self._hors_de_sqlite = self._fonctions_hors_de_sqlite()
        self._connexion.set_authorizer(self._autoriser)
        self._vu = self._etat()
        if raison is not None:
            self._refuser(raison, "schéma de la base au départ")

    def fermer(self) -> None:
        """Contrôle l'état de la connexion une dernière fois, puis retire l'autorisation ; une
        erreur SQL rattrapée ou un écart de l'état devient un refus (relevé par
        lever_si_refusee, que env.py appelle avant de valider la transaction)."""
        hors = self.etat_hors_de_sqlalchemy() if self._ouverte else None
        self._ouverte = False
        self._courante = None
        self._connexion.set_authorizer(None)
        self._refus = self._refus or self._erreur or hors

    def avant(self, texte: str) -> None:
        """Avant l'exécution d'une instruction (before_cursor_execute) : état de la connexion
        depuis l'instruction précédente, autorisation reposée, puis jugement du texte."""
        if not self._ouverte:
            return
        hors = self.etat_hors_de_sqlalchemy()
        self._refus = self._refus or self._erreur or (_avec_extrait(hors, texte) if hors else None)
        self.lever_si_refusee()
        self._courante = None
        instruction, raison = self._lire(texte)
        if raison is not None:
            self._refuser(raison, texte)
        self._courante = instruction

    def apres(self, *, rend_des_lignes: bool) -> None:
        """Après l'exécution (after_cursor_execute) : lignes privées rendues, schéma relu s'il a
        changé, état de la connexion relevé."""
        instruction, self._courante = self._courante, None
        if not self._ouverte or instruction is None:
            return
        if instruction.lues and rend_des_lignes:
            raison = f"lignes de « {min(instruction.lues)} », table privée, rendues à Python"
            self._refuser(raison, instruction.texte)
        if instruction.copie is not None:
            self._copies[instruction.copie.cible] = instruction.copie.source
        if instruction.modification is not None:
            self._copies.pop(instruction.modification.table, None)
        etat = self._etat()
        derivee = self._relire_le_schema() if etat.schema != self._vu.schema else None
        self._vu = etat
        if derivee is not None:
            self._refuser(derivee, instruction.texte)

    def code_python(self, colonne: str | None) -> None:
        """Avant l'exécution d'une construction (before_execute, relevé par env.py) : colonne
        dont la valeur par défaut est calculée en Python (default= ou onupdate= appelable),
        None sinon. SQLAlchemy appellerait ce code pendant l'instruction avec le contexte
        d'exécution, donc la connexion : refusé avant qu'il ne tourne."""
        if self._ouverte and colonne is not None:
            self._refuser(
                f"valeur par défaut de « {colonne} » calculée en Python (default= ou onupdate= "
                "appelable) : SQLAlchemy l'appellerait pendant l'instruction, avec la connexion "
                "de la base. Une valeur de départ s'écrit dans chaque ligne de op.bulk_insert(t, "
                "[{…}]), une valeur par défaut de la base par server_default=sa.text(\"'valeur'\")",
                "",
            )

    def etat_hors_de_sqlalchemy(self) -> str | None:
        """Ce qui a changé sur la connexion depuis la dernière instruction jugée, sans passer par
        SQLAlchemy (un code qui a atteint la connexion sqlite3) ; None si rien. L'autorisation
        de la barrière est reposée dans tous les cas."""
        en_place = self._autorisation_en_place()
        self._connexion.set_authorizer(self._autoriser)
        etat, vu = self._etat(), self._vu
        ecarts = [
            (not en_place, "autorisation de la barrière retirée ou remplacée"),
            (etat.schema != vu.schema, "schéma changé"),
            (etat.transaction != vu.transaction, "transaction d'alembic validée ou annulée"),
            (etat.fonctions != vu.fonctions, "fonction ou collation SQL écrite en Python"),
        ]
        dits = [texte for ecart, texte in ecarts if ecart]
        if not dits:
            return None
        return (
            f"{', '.join(dits)} hors de SQLAlchemy, par un code qui atteint la connexion sqlite3 "
            "de la migration (connexion brute : valeur par défaut calculée, fonction appelée par "
            "SQLAlchemy ou alembic)"
        )

    def echec(self) -> None:
        """Erreur d'exécution (handle_error) : un refus de l'autorisation devient
        MigrationRefusee, avec sa raison. Une autre erreur suit son cours, et la migration ne
        va pas plus loin : rattrapée par son code, elle servirait d'indice sur des lignes
        privées (« UPDATE … SET titre = NULL WHERE titre LIKE 'S%' » échoue ou non)."""
        instruction, self._courante = self._courante, None
        if not self._ouverte:
            return
        self.lever_si_refusee()
        self._erreur = self._erreur or _avec_extrait(
            "erreur SQL rattrapée par le code de la migration (une migration s'arrête à sa "
            "première erreur)",
            instruction.texte if instruction is not None else "",
        )

    def lever_si_refusee(self) -> None:
        if self._refus is not None:
            raise MigrationRefusee(
                f"Migration refusée par la barrière du socle : {self._refus}. Raison : {_RAISON}."
                f" {_VOIE}"
            )

    # --- Texte de l'instruction --------------------------------------------------------------

    def _refuser(self, raison: str, texte: str) -> None:
        if self._refus is None:
            self._refus = _avec_extrait(raison, texte)
        self.lever_si_refusee()

    def _lire(self, texte: str) -> tuple[_Instruction, str | None]:
        instruction = _Instruction(texte)
        suite = jetons(texte)
        debut = suite[0].valeur.upper() if suite and suite[0].genre == "mot" else ""
        if debut not in DEBUTS_ADMIS:
            return instruction, (
                f"instruction « {debut or texte[:20]} » : une migration n'emploie que "
                f"{', '.join(sorted(DEBUTS_ADMIS))}"
            )
        instruction.renvoie = any(j.mot("RETURNING") for j in suite)
        if debut in ("INSERT", "REPLACE"):
            instruction.valeurs = _insertion_par_valeurs(suite)
            copie = self._recopie(texte)
            if isinstance(copie, str):
                return instruction, copie
            instruction.copie = copie
        elif debut == "ALTER":
            modification = modification_de_table(suite)
            if isinstance(modification, str):
                return instruction, modification
            instruction.modification = modification
            return instruction, self._renommage(modification)
        return instruction, None

    def _recopie(self, texte: str) -> _Copie | str | None:
        """Recopie d'alembic en mode batch (None si le texte n'en est pas une) ; la raison du
        refus si une colonne de portée de la source ou de la cible n'y est pas recopiée telle
        quelle, d'elle-même."""
        lue = recopie_de_lot(texte)
        if lue is None:
            return None
        copie, paires = lue
        vides: frozenset[str] = frozenset()
        recopiees = {cible for cible, source, nue in paires if nue and cible == source}
        nommees = {nom for cible, source, _ in paires for nom in (cible, source)}
        portee = COLONNES_DE_PORTEE & (
            nommees
            | self._colonnes.get(copie.cible, vides)
            | self._colonnes.get(copie.source, vides)
        )
        if portee <= recopiees:
            return copie
        return (
            f"recopie de « {copie.source} » (mode batch) où la colonne de portée "
            f"« {min(portee - recopiees)} » n'est pas recopiée telle quelle, d'elle-même : elle "
            "ne se renomme, ne se convertit, ne s'ajoute ni ne se retire par une migration"
        )

    def _renommage(self, modification: _Modification) -> str | None:
        table, nouveau = modification.table, modification.nouveau_nom
        if nouveau is None or not self._privee(table) or self._copies.get(table) == nouveau:
            return None
        return (
            f"renommage de « {table} », table privée (colonne proprietaire), en « {nouveau} » : "
            "seule la recopie d'alembic en mode batch se renomme, vers sa table d'origine"
        )

    def _privee(self, table: str) -> bool:
        return table in self._privees or PROPRIETAIRE in self._colonnes.get(table, frozenset())

    # --- Actions relevées par SQLite ----------------------------------------------------------

    def _autoriser(self, action: int, *noms: str | None) -> int:
        """Rappel de set_authorizer : SQLITE_OK ou SQLITE_DENY (raison gardée pour echec)."""
        if self._interne:  # lecture du schéma ou de l'état par la barrière, sonde comprise
            self._sonde_vue = True
            return sqlite3.SQLITE_OK
        raison = self._juger(action, _Noms.de(noms))
        if raison is None:
            return sqlite3.SQLITE_OK
        if self._refus is None:
            texte = self._courante.texte if self._courante is not None else ""
            self._refus = _avec_extrait(raison, texte)
        return sqlite3.SQLITE_DENY

    def _juger(self, action: int, noms: _Noms) -> str | None:
        instruction = self._courante
        raison = self._prealable(action, noms)
        if raison is not None or instruction is None or action in _ACTIONS_DE_SCHEMA:
            return raison
        juge = self._actions.get(action)
        if juge is None:
            return f"action SQLite {action} inconnue de la barrière"
        return juge(instruction, noms) or self._melange(instruction)

    def _prealable(self, action: int, noms: _Noms) -> str | None:
        if self._refus is not None:
            return "migration déjà refusée"
        if self._courante is None:
            return "instruction passée hors de SQLAlchemy (connexion brute)"
        if noms.source is not None:
            return f"action d'un déclencheur, d'une vue ou d'une requête nommée (« {noms.source} »)"
        return _ACTIONS_REFUSEES.get(action)

    def _table_connue(self, instruction: _Instruction, table: str) -> str | None:
        if table in TABLES_DU_SYSTEME or table in self._colonnes or table in instruction.creees:
            return None
        return (
            f"table « {table} » inconnue du schéma de l'app (table virtuelle ou interne de "
            "SQLite, vue, table temporaire)"
        )

    def _lecture(self, instruction: _Instruction, noms: _Noms) -> str | None:
        inconnue = self._table_connue(instruction, noms.premier)
        if inconnue is None and self._privee(noms.premier):
            instruction.lues.add(noms.premier)
        return inconnue

    def _ajout(self, instruction: _Instruction, noms: _Noms) -> str | None:
        table = noms.premier
        inconnue = self._table_connue(instruction, table)
        if inconnue is not None or table in TABLES_DU_SYSTEME:
            return inconnue
        instruction.ajouts.add(table)
        instruction.ecrites.add(table)
        copie = instruction.copie is not None and instruction.copie.cible == table
        if self._privee(table) and not copie:
            return (
                f"ajout de lignes à « {table} », table privée (colonne proprietaire) : seule la "
                "recopie d'alembic en mode batch y écrit (mêmes colonnes, proprietaire recopiée "
                "telle quelle)"
            )
        commune = CREE_PAR in self._colonnes.get(table, frozenset())
        if commune and not (instruction.valeurs or copie):
            return (
                f"« cree_par » de « {table} » écrit autrement que par des valeurs écrites "
                "(op.bulk_insert, ou une insertion « VALUES (…) » sans SELECT)"
            )
        return None

    def _mise_a_jour(self, instruction: _Instruction, noms: _Noms) -> str | None:
        table = noms.premier
        inconnue = self._table_connue(instruction, table)
        if inconnue is not None or table in TABLES_DU_SYSTEME:
            return inconnue
        instruction.ecrites.add(table)
        if noms.second in COLONNES_DE_PORTEE:
            return f"écriture de la colonne « {noms.second} » de « {table} » (UPDATE)"
        return None

    def _suppression(self, instruction: _Instruction, noms: _Noms) -> str | None:
        inconnue = self._table_connue(instruction, noms.premier)
        if inconnue is None and noms.premier not in TABLES_DU_SYSTEME:
            instruction.ecrites.add(noms.premier)
        return inconnue

    @staticmethod
    def _selection(instruction: _Instruction, _noms: _Noms) -> str | None:
        instruction.select = True
        return None

    @staticmethod
    def _creation(instruction: _Instruction, noms: _Noms) -> str | None:
        """CREATE TABLE : SQLite lit ensuite la table créée (index, contraintes)."""
        instruction.creation = True
        instruction.creees.add(noms.premier)
        return None

    @staticmethod
    def _modification(instruction: _Instruction, noms: _Noms) -> str | None:
        """ALTER TABLE : premier nom, la base ; second, la table ; troisième, la colonne
        supprimée (DROP COLUMN)."""
        prevue = instruction.modification
        if noms.premier != "main" or prevue is None or prevue.table != noms.second:
            return "ALTER TABLE non reconnu"
        if noms.troisieme in COLONNES_DE_PORTEE:
            return f"suppression de la colonne de portée « {noms.troisieme} »"
        return None

    @staticmethod
    def _pragma(_instruction: _Instruction, noms: _Noms) -> str | None:
        if noms.premier in PRAGMAS_ADMIS:
            return None
        return f"PRAGMA « {noms.premier} » (seule la lecture du schéma est admise)"

    def _fonction(self, _instruction: _Instruction, noms: _Noms) -> str | None:
        """Ni fonction qui sortirait de la base, ni fonction qui n'est pas intégrée à SQLite
        (écrite en Python, peut-être remplacée depuis : voir _FONCTIONS_HORS_DE_SQLITE)."""
        if noms.second in FONCTIONS_REFUSEES:
            return f"fonction SQL « {noms.second} » (elle sortirait de la base)"
        if str(noms.second).lower() in self._hors_de_sqlite:
            return (
                f"fonction SQL « {noms.second} » écrite en Python ou par une extension : une "
                "migration n'emploie que les fonctions intégrées à SQLite"
            )
        return None

    @staticmethod
    def _melange(instruction: _Instruction) -> str | None:
        """Une table privée lue ne l'est que pour écrire ses propres lignes, sans SELECT."""
        if instruction.creation and instruction.select:
            return "CREATE TABLE … AS SELECT (copie de lignes)"
        if not instruction.lues:
            return None
        copie = instruction.copie
        if (
            copie is not None
            and instruction.lues == {copie.source}
            and instruction.ecrites <= {copie.cible}
            and not instruction.renvoie
        ):
            return None
        autres = instruction.ecrites - instruction.lues
        if not (instruction.select or instruction.ajouts or autres or instruction.renvoie):
            return None
        return (
            f"lecture de « {min(instruction.lues)} », table privée, dans une instruction qui "
            "lit d'autres lignes (SELECT, sous-requête, FROM), écrit une autre table, ajoute des "
            "lignes ou rend des lignes (RETURNING)"
        )

    # --- Schéma et état de la connexion ----------------------------------------------------------

    def _autorisation_en_place(self) -> bool:
        """La sonde, préparée à nouveau (voir _SONDE), appelle-t-elle l'autorisation de la
        barrière ? Non si une connexion brute l'a retirée ou remplacée."""
        self._sonde_vue = False
        self._interne = True
        try:
            self._connexion.execute(_SONDE).fetchall()
        except sqlite3.Error:  # autorisation remplacée par une autre, qui refuse
            return False
        finally:
            self._interne = False
        return self._sonde_vue

    def _fonctions_hors_de_sqlite(self) -> frozenset[str]:
        self._interne = True
        try:
            lues = self._connexion.execute(_FONCTIONS_HORS_DE_SQLITE).fetchall()
        finally:
            self._interne = False
        return frozenset(str(nom) for (nom,) in lues)

    def _etat(self) -> _Etat:
        self._interne = True
        try:
            (schema,) = self._connexion.execute("PRAGMA schema_version").fetchone()
            fonctions = frozenset(
                str(nom) for (nom,) in self._connexion.execute(_FONCTIONS_EN_PYTHON)
            )
        finally:
            self._interne = False
        return _Etat(int(schema), transaction=self._connexion.in_transaction, fonctions=fonctions)

    def _relire_le_schema(self) -> str | None:
        """Colonnes de chaque table ; raison du refus si une colonne de portée a une valeur par
        défaut, une expression calculée ou une clé étrangère."""
        self._interne = True
        try:
            tables = [
                str(ligne[0])
                for ligne in self._connexion.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            ]
            colonnes: dict[str, frozenset[str]] = {}
            raison: str | None = None
            for table in tables:
                lues = self._connexion.execute(
                    "SELECT name, dflt_value, hidden FROM pragma_table_xinfo(?)", (table,)
                ).fetchall()
                colonnes[table.lower()] = frozenset(str(nom).lower() for nom, _, _ in lues)
                cles = self._connexion.execute(
                    'SELECT "from" FROM pragma_foreign_key_list(?)', (table,)
                ).fetchall()
                raison = raison or _portee_derivee(table, lues, [str(c[0]) for c in cles])
        finally:
            self._interne = False
        self._colonnes = colonnes
        self._privees |= {table for table, noms in colonnes.items() if PROPRIETAIRE in noms}
        return raison


def _portee_derivee(
    table: str, colonnes: list[tuple[object, object, object]], cles: list[str]
) -> str | None:
    """Une colonne de portée prend toujours la valeur que le socle écrit : ni valeur par défaut,
    ni expression calculée, ni clé étrangère (une cascade la réécrirait)."""
    for nom, defaut, cachee in colonnes:
        nom_lu = str(nom).lower()
        if nom_lu in COLONNES_DE_PORTEE and (defaut is not None or cachee != 0):
            return f"colonne « {nom_lu} » de « {table} » avec une valeur par défaut ou calculée"
    for colonne in cles:
        if colonne.lower() in COLONNES_DE_PORTEE:
            return f"clé étrangère sur la colonne « {colonne.lower()} » de « {table} »"
    return None


figer(__name__)
