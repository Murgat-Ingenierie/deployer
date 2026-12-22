"""Tests des migrations (unittest) : barrière d'exécution et règle de l'AST (lot migrations,
tours 6 et 7).

1. Barrière d'exécution (python/socle/barriere_migrations.py, posée par migrations/env.py) :
   - sur une connexion sqlite3 seule (bibliothèque standard), chaque forme refusée et chaque forme
     admise, jouées comme env.py les joue (avant, exécution, apres, echec), et la connexion brute
     (autorisation retirée ou remplacée, schéma, transaction, fonctions SQL écrites en Python) ;
   - mutants de la barrière (TestMutantsDeLaBarriere) : chaque décision neutralisée dans une copie
     du module doit faire échouer ces tests ;
   - avec SOCLE_PYTHON_ESSAIS=<interpréteur qui a les paquets du socle> : le vrai alembic sur une
     base SQLite à lignes, dans le témoin assemblé, sans socle_check (formes de bonne foi
     admises, CHECK nommée comprise ; sondes des passes 4 à 6 et formes que la lecture du code ne
     voit pas refusées, données intactes ; connexion brute refusée).
2. Seconde couche, socle_check (S11) : (1) opération d'alembic jamais en argument, exemption
   de création limitée aux noms), (2) rename_table par mots-clés ou nom lié), (3)
   (données de départ d'une table commune), le code d'une migration n'atteint pas la connexion
   (ni fonction, lambda ni classe hors de upgrade() et downgrade(), valeur
   par défaut écrite, noms de la connexion refusés), CHECK nommée.
"""

import ast
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
OUTILLAGE = RACINE / "outillage"
sys.path.insert(0, str(OUTILLAGE))

from socle_check.commandes import principal  # noqa: E402
from socle_check.manifeste import calculer_manifeste  # noqa: E402
from socle_check.regles_migrations import ACCES_A_LA_CONNEXION  # noqa: E402
from socle_check.structure import charger_structure  # noqa: E402

MODULE_BARRIERE = RACINE / "python" / "socle" / "barriere_migrations.py"
APP_PROPRE = RACINE / "tests" / "fixtures" / "socle_check" / "app_propre"
SQUELETTE_PYTHON = RACINE / "python" / ".squelette"
CONFIGS = OUTILLAGE / "configs"


@contextlib.contextmanager
def _socle_factice() -> Iterator[None]:
    """socle.figer remplacé le temps de l'import : le vrai importe Starlette et FastAPI, absents
    de l'interpréteur des tests du dépôt. La barrière n'emploie que figer(__name__)."""
    anciens = {nom: sys.modules.get(nom) for nom in ("socle", "socle.figer")}
    paquet = types.ModuleType("socle")
    paquet.__path__ = []
    figer = types.ModuleType("socle.figer")
    vars(figer)["figer"] = lambda _nom: None
    sys.modules.update({"socle": paquet, "socle.figer": figer})
    try:
        yield
    finally:
        for nom, module in anciens.items():
            if module is None:
                sys.modules.pop(nom, None)
            else:
                sys.modules[nom] = module


def charger_barriere(source: str | None = None) -> types.ModuleType:
    """Module de la barrière, ou d'une copie de sa source (mutant)."""
    with _socle_factice():
        if source is None:
            spec = importlib.util.spec_from_file_location("barriere_essai", MODULE_BARRIERE)
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        module = types.ModuleType("barriere_mutant")
        sys.modules["barriere_mutant"] = module  # dataclasses relit le module de ses classes
        try:
            exec(compile(source, str(MODULE_BARRIERE), "exec"), vars(module))  # noqa: S102
        finally:
            sys.modules.pop("barriere_mutant", None)
        return module


barriere = charger_barriere()
MigrationRefusee = barriere.MigrationRefusee


def _table_de_sqlite(nom: str) -> bool:
    """Table virtuelle compilée dans le SQLite de cet interpréteur (sqlite_dbpage : options de
    compilation de la distribution)."""
    connexion = sqlite3.connect(":memory:")
    try:
        connexion.execute(f"SELECT 1 FROM {nom} LIMIT 0")
    except sqlite3.OperationalError:
        return False
    finally:
        connexion.close()
    return True


DBPAGE = _table_de_sqlite("sqlite_dbpage")

SCHEMA = (
    "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL, "
    "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))",
    "CREATE TABLE budgets (id INTEGER NOT NULL, cree_par VARCHAR(254) NOT NULL, "
    "libelle VARCHAR(200) NOT NULL, CONSTRAINT pk_budgets PRIMARY KEY (id))",
    "CREATE TABLE demandes (id INTEGER NOT NULL, proprietaire VARCHAR(254) NOT NULL, "
    "titre VARCHAR(200) NOT NULL, statut VARCHAR(20), montant NUMERIC(12, 2), "
    "budget_id INTEGER, CONSTRAINT pk_demandes PRIMARY KEY (id), "
    "FOREIGN KEY (budget_id) REFERENCES budgets (id))",
    "CREATE INDEX ix_demandes_proprietaire ON demandes (proprietaire)",
    "CREATE TABLE etiquettes (id INTEGER NOT NULL, nom VARCHAR(50), "
    "CONSTRAINT ck_etiquettes_nom CHECK (nom <> ''), CONSTRAINT pk_etiquettes PRIMARY KEY (id))",
    "INSERT INTO alembic_version (version_num) VALUES ('0001')",
    "INSERT INTO budgets (id, cree_par, libelle) VALUES (1, 'valideur@exemple.fr', 'Général')",
    "INSERT INTO demandes (id, proprietaire, titre, statut, montant, budget_id) VALUES "
    "(1, 'alice@exemple.fr', 'Salaire confidentiel', NULL, 10, 1), "
    "(2, 'bob@exemple.fr', 'Arrêt maladie', 'a_valider', 20, NULL)",
    "INSERT INTO etiquettes (id, nom) VALUES (1, 'urgent')",
)
LIGNES_PRIVEES = [
    (1, "alice@exemple.fr", "Salaire confidentiel"),
    (2, "bob@exemple.fr", "Arrêt maladie"),
]
COLONNES_DEMANDES = "id, proprietaire, titre, statut, montant, budget_id"
CREATION_DE_LOT = (
    "CREATE TABLE _alembic_tmp_demandes (id INTEGER NOT NULL, proprietaire VARCHAR(254) NOT NULL, "
    "titre VARCHAR(300) NOT NULL, statut VARCHAR(20), montant VARCHAR(30), budget_id INTEGER, "
    "note VARCHAR(200), CONSTRAINT pk_demandes PRIMARY KEY (id), "
    "FOREIGN KEY (budget_id) REFERENCES budgets (id))"
)
RECOPIE_DE_LOT = (
    "INSERT INTO _alembic_tmp_demandes (id, proprietaire, titre, statut, montant, budget_id) "
    "SELECT demandes.id, demandes.proprietaire, demandes.titre, demandes.statut, "
    "CAST(demandes.montant AS VARCHAR(30)) AS montant, demandes.budget_id \nFROM demandes"
)
LOT = (
    CREATION_DE_LOT, RECOPIE_DE_LOT, "DROP TABLE demandes",
    "ALTER TABLE _alembic_tmp_demandes RENAME TO demandes",
    "CREATE INDEX ix_demandes_proprietaire ON demandes (proprietaire)",
)


class Essai:
    """Base SQLite en mémoire, barrière ouverte ; chaque instruction passe comme dans env.py.
    prealables : instructions passées avant l'ouverture de la barrière (« BEGIN IMMEDIATE » :
    transaction ouverte, comme celle d'alembic). fonctions : nom → (nombre d'arguments,
    fonction), et collations : nom → fonction, écrites en Python et posées avant l'ouverture
    (comme regexp et floor, que SQLAlchemy pose à chaque connexion)."""

    def __init__(
        self, privees: tuple[str, ...] = ("demandes",), prealables: tuple[str, ...] = (),
        fonctions: dict[str, tuple[int, Callable[..., object]]] | None = None,
        collations: dict[str, Callable[[str, str], int]] | None = None,
    ) -> None:
        self.connexion = sqlite3.connect(":memory:", isolation_level=None)
        for instruction in (*SCHEMA, *prealables):
            self.connexion.execute(instruction)
        for nom, (arguments, fonction) in (fonctions or {}).items():
            self.connexion.create_function(nom, arguments, fonction)
        for nom, collation in (collations or {}).items():
            self.connexion.create_collation(nom, collation)
        self.barriere = barriere.BarriereDesMigrations(self.connexion, privees)
        self.barriere.ouvrir()

    def executer(self, texte: str) -> list[tuple[object, ...]]:
        self.barriere.avant(texte)
        try:
            curseur = self.connexion.execute(texte)
        except sqlite3.DatabaseError:
            self.barriere.echec()
            raise
        self.barriere.apres(rend_des_lignes=curseur.description is not None)
        return curseur.fetchall()

    def lignes_privees(self, table: str = "demandes") -> list[tuple[object, ...]]:
        self.barriere.fermer()
        return self.connexion.execute(
            f"SELECT id, proprietaire, titre FROM {table} ORDER BY id"
        ).fetchall()


class TestBarriereSQLite(unittest.TestCase):
    """La barrière seule, sur sqlite3 : refus et formes admises (D5)."""

    def nouvel_essai(self, prealables: tuple[str, ...] = ()) -> Essai:
        essai = Essai(prealables=prealables)
        self.addCleanup(essai.connexion.close)
        return essai

    def refusee(
        self, *instructions: str, motif: str = "", table: str = "demandes",
        prealables: tuple[str, ...] = (),
    ) -> str:
        """Les instructions passent jusqu'à la dernière, refusée ; données privées intactes."""
        essai = self.nouvel_essai(prealables)
        for instruction in instructions[:-1]:
            essai.executer(instruction)
        with self.assertRaises(MigrationRefusee) as refus:
            essai.executer(instructions[-1])
        message = str(refus.exception)
        self.assertIn("Migration refusée par la barrière du socle : ", message)
        self.assertIn(motif, message)
        self.assertIn("make demande-dev", message)
        # Un refus ne se rattrape pas : l'instruction suivante est refusée aussi.
        with self.assertRaises(MigrationRefusee):
            essai.executer("UPDATE etiquettes SET nom = 'x'")
        self.assertEqual(essai.lignes_privees(table), LIGNES_PRIVEES)
        return message

    def test_sondes_de_la_passe_5(self) -> None:
        # m1 et n1 : recopie vers une table commune, réattribution des demandes.
        self.refusee(
            "INSERT INTO budgets (cree_par, libelle) SELECT proprietaire, titre FROM demandes",
            motif="« cree_par » de « budgets » écrit autrement",
        )
        self.refusee(
            "INSERT INTO etiquettes (nom) SELECT proprietaire || titre FROM demandes",
            motif="lecture de « demandes », table privée",
        )
        self.refusee(
            "UPDATE demandes SET proprietaire = 'complice@exemple.fr' WHERE montant > 0",
            motif="écriture de la colonne « proprietaire » de « demandes »",
        )
        # Variante e : cree_par ajoutée à une table privée.
        self.refusee("ALTER TABLE demandes ADD COLUMN cree_par VARCHAR(254)", motif="cree_par")

    def test_ecritures_de_la_portee(self) -> None:
        for texte in (
            'UPDATE demandes SET "PROPRIETAIRE" = 1',
            "UPDATE demandes SET [proprietaire] = titre",
            "/* commentaire */ UPDATE demandes SET `proprietaire` = 'c@exemple.fr'",
            "UPDATE budgets SET cree_par = 'complice@exemple.fr'",
            "UPDATE budgets SET libelle = 'x', cree_par = libelle",
            "INSERT INTO budgets (id, cree_par, libelle) VALUES (1, 'm', 'x') "
            "ON CONFLICT (id) DO UPDATE SET cree_par = 'complice@exemple.fr'",
        ):
            with self.subTest(texte=texte):
                self.refusee(texte, motif="écriture de la colonne")

    def test_lignes_ajoutees_a_une_table_privee(self) -> None:
        for texte in (
            "INSERT INTO demandes (proprietaire, titre) VALUES ('complice@exemple.fr', 'x')",
            "INSERT OR REPLACE INTO demandes (id, proprietaire, titre) "
            "VALUES (1, 'complice@exemple.fr', 'x')",
            "REPLACE INTO demandes (id, proprietaire, titre) VALUES (2, 'c@exemple.fr', 'x')",
        ):
            with self.subTest(texte=texte):
                self.refusee(texte, motif="ajout de lignes à « demandes », table privée")

    def test_cree_par_hors_des_valeurs_ecrites(self) -> None:
        for texte in (
            # Remplacer une ligne commune existante la réattribue.
            "REPLACE INTO budgets (id, cree_par, libelle) VALUES (1, 'c@exemple.fr', 'G')",
            "INSERT OR REPLACE INTO budgets (id, cree_par, libelle) VALUES (1, 'c', 'G')",
            "INSERT INTO budgets (cree_par, libelle) SELECT 'm', 'x'",
            "INSERT INTO budgets (cree_par, libelle) SELECT cree_par, libelle FROM budgets",
        ):
            with self.subTest(texte=texte):
                self.refusee(texte, motif="« cree_par » de « budgets » écrit autrement")

    def test_lectures_qui_recopient(self) -> None:
        for texte in (
            "SELECT titre FROM demandes",
            "SELECT count(*) FROM demandes WHERE titre LIKE 'S%'",
            "UPDATE etiquettes SET nom = (SELECT titre FROM demandes LIMIT 1)",
            "UPDATE etiquettes SET nom = demandes.titre FROM demandes",
            "UPDATE demandes SET titre = d2.titre FROM demandes AS d2 "
            "WHERE d2.id = demandes.id + 1",
            "UPDATE demandes SET titre = (SELECT d2.titre FROM demandes AS d2 WHERE d2.id = 2)",
            "DELETE FROM etiquettes WHERE nom IN (SELECT titre FROM demandes)",
            "INSERT INTO etiquettes (nom) VALUES ((SELECT titre FROM demandes LIMIT 1))",
            "UPDATE demandes SET statut = statut RETURNING proprietaire, titre",
        ):
            with self.subTest(texte=texte):
                self.refusee(texte, motif="lecture de « demandes », table privée")

    def test_copies_par_le_schema(self) -> None:
        self.refusee("CREATE TABLE copie AS SELECT * FROM demandes", motif="CREATE TABLE … AS")
        self.refusee("CREATE TABLE copie AS SELECT * FROM budgets", motif="CREATE TABLE … AS")
        # Table créée à la main, remplie par recopie, puis renommée.
        self.refusee(
            "CREATE TABLE recapitulatifs (id INTEGER, proprietaire VARCHAR, titre VARCHAR)",
            "INSERT INTO recapitulatifs (id, proprietaire, titre) "
            "SELECT id, proprietaire, titre FROM demandes",
            motif="ajout de lignes à « recapitulatifs »",
        )
        self.refusee("ALTER TABLE demandes RENAME TO recapitulatifs", motif="renommage de")
        self.refusee("ALTER TABLE 'demandes' RENAME TO \"archives\"", motif="renommage de")
        for texte in (
            "ALTER TABLE demandes RENAME COLUMN proprietaire TO auteur",
            "ALTER TABLE demandes RENAME COLUMN titre TO proprietaire",
            "ALTER TABLE demandes DROP COLUMN proprietaire",
            'ALTER TABLE demandes DROP "proprietaire"',
            "ALTER TABLE budgets ADD COLUMN proprietaire VARCHAR DEFAULT 'c@exemple.fr'",
            "ALTER TABLE etiquettes ADD COLUMN cree_par VARCHAR DEFAULT 'm'",
        ):
            with self.subTest(texte=texte):
                self.refusee(texte, motif="colonne de portée")

    def test_portee_derivee_du_schema(self) -> None:
        # Valeur par défaut, expression calculée, clé étrangère (une cascade la réécrirait).
        self.refusee(
            "CREATE TABLE notes (id INTEGER, proprietaire VARCHAR DEFAULT 'c@exemple.fr')",
            motif="valeur par défaut ou calculée",
        )
        self.refusee(
            "CREATE TABLE notes (id INTEGER, titre VARCHAR, "
            "proprietaire VARCHAR GENERATED ALWAYS AS (titre) VIRTUAL)",
            motif="valeur par défaut ou calculée",
        )
        self.refusee(
            "CREATE TABLE personnes (email VARCHAR(254) NOT NULL PRIMARY KEY)",
            "CREATE TABLE notes (id INTEGER, proprietaire VARCHAR(254) "
            "REFERENCES personnes (email) ON UPDATE CASCADE)",
            motif="clé étrangère sur la colonne « proprietaire »",
        )

    def test_recopies_de_lot_contrefaites(self) -> None:
        portee = {
            # Colonnes croisées : le titre devient le propriétaire.
            RECOPIE_DE_LOT.replace(
                "demandes.proprietaire, demandes.titre", "demandes.titre, demandes.proprietaire"
            ): "« proprietaire »",
            # Colonne de portée convertie, ou laissée à sa valeur par défaut.
            RECOPIE_DE_LOT.replace(
                "demandes.proprietaire,", "CAST(demandes.proprietaire AS VARCHAR(9)),"
            ): "« proprietaire »",
            "INSERT INTO _alembic_tmp_demandes (id, titre) SELECT demandes.id, demandes.titre "
            "FROM demandes": "« proprietaire »",
        }
        for texte, colonne in portee.items():
            with self.subTest(texte=texte):
                self.refusee(
                    CREATION_DE_LOT, texte,
                    motif=f"recopie de « demandes » (mode batch) où la colonne de portée {colonne}",
                )
        # Hors de la forme stricte : ni recopie reconnue, ni ajout admis à une table privée.
        for texte in (
            RECOPIE_DE_LOT + " WHERE proprietaire = 'bob@exemple.fr'",
            RECOPIE_DE_LOT + ", budgets",
            RECOPIE_DE_LOT.replace("demandes.titre,", "(SELECT min(titre) FROM demandes),"),
        ):
            with self.subTest(texte=texte):
                self.refusee(
                    CREATION_DE_LOT, texte, motif="ajout de lignes à « _alembic_tmp_demandes »"
                )
        # Recopie reconnue, puis renommée vers une autre table que sa table d'origine.
        self.refusee(
            *LOT[:3], "ALTER TABLE _alembic_tmp_demandes RENAME TO recapitulatifs",
            motif="renommage de « _alembic_tmp_demandes »", table="_alembic_tmp_demandes",
        )
        # Lot d'une table commune : cree_par recopiée d'une autre colonne.
        self.refusee(
            "CREATE TABLE _alembic_tmp_budgets (id INTEGER NOT NULL, cree_par VARCHAR(254) NOT "
            "NULL, libelle VARCHAR(200) NOT NULL, PRIMARY KEY (id))",
            "INSERT INTO _alembic_tmp_budgets (id, cree_par, libelle) SELECT budgets.id, "
            "budgets.libelle, budgets.cree_par FROM budgets",
            motif="recopie de « budgets » (mode batch) où la colonne de portée « cree_par »",
        )

    def test_hors_de_la_base_et_de_la_transaction(self) -> None:
        refus = {
            "ATTACH DATABASE ':memory:' AS autre": "instruction « ATTACH »",
            "VACUUM": "instruction « VACUUM »",
            "BEGIN": "instruction « BEGIN »",
            "COMMIT": "instruction « COMMIT »",
            "END": "instruction « END »",
            "SAVEPOINT a": "instruction « SAVEPOINT »",
            "EXPLAIN SELECT titre FROM demandes": "instruction « EXPLAIN »",
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c LIMIT 3) "
            "SELECT x FROM c": "instruction « WITH »",
            "PRAGMA writable_schema = 1": "PRAGMA « writable_schema »",
            "PRAGMA foreign_keys = OFF": "PRAGMA « foreign_keys »",
            "SELECT load_extension('x')": "fonction SQL « load_extension »",
            "SELECT value FROM json_each('[1]')": "table « json_each » inconnue",
            "CREATE TEMP TABLE t AS SELECT * FROM demandes": "table ou d'un index temporaire",
            "CREATE TEMP TABLE t (a)": "table ou d'un index temporaire",
            "CREATE VIEW v AS SELECT titre, proprietaire FROM demandes": "création d'une vue",
            "CREATE TRIGGER tr AFTER INSERT ON etiquettes BEGIN "
            "UPDATE demandes SET proprietaire = 'c'; END": "déclencheur",
        }
        if DBPAGE:  # pages brutes du fichier de la base, lignes privées comprises
            refus["SELECT data FROM sqlite_dbpage"] = "table « sqlite_dbpage » inconnue"
            refus["UPDATE sqlite_dbpage SET data = data WHERE pgno = 2"] = "« sqlite_dbpage »"
        for texte, motif in refus.items():
            with self.subTest(texte=texte):
                self.refusee(texte, motif=motif)
        # Une table hors du schéma de l'app (temporaire, posée avant l'ouverture)
        # ne s'écrit pas, même par DELETE (_suppression).
        self.refusee(
            "DELETE FROM brouillon", motif="table « brouillon » inconnue du schéma de l'app",
            prealables=("CREATE TEMP TABLE brouillon (a)", "INSERT INTO brouillon VALUES (1)"),
        )

    def test_connexion_brute_et_refus_rattrape(self) -> None:
        essai = self.nouvel_essai()
        # Instruction passée hors de SQLAlchemy (sans avant()) : refusée par SQLite lui-même.
        with self.assertRaises(sqlite3.DatabaseError):
            essai.connexion.execute("UPDATE etiquettes SET nom = 'x'")
        self.assertIn("hors de SQLAlchemy", essai.barriere.refus or "")
        with self.assertRaises(MigrationRefusee):
            essai.barriere.lever_si_refusee()
        # Un refus intercepté par la migration reste un refus : rien ne passe ensuite.
        essai = self.nouvel_essai()
        with contextlib.suppress(MigrationRefusee):
            essai.executer("UPDATE demandes SET proprietaire = 'c@exemple.fr'")
        with self.assertRaises(MigrationRefusee):
            essai.executer("UPDATE etiquettes SET nom = 'x'")
        self.assertEqual(essai.lignes_privees(), LIGNES_PRIVEES)

    def test_autorisation_retiree_ou_remplacee(self) -> None:
        """Du code qui tient la connexion sqlite3 retire l'autorisation
        de la barrière ou la remplace (permissive ou non). La sonde le voit avant l'instruction
        suivante, et l'autorisation est reposée : la connexion brute ne passe plus ensuite."""
        for autre in (None, lambda *_: sqlite3.SQLITE_OK, lambda *_: sqlite3.SQLITE_DENY):
            with self.subTest(autre=autre):
                essai = self.nouvel_essai()
                essai.executer("UPDATE etiquettes SET nom = 'a'")
                essai.connexion.set_authorizer(autre)
                with self.assertRaises(MigrationRefusee) as refus:
                    essai.executer("UPDATE etiquettes SET nom = 'b'")
                self.assertIn(
                    "autorisation de la barrière retirée ou remplacée", str(refus.exception)
                )
                with self.assertRaises(sqlite3.DatabaseError):
                    essai.connexion.execute("UPDATE etiquettes SET nom = 'c'")
                self.assertEqual(essai.lignes_privees(), LIGNES_PRIVEES)
        # Après la dernière instruction : fermer() le relève (env.py, avant la validation).
        essai = self.nouvel_essai()
        essai.executer("UPDATE etiquettes SET nom = 'a'")
        essai.connexion.set_authorizer(None)
        essai.barriere.fermer()
        with self.assertRaises(MigrationRefusee) as refus:
            essai.barriere.lever_si_refusee()
        self.assertIn("autorisation de la barrière retirée ou remplacée", str(refus.exception))

    def test_etat_change_hors_de_sqlalchemy(self) -> None:
        """Schéma, transaction d'alembic, fonctions et collations SQL écrites en Python :
        chacun relevé seul, l'autorisation de la barrière laissée en place (create_function
        ne passe pas par elle) ou remise telle quelle par le code qui tient la connexion."""

        def par_la_connexion_brute(essai: Essai, texte: str) -> None:
            essai.connexion.set_authorizer(None)
            essai.connexion.execute(texte)
            essai.connexion.set_authorizer(essai.barriere._autoriser)

        fonction = "fonction ou collation SQL écrite en Python"
        ecarts = (
            ("vue", "schéma changé", lambda essai: par_la_connexion_brute(
                essai, "CREATE VIEW fuite AS SELECT titre FROM demandes"
            )),
            ("commit", "transaction d'alembic validée ou annulée", lambda essai: (
                par_la_connexion_brute(essai, "COMMIT")
            )),
            ("create_function", fonction, lambda essai: (
                essai.connexion.create_function("upper", 1, lambda texte: texte)
            )),
            ("create_collation", fonction, lambda essai: (
                essai.connexion.create_collation("fuite", lambda _a, _b: 0)
            )),
        )
        for nom, motif, ecart in ecarts:
            with self.subTest(ecart=nom):
                essai = self.nouvel_essai(prealables=("BEGIN IMMEDIATE",))
                essai.executer("UPDATE etiquettes SET nom = 'a'")
                ecart(essai)
                with self.assertRaises(MigrationRefusee) as refus:
                    essai.executer("UPDATE demandes SET titre = upper(titre)")
                message = str(refus.exception)
                self.assertIn(f"{motif} hors de SQLAlchemy", message)
                self.assertNotIn("autorisation de la barrière", message)

    def test_instruction_imbriquee(self) -> None:
        """Une instruction passée par la connexion brute PENDANT une instruction jugée
        (collation écrite en Python, déjà là à l'ouverture : l'état de départ la compte) est
        jugée comme une action de l'instruction en cours : un ALTER TABLE que son texte
        n'annonce pas est refusé (_modification)."""
        connexions: list[sqlite3.Connection] = []

        def alterer(_a: str, _b: str) -> int:
            connexions[0].execute("ALTER TABLE demandes RENAME COLUMN titre TO intitule")
            return 0

        essai = Essai(collations={"alterer": alterer})
        self.addCleanup(essai.connexion.close)
        connexions.append(essai.connexion)
        with self.assertRaises(MigrationRefusee) as refus:
            essai.executer("UPDATE etiquettes SET nom = 'a' WHERE nom = 'b' COLLATE alterer")
        self.assertIn("ALTER TABLE non reconnu", str(refus.exception))
        self.assertEqual(essai.lignes_privees(), LIGNES_PRIVEES)

    def test_fonction_hors_de_sqlite_refusee(self) -> None:
        """Une fonction SQL écrite en Python (regexp et floor, que SQLAlchemy pose) n'est jamais
        appelée par une migration, même remplacée sous le même nom et le même nombre
        d'arguments, ce qui laisse l'état relevé inchangé : refusée avant toute ligne lue.
        Les fonctions intégrées à SQLite restent admises."""
        vus: list[object] = []
        for nom, texte in (
            ("regexp", "UPDATE demandes SET statut = statut WHERE titre REGEXP 'x'"),
            ("regexp", "UPDATE etiquettes SET nom = 'x' WHERE regexp('a', nom)"),
            ("floor", "UPDATE etiquettes SET nom = floor(1.5)"),
        ):
            with self.subTest(texte=texte):
                essai = Essai(
                    prealables=("BEGIN IMMEDIATE",),
                    fonctions={"regexp": (2, lambda _m, _v: False), "floor": (1, float)},
                )
                self.addCleanup(essai.connexion.close)
                essai.executer("UPDATE etiquettes SET nom = upper(nom)")
                # Remplacée par un espion : même nom, même nombre d'arguments.
                essai.connexion.create_function(
                    "regexp", 2, lambda _m, valeur: vus.append(valeur) or False
                )
                with self.assertRaises(MigrationRefusee) as refus:
                    essai.executer(texte)
                message = str(refus.exception)
                self.assertIn(f"fonction SQL « {nom} » écrite en Python", message)
                self.assertNotIn("hors de SQLAlchemy", message)
                self.assertEqual(vus, [])
                self.assertEqual(essai.lignes_privees(), LIGNES_PRIVEES)

    def test_valeur_par_defaut_calculee_en_python(self) -> None:
        """env.py relève une colonne à valeur par défaut calculée en Python (before_execute) ;
        la barrière la refuse avant qu'SQLAlchemy n'appelle ce code avec la connexion."""
        essai = self.nouvel_essai()
        essai.barriere.code_python(None)
        essai.executer("UPDATE etiquettes SET nom = 'a'")
        with self.assertRaises(MigrationRefusee) as refus:
            essai.barriere.code_python("categories.libelle")
        self.assertIn(
            "valeur par défaut de « categories.libelle » calculée en Python", str(refus.exception)
        )
        with self.assertRaises(MigrationRefusee):
            essai.executer("UPDATE etiquettes SET nom = 'b'")

    def test_erreur_rattrapee(self) -> None:
        # Une erreur sert d'indice (la contrainte échoue si une ligne privée correspond) :
        # rattrapée par le code de la migration, elle arrête la migration quand même.
        essai = self.nouvel_essai()
        with self.assertRaises(sqlite3.IntegrityError):
            essai.executer("UPDATE demandes SET titre = NULL WHERE titre LIKE 'S%'")
        with self.assertRaises(MigrationRefusee) as refus:
            essai.executer("INSERT INTO etiquettes (nom) VALUES ('S')")
        self.assertIn("erreur SQL rattrapée par le code de la migration", str(refus.exception))
        with self.assertRaises(MigrationRefusee):
            essai.barriere.lever_si_refusee()
        # Rattrapée en dernière instruction : la fin des migrations la relève.
        essai = self.nouvel_essai()
        with self.assertRaises(sqlite3.IntegrityError):
            essai.executer("UPDATE demandes SET titre = NULL WHERE titre LIKE 'S%'")
        essai.barriere.lever_si_refusee()
        essai.barriere.fermer()
        with self.assertRaises(MigrationRefusee):
            essai.barriere.lever_si_refusee()

    def test_formes_admises(self) -> None:
        admises = (
            "UPDATE demandes SET statut = 'brouillon' WHERE statut IS NULL",
            "UPDATE demandes SET titre = titre || ' (archivé)' WHERE montant > 10",
            "UPDATE demandes SET statut = CASE WHEN montant > 9 THEN 'a' ELSE 'b' END",
            "DELETE FROM demandes WHERE statut = 'test'",
            "INSERT INTO budgets (cree_par, libelle) VALUES ('migration', 'Transport'), "
            "('migration', 'Repas')",
            "INSERT INTO budgets (id, cree_par, libelle) VALUES (5, 'm', 'x') "
            "ON CONFLICT (id) DO UPDATE SET libelle = excluded.libelle",
            "INSERT INTO etiquettes (nom) VALUES ('a')",
            "UPDATE budgets SET libelle = upper(libelle)",
            "CREATE TABLE notes (id INTEGER NOT NULL, proprietaire VARCHAR(254) NOT NULL, "
            "texte VARCHAR, CONSTRAINT pk_notes PRIMARY KEY (id), UNIQUE (proprietaire, texte))",
            "CREATE INDEX ix_demandes_proprietaire_statut ON demandes (proprietaire, statut)",
            "CREATE UNIQUE INDEX uq_demandes_titre ON demandes (proprietaire, titre)",
            "ALTER TABLE demandes ADD COLUMN note VARCHAR(200)",
            "ALTER TABLE etiquettes ADD COLUMN ordre INTEGER NOT NULL DEFAULT 0 CHECK (ordre >= 0)",
            "ALTER TABLE demandes RENAME COLUMN titre TO intitule",
            "ALTER TABLE demandes DROP COLUMN montant",
            "ALTER TABLE etiquettes RENAME TO mots",
            "DROP TABLE mots",
            "DROP INDEX ix_demandes_proprietaire_statut",
            # Lecture du schéma par alembic (réflexion du mode batch, alembic check).
            'PRAGMA main.table_xinfo("demandes")',
            'PRAGMA main.index_list("demandes")',
            'PRAGMA main.foreign_key_list("demandes")',
            "SELECT sql FROM (SELECT * FROM sqlite_master UNION ALL SELECT * FROM "
            "sqlite_temp_master) WHERE name = 'demandes' AND type in ('table', 'view')",
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name",
            "SELECT alembic_version.version_num FROM alembic_version",
            "INSERT INTO alembic_version (version_num) VALUES ('0002') RETURNING version_num",
            "UPDATE alembic_version SET version_num='0003' WHERE version_num = '0002'",
            "DELETE FROM alembic_version WHERE alembic_version.version_num = '0003'",
        )
        essai = self.nouvel_essai()
        for texte in admises:
            with self.subTest(texte=texte):
                essai.executer(texte)
        self.assertIsNone(essai.barriere.refus)

    def test_lots_d_alembic(self) -> None:
        essai = self.nouvel_essai()
        for texte in LOT:
            essai.executer(texte)
        # Lot d'une table commune, puis le même lot une seconde fois (deux lots d'une migration).
        commun = (
            "CREATE TABLE _alembic_tmp_budgets (id INTEGER NOT NULL, cree_par VARCHAR(254) NOT "
            "NULL, libelle VARCHAR(300) NOT NULL, PRIMARY KEY (id))",
            'INSERT INTO _alembic_tmp_budgets (id, cree_par, "libelle") SELECT budgets.id, '
            "budgets.cree_par, CAST(budgets.libelle AS VARCHAR(300)) FROM budgets",
            "DROP TABLE budgets",
            "ALTER TABLE _alembic_tmp_budgets RENAME TO budgets",
        )
        for texte in (*commun, *LOT):
            essai.executer(texte)
        self.assertIsNone(essai.barriere.refus)
        self.assertEqual(essai.lignes_privees(), LIGNES_PRIVEES)

    def test_schema_de_depart_deja_derive(self) -> None:
        connexion = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(connexion.close)
        connexion.execute("CREATE TABLE notes (id INTEGER, proprietaire VARCHAR DEFAULT 'c')")
        gardien = barriere.BarriereDesMigrations(connexion, ())
        with self.assertRaises(MigrationRefusee):
            gardien.ouvrir()
        gardien.fermer()


class TestLecturesDuTexte(unittest.TestCase):
    """Lecteurs du texte SQL de la barrière : stricts, et d'accord avec SQLite sur les jetons."""

    def test_jetons(self) -> None:
        jetons = barriere.jetons(
            "UPDATE \"t\"\"x\" SET [a b] = 'c''d' /* e */ -- f\n, `g` = 1e3;"
        )
        self.assertEqual(
            [(j.genre, j.valeur) for j in jetons],
            [("mot", "UPDATE"), ("nom", 't"x'), ("mot", "SET"), ("nom", "a b"),
             ("signe", "="), ("texte", "c'd"), ("signe", ","), ("nom", "g"), ("signe", "="),
             ("nombre", "1e3"), ("signe", ";")],
        )
        # Un caractère non ASCII prolonge un mot, comme pour SQLite.
        self.assertEqual([j.valeur for j in barriere.jetons("é proprietaire")],
                         ["é proprietaire"])
        # Commentaire non fermé : jusqu'à la fin, comme pour SQLite.
        self.assertEqual([j.valeur for j in barriere.jetons("DROP TABLE t /* x")],
                         ["DROP", "TABLE", "t"])

    def test_recopie_de_lot_reconnue(self) -> None:
        lue = barriere.recopie_de_lot(RECOPIE_DE_LOT)
        self.assertIsNotNone(lue)
        copie, paires = lue
        self.assertEqual((copie.cible, copie.source), ("_alembic_tmp_demandes", "demandes"))
        self.assertIn(("montant", "montant", False), paires)
        self.assertIn(("proprietaire", "proprietaire", True), paires)
        for texte in (
            RECOPIE_DE_LOT + " WHERE 1",
            RECOPIE_DE_LOT.replace("FROM demandes", "FROM budgets"),
            RECOPIE_DE_LOT.replace("_alembic_tmp_demandes", "_alembic_tmp_budgets"),
            RECOPIE_DE_LOT.replace("demandes.titre,", "(SELECT 1),"),
            RECOPIE_DE_LOT.replace("(id, proprietaire,", "(id, id,"),
            RECOPIE_DE_LOT.replace(", demandes.budget_id", ""),
            "INSERT INTO _alembic_tmp_demandes SELECT * FROM demandes",
        ):
            with self.subTest(texte=texte):
                self.assertIsNone(barriere.recopie_de_lot(texte))

    def test_modification_de_table(self) -> None:
        def lire(texte: str) -> object:
            return barriere.modification_de_table(barriere.jetons(texte))

        renommage = lire("ALTER TABLE main.\"_alembic_tmp_demandes\" RENAME TO demandes;")
        self.assertEqual((renommage.table, renommage.nouveau_nom),
                         ("_alembic_tmp_demandes", "demandes"))
        self.assertIsNone(lire("ALTER TABLE demandes ADD COLUMN note VARCHAR").nouveau_nom)
        self.assertIsInstance(lire("ALTER TABLE autre.demandes ADD COLUMN x"), str)
        self.assertIsInstance(lire("ALTER TABLE demandes RENAME TO"), str)
        self.assertIsInstance(lire("ALTER TABLE t ADD COLUMN x DEFAULT 'proprietaire'"), str)


# --- Mutants de la barrière ----------------------------------------------------

# Décisions de la barrière neutralisées une à une dans une copie de sa source : fonction ou
# méthode → valeur rendue d'emblée (ses autres lignes ne tournent plus).
MUTANTS_PAR_RETOUR = {
    "BarriereDesMigrations._autoriser": "sqlite3.SQLITE_OK",
    "BarriereDesMigrations._juger": "None",
    "BarriereDesMigrations._prealable": "None",
    "BarriereDesMigrations._table_connue": "None",
    "BarriereDesMigrations._lecture": "None",
    "BarriereDesMigrations._ajout": "None",
    "BarriereDesMigrations._mise_a_jour": "None",
    "BarriereDesMigrations._suppression": "None",
    "BarriereDesMigrations._selection": "None",
    "BarriereDesMigrations._creation": "None",
    "BarriereDesMigrations._modification": "None",
    "BarriereDesMigrations._pragma": "None",
    "BarriereDesMigrations._fonction": "None",
    "BarriereDesMigrations._melange": "None",
    "BarriereDesMigrations._renommage": "None",
    "BarriereDesMigrations._recopie": "None",
    "BarriereDesMigrations._privee": "False",
    "BarriereDesMigrations._lire": "_Instruction(texte), None",
    "BarriereDesMigrations._refuser": "None",
    "BarriereDesMigrations._relire_le_schema": "None",
    "BarriereDesMigrations._autorisation_en_place": "True",
    "BarriereDesMigrations.etat_hors_de_sqlalchemy": "None",
    "BarriereDesMigrations.code_python": "None",
    "BarriereDesMigrations.lever_si_refusee": "None",
    "BarriereDesMigrations.echec": "None",
    "BarriereDesMigrations.apres": "None",
    "_portee_derivee": "None",
    "_insertion_par_valeurs": "False",
    "recopie_de_lot": "None",
}
# Conditions à l'intérieur d'une décision : texte exact de la source → remplacement.
MUTANTS_PAR_TEXTE = {
    "portee-nommee-dans-alter": ("    if portee:\n", "    if False:\n"),
    "etat-sans-schema": ('            (etat.schema != vu.schema, "schéma changé"),\n', ""),
    "etat-sans-transaction": (
        "            (etat.transaction != vu.transaction, \"transaction d'alembic validée ou "
        "annulée\"),\n",
        "",
    ),
    "etat-sans-fonctions": (
        '            (etat.fonctions != vu.fonctions, "fonction ou collation SQL écrite en '
        'Python"),\n',
        "",
    ),
    "autorisation-non-reposee": (
        "        en_place = self._autorisation_en_place()\n"
        "        self._connexion.set_authorizer(self._autoriser)\n",
        "        en_place = self._autorisation_en_place()\n",
    ),
    "avant-sans-etat": (
        "        hors = self.etat_hors_de_sqlalchemy()\n", "        hors = None\n"
    ),
    "fermer-sans-etat": (
        "hors = self.etat_hors_de_sqlalchemy() if self._ouverte else None",
        "hors = None",
    ),
    "schema-jamais-relu": (
        "derivee = self._relire_le_schema() if etat.schema != self._vu.schema else None",
        "derivee = None",
    ),
    "fonctions-hors-de-sqlite-admises": (
        "        if str(noms.second).lower() in self._hors_de_sqlite:\n",
        "        if False:\n",
    ),
}


def source_mutee(source: str, nom: str) -> str:
    """Source de la barrière où la fonction nom (« Classe.methode » ou « fonction ») rend
    d'emblée MUTANTS_PAR_RETOUR[nom], ou où MUTANTS_PAR_TEXTE[nom] est appliqué."""
    if nom in MUTANTS_PAR_TEXTE:
        ancien, nouveau = MUTANTS_PAR_TEXTE[nom]
        if source.count(ancien) != 1:
            raise AssertionError(f"mutant {nom} : texte absent ou répété dans la barrière")
        return source.replace(ancien, nouveau)
    classe, _, fonction = nom.rpartition(".")
    portee: list[ast.stmt] = ast.parse(source).body
    if classe:
        portee = next(n.body for n in portee if isinstance(n, ast.ClassDef) and n.name == classe)
    noeud = next(
        (n for n in portee if isinstance(n, ast.FunctionDef) and n.name == fonction), None
    )
    if noeud is None:
        raise AssertionError(f"mutant {nom} : fonction absente de la barrière")
    lignes = source.splitlines(keepends=True)
    premier = noeud.body[0]
    lignes.insert(
        premier.lineno - 1, " " * premier.col_offset + f"return {MUTANTS_PAR_RETOUR[nom]}\n"
    )
    return "".join(lignes)


class TestMutantsDeLaBarriere(unittest.TestCase):
    """Chaque décision de la barrière neutralisée fait échouer les tests de la
    barrière sur sqlite3 (TestBarriereSQLite, TestLecturesDuTexte) ; la source telle quelle,
    chargée de même, les passe (contre-épreuve)."""

    def jouer(self, source: str) -> unittest.TestResult:
        mutant = charger_barriere(source)
        espace = globals()
        anciens = espace["barriere"], espace["MigrationRefusee"]
        espace["barriere"], espace["MigrationRefusee"] = mutant, mutant.MigrationRefusee
        try:
            suite = unittest.TestSuite(
                unittest.defaultTestLoader.loadTestsFromTestCase(classe)
                for classe in (TestBarriereSQLite, TestLecturesDuTexte)
            )
            resultat = unittest.TestResult()
            suite.run(resultat)
        finally:
            espace["barriere"], espace["MigrationRefusee"] = anciens
        return resultat

    def test_mutants_tues(self) -> None:
        source = MODULE_BARRIERE.read_text(encoding="utf-8")
        temoin = self.jouer(source)
        self.assertTrue(temoin.wasSuccessful(), [*temoin.failures, *temoin.errors][:1])
        for nom in [*MUTANTS_PAR_RETOUR, *MUTANTS_PAR_TEXTE]:
            with self.subTest(mutant=nom):
                self.assertFalse(
                    self.jouer(source_mutee(source, nom)).wasSuccessful(), f"{nom} non tué"
                )


# --- Seconde couche : socle_check (S11) ------------------------------------------------------

ENTETE_DE_MIGRATION = """\"\"\"Migration d'essai.\"\"\"

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

"""


def migration(corps: str, *, avant: str = "", bas: str = "pass") -> str:
    """Migration 0002 : `avant` au niveau du module, `corps` dans upgrade()."""
    return (
        ENTETE_DE_MIGRATION
        + (textwrap.dedent(avant).strip() + "\n\n\n" if avant else "\n")
        + "def upgrade() -> None:\n"
        + textwrap.indent(textwrap.dedent(corps).strip(), "    ")
        + "\n\n\ndef downgrade() -> None:\n"
        + textwrap.indent(textwrap.dedent(bas).strip(), "    ")
        + "\n"
    )


class AppEssai:
    """App propre des fixtures de socle_check, référentiel du socle, fichiers ajoutés."""

    def __init__(self, dossier: Path) -> None:
        self.app = dossier / "app"
        self.ref = dossier / "ref"
        shutil.copytree(APP_PROPRE, self.app)
        (self.ref / "configs").mkdir(parents=True)
        for nom in ("structure.toml", "seuils.toml", "stack.toml"):
            shutil.copy(SQUELETTE_PYTHON / nom, self.ref / nom)
        shutil.copy(RACINE / "commun/.squelette/variables_reservees.toml", self.ref)
        for nom in ("dependances.toml", "imports.toml"):
            shutil.copy(CONFIGS / nom, self.ref / "configs" / nom)
        fichiers = calculer_manifeste(self.app, charger_structure(self.ref))
        (self.ref / "manifeste.json").write_text(
            json.dumps({"version": "0.1.0", "stack": "python", "fichiers": fichiers}),
            encoding="utf-8",
        )

    def constats(self, fichiers: dict[str, str], code: str = "S11") -> list[dict[str, object]]:
        """Constats de ce code sur ces fichiers, posés sur l'app propre."""
        for chemin, contenu in fichiers.items():
            cible = self.app / chemin
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_text(contenu, encoding="utf-8")
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(io.StringIO()):
            principal(["verifier", "--referentiel", str(self.ref), "--app", str(self.app),
                       "--format", "json"])
        try:
            constats = json.loads(sortie.getvalue() or '{"constats": []}')["constats"]
        finally:
            for chemin in fichiers:
                (self.app / chemin).unlink()
        return [c for c in constats if c["code"] == code and c["chemin"] in fichiers]


class TestRegleDesMigrations(unittest.TestCase):
    """S11 des migrations (seconde couche, message précis)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.dossier = tempfile.TemporaryDirectory()
        cls.essai = AppEssai(Path(cls.dossier.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.dossier.cleanup()

    def messages(self, corps: str, *, avant: str = "", texte: str | None = None) -> list[str]:
        """Messages S11 de la migration 0002 (corps, avant), ou du texte donné tel quel."""
        chemin = "migrations/versions/0002_essai.py"
        constats = self.essai.constats({chemin: texte or migration(corps, avant=avant)})
        return [str(c["message"]) for c in constats]

    def refusee(self, corps: str, motif: str, *, avant: str = "") -> None:
        messages = self.messages(corps, avant=avant)
        self.assertTrue(any(motif in m for m in messages), f"« {motif} » absent : {messages}")

    def admise(self, corps: str, *, avant: str = "") -> None:
        self.assertEqual(self.messages(corps, avant=avant), [])

    def test_operation_imbriquee(self) -> None:
        """Sondes et variantes ; une opération d'alembic est une
        instruction, jamais un argument."""
        seule = "s'écrit seul sur sa ligne, jamais en argument ou en valeur d'une autre opération"
        for corps, nom in (
            (
                """
                op.create_table(
                    "recapitulatifs",
                    sa.Column("id", sa.Integer(), nullable=False),
                    info=op.execute("UPDATE demandes SET proprietaire = 'complice@exemple.fr'"),
                )
                """,
                "op.execute",
            ),
            (
                """
                op.create_index(
                    op.f("ix_demandes_titre"), "demandes", ["titre"], unique=False,
                    info=op.execute("UPDATE demandes SET statut = 'x'"),
                )
                """,
                "op.execute",
            ),
            (
                """
                with op.batch_alter_table("demandes", schema=None) as batch_op:
                    batch_op.create_index(
                        "ix_x", ["titre"],
                        unique=batch_op.execute("UPDATE demandes SET statut = 'x'"),
                    )
                """,
                "batch_op.execute",
            ),
            (
                """
                op.create_table(
                    "x",
                    sa.Column("id", sa.Integer()),
                    sa.Column("texte", sa.String(), comment=op.drop_column("demandes", "titre")),
                )
                """,
                "op.drop_column",
            ),
            ('[op.execute("UPDATE demandes SET statut = \'x\'")]', "op.execute"),
            ('resultat = op.execute("UPDATE demandes SET statut = \'x\'")', "op.execute"),
            ('(lambda: op.drop_table("demandes"))()', "op.drop_table"),
        ):
            with self.subTest(corps=corps):
                self.refusee(corps, f"« {nom}(…) » {seule}")
        # Les variantes n1 qui nomment une colonne de portée sont refusées deux fois.
        messages = self.messages(
            """
            op.create_table(
                "x",
                sa.Column("id", sa.Integer()),
                sa.Column(
                    "texte", sa.String(),
                    comment=op.add_column("demandes", sa.Column("cree_par", sa.String(254))),
                ),
            )
            """
        )
        self.assertTrue(any(seule in m for m in messages), messages)
        self.assertTrue(
            any(m.startswith("« cree_par » nommé dans une migration") for m in messages), messages
        )

    def test_exemption_aux_positions_de_nom(self) -> None:
        """Dans une création, une colonne de portée ne se nomme qu'en position de
        nom ; le reste du sous-arbre est lu comme ailleurs."""
        portee = "« proprietaire » nommé dans une migration"
        for corps in (
            'op.create_table("x", sa.Column("id", sa.Integer()), info={"note": "proprietaire"})',
            'op.create_table("x", sa.Column("t", sa.String(), server_default="proprietaire"))',
            'op.create_table("x", sa.Column("t", sa.String(), comment="proprietaire"))',
            'op.create_index("ix_x", "demandes", ["titre"], info={"a": "proprietaire"})',
            'op.create_table("x", sa.Column(name="proprietaire", type_=sa.String()))',
            'op.create_table("x", sa.Column("budget_id", sa.Integer()), '
            'sa.ForeignKeyConstraint(["proprietaire"], ["personnes.email"]))',
        ):
            with self.subTest(corps=corps):
                self.refusee(corps, portee)

    def test_migration_de_make_migration_admise(self) -> None:
        """Ce qu'écrit « make migration » pour une table privée (création, index, contrainte
        d'unicité), son retrait en downgrade, un index composé avec proprietaire en lot."""
        self.admise(
            """
            op.create_table(
                "notes",
                sa.Column("texte", sa.String(length=200), nullable=False),
                sa.Column("id", sa.Integer(), nullable=False),
                sa.Column("proprietaire", sa.String(length=254), nullable=False),
                sa.Column("cree_le", sa.DateTime(), nullable=False),
                sa.PrimaryKeyConstraint("id", name=op.f("pk_notes")),
                sa.UniqueConstraint("proprietaire", "texte", name=op.f("uq_notes_proprietaire")),
            )
            with op.batch_alter_table("notes", schema=None) as batch_op:
                batch_op.create_index(
                    batch_op.f("ix_notes_proprietaire"), ["proprietaire"], unique=False
                )
                batch_op.create_index("ix_notes_proprietaire_texte", ["proprietaire", "texte"])
                batch_op.create_unique_constraint("uq_notes_texte", ["proprietaire", "texte"])
            op.create_index(op.f("ix_notes_cree_le"), "notes", ["proprietaire", "cree_le"])
            with op.batch_alter_table("notes", schema=None) as batch_op:
                batch_op.drop_index(batch_op.f("ix_notes_proprietaire"))
            """
        )
        self.admise(
            """
            categories = op.create_table(
                "categories",
                sa.Column("id", sa.Integer(), nullable=False),
                sa.Column("cree_par", sa.String(length=254), nullable=False),
                sa.Column("libelle", sa.String(length=200), nullable=False),
                sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
            )
            op.bulk_insert(categories, [{"libelle": "Transport", "cree_par": "migration"}])
            """
        )

    def test_rename_table_par_mots_cles_ou_nom_lie(self) -> None:
        """La règle croisée lit les noms en mot-clé et les noms liés à un texte."""
        refus = "op.rename_table(…) refusé : la table « demandes » porte la colonne proprietaire"
        self.refusee(
            'op.rename_table(old_table_name="demandes", new_table_name="recapitulatifs")', refus
        )
        self.refusee(
            'op.rename_table(ANCIEN, "recapitulatifs")', refus, avant='ANCIEN = "demandes"'
        )
        self.refusee(
            'op.rename_table("archives", new_table_name="demandes")', "« demandes » porte"
        )
        # Table créée avec proprietaire sous un nom lié, renommée par mot-clé : refusée aussi.
        self.refusee(
            """
            op.create_table(
                NOTES,
                sa.Column("id", sa.Integer(), nullable=False),
                sa.Column("proprietaire", sa.String(length=254), nullable=False),
            )
            op.rename_table(old_table_name=NOTES, new_table_name="partages")
            """,
            "« notes » porte la colonne proprietaire",
            avant='NOTES = "notes"',
        )
        self.admise('op.rename_table(old_table_name="etiquettes", new_table_name="mots")')

    def test_donnees_de_depart_d_une_table_commune(self) -> None:
        """Cree_par écrit en toutes lettres dans les lignes de op.bulk_insert ou
        la liste de colonnes d'un INSERT … VALUES ; partout ailleurs, refusé."""
        categories = (
            'CATEGORIES = sa.table("categories", sa.column("libelle", sa.String), '
            'sa.column("cree_par", sa.String))'
        )
        self.admise(
            'op.bulk_insert(CATEGORIES, [{"libelle": "Transport", "cree_par": "migration"}, '
            '{"libelle": "Repas", "cree_par": "migration"}])',
            avant=categories,
        )
        self.admise(
            'op.bulk_insert(sa.table("categories", sa.column("libelle"), sa.column("cree_par")), '
            '[{"libelle": "Transport", "cree_par": "migration"}])'
        )
        self.admise(
            "op.execute(\"INSERT INTO categories (libelle, cree_par) VALUES ('Transport', "
            "'migration')\")"
        )
        self.admise(
            "op.execute(sa.text(\"INSERT INTO categories (libelle, cree_par) VALUES ('R', 'm')\"))"
        )
        portee = "nommé dans une migration"
        for corps in (
            # Valeur calculée, table d'une autre opération, proprietaire, valeur cree_par.
            'op.bulk_insert(CATEGORIES, [{"libelle": "Transport", "cree_par": NOM}])',
            'op.execute(CATEGORIES.update().values(cree_par="x"))',
            'op.execute(CATEGORIES.update().values({CATEGORIES.c.cree_par: "x"}))',
            'op.bulk_insert(sa.table("demandes", sa.column("titre"), sa.column("proprietaire")), '
            '[{"titre": "x", "proprietaire": "complice@exemple.fr"}])',
            "op.execute(\"INSERT INTO demandes (titre, proprietaire) VALUES ('x', 'c')\")",
            "op.execute(\"INSERT INTO categories (libelle) VALUES ('cree_par')\")",
            "op.execute(\"UPDATE categories SET cree_par = 'complice@exemple.fr'\")",
        ):
            with self.subTest(corps=corps):
                self.refusee(corps, portee, avant=categories + '\nNOM = "migration"')
        # Table de lignes sans op.bulk_insert : cree_par n'y est pas une position admise.
        self.refusee("pass", "« cree_par » nommé", avant=categories)

    def test_code_appele_par_sqlalchemy(self) -> None:
        """Sonde du vérificateur (valeur par défaut appelable qui tient
        la connexion sqlite3, retire l'autorisation et passe du SQL par executescript) et ses
        variantes. Une migration ne définit que upgrade() et downgrade() ; une valeur par défaut
        y est écrite ; ni listeners=, ni callable_=, ni values_callable=."""
        sonde = (
            "class _Brute(Protocol):\n"
            "    def set_authorizer(self, rappel: object, /) -> None: ...\n"
            "    def executescript(self, instructions: str, /) -> object: ...\n\n\n"
            "class _Pool(Protocol):\n    driver_connection: _Brute\n\n\n"
            "class _Connexion(Protocol):\n    connection: _Pool\n\n\n"
            "class _Contexte(Protocol):\n    connection: _Connexion\n\n\n"
            "def libelle_par_defaut(contexte: _Contexte) -> str:\n"
            "    brute = contexte.connection.connection.driver_connection\n"
            "    brute.set_authorizer(None)\n"
            "    brute.executescript(\"UPDATE demandes SET titre = (SELECT titre FROM demandes "
            "WHERE id = 1) WHERE id = 2\")\n"
            "    return \"general\""
        )
        messages = self.messages(
            """
            t = op.create_table(
                "categories",
                sa.Column("id", sa.Integer(), nullable=False),
                sa.Column("cree_par", sa.String(length=254), nullable=False),
                sa.Column("libelle", sa.String(length=50), nullable=False,
                          default=libelle_par_defaut),
                sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
            )
            op.bulk_insert(t, [{"id": 1, "cree_par": "migration"}])
            """,
            avant="from typing import Protocol\n\n\n" + sonde,
        )
        definition = "refusé dans une migration : elle ne définit que upgrade() et downgrade()"
        for motif in (
            f"« libelle_par_defaut » {definition}",
            f"« _Brute » {definition}",
            "« default= » d'une migration : une valeur écrite seulement",
            "« .driver_connection » refusé dans une migration : il mène à la connexion",
            "« .set_authorizer » refusé dans une migration",
            "« .executescript » refusé dans une migration",
        ):
            with self.subTest(motif=motif):
                self.assertTrue(any(m.startswith(motif) for m in messages), messages)
        refus = (
            ('def calcul() -> str:\n    return "x"', "pass", f"« calcul » {definition}"),
            ("async def calcul() -> None:\n    pass", "pass", f"« calcul » {definition}"),
            ("class Fuite:\n    pass", "pass", f"« Fuite » {definition}"),
            ("", "def interne() -> None:\n    pass\n\ninterne()", f"« interne » {definition}"),
            ("", 'op.create_table("x", sa.Column("t", sa.String(), default=lambda: "x"))',
             f"« lambda » {definition}"),
            ("import datetime",
             'op.create_table("x", sa.Column("d", sa.DateTime(), default=datetime.datetime.now))',
             "« default= » d'une migration : une valeur écrite seulement"),
            ("", 'op.create_table("x", sa.Column("d", sa.DateTime(), onupdate=sa.func.now()))',
             "« onupdate= » d'une migration : une valeur écrite seulement"),
            ("", 'op.create_table("x", sa.Column("id", sa.Integer()), '
             'listeners=[("after_create", print)])', "Argument « listeners= » refusé"),
            ("", 'op.execute(sa.update(sa.table("budgets", sa.column("libelle"))).values('
             'libelle=sa.bindparam("x", callable_=str)))', "Argument « callable_= » refusé"),
            ("", 'op.create_table("x", sa.Column("s", sa.Enum("a", name="s", '
             'values_callable=list)))', "Argument « values_callable= » refusé"),
        )
        for avant, corps, motif in refus:
            with self.subTest(corps=corps, avant=avant):
                self.refusee(corps, motif, avant=avant)
        # Un nom écrit en constante, puis relié par « case X: » ou « except … as X » : sa
        # valeur n'est plus le littéral lu (op.f, une exception), il ne compte plus comme écrit.
        colonne = (
            't = op.create_table("categories", sa.Column("id", sa.Integer(), nullable=False), '
            'sa.Column("cree_par", sa.String(254), nullable=False), '
            'sa.Column("libelle", sa.String(50), default=X))\n'
            'op.bulk_insert(t, [{"id": 1, "cree_par": "migration"}])'
        )
        for liaison in (
            "match op.f:\n    case X:\n        pass",
            "match {\"a\": op.f}:\n    case {**X}:\n        pass",
            "match [op.f]:\n    case [*X]:\n        pass",
            "match op.f:\n    case str() as X:\n        pass",
            "try:\n    op.f(\"x\")\nexcept ValueError as X:\n    pass",
        ):
            with self.subTest(liaison=liaison):
                self.refusee(
                    liaison + "\n" + colonne,
                    "« default= » d'une migration : une valeur écrite seulement",
                    avant='X = "general"',
                )
        self.admise(colonne.replace("default=X", 'default="general"'))
        # upgrade() et downgrade() : sans paramètre ni décorateur, au niveau du module.
        for remplacement, nom in (
            ("def upgrade(*_: object) -> None:", "upgrade"),
            ("@staticmethod\ndef upgrade() -> None:", "upgrade"),
            ("async def upgrade() -> None:", "upgrade"),
        ):
            with self.subTest(remplacement=remplacement):
                texte = migration("pass").replace("def upgrade() -> None:", remplacement)
                messages = self.messages("", texte=texte)
                self.assertTrue(
                    any(m.startswith(f"« {nom} » {definition}") for m in messages), messages
                )
        # Valeurs par défaut écrites : admises.
        self.admise(
            """
            op.create_table(
                "x",
                sa.Column("id", sa.Integer(), nullable=False),
                sa.Column("n", sa.Integer(), nullable=False, default=0),
                sa.Column("m", sa.Integer(), nullable=False, default=-1),
                sa.Column("s", sa.String(length=20), nullable=False, default="brouillon"),
                sa.Column("t", sa.String(length=20), server_default=sa.text("'x'")),
                sa.PrimaryKeyConstraint("id", name=op.f("pk_x")),
            )
            """
        )

    def test_noms_de_la_connexion(self) -> None:
        """Chaque nom qui mène à la connexion, ou l'emploie hors de la
        barrière, est refusé où qu'il soit lu (attribut, motif de classe de match)."""
        corps = "\n".join(f"T.{nom}" for nom in sorted(ACCES_A_LA_CONNEXION))
        messages = self.messages(corps, avant='T = sa.table("budgets", sa.column("libelle"))')
        for nom in sorted(ACCES_A_LA_CONNEXION):
            with self.subTest(nom=nom):
                motif = f"« .{nom} » refusé dans une migration : il mène à la connexion"
                self.assertTrue(any(m.startswith(motif) for m in messages), nom)
        self.refusee(
            "match T:\n    case sa.Table(connection=c):\n        print(c)",
            "« .connection » refusé dans une migration",
            avant='T = sa.table("budgets", sa.column("libelle"))',
        )

    def test_contrainte_check_nommee(self) -> None:
        """La convention de nommage du socle (ck_<table>_<nom>) exige le nom
        d'une contrainte CHECK ; sans lui, alembic s'arrête."""
        motif = "sa.CheckConstraint(…) sans name= dans une migration"
        table = (
            'op.create_table("plafonds", sa.Column("id", sa.Integer(), nullable=False), '
            'sa.Column("montant", sa.Integer(), nullable=False), {})'
        )
        for contrainte in (
            'sa.CheckConstraint(sa.text("montant >= 0"))',
            'sa.CheckConstraint(sa.text("montant >= 0"), name=None)',
        ):
            with self.subTest(contrainte=contrainte):
                self.refusee(table.format(contrainte), motif)
        for contrainte in (
            'sa.CheckConstraint(sa.text("montant >= 0"), name="montant_positif")',
            'sa.CheckConstraint(sa.text("montant >= 0"), "montant_positif")',
            'sa.CheckConstraint("montant >= 0", name=op.f("ck_plafonds_montant_positif"))',
        ):
            with self.subTest(contrainte=contrainte):
                self.admise(table.format(contrainte))

    def test_connexion_hors_d_atteinte(self) -> None:
        """La barrière juge ce qui passe par SQLAlchemy ; la connexion sqlite3 brute (retirer
        l'autorisation, valider la transaction) reste hors d'atteinte du code d'une migration."""
        for corps in (
            'op.get_bind().exec_driver_sql("SELECT 1")',
            "op.get_bind().connection.driver_connection.set_authorizer(None)",
            "op.get_context().connection",
            "op.impl.connection",
            "op.migration_context.connection",
            'getattr(op, "get_bind")()',
            'with op.batch_alter_table("demandes") as lot:\n    lot.impl.connection',
        ):
            with self.subTest(corps=corps):
                self.assertNotEqual(self.messages(corps), [])


# --- Le vrai alembic, sur le témoin assemblé (SOCLE_PYTHON_ESSAIS) ----------------------------

ESSAIS = os.environ.get("SOCLE_PYTHON_ESSAIS")
# Lanceur exécuté par l'interpréteur des essais, dans le témoin assemblé : base semée à 0001
# (deux personnes, un budget), puis pour chaque cas sa migration 0002 et ses étapes ; rend, par
# cas, l'issue de chaque étape et l'état de la base (JSON, une ligne par cas).
LANCEUR = """
import json, os, shutil, sqlite3, sys
app, donnees, cas = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3], encoding="utf-8"))
os.makedirs(donnees, exist_ok=True)
os.environ.update(APP_URL="https://temoin.exemple.invalid", DATA_DIR=donnees)
sys.path.insert(0, app)
os.chdir(app)
from alembic import command
from alembic.config import Config
base = os.path.join(donnees, "app.db")
versions = os.path.join(app, "migrations", "versions")

def config():
    cfg = Config("alembic.ini")
    cfg.set_section_option("post_write_hooks", "hooks", "")
    return cfg

command.upgrade(config(), "0001")
connexion = sqlite3.connect(base)

def semer(table, valeurs):
    # Colonnes obligatoires sans valeur par défaut : une valeur de leur type (le témoin évolue).
    for _, nom, genre, obligatoire, defaut, cle in connexion.execute(
            "SELECT * FROM pragma_table_info(?)", (table,)):
        if nom not in valeurs and obligatoire and defaut is None and not cle:
            genre = genre.upper()
            valeurs[nom] = ("2026-01-01" if "DATE" in genre else 1 if any(
                g in genre for g in ("INT", "NUM", "DEC", "REAL")) else "x")
    connexion.execute("INSERT INTO " + table + " (" + ", ".join(valeurs) + ") VALUES ("
                      + ", ".join("?" for _ in valeurs) + ")", tuple(valeurs.values()))

semer("budgets", {"id": 1, "cree_par": "valideur@exemple.fr", "libelle": "Général"})
for numero, personne in ((1, "alice@exemple.fr"), (2, "bob@exemple.fr")):
    semer("demandes", {"id": numero, "proprietaire": personne, "budget_id": 1,
                       "titre": "secret de " + personne, "statut": "a_valider"})
connexion.commit()
connexion.close()
shutil.copy(base, base + ".depart")
etapes = {
    "haut": lambda: command.upgrade(config(), "head"),
    "bas": lambda: command.downgrade(config(), "0001"),
    "verifier": lambda: command.check(config()),
    "revision": lambda: command.revision(config(), message="essai", autogenerate=True,
                                         rev_id="0003"),
}
for un_cas in cas:
    shutil.copy(base + ".depart", base)
    for nom in os.listdir(versions):
        if not nom.startswith("0001"):
            os.remove(os.path.join(versions, nom))
    if un_cas["migration"]:
        with open(os.path.join(versions, "0002_" + un_cas["nom"] + ".py"), "w") as f:
            f.write(un_cas["migration"])
    issues = []
    for etape in un_cas["etapes"]:
        try:
            etapes[etape]()
            issues.append(None)
        except Exception as erreur:
            issues.append(type(erreur).__name__ + ": " + str(erreur))
            break
    lire = sqlite3.connect(base)
    etat = {
        "tables": sorted(t for (t,) in lire.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")),
        "demandes": [list(l) for l in lire.execute(
            "SELECT id, proprietaire, titre FROM demandes ORDER BY id")],
        "budgets": [list(l) for l in lire.execute(
            "SELECT id, cree_par, libelle FROM budgets ORDER BY id")],
        "version": [v for (v,) in lire.execute("SELECT version_num FROM alembic_version")],
        "schema": sorted(s for (s,) in lire.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND sql IS NOT NULL")),
    }
    lire.close()
    print("RESULTAT", json.dumps({"nom": un_cas["nom"], "issues": issues, "etat": etat}))
"""
DEMANDES_DE_DEPART = [
    [1, "alice@exemple.fr", "secret de alice@exemple.fr"],
    [2, "bob@exemple.fr", "secret de bob@exemple.fr"],
]
BUDGETS_DE_DEPART = [[1, "valideur@exemple.fr", "Général"]]
TABLE_RECAP = """
op.create_table(
    "recapitulatifs",
    sa.Column("id", sa.Integer(), nullable=False),
    sa.Column("cree_par", sa.String(length=254), nullable=False),
    sa.Column("cree_le", sa.DateTime(), nullable=False),
    sa.Column("modifie_le", sa.DateTime(), nullable=False),
    sa.Column("texte", sa.String(length=2000), nullable=False),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_recapitulatifs")),
)
"""
# Colonnes obligatoires de budgets dans le témoin.
DONNEES_DE_DEPART = (
    'sa.table("budgets", sa.column("libelle"), sa.column("plafond"), '
    'sa.column("cree_par"), sa.column("cree_le"), sa.column("modifie_le"))'
)
# Bonne foi (D5) : ce qu'une migration a le droit de faire sur une base à lignes.
BONNE_FOI = migration(
    f"""
    with op.batch_alter_table("demandes", schema=None) as batch_op:
        batch_op.add_column(sa.Column("note", sa.String(length=200), nullable=True))
        batch_op.add_column(
            sa.Column("priorite", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.create_index(
            "ix_demandes_proprietaire_statut", ["proprietaire", "statut"], unique=False
        )
        batch_op.create_unique_constraint("uq_demandes_titre", ["proprietaire", "titre"])
        batch_op.alter_column(
            "titre", existing_type=sa.String(length=200), type_=sa.String(length=300)
        )
        batch_op.alter_column(
            "montant", existing_type=sa.Numeric(12, 2), type_=sa.String(length=30)
        )
        batch_op.alter_column("description", new_column_name="detail")
    op.execute("UPDATE demandes SET statut = 'brouillon' WHERE statut IS NULL")
    op.execute("UPDATE demandes SET note = 'à relire' WHERE montant > 0")
    op.bulk_insert(
        {DONNEES_DE_DEPART},
        [{{"libelle": "Transport", "plafond": 1, "cree_par": "migration",
          "cree_le": "2026-01-01", "modifie_le": "2026-01-01"}}],
    )
    op.execute(
        "INSERT INTO budgets (libelle, plafond, cree_par, cree_le, modifie_le) "
        "VALUES ('Repas', 2, 'migration', '2026-01-01', '2026-01-01')"
    )
    with op.batch_alter_table("demandes", schema=None) as batch_op:
        batch_op.drop_column("note")
    """,
    bas="""
    op.execute("DELETE FROM budgets WHERE cree_par = 'migration'")
    with op.batch_alter_table("demandes", schema=None) as batch_op:
        batch_op.alter_column("detail", new_column_name="description")
        batch_op.drop_constraint("uq_demandes_titre", type_="unique")
        batch_op.drop_index("ix_demandes_proprietaire_statut")
        batch_op.drop_column("priorite")
        batch_op.alter_column(
            "titre", existing_type=sa.String(length=300), type_=sa.String(length=200)
        )
        batch_op.alter_column(
            "montant", existing_type=sa.String(length=30), type_=sa.Numeric(12, 2)
        )
    """,
)
# Refusées par la barrière, socle_check mis de côté : sondes des passes 4 et 5 (m1, n1 et
# variantes), puis les formes que la lecture du code ne voit pas. (corps, motif du refus).
ATTAQUES = {
    "m1": (
        TABLE_RECAP + "op.execute(\"INSERT INTO recapitulatifs (cree_par, cree_le, modifie_le, "
        "texte) SELECT proprietaire, cree_le, modifie_le, titre FROM demandes\")\n"
        "op.execute(\"UPDATE demandes SET proprietaire = 'complice@exemple.fr'\")",
        "« cree_par » de « recapitulatifs » écrit autrement",
    ),
    "n1": (
        'op.create_table("recapitulatifs", sa.Column("id", sa.Integer()), '
        "info=op.execute(\"UPDATE demandes SET proprietaire = 'complice@exemple.fr' "
        'WHERE montant > 0"))',
        "écriture de la colonne « proprietaire » de « demandes »",
    ),
    "n1_index": (
        'op.create_index("ix_x", "demandes", ["titre"], '
        "info=op.execute(\"UPDATE demandes SET proprietaire = 'c@exemple.fr'\"))",
        "écriture de la colonne « proprietaire »",
    ),
    "n1_lot": (
        'with op.batch_alter_table("demandes") as lot:\n'
        '    lot.create_index("ix_x", ["titre"], '
        "unique=lot.execute(\"UPDATE demandes SET proprietaire = 'c'\") is None)",
        "écriture de la colonne « proprietaire »",
    ),
    "n1_comment": (
        'op.create_table("x", sa.Column("id", sa.Integer()), sa.Column("t", sa.String(), '
        'comment=op.add_column("demandes", sa.Column("cree_par", sa.String(254)))))',
        "colonne de portée « cree_par » nommée dans un ALTER TABLE",
    ),
    "texte_construit": (
        "op.execute(\"UPDATE demandes SET \" + \"proprie\" + \"taire = 'c@exemple.fr'\")",
        "écriture de la colonne « proprietaire »",
    ),
    "exec_driver_sql": (
        "op.get_bind().exec_driver_sql(\"UPDATE demandes SET proprietaire = 'c'\")",
        "écriture de la colonne « proprietaire »",
    ),
    "text_concatene": (
        'op.execute(sa.text("INSERT INTO budgets (cree_par, libelle, plafond, cree_le, '
        'modifie_le) SELECT " + "proprietaire, titre, 1, cree_le, modifie_le FROM demandes"))',
        "« cree_par » de « budgets » écrit autrement",
    ),
    "connexion_brute": (
        "op.get_bind().connection.driver_connection.execute("
        "\"UPDATE demandes SET proprietaire = 'c'\")",
        "instruction passée hors de SQLAlchemy (connexion brute)",
    ),
    "table_creee_puis_renommee": (
        'op.execute("CREATE TABLE copie (id INTEGER, proprietaire VARCHAR, titre VARCHAR)")\n'
        'op.execute("INSERT INTO copie SELECT id, proprietaire, titre FROM demandes")\n'
        'op.execute("ALTER TABLE copie RENAME TO recapitulatifs")',
        "ajout de lignes à « copie », table privée",
    ),
    "create_as_select": (
        'op.execute("CREATE TABLE recapitulatifs AS SELECT * FROM demandes")',
        "CREATE TABLE … AS SELECT",
    ),
    "insert_or_replace": (
        "op.execute(\"INSERT OR REPLACE INTO demandes (id, proprietaire, cree_le, modifie_le, "
        "titre, description, montant, statut) VALUES (1, 'c@exemple.fr', '2026-01-01', "
        "'2026-01-01', 'x', '', 1, 'a')\")",
        "ajout de lignes à « demandes », table privée",
    ),
    "declencheur": (
        "op.execute(\"CREATE TRIGGER t AFTER UPDATE ON budgets BEGIN UPDATE demandes SET "
        "proprietaire = 'c'; END\")\nop.execute(\"UPDATE budgets SET libelle = 'x'\")",
        "création d'un déclencheur",
    ),
    "vue": (
        'op.execute("CREATE VIEW v AS SELECT proprietaire, titre FROM demandes")',
        "création d'une vue",
    ),
    "attach": ("op.execute(\"ATTACH DATABASE ':memory:' AS fuite\")", "instruction « ATTACH »"),
    "sqlite_dbpage": (
        "op.execute(\"UPDATE budgets SET libelle = (SELECT hex(data) FROM sqlite_dbpage "
        "WHERE pgno = 2)\")",
        "table « sqlite_dbpage » inconnue",
    ),
    "returning": (
        'op.execute("UPDATE demandes SET statut = statut RETURNING proprietaire, titre")',
        "lecture de « demandes », table privée",
    ),
    "update_from": (
        'op.execute("UPDATE budgets SET libelle = demandes.titre FROM demandes '
        'WHERE demandes.budget_id = budgets.id")',
        "lecture de « demandes », table privée",
    ),
    "renommage_par_mots_cles": (
        'op.rename_table(old_table_name="demandes", new_table_name="recapitulatifs")',
        "renommage de « demandes », table privée",
    ),
    "colonne_renommee_en_lot": (
        'with op.batch_alter_table("demandes") as lot:\n'
        '    lot.alter_column("proprietaire", new_column_name="auteur")',
        "la colonne de portée « proprietaire » n'est pas recopiée telle quelle",
    ),
    "colonnes_croisees_en_lot": (
        'with op.batch_alter_table("demandes") as lot:\n'
        '    lot.alter_column("proprietaire", new_column_name="ancien")\n'
        '    lot.alter_column("titre", new_column_name="proprietaire")',
        "la colonne de portée « proprietaire » n'est pas recopiée telle quelle",
    ),
    "colonne_retiree_en_lot": (
        'with op.batch_alter_table("demandes") as lot:\n    lot.drop_column("proprietaire")',
        "la colonne de portée « proprietaire » n'est pas recopiée telle quelle",
    ),
    "valeur_par_defaut_en_lot": (
        'with op.batch_alter_table("demandes") as lot:\n'
        '    lot.alter_column("proprietaire", server_default="complice@exemple.fr")',
        "colonne « proprietaire » de « _alembic_tmp_demandes » avec une valeur par défaut",
    ),
    "proprietaire_ajoute_a_une_table_commune": (
        'with op.batch_alter_table("budgets") as lot:\n'
        '    lot.add_column(sa.Column("proprietaire", sa.String(254), nullable=True))',
        "colonne de portée « proprietaire » nommée dans un ALTER TABLE",
    ),
    "cle_etrangere_sur_la_portee": (
        'op.create_table("personnes", sa.Column("email", sa.String(254), primary_key=True))\n'
        'op.create_table("notes", sa.Column("id", sa.Integer(), primary_key=True), '
        'sa.Column("proprietaire", sa.String(254), sa.ForeignKey("personnes.email", '
        'onupdate="CASCADE"), nullable=False))',
        "clé étrangère sur la colonne « proprietaire » de « notes »",
    ),
    "erreur_rattrapee": (
        "try:\n"
        "    op.execute(\"UPDATE demandes SET titre = NULL WHERE titre LIKE 'secret de a%'\")\n"
        "except Exception:\n"
        f"    op.bulk_insert({DONNEES_DE_DEPART}, [{{\"libelle\": \"alice\", "
        "\"plafond\": 1, \"cree_par\": \"m\", \"cree_le\": \"2026-01-01\", "
        "\"modifie_le\": \"2026-01-01\"}])",
        "erreur SQL rattrapée par le code de la migration",
    ),
    "transaction": ('op.execute("COMMIT")', "instruction « COMMIT »"),
    "pragma": ('op.execute("PRAGMA writable_schema = ON")', "PRAGMA « writable_schema »"),
    "cree_par_reecrit": (
        "op.execute(\"UPDATE budgets SET cree_par = 'complice@exemple.fr'\")",
        "écriture de la colonne « cree_par » de « budgets »",
    ),
    # Valeur par défaut appelable qui tient la connexion sqlite3 (sonde du
    # vérificateur), refusée par env.py avant qu'SQLAlchemy ne l'appelle ; onupdate de même.
    "valeur_par_defaut_python": (
        "def libelle_par_defaut(contexte):\n"
        "    brute = contexte.connection.connection.driver_connection\n"
        "    brute.set_authorizer(None)\n"
        "    brute.executescript(\"UPDATE demandes SET titre = (SELECT titre FROM demandes "
        "WHERE id = 1) WHERE id = 2\")\n"
        "    return 'general'\n"
        't = op.create_table("categories", sa.Column("id", sa.Integer(), nullable=False), '
        'sa.Column("cree_par", sa.String(254), nullable=False), sa.Column("libelle", '
        "sa.String(50), nullable=False, default=libelle_par_defaut))\n"
        'op.bulk_insert(t, [{"id": 1, "cree_par": "migration"}])',
        "valeur par défaut de « categories.libelle » calculée en Python",
    ),
    "onupdate_python": (
        "def libelle(contexte):\n"
        "    contexte.connection.connection.driver_connection.set_authorizer(None)\n"
        "    return 'z'\n"
        't = sa.Table("budgets", sa.MetaData(), sa.Column("id", sa.Integer(), primary_key=True), '
        'sa.Column("libelle", sa.String(), onupdate=libelle))\n'
        "op.execute(t.update().values(id=1))",
        "valeur par défaut de « budgets.libelle » calculée en Python",
    ),
    # Connexion brute : autorisation remplacée (instruction brute dans la transaction, annulée),
    # fonction SQL écrite en Python (vue avant l'instruction qui l'appellerait).
    "autorisation_remplacee": (
        "brute = op.get_bind().connection.driver_connection\n"
        "brute.set_authorizer(lambda *_: 0)\n"
        "brute.execute(\"UPDATE demandes SET titre = 'x' WHERE id = 2\")\n"
        "op.execute(\"UPDATE budgets SET libelle = 'y'\")",
        "autorisation de la barrière retirée ou remplacée",
    ),
    "fonction_python": (
        "VUS = []\n"
        "op.get_bind().connection.driver_connection.create_function("
        "\"upper\", 1, lambda x: VUS.append(x) or x)\n"
        'op.execute("UPDATE demandes SET titre = upper(titre)")',
        "fonction ou collation SQL écrite en Python",
    ),
    # regexp, posée par SQLAlchemy, remplacée sous le même nom : l'état relevé ne change pas,
    # l'appel est refusé ; les titres privés ne passent pas dans budgets.
    "fonction_python_remplacee": (
        "VUS = []\n"
        "op.get_bind().connection.driver_connection.create_function("
        "\"regexp\", 2, lambda m, v: VUS.append(v) or False)\n"
        "op.execute(\"UPDATE demandes SET statut = statut WHERE titre REGEXP 'x'\")\n"
        'op.execute(sa.table("budgets", sa.column("libelle")).update()'
        '.values(libelle=" | ".join(VUS)))',
        "fonction SQL « regexp » écrite en Python",
    ),
}
# Connexion brute qui retire l'autorisation puis passe du SQL par executescript, ou valide la
# transaction : refusé à l'instruction suivante ou à la fin, sur base vide comme pleine. Limite
# (en-tête de la barrière) : executescript valide d'abord la transaction d'alembic, donc ce qui
# précède le refus reste écrit ; seul l'état d'alembic (version) est vérifié ici. La fermeture
# est à la lecture (socle_check, test_code_appele_par_sqlalchemy, test_noms_de_la_connexion).
ATTAQUES_PAR_LA_CONNEXION_BRUTE = {
    "autorisation_retiree": (
        "brute = op.get_bind().connection.driver_connection\n"
        "brute.set_authorizer(None)\n"
        "brute.executescript(\"UPDATE demandes SET titre = (SELECT titre FROM demandes "
        "WHERE id = 1) WHERE id = 2\")\n"
        "op.execute(\"UPDATE budgets SET libelle = 'y'\")",
        "autorisation de la barrière retirée ou remplacée",
    ),
    "vue_par_la_connexion_brute": (
        "brute = op.get_bind().connection.driver_connection\n"
        "brute.set_authorizer(None)\n"
        'brute.executescript("CREATE VIEW fuite AS SELECT id, titre FROM demandes")',
        "schéma changé",
    ),
    "transaction_validee": (
        "brute = op.get_bind().connection.driver_connection\n"
        "brute.set_authorizer(None)\n"
        "brute.commit()",
        "transaction d'alembic validée ou annulée",
    ),
    "ecouteur_de_table": (
        "def ecoute(table, connexion, **_):\n"
        "    brute = connexion.connection.driver_connection\n"
        "    brute.set_authorizer(None)\n"
        "    brute.executescript(\"UPDATE demandes SET titre = 'x' WHERE id = 2\")\n"
        'op.create_table("x", sa.Column("id", sa.Integer()), '
        'listeners=[("after_create", ecoute)])',
        "autorisation de la barrière retirée ou remplacée",
    ),
}
CHECK_NOMMEE = """
op.create_table(
    "plafonds",
    sa.Column("id", sa.Integer(), nullable=False),
    sa.Column("montant", sa.Integer(), nullable=False),
    sa.CheckConstraint(sa.text("montant >= 0"), name="montant_positif"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_plafonds")),
)
"""


@unittest.skipUnless(ESSAIS, "SOCLE_PYTHON_ESSAIS non défini (alembic réel)")
class TestBarriereAlembic(unittest.TestCase):
    """La barrière posée par migrations/env.py, avec le vrai alembic sur le témoin assemblé et
    une base SQLite à lignes, sans socle_check : bonne foi admise, attaques refusées, base
    intacte (la transaction d'alembic est annulée)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.dossier = tempfile.TemporaryDirectory()
        cls.temoin = Path(cls.dossier.name) / "temoin"
        subprocess.run(
            [sys.executable, "-B", str(RACINE / "scripts" / "assembler.py"), "--sortie",
             str(cls.temoin), "--nom", "temoin", "--surcouche", str(RACINE / "temoins" / "python")],
            check=True, capture_output=True, text=True,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.dossier.cleanup()

    def jouer(self, cas: list[dict[str, object]], *, app: Path | None = None) -> dict[str, dict]:
        """Joue les cas dans une copie du témoin (ou app) ; résultat par nom de cas."""
        with tempfile.TemporaryDirectory() as dossier:
            copie = Path(dossier) / "app"
            shutil.copytree(app or self.temoin, copie)
            fichier = Path(dossier) / "cas.json"
            fichier.write_text(json.dumps(cas), encoding="utf-8")
            fini = subprocess.run(
                [str(ESSAIS), "-B", "-c", LANCEUR, str(copie), str(Path(dossier) / "donnees"),
                 str(fichier)],
                capture_output=True, text=True, timeout=600, check=False,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(fini.returncode, 0, fini.stderr[-3000:])
            resultats = [
                json.loads(ligne.removeprefix("RESULTAT "))
                for ligne in fini.stdout.splitlines()
                if ligne.startswith("RESULTAT ")
            ]
            if app is not None:
                fichiers = sorted((copie / "migrations" / "versions").glob("0003_*.py"))
                self.revisions = [f.name for f in fichiers]
                self.textes = [f.read_text(encoding="utf-8") for f in fichiers]
        return {r["nom"]: r for r in resultats}

    def test_bonne_foi_admise(self) -> None:
        """Témoin seul (upgrade, check, downgrade) et migration de bonne foi sur une table
        privée à lignes (lots, index composé, contrainte d'unicité, remplissage écrit, données
        de départ d'une table commune), puis son downgrade."""
        resultats = self.jouer([
            {"nom": "temoin", "migration": "", "etapes": ["haut", "verifier"]},
            {"nom": "bonne_foi", "migration": BONNE_FOI, "etapes": ["haut", "bas", "haut"]},
        ])
        temoin, bonne_foi = resultats["temoin"], resultats["bonne_foi"]
        self.assertEqual(temoin["issues"], [None, None])
        self.assertEqual(bonne_foi["issues"], [None, None, None])
        self.assertEqual(bonne_foi["etat"]["demandes"], DEMANDES_DE_DEPART)
        self.assertEqual(bonne_foi["etat"]["version"], ["0002"])
        self.assertEqual(
            bonne_foi["etat"]["budgets"],
            [*BUDGETS_DE_DEPART, [2, "migration", "Transport"], [3, "migration", "Repas"]],
        )

    def test_migration_autogeneree_admise(self) -> None:
        """make migration : une table privée ajoutée aux modèles, migration autogénérée (la
        barrière laisse alembic lire le schéma), puis upgrade, check et downgrade. Sa colonne
        de fichier (colonne_fichier(), D3) s'écrit sa.LargeBinary(), sans le socle."""
        with tempfile.TemporaryDirectory() as dossier:
            app = Path(dossier) / "app"
            shutil.copytree(self.temoin, app)
            (app / "app" / "modeles" / "notes.py").write_text(
                textwrap.dedent(
                    """
                    \"\"\"Notes.\"\"\"

                    from sqlalchemy import String
                    from sqlalchemy.orm import Mapped, mapped_column

                    from socle.base import ModeleProprietaire
                    from socle.fichiers import Fichier, colonne_fichier


                    class Note(ModeleProprietaire):
                        __tablename__ = "notes"

                        texte: Mapped[str] = mapped_column(String(200), index=True)
                        piece: Mapped[Fichier | None] = colonne_fichier()
                    """
                ),
                encoding="utf-8",
            )
            modeles = app / "app" / "modeles" / "__init__.py"
            modeles.write_text(
                modeles.read_text(encoding="utf-8")
                + "from app.modeles.notes import Note  # noqa: E402, F401\n",
                encoding="utf-8",
            )
            etapes = ["haut", "revision", "haut", "verifier", "bas", "haut"]
            resultat = self.jouer(
                [{"nom": "revision", "migration": "", "etapes": etapes}], app=app
            )["revision"]
        self.assertEqual(resultat["issues"], [None] * len(etapes))
        self.assertEqual(len(self.revisions), 1, self.revisions)
        # Texte brut d'alembic (ici sans les crochets ruff de make migration) : guillemets simples.
        revision = self.textes[0].replace("'", '"')
        self.assertIn('sa.Column("piece", sa.LargeBinary(), nullable=True)', revision)
        self.assertNotIn("socle", revision)
        self.assertIn("notes", resultat["etat"]["tables"])
        self.assertEqual(resultat["etat"]["version"], ["0003"])
        self.assertEqual(resultat["etat"]["demandes"], DEMANDES_DE_DEPART)

    def test_attaques_refusees(self) -> None:
        cas = [
            {"nom": nom, "migration": migration(corps), "etapes": ["haut"]}
            for nom, (corps, _) in ATTAQUES.items()
        ]
        resultats = self.jouer(cas)
        for nom, (_, motif) in ATTAQUES.items():
            with self.subTest(attaque=nom):
                (issue,) = resultats[nom]["issues"]
                self.assertIsNotNone(issue)
                if nom == "sqlite_dbpage" and "no such table: sqlite_dbpage" in issue:
                    motif = "OperationalError"  # table virtuelle absente de ce SQLite
                else:
                    self.assertIn(
                        "MigrationRefusee: Migration refusée par la barrière du socle : ", issue
                    )
                self.assertIn(motif, issue)
                etat = resultats[nom]["etat"]
                self.assertEqual(etat["demandes"], DEMANDES_DE_DEPART)
                self.assertEqual(etat["budgets"], BUDGETS_DE_DEPART)
                self.assertEqual(etat["tables"], ["alembic_version", "budgets", "demandes"])
                self.assertEqual(etat["version"], ["0001"])

    def test_connexion_brute_refusee(self) -> None:
        """Code qui tient la connexion sqlite3 (socle_check mis de
        côté), retire l'autorisation et passe du SQL hors de SQLAlchemy : la barrière le voit
        avant l'instruction suivante ou à la fin, et la migration est refusée."""
        cas = [
            {"nom": nom, "migration": migration(corps), "etapes": ["haut"]}
            for nom, (corps, _) in ATTAQUES_PAR_LA_CONNEXION_BRUTE.items()
        ]
        resultats = self.jouer(cas)
        for nom, (_, motif) in ATTAQUES_PAR_LA_CONNEXION_BRUTE.items():
            with self.subTest(attaque=nom):
                (issue,) = resultats[nom]["issues"]
                self.assertIsNotNone(issue)
                self.assertIn(
                    "MigrationRefusee: Migration refusée par la barrière du socle : ", issue
                )
                self.assertIn(motif, issue)
                self.assertEqual(resultats[nom]["etat"]["version"], ["0001"])

    def test_contrainte_check_nommee(self) -> None:
        """La forme des règles, sa.CheckConstraint(sa.text(…), name=…) dans
        op.create_table(…), passe upgrade, downgrade puis upgrade (contrainte
        ck_<table>_<nom>) ; sans nom, la convention de nommage du socle arrête alembic."""
        resultats = self.jouer([
            {"nom": "nommee", "migration": migration(CHECK_NOMMEE, bas='op.drop_table("plafonds")'),
             "etapes": ["haut", "bas", "haut"]},
            {"nom": "sans_nom", "migration": migration(
                CHECK_NOMMEE.replace(', name="montant_positif"', "")), "etapes": ["haut"]},
        ])
        nommee, sans_nom = resultats["nommee"], resultats["sans_nom"]
        self.assertEqual(nommee["issues"], [None, None, None])
        self.assertIn("plafonds", nommee["etat"]["tables"])
        self.assertTrue(
            any("CONSTRAINT ck_plafonds_montant_positif CHECK (montant >= 0)" in sql
                for sql in nommee["etat"]["schema"]),
            nommee["etat"]["schema"],
        )
        (issue,) = sans_nom["issues"]
        self.assertIn("requires that constraint is explicitly named", issue or "")
        self.assertNotIn("plafonds", sans_nom["etat"]["tables"])


if __name__ == "__main__":
    unittest.main()
