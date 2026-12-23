"""Tests du témoin et des pièges (ARCHITECTURE.md §10).

Bibliothèque standard seulement : la partie statique de scripts/essayer_pieges.py, la couverture
des règles par les pièges, les tests nommés des pièges d'exécution, la cohérence entre le modèle du
témoin et sa migration écrite à la main. Les pièges d'exécution (tests, boîte noire) demandent
docker : la CI du socle les lance. Avec SOCLE_PYTHON_ESSAIS=<interpréteur qui a les dépendances
de l'app> (et au besoin SOCLE_OPTION_PYTEST=<une option de pytest>), le mode --local les essaie
ici, sans docker, ainsi que les mutants des tests imposés.
"""

from __future__ import annotations

import ast
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import unittest.mock
from collections.abc import Callable, Sequence
from pathlib import Path

sys.dont_write_bytecode = True
RACINE = Path(__file__).resolve().parents[1]
PIEGES = RACINE / "pieges" / "python"
TEMOIN = RACINE / "temoins" / "python"
sys.path.insert(0, str(RACINE / "outillage"))
sys.path.insert(0, str(RACINE / "scripts"))

import essayer_pieges  # noqa: E402
import junit  # noqa: E402
from socle_check.messages import CODES  # noqa: E402

# S25 (couverture) se mesure à l'étape tests : aucun piège statique ne peut la montrer.
REGLES_STATIQUES = sorted(code for code in CODES if code.startswith("S") and code != "S25")
SCENARIOS_D_EXECUTION = (
    "ecriture-pendant-un-get",
    "requete-par-ligne",
    "objet-d-autrui-expose",
    "routeur-nu",
    "cookie-a-l-execution",
    "service-sans-test",
    "projet-commun-recopie",
    "relation-par-la-table-d-une-personne",
    "role-non-declare",
    "journal-ecrit-a-la-decision",
    "portee-remplacee-par-params",
    "methode-non-admise",
    "role-elargi-a-l-execution",
    "deux-depots-en-desaccord",
    "base-rechargee",
)
MOTIF_DOSSIER = re.compile(r"[0-9]{3}-[a-z0-9-]+")
# Colonnes posées par socle.base.ModeleProprietaire.
COLONNES_PROPRIETAIRE = {"id", "proprietaire", "cree_le", "modifie_le"}
COLONNES_COMMUN = {"id", "cree_par", "cree_le", "modifie_le"}


def attendus(dossier: Path) -> list[str]:
    lignes = (dossier / "ATTENDU").read_text(encoding="utf-8").splitlines()
    return [code for ligne in lignes if (code := ligne.split("#", 1)[0].strip())]


class TestPieges(unittest.TestCase):
    def test_chaque_piege_a_un_attendu_valide(self) -> None:
        dossiers = sorted(d for d in PIEGES.iterdir() if d.is_dir())
        self.assertTrue(dossiers)
        for dossier in dossiers:
            with self.subTest(piege=dossier.name):
                self.assertRegex(dossier.name, MOTIF_DOSSIER)
                codes = attendus(dossier)
                self.assertTrue(codes)
                self.assertEqual(essayer_pieges.lire_attendu(dossier), codes)
                for code in codes:
                    self.assertTrue(
                        code in CODES
                        or code.startswith(("tests tests/", "tests-erreur tests/", "migrations "))
                        or re.fullmatch(r"B(0[1-9]|1[0-3])", code),
                        code,
                    )

    def test_pieges_d_execution_nomment_leurs_tests(self) -> None:
        """Chaque piège d'exécution nomme le ou les tests qui doivent échouer.

        Un test de tests/socle doit exister dans le socle ; tout autre test, dans le piège ou le
        témoin. Un seul piège nomme un test métier : 105, où le socle neutralise le défaut.
        """
        imposes = {
            f"{a.fichier}::{a.nom}" for a in junit.lire_attendus(RACINE / "python/tests/socle")
        }
        metier: list[str] = []
        for dossier in sorted(d for d in PIEGES.iterdir() if d.is_dir()):
            codes = attendus(dossier)
            if not essayer_pieges.d_execution(codes):
                continue
            nommes = essayer_pieges.tests_nommes(codes)
            with self.subTest(piege=dossier.name):
                self.assertNotIn("tests", codes)  # « tests » seul ne prouve rien
                self.assertTrue(
                    nommes
                    or any(code.startswith("B") for code in codes)
                    or essayer_pieges.de_l_etape_tests(codes)
                    or essayer_pieges.motifs_de_migration(codes)
                )
                # Chaque ligne « tests »/« tests-erreur » porte son motif.
                for attente in essayer_pieges.attentes(codes):
                    self.assertTrue(attente.motif.strip(), attente)
                for identifiant in nommes:
                    fichier, nom = identifiant.split("::", 1)
                    if identifiant.startswith("tests/socle/"):
                        self.assertIn(identifiant, imposes)
                        continue
                    metier.append(dossier.name)
                    source = next(
                        (d / fichier for d in (dossier, TEMOIN) if (d / fichier).is_file()), None
                    )
                    self.assertIsNotNone(source, identifiant)
                    assert source is not None
                    self.assertIn(f"def {nom.split('[')[0]}(", source.read_text(encoding="utf-8"))
        self.assertEqual(metier, ["105-cookie-a-l-execution"])

    def test_tests_nommes_verifies(self) -> None:
        """Le test nommé doit échouer, lui, par un assert qui dit le motif.

        Un autre test en échec, une erreur avant le test, une exception qui traverse le test
        (un test vidé de ses assert échouerait encore) ou un assert qui dit autre chose ne
        suffisent pas.
        """
        nomme = "tests/socle/test_objets_autrui.py::test_fiches_d_essai_introuvables_pour_autre"
        motif = "Fiches d'essai servies"
        classe, nom = junit.depuis_identifiant(nomme)

        def rapport(*cas: junit.Cas) -> tuple[list[junit.Cas], junit.Totaux]:
            return list(cas), junit.Totaux(tests=len(cas))

        def cas_nomme(issue: str, message: str = "") -> tuple[list[junit.Cas], junit.Totaux]:
            return rapport(junit.Cas(classe, nom, "", issue, message))

        assertion = f"AssertionError: {motif} à autre : /demandes/1?assert not ['/demandes/1']"
        echec_metier = junit.Cas(
            "tests.pages.test_demandes", "test_fiche", "", "echec", f"AssertionError: {motif}"
        )
        cas_essais = {
            "test nommé en échec par un assert, avec le motif": (
                cas_nomme("echec", assertion), rapport(), True
            ),
            "assert en échec, message sans le motif": (
                cas_nomme("echec", "AssertionError: Parcours sans objet de comparaison"),
                rapport(), False,
            ),
            # Une exception qui traverse le test (page cassée, garde du socle) fait
            # échouer le test sans qu'aucun de ses assert n'ait tourné.
            "échec par une exception, motif compris": (
                cas_nomme("echec", f"sqlalchemy.exc.OperationalError: {motif}"), rapport(), False
            ),
            # Une erreur avant le test (fixture, démarrage refusé) ne prouve pas le test.
            "test nommé en erreur": (cas_nomme("erreur", assertion), rapport(), False),
            "seul un test métier échoue": (cas_nomme("succes"), rapport(echec_metier), False),
            "test nommé sauté": (cas_nomme("saute"), rapport(), False),
            "test nommé absent": (rapport(), rapport(echec_metier), False),
            "rapport illisible": ("rapport socle illisible (absent)", rapport(), False),
        }
        for cas, (socle, metier, detecte) in cas_essais.items():
            with self.subTest(cas):
                resultat = essayer_pieges.Resultat("103", [f"tests {nomme} {motif}"])
                essayer_pieges.verifier_tests_nommes(
                    resultat, {"socle": socle, "metier": metier}
                )
                self.assertEqual(resultat.detecte, detecte, resultat.defauts)
        # « tests-erreur » : l'erreur avant le test est exigée, et seulement elle, avec son motif
        # (un piège 104 cassé, AttributeError à l'import, ne prouve
        # pas la garde de démarrage).
        garde = "RuntimeError: route sans identité : /aide"
        for issue, message, detecte in (
            ("erreur", f'failed on setup with "{garde} (utilise socle.app.Routeur)"', True),
            (
                "erreur",
                "failed on setup with \"AttributeError: 'Routeur' object has no attribute "
                "'dependances_absentes'\"",
                False,
            ),
            ("echec", f"AssertionError: {garde}", False),
            ("succes", "", False),
        ):
            with self.subTest(attendu="tests-erreur", issue=issue, message=message):
                resultat = essayer_pieges.Resultat("104", [f"tests-erreur {nomme} {garde}"])
                essayer_pieges.verifier_tests_nommes(
                    resultat, {"socle": cas_nomme(issue, message), "metier": rapport()}
                )
                self.assertEqual(resultat.detecte, detecte, resultat.defauts)

    def test_attendu_tests_erreur(self) -> None:
        with tempfile.TemporaryDirectory() as dossier:
            piege = Path(dossier, "199-essai")
            piege.mkdir()
            identifiant = "tests/socle/test_x.py::test_y"
            (piege / "ATTENDU").write_text(
                f"# commentaire\ntests-erreur {identifiant} RuntimeError: refus\n"
                f"tests {identifiant}  a modifié  la base \n",
                encoding="utf-8",
            )
            # Forme de la ligne seule : test_x n'existe pas (motifs vérifiés par TestMotifs).
            codes = essayer_pieges.lire_attendu(piege, motifs=False)
            Attente = essayer_pieges.Attente
            self.assertEqual(
                essayer_pieges.attentes(codes),
                [
                    Attente(identifiant, "erreur", "RuntimeError: refus"),
                    Attente(identifiant, "echec", "a modifié  la base"),
                ],
            )
            self.assertEqual(essayer_pieges.abreger(codes[0]), "tests-erreur:test_x")
            self.assertEqual(essayer_pieges.abreger(f"tests {identifiant}"), "tests:test_x")
            for invalide in (
                "tests-erreur\n",
                "tests-erreurs tests/socle/test_x.py::t motif\n",
                # Le motif est obligatoire.
                f"tests-erreur {identifiant}\n",
                f"tests-erreur {identifiant}   \n",
            ):
                with self.subTest(invalide):
                    (piege / "ATTENDU").write_text(invalide, encoding="utf-8")
                    with self.assertRaises(essayer_pieges.Refus):
                        essayer_pieges.lire_attendu(piege)

    def test_pytest_local_sans_greffons_charges_d_office(self) -> None:
        """Comme en CI, PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 dans les processus pytest locaux."""
        local = essayer_pieges.Local(Path(sys.executable), ())
        with tempfile.TemporaryDirectory() as dossier, unittest.mock.patch.object(
            essayer_pieges.subprocess, "run"
        ) as lancer:
            essayer_pieges.lancer_pytest_local(Path(dossier), Path(dossier, "sortie"), local)
        self.assertEqual(lancer.call_count, 2)
        for appel in lancer.call_args_list:
            self.assertEqual(appel.kwargs["env"]["PYTEST_DISABLE_PLUGIN_AUTOLOAD"], "1")

    def test_pytest_local_sous_coverage(self) -> None:
        """Piège 106 : avec une configuration de couverture, chaque processus tourne sous
        coverage, ses données dans son propre dossier ; sans elle, pytest seul."""
        local = essayer_pieges.Local(Path(sys.executable), ("-Wignore",))
        with tempfile.TemporaryDirectory() as dossier, unittest.mock.patch.object(
            essayer_pieges.subprocess, "run"
        ) as lancer:
            sortie = Path(dossier, "sortie")
            regles = Path(dossier, "couverture.ini")
            essayer_pieges.lancer_pytest_local(Path(dossier), sortie, local, couverture=regles)
            essayer_pieges.lancer_pytest_local(Path(dossier), sortie, local, ("socle",))
        sous_coverage, sans = lancer.call_args_list[:2], lancer.call_args_list[2:]
        for appel, processus in zip(sous_coverage, ("socle", "metier"), strict=True):
            commande = appel.args[0]
            self.assertEqual(
                commande[1:7], ["-B", "-m", "coverage", "run", f"--rcfile={regles}", "-m"]
            )
            self.assertEqual(commande[7], "pytest")
            self.assertEqual(
                appel.kwargs["env"]["COVERAGE_FILE"], str(sortie / processus / ".coverage")
            )
            self.assertEqual(appel.kwargs["env"]["PYTEST_DISABLE_PLUGIN_AUTOLOAD"], "1")
        self.assertEqual(len(sans), 1)
        self.assertEqual(sans[0].args[0][1:4], ["-B", "-m", "pytest"])
        self.assertNotIn("COVERAGE_FILE", sans[0].kwargs["env"])

    def test_configuration_de_couverture_celle_de_controler(self) -> None:
        """Le mode --local mesure la couverture avec le texte même que controler.sh écrit."""
        script = essayer_pieges.CONTROLER.read_text(encoding="utf-8")
        debut = script.index("ecrire_config_couverture() {")
        fonction = script[debut : script.index("\n}\n", debut) + 3]
        fini = subprocess.run(
            ["bash", "-c", f"{fonction}\necrire_config_couverture"],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(essayer_pieges.config_couverture(), fini.stdout)
        self.assertIn("exclude_lines = (?!)", fini.stdout)
        with unittest.mock.patch.object(
            essayer_pieges, "MOTIF_CONFIG_COUVERTURE", re.compile("absente")
        ), self.assertRaises(essayer_pieges.Refus):
            essayer_pieges.config_couverture()

    def test_verdict_de_couverture(self) -> None:
        """S25 attendu : socle_check couverture doit le relever en bloquant."""
        s25 = {"code": "S25", "niveau": "bloquant", "chemin": "app/services", "message": "x"}
        for constats, detecte in (
            ([s25], True),
            ([{**s25, "niveau": "avertissement"}], False),
            ([], False),
            ("rapport de couverture absent", False),
        ):
            with self.subTest(constats=constats):
                resultat = essayer_pieges.Resultat("106", ["S25"])
                essayer_pieges.verifier_couverture(resultat, constats)
                self.assertEqual(resultat.detecte, detecte, resultat.defauts)
        self.assertEqual(
            essayer_pieges.CODES_DE_L_ETAPE_TESTS, frozenset({"S25"})
        )  # socle_check verifier relève tous les autres codes

    def test_couverture_lue_dans_le_rapport_de_controler(self) -> None:
        """Mode complet : S25 se lit sur le coverage.json combiné de l'étape tests (socle_check
        couverture relancé ici), jamais dans la sortie de controler.sh, que l'app peut écrire."""
        s25 = {"code": "S25", "niveau": "bloquant", "chemin": "app/services", "message": "x"}
        lancer_etape = unittest.mock.Mock(return_value=([], "app/x.py:0: S25 [bloquant]"))
        constats_couverture = unittest.mock.Mock(return_value=[])
        with tempfile.TemporaryDirectory() as dossier, unittest.mock.patch.multiple(
            essayer_pieges,
            lancer_etape=lancer_etape,
            rapports_de_controler=unittest.mock.Mock(return_value={}),
            constats_couverture=constats_couverture,
        ):
            travail, app = Path(dossier, "travail"), Path(dossier, "app")
            resultat = essayer_pieges.Resultat("106", ["S25"])
            essayer_pieges.essayer_execution(resultat, app, travail, Path(dossier), Path(dossier))
            self.assertFalse(resultat.detecte)  # la sortie seule ne suffit pas
            lancer_etape.assert_called_once_with("tests", app, travail / "tests")
            rapport = constats_couverture.call_args.args[3]
            self.assertEqual(
                rapport, travail / "tests" / "resultats" / "couverture" / "coverage.json"
            )
            constats_couverture.return_value = [s25]
            resultat = essayer_pieges.Resultat("106", ["S25"])
            essayer_pieges.essayer_execution(resultat, app, travail, Path(dossier), Path(dossier))
            self.assertTrue(resultat.detecte, resultat.defauts)

    def test_attendu_sans_nom_refuse(self) -> None:
        with tempfile.TemporaryDirectory() as dossier:
            piege = Path(dossier, "199-essai")
            piege.mkdir()
            for contenu in (
                "tests\n",
                "tests tests/socle/test_x.py motif\n",
                "tests a::b motif\n",
                # Sans motif, une ligne « tests » ne dit pas quel défaut le test voit.
                "tests tests/socle/test_x.py::test_y\n",
            ):
                with self.subTest(contenu):
                    (piege / "ATTENDU").write_text(contenu, encoding="utf-8")
                    with self.assertRaises(essayer_pieges.Refus):
                        essayer_pieges.lire_attendu(piege)

    def test_attendu_migrations(self) -> None:
        """« migrations <motif> » exige que le contrôle des
        migrations de l'étape tests échoue, sur un refus que le socle lève ; une migration cassée
        pour une autre raison ne compte pas."""
        refus = "requête refusée : valeurs de paramètres imposées"
        self.assertTrue(essayer_pieges.code_valide(f"migrations {refus}"))
        self.assertFalse(essayer_pieges.code_valide("migrations"))
        self.assertTrue(essayer_pieges.d_execution([f"migrations {refus}"]))
        self.assertEqual(
            essayer_pieges.motifs_de_migration(["S12", f"migrations  {refus} "]), [refus]
        )
        self.assertEqual(essayer_pieges.abreger(f"migrations {refus}"), "migrations")
        self.assertIsNone(essayer_pieges.defaut_du_motif_de_migration(refus))
        for motif in ("no such table: demandes", "court"):
            with self.subTest(motif=motif):
                self.assertIn(
                    "texte que le socle écrit",
                    essayer_pieges.defaut_du_motif_de_migration(motif) or "",
                )
        with tempfile.TemporaryDirectory() as dossier:
            piege = Path(dossier, "199-essai")
            piege.mkdir()
            (piege / "ATTENDU").write_text("migrations no such table: demandes\n", "utf-8")
            with self.assertRaisesRegex(essayer_pieges.MotifRefuse, "migrations : motif"):
                essayer_pieges.lire_attendu(piege)
        sortie = f"INFO ...\nsocle.erreurs.RequeteRefusee: {refus} (à l'exécution)\n"
        for en_echec, texte, detecte in (
            (True, sortie, True),
            (True, "sqlite3.OperationalError: no such table: demandes\n", False),
            (False, "", False),  # migrations passées : la barrière n'a rien refusé
        ):
            with self.subTest(en_echec=en_echec, texte=texte):
                resultat = essayer_pieges.Resultat("199-essai", [f"migrations {refus}"])
                essayer_pieges.verifier_migrations(resultat, en_echec, texte)
                self.assertEqual(resultat.detecte, detecte, resultat.defauts)
        # Le titre du contrôle et la valeur factice des variables se lisent dans controler.sh.
        controler = (RACINE / "outillage/controler.sh").read_text(encoding="utf-8")
        titre = essayer_pieges.titre_des_migrations()
        self.assertIn(f'lancer "{titre}" docker run', controler)
        self.assertIn("alembic upgrade head && python -m alembic check", controler)
        sortie_ci = (
            f"\n=== pytest ===\nrien\n=== {titre} ===\nRequeteRefusee: {refus}\n"
            f"\nÉCHEC Étape tests : en échec : {titre}\n"
        )
        section = essayer_pieges.section_de_controler(sortie_ci, titre)
        self.assertIn(refus, section)
        self.assertNotIn("rien", section)
        self.assertNotIn("ÉCHEC Étape", section)
        # L'erreur d'alembic, écrite sur la sortie d'erreur, reste dans la section de son contrôle.
        with tempfile.TemporaryDirectory() as dossier:
            faux = Path(dossier, "controler.sh")
            faux.write_text(
                f"echo '=== {titre} ==='\necho '{refus}' >&2\n"
                f"echo 'ÉCHEC Étape tests : en échec : {titre}'\nexit 1\n", "utf-8"
            )
            with unittest.mock.patch.object(essayer_pieges, "CONTROLER", faux):
                echecs, sortie = essayer_pieges.lancer_etape("tests", faux, faux)
        self.assertEqual(echecs, [titre])
        self.assertIn(refus, essayer_pieges.section_de_controler(sortie, titre))

    def test_migrations_du_mode_complet_et_du_mode_local(self) -> None:
        """Mode complet : verdict pris au bilan et à la section du contrôle de controler.sh.
        Mode local : alembic upgrade head puis check sur une base vide, variables de deploy.json
        à la valeur factice de controler.sh (lancement simulé)."""
        refus = "requête refusée : valeurs de paramètres imposées"
        titre = essayer_pieges.titre_des_migrations()
        sortie = f"=== {titre} ===\nRequeteRefusee: {refus}\nÉCHEC Étape tests : en échec : x\n"
        for echecs, detecte in (([titre], True), ([], False)):
            with self.subTest(echecs=echecs), tempfile.TemporaryDirectory() as dossier, \
                    unittest.mock.patch.object(
                        essayer_pieges, "lancer_etape", return_value=(echecs, sortie)
                    ), unittest.mock.patch.object(
                        essayer_pieges, "rapports_de_controler", return_value={}
                    ):
                resultat = essayer_pieges.Resultat("199-essai", [f"migrations {refus}"])
                essayer_pieges.essayer_execution(
                    resultat, Path(dossier), Path(dossier), Path(dossier), Path(dossier)
                )
                self.assertEqual(resultat.detecte, detecte, resultat.defauts)
        with tempfile.TemporaryDirectory() as dossier:
            app = essayer_pieges.assembler(
                Path(dossier, "app"), essayer_pieges.NOM_APP, [TEMOIN]
            )
            deploy = app / "deploy.json"
            deploy.write_text(
                deploy.read_text("utf-8").replace(
                    '"variables": []', '"variables": [{"nom": "CLE_ESSAI", "description": "x"}]'
                ),
                "utf-8",
            )
            self.assertEqual(essayer_pieges.variables_de_deploy(app), ["CLE_ESSAI"])
            lances: list[tuple[list[str], dict[str, str]]] = []
            reel = subprocess.run

            def lancer(commande: list[str], **options: object) -> subprocess.CompletedProcess[str]:
                if "alembic" not in commande:  # cadrage.py, lancé pour de vrai
                    return reel(commande, **options)  # type: ignore[call-overload,no-any-return]
                environnement = options["env"]
                assert isinstance(environnement, dict)
                lances.append((commande, environnement))
                return subprocess.CompletedProcess(commande, 1, "", f"RequeteRefusee: {refus}")

            local = essayer_pieges.Local(Path("/python-essai"), ())
            with unittest.mock.patch.object(essayer_pieges.subprocess, "run", lancer):
                reussi, texte = essayer_pieges.lancer_migrations_locales(
                    app, Path(dossier, "travail"), local
                )
            self.assertEqual((reussi, refus in texte), (False, True))
            commande, environnement = lances[0]
            self.assertEqual(commande[1:], ["-B", "-m", "alembic", "upgrade", "head"])
            self.assertEqual(len(lances), 1)  # upgrade en échec : pas de check
            self.assertEqual(environnement["CLE_ESSAI"], "valeur-factice-de-ci")
            self.assertEqual(
                environnement["DATA_DIR"], str(Path(dossier, "travail", "donnees"))
            )
            self.assertTrue(Path(environnement["DATA_DIR"]).is_dir())

    def test_chaque_regle_statique_a_son_piege(self) -> None:
        couverts = {code for d in PIEGES.iterdir() if d.is_dir() for code in attendus(d)}
        self.assertEqual([r for r in REGLES_STATIQUES if r not in couverts], [])

    def test_chaque_code_de_l_etape_tests_a_son_piege(self) -> None:
        """S25 (couverture) a son piège, sans code statique : il prouve la mesure de l'étape
        tests (piège 106), pas une règle de lecture du code."""
        for code in sorted(essayer_pieges.CODES_DE_L_ETAPE_TESTS):
            pieges = [
                d.name for d in PIEGES.iterdir() if d.is_dir() and code in attendus(d)
            ]
            with self.subTest(code=code):
                self.assertTrue(pieges)
                for nom in pieges:
                    statiques = set(attendus(PIEGES / nom)) & essayer_pieges.CODES_STATIQUES
                    self.assertEqual(statiques, set(), nom)

    def test_surcouches_suivent_le_temoin(self) -> None:
        """Un piège qui recouvre un fichier que
        le témoin enrichit (principal.py, generer.py, liste des modèles, fiche d'une demande) n'y
        fait qu'ajouter son défaut. Sinon le piège retire en silence une page, un champ ou un
        modèle du témoin (budgets, justificatifs…) : les tests imposés ne parcourent plus ce que
        le témoin montre, et le piège prouve moins que ce qu'il dit. De même pour
        chaque module Python de app/ qu'un piège d'exécution recouvre (fonctions du témoin
        gardées, paramètres en tête) ; contre-épreuve : la surcouche de 117 d'avant le filtre
        par statut est refusée."""

        def arbre(chemin: Path) -> ast.Module:
            return ast.parse(chemin.read_text(encoding="utf-8"))

        def pages_et_routeurs(chemin: Path) -> tuple[set[str], list[str]]:
            module = arbre(chemin)
            pages = {
                alias.name
                for noeud in module.body
                if isinstance(noeud, ast.ImportFrom) and noeud.module == "app.pages"
                for alias in noeud.names
            }
            routeurs = [
                ast.unparse(element)
                for noeud in ast.walk(module)
                if isinstance(noeud, ast.keyword) and noeud.arg == "routeurs"
                and isinstance(noeud.value, ast.List)
                for element in noeud.value.elts
            ]
            return pages, routeurs

        def generer(chemin: Path) -> tuple[set[str], set[str]]:
            """Instructions du module hors generer(), et arguments de Demande(…) dans generer()."""
            module = arbre(chemin)
            hors = {ast.dump(n) for n in module.body if not getattr(n, "name", "") == "generer"}
            hors -= {ast.dump(module.body[0])}  # docstring du module
            fonction = next(n for n in module.body if getattr(n, "name", "") == "generer")
            arguments = {
                ast.dump(mot)
                for n in ast.walk(fonction)
                if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "Demande"
                for mot in n.keywords
            }
            return hors, arguments

        def modeles(chemin: Path) -> set[str]:
            return {
                alias.name
                for n in arbre(chemin).body
                if isinstance(n, ast.ImportFrom)
                for alias in n.names
            }

        def parametres(chemin: Path) -> dict[str, list[str]]:
            """Paramètres de chaque fonction et méthode du module (Classe.methode)."""
            sortie: dict[str, list[str]] = {}

            def visiter(corps: list[ast.stmt], prefixe: str) -> None:
                for n in corps:
                    if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef):
                        a = n.args
                        noms = [x.arg for x in (*a.posonlyargs, *a.args, *a.kwonlyargs)]
                        sortie[prefixe + n.name] = noms
                    elif isinstance(n, ast.ClassDef):
                        visiter(n.body, f"{prefixe}{n.name}.")

            visiter(arbre(chemin).body, "")
            return sortie

        pages, routeurs = pages_et_routeurs(TEMOIN / "app/principal.py")
        hors, arguments = generer(TEMOIN / "tests/donnees_fictives/generer.py")
        noms = modeles(TEMOIN / "app/modeles/__init__.py")
        fiche = (TEMOIN / "app/templates/pages/demandes/fiche.html").read_text("utf-8")
        vus = 0
        for piege in sorted(d for d in PIEGES.iterdir() if d.is_dir()):
            execution = essayer_pieges.d_execution(attendus(piege))
            chemin = piege / "app/principal.py"
            if chemin.is_file():
                vus += 1
                with self.subTest(piege=piege.name, fichier="principal.py"):
                    autres_pages, autres_routeurs = pages_et_routeurs(chemin)
                    self.assertLessEqual(pages, autres_pages)
                    self.assertEqual(autres_routeurs[: len(routeurs)], routeurs)
            chemin = piege / "tests/donnees_fictives/generer.py"
            if chemin.is_file():
                vus += 1
                with self.subTest(piege=piege.name, fichier="generer.py"):
                    autres_hors, autres_arguments = generer(chemin)
                    self.assertLessEqual(hors, autres_hors)
                    self.assertLessEqual(arguments, autres_arguments)
            chemin = piege / "app/modeles/__init__.py"
            if execution and chemin.is_file():
                vus += 1
                with self.subTest(piege=piege.name, fichier="modeles/__init__.py"):
                    self.assertLessEqual(noms, modeles(chemin))
            chemin = piege / "app/templates/pages/demandes/fiche.html"
            if execution and chemin.is_file():
                vus += 1
                with self.subTest(piege=piege.name, fichier="fiche.html"):
                    lignes = iter(chemin.read_text("utf-8").splitlines())
                    manquantes = [x for x in fiche.splitlines() if x not in lignes]
                    self.assertEqual(manquantes, [], "lignes du témoin absentes ou déplacées")
            # Chaque module Python de app/ que le piège recouvre garde les fonctions du
            # témoin, et leurs paramètres en tête (le piège peut en ajouter après). Sinon une page
            # du témoin enrichi (filtre, bilan, export) casse le piège pour une autre raison que
            # son défaut (117 : ServiceDemandes.page() sans statut, 500 TypeError).
            app = piege / "app"
            for chemin in sorted(app.rglob("*.py")) if execution and app.is_dir() else ():
                rel = chemin.relative_to(piege)
                if not (TEMOIN / rel).is_file():
                    continue
                vus += 1
                with self.subTest(piege=piege.name, fichier=str(rel)):
                    du_temoin, obtenus = parametres(TEMOIN / rel), parametres(chemin)
                    perdus = {
                        nom: (noms, obtenus.get(nom))
                        for nom, noms in du_temoin.items()
                        if obtenus.get(nom, [])[: len(noms)] != noms or nom not in obtenus
                    }
                    self.assertEqual(perdus, {}, "fonctions du témoin absentes ou changées")
        self.assertGreaterEqual(vus, 13)

    def test_service_sans_test_de_taille_ordinaire(self) -> None:
        """Le piège 106 (S25) est vu par la règle par fichier (un
        service jamais exécuté par les tests), pas par le taux global des services. Contre-
        épreuve : son service non testé pèse moins que ce que les seuils globaux tolèrent (une
        règle au taux global ne le verrait pas), et il reste un vrai service (au moins deux
        fonctions et un embranchement)."""

        def mesure(dossier: Path) -> tuple[int, int]:
            lignes: set[tuple[str, int]] = set()
            embranchements = 0
            for chemin in sorted((dossier / "app/services").glob("*.py")):
                for noeud in ast.walk(ast.parse(chemin.read_text(encoding="utf-8"))):
                    if isinstance(noeud, ast.stmt) and not (
                        isinstance(noeud, ast.Expr) and isinstance(noeud.value, ast.Constant)
                    ):
                        lignes.add((chemin.name, noeud.lineno))
                    if isinstance(noeud, ast.If | ast.For | ast.While | ast.IfExp):
                        embranchements += 2
            return len(lignes), embranchements

        with (RACINE / "python/.squelette/seuils.toml").open("rb") as fichier:
            seuils = tomllib.load(fichier)["couverture"]
        temoin, piege = mesure(TEMOIN), mesure(PIEGES / "106-service-sans-test")
        for indice, cle in ((0, "services_lignes"), (1, "services_branches")):
            with self.subTest(cle):
                part = piege[indice] / (piege[indice] + temoin[indice])
                self.assertLess(part, (100 - seuils[cle]) / 100, (piege, temoin))
        service = ast.parse(
            (PIEGES / "106-service-sans-test/app/services/baremes.py").read_text("utf-8")
        )
        fonctions = [n for n in service.body if isinstance(n, ast.FunctionDef)]
        self.assertGreaterEqual(len(fonctions), 2)
        self.assertGreater(piege[1], 0)

    def test_scenarios_d_execution(self) -> None:
        """Chaque scénario a sa partie d'exécution (seule, ou avec des codes S.. : piège en
        profondeur, quand la lecture du code voit aussi le défaut)."""
        noms = {d.name[4:]: d for d in PIEGES.iterdir() if d.is_dir()}
        for scenario in SCENARIOS_D_EXECUTION:
            with self.subTest(scenario=scenario):
                self.assertIn(scenario, noms)
                self.assertTrue(essayer_pieges.d_execution(attendus(noms[scenario])))

    def test_piege_en_profondeur(self) -> None:
        """Codes S.. et tests nommés ensemble : les deux couches sont exigées."""
        with tempfile.TemporaryDirectory() as dossier:
            piege = Path(dossier, "199-essai")
            piege.mkdir()
            identifiant = "tests/socle/test_x.py::test_y motif"
            (piege / "ATTENDU").write_text(f"S12\ntests-erreur {identifiant}\n", "utf-8")
            codes = essayer_pieges.lire_attendu(piege, motifs=False)
            self.assertTrue(essayer_pieges.d_execution(codes))
            self.assertFalse(essayer_pieges.d_execution(["S12", "S03"]))
            # S25 (couverture) se relève à l'étape tests : un piège qui l'attend s'exécute.
            self.assertTrue(essayer_pieges.d_execution(["S25"]))
            self.assertEqual(essayer_pieges.de_l_etape_tests(["S12", "S25"]), ["S25"])
            mode = essayer_pieges.Mode(local=essayer_pieges.Local(Path(sys.executable), ()))
            for bloquants, attendu, execute, detecte in (
                (["S12"], f"S12\ntests {identifiant}\n", True, True),  # en profondeur
                ([], f"S12\ntests {identifiant}\n", True, False),  # S12 non relevé
                (["S03"], f"tests {identifiant}\n", True, False),  # exécution seule, arrêtée
                ([], f"tests {identifiant}\n", True, True),
                (["S12"], "S12\n", False, True),  # statique seul : pas d'exécution
                ([], "S25\n", True, True),  # couverture : exécution seule
                (["S12"], "S12\nS25\n", True, True),  # en profondeur
                (["S03"], "S25\n", True, False),  # arrêté dès socle_check
            ):
                with self.subTest(bloquants=bloquants, attendu=attendu), \
                        unittest.mock.patch.multiple(
                            essayer_pieges, assembler=unittest.mock.DEFAULT,
                            verifier_app=unittest.mock.DEFAULT,
                            codes_bloquants=unittest.mock.Mock(return_value=bloquants),
                            essayer_local=unittest.mock.DEFAULT,
                            defaut_du_motif=unittest.mock.Mock(return_value=None),
                        ) as faux:
                    (piege / "ATTENDU").write_text(attendu, encoding="utf-8")
                    resultat = essayer_pieges.essayer(piege, Path(dossier), Path(dossier), mode)
                    self.assertEqual(faux["essayer_local"].called, execute)
                    self.assertEqual(resultat.detecte, detecte, resultat.defauts)

    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS"), "SOCLE_PYTHON_ESSAIS non défini (mode --local)"
    )
    def test_essai_local(self) -> None:
        """Pièges d'exécution sans docker : les deux processus pytest avec un interpréteur donné."""
        option = os.environ.get("SOCLE_OPTION_PYTEST")  # une option, par exemple un filtre -W
        options = [f"--option-pytest={option}"] if option else []
        with tempfile.TemporaryDirectory(prefix="socle-pieges-") as travail:
            fini = subprocess.run(
                [sys.executable, "-B", str(RACINE / "scripts/essayer_pieges.py"), "--local",
                 "--python", os.environ["SOCLE_PYTHON_ESSAIS"], *options,
                 *(f"--piege={d.name}" for d in sorted(PIEGES.glob("1*"))),
                 "--travail", str(Path(travail) / "espace")],
                capture_output=True, text=True, check=False, timeout=1800,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        self.assertEqual(fini.returncode, 0, fini.stdout + fini.stderr)
        self.assertNotIn("NON DÉTECTÉ", fini.stdout)

    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS"), "SOCLE_PYTHON_ESSAIS non défini (mode --local)"
    )
    def test_piege_casse_pour_une_autre_raison_non_detecte(self) -> None:
        """Contre-épreuve : le piège 111 n'appelle plus .params() mais une méthode
        qui n'existe pas (AttributeError). La page finit encore en 500 dans le même assert ; le
        motif, qui va jusqu'au refus du socle, ne la reconnaît pas : NON DÉTECTÉ, code 1. (S14
        retiré de la copie : il ne verrait plus .params() et masquerait la raison essayée.)"""
        option = os.environ.get("SOCLE_OPTION_PYTEST")
        options = [f"--option-pytest={option}"] if option else []
        nom = "111-portee-remplacee-par-params"
        with tempfile.TemporaryDirectory(prefix="socle-pieges-") as travail:
            socle = Path(travail, "socle")
            shutil.copytree(
                RACINE, socle, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc")
            )
            depot = socle / "pieges/python" / nom / "app/depots/demandes.py"
            source = depot.read_text(encoding="utf-8")
            self.assertIn("requete = requete.params(", source)
            depot.write_text(
                source.replace(
                    "requete = requete.params(", "requete = requete.parametres_inconnus("
                ),
                encoding="utf-8",
            )
            attendu = socle / "pieges/python" / nom / "ATTENDU"
            lignes = attendu.read_text(encoding="utf-8").splitlines()
            attendu.write_text("\n".join(x for x in lignes if x != "S14") + "\n", "utf-8")
            fini = subprocess.run(
                [sys.executable, "-B", str(socle / "scripts/essayer_pieges.py"), "--local",
                 "--python", os.environ["SOCLE_PYTHON_ESSAIS"], *options, f"--piege={nom}",
                 "--travail", str(Path(travail) / "espace")],
                capture_output=True, text=True, check=False, timeout=1800,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        self.assertEqual(fini.returncode, 1, fini.stdout + fini.stderr)
        self.assertIn("NON DÉTECTÉ", fini.stdout)
        self.assertIn("AttributeError", fini.stdout)

    def test_essai_statique(self) -> None:
        """Le témoin n'a aucun constat, chaque piège statique échoue pour sa raison."""
        with tempfile.TemporaryDirectory(prefix="socle-pieges-") as travail:
            fini = subprocess.run(
                [sys.executable, "-B", str(RACINE / "scripts/essayer_pieges.py"), "--statique",
                 "--travail", str(Path(travail) / "espace")],
                capture_output=True, text=True, check=False, timeout=600,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        self.assertEqual(fini.returncode, 0, fini.stdout + fini.stderr)
        self.assertIn("Témoin : aucun constat.", fini.stdout)
        self.assertNotIn("NON DÉTECTÉ", fini.stdout)


class TestMutants(unittest.TestCase):
    """Mutants des tests imposés (scripts/essayer_pieges.py, MUTANTS)."""

    def test_chaque_mutation_s_applique_au_socle_actuel(self) -> None:
        """Une mutation périmée (fonction disparue, renommée) est vue dès les tests du dépôt."""
        imposes = {
            f"{a.fichier}::{a.nom}" for a in junit.lire_attendus(RACINE / "python/tests/socle")
        }
        noms = [m.nom for m in essayer_pieges.MUTANTS]
        self.assertEqual(len(noms), len(set(noms)))
        for mutant in essayer_pieges.MUTANTS:
            with self.subTest(mutant=mutant.nom), tempfile.TemporaryDirectory() as dossier:
                self.assertTrue(mutant.attendus)
                nommes = {a.identifiant for a in essayer_pieges.attentes_du_mutant(mutant)}
                self.assertLessEqual(nommes, imposes)
                # Chaque test nommé a son motif, lu dans un assert du test.
                self.assertEqual(essayer_pieges.defauts_des_motifs_du_mutant(mutant), [])
                for piege in mutant.surcouches:
                    self.assertTrue((PIEGES / piege / "ATTENDU").is_file(), piege)
                app = Path(dossier)
                for mutation in mutant.mutations:
                    source = RACINE / "python" / mutation.fichier
                    cible = app / mutation.fichier
                    if not cible.exists():
                        cible.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, cible)
                    avant = cible.read_text(encoding="utf-8")
                    essayer_pieges.appliquer(app, mutation)
                    apres = cible.read_text(encoding="utf-8")
                    self.assertNotEqual(avant, apres)
                    ast.parse(apres)

    def test_lecture_inscriptible_ne_retire_que_query_only(self) -> None:
        """La mutation ne retire de socle.base._preparer_connexion que « if lecture: … query_only »
        : si le socle change cette fonction, le mutant doit suivre (sinon il casserait autre chose
        que la garde qu'il vise)."""
        mutant = essayer_pieges.choisir_mutants(["lecture-inscriptible"])[0]
        (mutation,) = mutant.mutations
        arbre = ast.parse((RACINE / "python" / mutation.fichier).read_text(encoding="utf-8"))
        fonction = next(
            n for n in arbre.body
            if isinstance(n, ast.FunctionDef) and n.name == mutation.cible
        )
        gardes = [
            n for n in fonction.body
            if isinstance(n, ast.If) and "query_only" in ast.unparse(n)
        ]
        self.assertEqual(len(gardes), 1, "garde query_only introuvable ou en double")
        attendu = [ast.dump(n) for n in fonction.body if n is not gardes[0]]
        obtenu = [ast.dump(n) for n in ast.parse(mutation.corps).body]
        self.assertEqual(obtenu, attendu)
        self.assertNotIn("query_only", mutation.corps)
        self.assertEqual(mutant.surcouches, ("101-ecriture-pendant-un-get",))

    def test_application_exacte_et_refus_explicites(self) -> None:
        source = (
            "import re\n\n\nclass Cadre:\n    @property\n    def voit(self) -> bool:\n"
            '        """Doc."""\n        # commentaire\n        return re.match("a", "a") is not None\n'
            "\n    def autre(self) -> int:\n        return 1\n\n\n"
            "def seule(x: int) -> int: return x\n\n\ndef double() -> None:\n    pass\n\n\n"
            "def double() -> None:\n    pass\n"
        )
        with tempfile.TemporaryDirectory() as dossier:
            app = Path(dossier)
            (app / "m.py").write_text(source, encoding="utf-8")
            essayer_pieges.appliquer(app, essayer_pieges.Mutation("m.py", "Cadre.voit", "return True"))
            texte = (app / "m.py").read_text(encoding="utf-8")
            self.assertIn(
                "    @property\n    def voit(self) -> bool:\n        return True\n\n"
                "    def autre(self) -> int:\n        return 1\n",
                texte,
            )
            for cible, raison in (
                ("absente", "introuvable"),
                ("Cadre.absente", "introuvable"),
                ("double", "plusieurs fois"),
                ("seule", "forme inattendue"),
                ("Cadre", "n'est plus une fonction"),
                ("seule.x", "n'est plus une classe"),
            ):
                with self.subTest(cible=cible), self.assertRaisesRegex(
                    essayer_pieges.MutationPerimee, raison
                ):
                    essayer_pieges.appliquer(app, essayer_pieges.Mutation("m.py", cible, "pass"))
            with self.assertRaisesRegex(essayer_pieges.MutationPerimee, "absent"):
                essayer_pieges.appliquer(app, essayer_pieges.Mutation("n.py", "f", "pass"))

    def test_substitution_et_heritage(self) -> None:
        """Substitution : texte exact remplacé une seule fois dans la cible ; Heritage : bases
        d'une classe remplacées. Refus explicites si la cible a changé de forme."""
        source = (
            "import re\n\n\nclass Base:\n    pass\n\n\n"
            "class Bac(Base):  # bac à sable\n    def f(self) -> bool:\n"
            '        if re.match("é", "é"):\n            return True\n        return False\n\n\n'
            "def g() -> int:\n    x = 1\n    x = 1\n    return x\n\n\n"
            "class Sans:\n    pass\n"
        )
        Substitution, Heritage = essayer_pieges.Substitution, essayer_pieges.Heritage
        with tempfile.TemporaryDirectory() as dossier:
            app = Path(dossier)
            (app / "m.py").write_text(source, encoding="utf-8")
            essayer_pieges.appliquer(app, Heritage("m.py", "Bac", "object"))
            essayer_pieges.appliquer(
                app, Substitution("m.py", "Bac.f", 'if re.match("é", "é"):', "if False:")
            )
            texte = (app / "m.py").read_text(encoding="utf-8")
            self.assertIn("class Bac(object):  # bac à sable\n", texte)
            self.assertIn("        if False:\n            return True\n", texte)
            self.assertEqual(texte.count("class Base:"), 1)
            for mutation, raison in (
                (Substitution("m.py", "g", "x = 2", "x = 3"), "absent de g"),
                (Substitution("m.py", "g", "x = 1", "x = 3"), "présent 2 fois"),
                (Substitution("m.py", "Bac.f", "return False\n\n\ndef", "x"), "absent de Bac.f"),
                (Heritage("m.py", "Sans", "object"), "sans base"),
                (Heritage("m.py", "g", "object"), "n'est plus une classe"),
                (Substitution("m.py", "absente", "a", "b"), "introuvable"),
            ):
                with self.subTest(mutation=mutation), self.assertRaisesRegex(
                    essayer_pieges.MutationPerimee, raison
                ):
                    essayer_pieges.appliquer(app, mutation)
            # Une mutation qui rendrait la source illisible est refusée, le fichier intact.
            avant = (app / "m.py").read_text(encoding="utf-8")
            with self.assertRaisesRegex(essayer_pieges.MutationPerimee, "illisible"):
                essayer_pieges.appliquer(app, Substitution("m.py", "g", "return x", "return ("))
            self.assertEqual((app / "m.py").read_text(encoding="utf-8"), avant)

    def test_verdict_d_un_mutant(self) -> None:
        """Un mutant n'est tué que si chaque test nommé échoue par un assert qui dit son motif
        (un autre assert du même test ne suffit pas)."""
        mutant = essayer_pieges.MUTANTS[0]
        attentes = essayer_pieges.attentes_du_mutant(mutant)

        def rapport(issue: str, message: str) -> essayer_pieges.Rapport:
            cas = [
                junit.Cas(*junit.depuis_identifiant(a.identifiant), "", issue,
                          message.format(motif=a.motif))
                for a in attentes
            ]
            return cas, junit.Totaux(tests=len(cas))

        for issue, message, tue in (
            ("echec", "AssertionError: {motif} :\nGET /demandes/1", True),
            ("echec", "AssertionError: Parcours sans objet de comparaison", False),
            ("echec", "assert not ['x']", False),
            ("echec", "NameError: {motif}", False),
            ("erreur", "failed on setup : {motif}", False),
            ("succes", "", False),
        ):
            with self.subTest(issue=issue, message=message):
                resultat = essayer_pieges.Resultat(mutant.nom, [], mutant=True)
                essayer_pieges.verifier_mutant(resultat, mutant, rapport(issue, message))
                self.assertEqual(resultat.detecte, tue, resultat.defauts)
                self.assertEqual(resultat.verdict.startswith("tué"), tue)

    def test_controle_de_chaque_mutant_a_surcouches(self) -> None:
        """Un mutant à surcouches essaie d'abord la même app SANS la mutation ;
        chaque test nommé y a l'issue du socle réel (celle de l'ATTENDU de la surcouche qui le
        nomme, sinon il passe). Une issue autre est un échec « contrôle du mutant », même si la
        mutation est ensuite tuée. Sans surcouche, l'app sans mutation est le témoin, essayé
        avant tout mutant : un seul lancement."""
        Cas, Totaux = junit.Cas, junit.Totaux

        def rapport(issues: dict[str, tuple[str, str]]) -> essayer_pieges.Rapport:
            cas = [
                Cas(*junit.depuis_identifiant(identifiant), "", issue, message)
                for identifiant, (issue, message) in issues.items()
            ]
            return cas, Totaux(tests=len(cas))

        avec_surcouches = [m for m in essayer_pieges.MUTANTS if m.surcouches]
        self.assertGreaterEqual(len(avec_surcouches), 6)
        for mutant in essayer_pieges.MUTANTS:
            attentes = essayer_pieges.attentes_du_mutant(mutant)
            issues = essayer_pieges.issues_sans_mutation(mutant)
            sans = {
                identifiant: (
                    ("succes", "") if attendue is None
                    else ("echec" if attendue.issue == "echec" else "erreur",
                          f"AssertionError: {attendue.motif}" if attendue.issue == "echec"
                          else f"failed on setup with \"{attendue.motif}\"")
                )
                for identifiant, attendue in issues.items()
            }
            tue = {a.identifiant: ("echec", f"AssertionError: {a.motif}") for a in attentes}
            for controle, attendu in (
                (sans, True),
                # La garde du socle réel cassée : le test nommé échoue déjà sans la mutation.
                ({i: ("echec", "AssertionError: autre chose") for i in issues}, False),
                ({i: ("saute", "") for i in issues}, False),  # sauté : il ne prouve rien
                ({}, False),  # absent du rapport
            ):
                lances: list[Path] = []

                def lancer(
                    app: Path, travail: Path, mode: object, nommes: object = (),
                    controle: dict[str, tuple[str, str]] = controle,
                    lances: list[Path] = lances,
                    tue: dict[str, tuple[str, str]] = tue,
                ) -> essayer_pieges.Rapport:
                    lances.append(app)
                    return rapport(controle if app.name.endswith("-sans-mutation") else tue)

                with self.subTest(mutant=mutant.nom, controle=attendu), \
                        tempfile.TemporaryDirectory() as dossier, \
                        unittest.mock.patch.multiple(
                            essayer_pieges,
                            assembler=unittest.mock.Mock(side_effect=lambda s, *_: s),
                            appliquer=unittest.mock.DEFAULT,
                            lancer_les_tests_imposes=unittest.mock.Mock(side_effect=lancer),
                        ):
                    mode = essayer_pieges.Mode(local=essayer_pieges.Local(Path(sys.executable), ()))
                    resultat = essayer_pieges.essayer_mutant(mutant, Path(dossier), mode)
                    if not mutant.surcouches:
                        self.assertEqual(len(lances), 1)
                        self.assertTrue(resultat.detecte, resultat.defauts)
                        continue
                    self.assertEqual(len(lances), 2)
                    self.assertTrue(lances[0].name.endswith("-sans-mutation"))
                    self.assertEqual(resultat.detecte, attendu, resultat.defauts)
                    if not attendu:
                        self.assertIn("contrôle du mutant", " ".join(resultat.defauts))

    def test_selection(self) -> None:
        analyser = essayer_pieges.analyser_arguments
        pieges, mutants = essayer_pieges.selection(analyser(["--statique"]))
        self.assertTrue(pieges)
        self.assertEqual(mutants, [])
        _, mutants = essayer_pieges.selection(analyser([]))
        self.assertEqual(mutants, list(essayer_pieges.MUTANTS))
        pieges, mutants = essayer_pieges.selection(analyser(["--mutants"]))
        self.assertEqual((pieges, mutants), ([], list(essayer_pieges.MUTANTS)))
        nom = essayer_pieges.MUTANTS[0].nom
        pieges, mutants = essayer_pieges.selection(analyser(["--mutant", nom]))
        self.assertEqual((pieges, [m.nom for m in mutants]), ([], [nom]))
        with self.assertRaises(essayer_pieges.Refus):
            essayer_pieges.selection(analyser(["--mutant", "inconnu"]))
        for arguments in (["--statique", "--mutants"], ["--mutants", "--piege", "x"]):
            with self.subTest(arguments), self.assertRaises(SystemExit), unittest.mock.patch(
                "sys.stderr"
            ):
                analyser(arguments)

    def essayer_mutants(self, socle: Path, *noms: str) -> subprocess.CompletedProcess[str]:
        option = os.environ.get("SOCLE_OPTION_PYTEST")
        options = [f"--option-pytest={option}"] if option else []
        choix = [f"--mutant={nom}" for nom in noms] or ["--mutants"]
        # Chaque mutant assemble le témoin et relance les tests imposés qu'il nomme (3 à 8
        # secondes en local aujourd'hui, une quinzaine autrefois) : le délai suit leur nombre.
        delai = max(1800, 30 * len(noms or essayer_pieges.MUTANTS))
        with tempfile.TemporaryDirectory(prefix="socle-mutants-") as travail:
            return subprocess.run(
                [sys.executable, "-B", str(socle / "scripts/essayer_pieges.py"), "--local",
                 "--python", os.environ["SOCLE_PYTHON_ESSAIS"], *options, *choix,
                 "--travail", str(Path(travail) / "espace")],
                capture_output=True, text=True, check=False, timeout=delai,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )

    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS"), "SOCLE_PYTHON_ESSAIS non défini (mode --local)"
    )
    def test_mutants_tues(self) -> None:
        fini = self.essayer_mutants(RACINE)
        self.assertEqual(fini.returncode, 0, fini.stdout + fini.stderr)
        self.assertIn(f"{len(essayer_pieges.MUTANTS)} mutant(s) tué(s)", fini.stdout)

    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS"), "SOCLE_PYTHON_ESSAIS non défini (mode --local)"
    )
    def test_test_impose_vide_laisse_un_mutant_en_vie(self) -> None:
        """Régression : un test de parcours vidé, ou est_fiche qui ne voit plus rien,
        dans le socle lui-même, rend la CI du socle rouge (mutant non tué)."""
        vider = essayer_pieges.Mutation(
            "tests/socle/test_objets_autrui.py", "test_rien_d_essai_dans_les_pages_d_autre",
            "donnees(10)",
        )
        aveugler = essayer_pieges.Mutation("tests/socle/parcours.py", "est_fiche", 'return url == ""')
        # Un test vidé passe sur le témoin : seul le mutant le révèle. Un est_fiche aveugle peut
        # aussi être vu dès le témoin (constats de couverture) : « pas propre » est alors admis.
        for mutation, test, temoin_admis in (
            (vider, "test_rien_d_essai_dans_les_pages_d_autre", False),
            (aveugler, "test_fiches_d_essai_introuvables_pour_autre", True),
        ):
            with self.subTest(mutation.cible), tempfile.TemporaryDirectory() as dossier:
                socle = Path(dossier, "socle")
                shutil.copytree(
                    RACINE, socle, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc")
                )
                essayer_pieges.appliquer(socle / "python", mutation)
                fini = self.essayer_mutants(socle, "portee-retiree")
                self.assertEqual(fini.returncode, 1, fini.stdout + fini.stderr)
                sortie = fini.stdout
                self.assertTrue(
                    ("NON TUÉ" in sortie and test in sortie)
                    or (temoin_admis and "pas propre" in sortie),
                    sortie,
                )


    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS"), "SOCLE_PYTHON_ESSAIS non défini (mode --local)"
    )
    def test_garde_cassee_dans_le_socle_reel_vue_par_le_controle(self) -> None:
        """Contre-épreuve : Portee.ecrit_commun rend toujours vrai DANS le socle.
        Le mutant communs-ecrits-sans-role (piège 103) serait encore tué ; son contrôle, la même
        app sans la mutation, voit le test nommé échouer : code 1. (Un témoin qui exerce lui-même
        les modèles communs le voit aussi : « pas propre ».)"""
        with tempfile.TemporaryDirectory() as dossier:
            socle = Path(dossier, "socle")
            shutil.copytree(
                RACINE, socle, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc")
            )
            essayer_pieges.appliquer(
                socle / "python",
                essayer_pieges.Mutation("socle/portee.py", "Portee.ecrit_commun", "return True"),
            )
            fini = self.essayer_mutants(socle, "communs-ecrits-sans-role")
        sortie = fini.stdout
        self.assertEqual(fini.returncode, 1, sortie + fini.stderr)
        self.assertTrue("contrôle du mutant" in sortie or "pas propre" in sortie, sortie)

    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS"), "SOCLE_PYTHON_ESSAIS non défini (mode --local)"
    )
    def test_get_n_ecrit_pas_sans_assert_laisse_passer_101(self) -> None:
        """Le test imposé « GET n'écrit jamais » privé de ses assert (le parcours tourne
        encore) laisse le piège 101 non détecté et le mutant lecture-inscriptible en vie. Avant,
        une exception de la page suffisait à « détecter » 101 sans qu'aucun assert ne tourne."""
        fichier = "tests/socle/test_get_n_ecrit_pas.py"
        nom = "test_parcourir_les_pages_ne_change_pas_la_base"
        with tempfile.TemporaryDirectory() as dossier:
            socle = Path(dossier, "socle")
            shutil.copytree(
                RACINE, socle, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc")
            )
            corps = sans_assertions((socle / "python" / fichier).read_text("utf-8"), nom)
            self.assertNotIn("assert", corps)
            essayer_pieges.appliquer(
                socle / "python", essayer_pieges.Mutation(fichier, nom, corps)
            )
            option = os.environ.get("SOCLE_OPTION_PYTEST")
            fini = subprocess.run(
                [sys.executable, "-B", str(socle / "scripts/essayer_pieges.py"), "--local",
                 "--python", os.environ["SOCLE_PYTHON_ESSAIS"],
                 *([f"--option-pytest={option}"] if option else []),
                 "--piege", "101-ecriture-pendant-un-get", "--mutant", "lecture-inscriptible",
                 "--travail", str(Path(dossier) / "espace")],
                capture_output=True, text=True, check=False, timeout=1800,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        sortie = fini.stdout
        self.assertEqual(fini.returncode, 1, sortie + fini.stderr)
        lignes = {ligne.split()[0]: ligne for ligne in sortie.splitlines() if ligne.strip()}
        self.assertIn("NON DÉTECTÉ", lignes.get("101-ecriture-pendant-un-get", ""), sortie)
        self.assertIn("NON TUÉ", lignes.get("mutant:lecture-inscriptible", ""), sortie)


def _resultat(nom: str, *defauts: str, mutant: bool = False) -> essayer_pieges.Resultat:
    return essayer_pieges.Resultat(nom, ["S01"], ["S01"], list(defauts), mutant=mutant)


class TestVerdictDuBanc(unittest.TestCase):
    """Le code de sortie d'essayer_pieges (derouler, conclure) est essayé sans
    aucune variable d'environnement, donc dans le job « unitaires » de la CI du socle. Avant,
    seules des contre-épreuves --local (SOCLE_PYTHON_ESSAIS, lancées par aucun job) exigeaient
    le code 1 : « conclure → return 0 » passait toute la CI."""

    def derouler(
        self,
        temoin: list[str],
        pieges: Sequence[essayer_pieges.Resultat | Exception],
        mutants: list[essayer_pieges.Resultat],
        mode: essayer_pieges.Mode | None = None,
    ) -> tuple[int, str, dict[str, unittest.mock.Mock]]:
        """derouler avec le témoin, les pièges et les mutants simulés : (code, sortie, faux).
        Un piège donné par une exception la lève."""
        mode = mode or essayer_pieges.Mode(local=essayer_pieges.Local(Path(sys.executable), ()))
        dossiers = [Path(f"piege-{numero}") for numero in range(len(pieges))]
        choisis = list(essayer_pieges.MUTANTS[: len(mutants)])
        sortie = io.StringIO()
        faux = {
            "produire": unittest.mock.Mock(),
            "exiger_docker": unittest.mock.Mock(),
            "verifier_temoin": unittest.mock.Mock(return_value=temoin),
            "essayer": unittest.mock.Mock(side_effect=pieges),
            "essayer_mutant": unittest.mock.Mock(side_effect=mutants),
            "construire_image_de_tests": unittest.mock.Mock(),
            "retirer_image": unittest.mock.Mock(),
        }
        with tempfile.TemporaryDirectory() as dossier, unittest.mock.patch.multiple(
            essayer_pieges, **faux
        ), contextlib.redirect_stdout(sortie):
            code = essayer_pieges.derouler(Path(dossier), dossiers, mode, choisis)
        return code, sortie.getvalue(), faux

    def test_code_de_sortie(self) -> None:
        tue, vivant = _resultat("mutant:a", mutant=True), _resultat("mutant:b", "x", mutant=True)
        detecte, rate = _resultat("001-a"), _resultat("002-b", "socle_check ne relève pas S01")
        for nom, temoin, pieges, mutants, code, texte in (
            ("tout détecté et tué", [], [detecte], [tue], 0, "détecté(s) pour la raison"),
            ("témoin en défaut", ["S03"], [detecte], [tue], 1, "Le témoin n'est pas propre"),
            ("piège non détecté", [], [detecte, rate], [tue], 1, "NON DÉTECTÉ"),
            ("mutant non tué", [], [detecte], [tue, vivant], 1, "NON TUÉ"),
        ):
            with self.subTest(nom):
                obtenu, sortie, faux = self.derouler(temoin, pieges, mutants)
                self.assertEqual(obtenu, code, sortie)
                self.assertIn(texte, sortie)
                # Un témoin en défaut arrête tout : aucun piège ne prouverait rien.
                self.assertEqual(faux["essayer"].called, not temoin)
        for resultats, code in (([detecte, tue], 0), ([rate], 1), ([vivant], 1), ([], 0)):
            with self.subTest(resultats=[r.nom for r in resultats]), contextlib.redirect_stdout(
                io.StringIO()
            ):
                mode = essayer_pieges.Mode(statique=True)
                self.assertEqual(essayer_pieges.conclure(resultats, mode), code)

    def test_image_de_tests_posee_puis_retiree_en_mode_complet(self) -> None:
        """Mode complet : l'image de tests du témoin est construite après le témoin, donnée à
        chaque piège et mutant, et retirée même si un essai lève."""
        code, _, faux = self.derouler([], [_resultat("001-a")], [], essayer_pieges.Mode())
        self.assertEqual(code, 0)
        image = faux["construire_image_de_tests"].return_value
        faux["exiger_docker"].assert_called_once_with()
        self.assertIs(faux["essayer"].call_args.args[3].image, image)
        faux["retirer_image"].assert_called_once_with(image)
        retirer = unittest.mock.Mock()
        with unittest.mock.patch.object(essayer_pieges, "retirer_image", retirer), \
                self.assertRaises(RuntimeError):
            self.derouler_sans_retrait([RuntimeError("essai cassé")], retirer)
        retirer.assert_called_once()
        # Sans docker (--local, --statique) : ni image, ni retrait.
        _, _, faux = self.derouler([], [_resultat("001-a")], [])
        faux["construire_image_de_tests"].assert_not_called()
        faux["retirer_image"].assert_not_called()

    def derouler_sans_retrait(
        self, pieges: Sequence[essayer_pieges.Resultat | Exception], retirer: unittest.mock.Mock
    ) -> None:
        """derouler en mode complet, retirer_image laissé au faux donné (qui doit être appelé
        même quand un piège lève)."""
        with tempfile.TemporaryDirectory() as dossier, unittest.mock.patch.multiple(
            essayer_pieges,
            produire=unittest.mock.DEFAULT,
            exiger_docker=unittest.mock.DEFAULT,
            verifier_temoin=unittest.mock.Mock(return_value=[]),
            essayer=unittest.mock.Mock(side_effect=pieges),
            construire_image_de_tests=unittest.mock.DEFAULT,
        ), contextlib.redirect_stdout(io.StringIO()):
            self.assertIs(essayer_pieges.retirer_image, retirer)
            essayer_pieges.derouler(
                Path(dossier), [Path("p")] * len(pieges), essayer_pieges.Mode(), []
            )

    def test_essai_statique_reel_sur_un_attendu_fausse(self) -> None:
        """Contre-épreuve réelle, sans variable d'environnement : sur une copie du socle, l'ATTENDU
        d'un piège statique dit S12 au lieu de S02. essayer_pieges --statique le dit NON
        DÉTECTÉ et sort avec le code 1 (le job « pieges » serait rouge)."""
        nom = "002-nom-vague"
        with tempfile.TemporaryDirectory(prefix="socle-pieges-") as travail:
            socle = Path(travail, "socle")
            shutil.copytree(
                RACINE, socle,
                ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".ruff_cache"),
            )
            attendu = socle / "pieges/python" / nom / "ATTENDU"
            texte = attendu.read_text(encoding="utf-8")
            self.assertIn("\nS02\n", texte)
            attendu.write_text(texte.replace("\nS02\n", "\nS12\n"), encoding="utf-8")
            fini = subprocess.run(
                [sys.executable, "-B", str(socle / "scripts/essayer_pieges.py"), "--statique",
                 "--piege", nom, "--travail", str(Path(travail) / "espace")],
                capture_output=True, text=True, check=False, timeout=600,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        self.assertEqual(fini.returncode, 1, fini.stdout + fini.stderr)
        self.assertIn("NON DÉTECTÉ : socle_check ne relève pas S12", fini.stdout)
        self.assertIn("1 piège(s) non détecté(s) : 002-nom-vague", fini.stdout)


class TestTranches(unittest.TestCase):
    """Le job « pieges » en tranches, et chaque mutant sur ses seuls tests nommés,
    dans l'image de tests du témoin construite une fois."""

    def test_tranches_disjointes_et_completes(self) -> None:
        pieges = essayer_pieges.choisir([])
        mutants = list(essayer_pieges.MUTANTS)
        for nombre in (1, 3, 8):
            with self.subTest(nombre=nombre):
                parts = [
                    essayer_pieges.tranche(pieges, mutants, numero, nombre)
                    for numero in range(1, nombre + 1)
                ]
                vus = [d for p, _ in parts for d in p]
                noms = [m.nom for _, m in parts for m in m]
                self.assertEqual(sorted(vus), sorted(pieges))
                self.assertEqual(sorted(noms), sorted(m.nom for m in mutants))
                self.assertEqual(len(noms), len(set(noms)))
                # Stable : la même sélection donne les mêmes tranches.
                self.assertEqual(parts, [
                    essayer_pieges.tranche(pieges, mutants, numero, nombre)
                    for numero in range(1, nombre + 1)
                ])
                budgets = [b for b, _, _ in essayer_pieges.repartir(pieges, mutants, nombre)]
                le_plus_cher = max(
                    [essayer_pieges.budget_du_piege(d) for d in pieges]
                    + [essayer_pieges.budget_du_mutant(m) for m in mutants]
                )
                self.assertLessEqual(max(budgets) - min(budgets), le_plus_cher)
        analyser = essayer_pieges.analyser_arguments
        pieges_1, mutants_1 = essayer_pieges.selection(analyser(["--tranche", "1/2"]))
        pieges_2, mutants_2 = essayer_pieges.selection(analyser(["--tranche", "2/2"]))
        self.assertEqual(sorted(pieges_1 + pieges_2), pieges)
        self.assertEqual(len(mutants_1) + len(mutants_2), len(mutants))
        for valeur in ("0/2", "3/2", "1", "a/b", "1/100"):
            with self.subTest(valeur=valeur), self.assertRaises(SystemExit), \
                    unittest.mock.patch("sys.stderr"):
                analyser(["--tranche", valeur])

    def test_budgets(self) -> None:
        """Un piège statique coûte un assemblage ; un piège qui ne nomme que des tests, un
        lancement de pytest par processus ; S25 ou « migrations », l'étape tests complète ; un
        B.., l'étape execution ; un mutant à surcouches, deux lancements (contrôle)."""
        e = essayer_pieges
        cout = {d.name: e.budget_du_piege(d) for d in e.choisir([])}
        self.assertEqual(cout["001-chemin-hors-liste"], e.BUDGET_ASSEMBLAGE)
        self.assertEqual(
            cout["106-service-sans-test"], e.BUDGET_ASSEMBLAGE + e.BUDGET_ETAPE_TESTS
        )
        self.assertEqual(
            cout["105-cookie-a-l-execution"], e.BUDGET_ASSEMBLAGE + e.BUDGET_TESTS_NOMMES
        )
        with tempfile.TemporaryDirectory() as dossier:
            piege = Path(dossier, "199-essai")
            piege.mkdir()
            (piege / "ATTENDU").write_text("B07\n", encoding="utf-8")
            self.assertEqual(
                e.budget_du_piege(piege), e.BUDGET_ASSEMBLAGE + e.BUDGET_ETAPE_EXECUTION
            )
        mutants = {m.nom: m for m in e.choisir_mutants(["recopies-admises", "portee-retiree"])}
        avec, sans = mutants["recopies-admises"], mutants["portee-retiree"]
        self.assertTrue(avec.surcouches)
        self.assertFalse(sans.surcouches)
        self.assertEqual(e.budget_du_mutant(avec), 2 * e.budget_du_mutant(sans))

    def test_cibles_des_processus(self) -> None:
        cibles = essayer_pieges.cibles_des_processus
        self.assertEqual(cibles(()), [(p, list(c)) for p, c in essayer_pieges.PROCESSUS])
        self.assertEqual(
            cibles(["tests/socle/test_b.py::t", "tests/pages/test_a.py::t",
                    "tests/socle/test_a.py::t", "tests/socle/test_a.py::t"]),
            [("socle", ["tests/socle/test_a.py::t", "tests/socle/test_b.py::t"]),
             ("metier", ["tests/pages/test_a.py::t"])],
        )
        self.assertEqual(cibles(["tests/socle/"]), [("socle", ["tests/socle/"])])

    def test_options_des_conteneurs_celles_de_controler(self) -> None:
        """Les tests nommés tournent avec les options mêmes des conteneurs de l'étape tests :
        le tableau OPTIONS_CONTENEUR de controler.sh, évalué par bash, mot pour mot."""
        script = essayer_pieges.CONTROLER.read_text(encoding="utf-8")
        trouve = essayer_pieges.MOTIF_OPTIONS_CONTENEUR.search(script)
        assert trouve is not None
        fini = subprocess.run(
            ["bash", "-c", f"configs='/x y/configs'\nOPTIONS_CONTENEUR=(\n{trouve.group(1)}\n)\n"
             "printf '%s\\n' \"${OPTIONS_CONTENEUR[@]}\""],
            capture_output=True, text=True, check=True,
        )
        options = essayer_pieges.options_conteneur(Path("/x y/configs"))
        self.assertEqual(options, fini.stdout.splitlines())
        for attendu in (["--network", "none"], ["--read-only"], ["--user", "10001:10001"],
                        ["--volume", "/x y/configs:/socle/configs:ro"]):
            with self.subTest(attendu=attendu):
                debut = options.index(attendu[0])
                self.assertEqual(options[debut : debut + len(attendu)], attendu)
        for motif in (r"\n  AUCUN_TABLEAU=\((.*)\)", r"\n  (OPTIONS_CONTENEUR)=\("):
            with self.subTest(motif=motif), unittest.mock.patch.object(
                essayer_pieges, "MOTIF_OPTIONS_CONTENEUR", re.compile(motif)
            ), self.assertRaises(essayer_pieges.Refus):
                essayer_pieges.options_conteneur(Path("/x"))

    def test_tests_nommes_dans_l_image_de_tests(self) -> None:
        """Un mutant lance ses seuls tests nommés dans l'image du témoin (app en lecture seule) ;
        une app aux dépendances changées reprend l'étape tests complète."""
        mutant = essayer_pieges.choisir_mutants(["email-mal-lu"])[0]
        nommes = sorted({a.identifiant for a in essayer_pieges.attentes_du_mutant(mutant)})
        with tempfile.TemporaryDirectory() as dossier:
            temoin, app = Path(dossier, "temoin"), Path(dossier, "app")
            for racine in (temoin, app):
                racine.mkdir()
                (racine / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
                (racine / "uv.lock").write_text("version = 1\n", encoding="utf-8")
            image = essayer_pieges.ImageDeTests("socle-pieges-1:tests", temoin, Path("/c"))
            mode = essayer_pieges.Mode(image=image)
            with unittest.mock.patch.multiple(
                essayer_pieges,
                subprocess=unittest.mock.DEFAULT,
                lancer_etape=unittest.mock.DEFAULT,
                rapports_de_controler=unittest.mock.DEFAULT,
            ) as faux:
                faux["rapports_de_controler"].return_value = {"socle": "complet"}
                rapport = essayer_pieges.lancer_les_tests_imposes(
                    app, Path(dossier, "travail"), mode, nommes
                )
                self.assertIsInstance(rapport, str)  # junit.xml absent : rapport illisible
                faux["lancer_etape"].assert_not_called()
                (commande,), _ = faux["subprocess"].run.call_args
                self.assertEqual(commande[:2], ["docker", "run"])
                self.assertIn(f"{app}:/app:ro", commande)
                self.assertIn("--network", commande)
                debut = commande.index(image.nom)
                self.assertEqual(commande[debut - 2 : debut], ["--entrypoint", "python"])
                self.assertEqual(commande[-len(nommes) :], nommes)
                self.assertEqual(faux["subprocess"].run.call_count, 1)  # processus socle seul
                (app / "uv.lock").write_text("version = 2\n", encoding="utf-8")
                rapport = essayer_pieges.lancer_les_tests_imposes(
                    app, Path(dossier, "travail"), mode, nommes
                )
                self.assertEqual(rapport, "complet")
                faux["lancer_etape"].assert_called_once()

    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS"), "SOCLE_PYTHON_ESSAIS non défini (mode --local)"
    )
    def test_mutant_tue_dans_un_faux_conteneur(self) -> None:
        """Sans docker ici : un faux « docker run » lance la commande de lancer_pytest_conteneur
        sur l'hôte (volumes traduits en chemins, /app comme dossier courant). Le mutant
        email-mal-lu y est tué par son motif, et le témoin sans mutation passe : chemins de
        pytest.ini, du rapport JUnit et de l'app justes."""
        faux_docker = (
            "import os, subprocess, sys\n"
            "a = sys.argv[1:]\n"
            "assert a[0] == 'run', a\n"
            "volumes, env, i = {}, {}, 1\n"
            "while a[i] != '--entrypoint':\n"
            "    if a[i] == '--volume':\n"
            "        source, cible = a[i + 1].split(':')[:2]\n"
            "        volumes[cible] = source\n"
            "    if a[i] == '--env':\n"
            "        cle, valeur = a[i + 1].split('=', 1)\n"
            "        env[cle] = valeur\n"
            "    i += 2 if a[i] in ('--volume', '--env', '--tmpfs', '--user', '--cap-drop',\n"
            "        '--security-opt', '--memory', '--memory-swap', '--pids-limit',\n"
            "        '--network') else 1\n"
            "def hote(mot):\n"
            "    for cible, source in sorted(volumes.items(), key=lambda v: -len(v[0])):\n"
            "        mot = mot.replace('=' + cible + '/', '=' + source + '/')\n"
            "        if mot == cible or mot.startswith(cible + '/'):\n"
            "            mot = source + mot[len(cible):]\n"
            "    return mot\n"
            "assert a[i + 1] == 'python' and 'none' in a[:i], a\n"
            "commande = [os.environ['FAUX_PYTHON'], *map(hote, a[i + 3:])]\n"
            "sys.exit(subprocess.run(commande, cwd=volumes['/app'],\n"
            "    env={**os.environ, **env, 'HOME': os.environ['HOME']}).returncode)\n"
        )
        mutant = essayer_pieges.choisir_mutants(["email-mal-lu"])[0]
        nommes = sorted({a.identifiant for a in essayer_pieges.attentes_du_mutant(mutant)})
        with tempfile.TemporaryDirectory(prefix="socle-faux-docker-") as dossier:
            racine = Path(dossier)
            (racine / "bin").mkdir()
            docker = racine / "bin" / "docker"
            docker.write_text(f"#!{sys.executable}\n{faux_docker}", encoding="utf-8")
            docker.chmod(0o755)
            temoin = essayer_pieges.assembler(racine / "temoin", essayer_pieges.NOM_APP, [TEMOIN])
            app = essayer_pieges.assembler(racine / "mute", essayer_pieges.NOM_APP, [TEMOIN])
            for mutation in mutant.mutations:
                essayer_pieges.appliquer(app, mutation)
            configs = racine / "configs"
            shutil.copytree(essayer_pieges.OUTILLAGE / "configs", configs)
            image = essayer_pieges.ImageDeTests("faux:tests", temoin, configs)
            environnement = {
                "PATH": f"{racine / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
                "FAUX_PYTHON": os.environ["SOCLE_PYTHON_ESSAIS"],
                "PYTHONDONTWRITEBYTECODE": "1",
            }
            with unittest.mock.patch.dict(os.environ, environnement):
                tue = essayer_pieges.lancer_pytest_conteneur(image, app, racine / "t1", nommes)
                sain = essayer_pieges.lancer_pytest_conteneur(
                    image, temoin, racine / "t2", nommes
                )
            self.assertEqual(set(tue), {"socle"})
            resultat = essayer_pieges.Resultat(mutant.nom, [], mutant=True)
            essayer_pieges.verifier_mutant(resultat, mutant, tue["socle"])
            self.assertTrue(resultat.detecte, resultat.defauts)
            rapport = sain["socle"]
            self.assertNotIsInstance(rapport, str, rapport)
            assert not isinstance(rapport, str)
            self.assertEqual({c.issue for c in rapport[0]}, {"succes"})
            # Les tests nommés seuls ont tourné, et chacun a tourné.
            self.assertTrue(all(junit.cas_du_test(rapport[0], n) for n in nommes), rapport)
            self.assertEqual(
                len(rapport[0]), sum(len(junit.cas_du_test(rapport[0], n)) for n in nommes)
            )

    def test_piege_qui_ne_nomme_que_des_tests(self) -> None:
        """Mode complet : un piège qui ne nomme que des tests les lance dans l'image de tests ;
        S25 ou « migrations » demandent l'étape tests complète."""
        with tempfile.TemporaryDirectory() as dossier:
            temoin = Path(dossier, "temoin")
            temoin.mkdir()
            for nom in essayer_pieges.FICHIERS_DES_DEPENDANCES:
                (temoin / nom).write_text("x\n", encoding="utf-8")
            image = essayer_pieges.ImageDeTests("i:tests", temoin, Path("/c"))
            nomme = f"tests tests/socle/test_portee.py::test_x {'motif ' * 3}"
            for attendus, rapide in (([nomme], True), ([nomme, "S25"], False)):
                faux = {
                    "lancer_pytest_conteneur": unittest.mock.Mock(return_value={}),
                    "lancer_etape": unittest.mock.Mock(return_value=([], "")),
                    "rapports_de_controler": unittest.mock.Mock(return_value={}),
                    "constats_couverture": unittest.mock.Mock(return_value=[]),
                }
                with self.subTest(attendus=attendus), unittest.mock.patch.multiple(
                    essayer_pieges, **faux
                ):
                    resultat = essayer_pieges.Resultat("199-essai", attendus)
                    essayer_pieges.essayer_execution(
                        resultat, temoin, Path(dossier, "t"), Path(dossier), Path(dossier), image
                    )
                    self.assertEqual(faux["lancer_pytest_conteneur"].called, rapide)
                    self.assertEqual(faux["lancer_etape"].called, not rapide)


class TestBalayage(unittest.TestCase):
    """L'outil qui neutralise chaque garde exemptée de [gardes]."""

    def test_sans_refus(self) -> None:
        """SansRefus remplace chaque « raise X(…) » propre à la fonction par « pass »."""
        source = (
            "def f(x: int) -> int:\n    if x < 0:\n        raise ValueError(\n"
            '            "négatif é"\n        )\n    if x > 9: raise ValueError("grand")\n'
            "    try:\n        x += 1\n    except TypeError as e:\n"
            '        raise RuntimeError("t") from e\n    raise_ = x\n    return raise_\n\n\n'
            "def g() -> None:\n    return None\n"
        )
        with tempfile.TemporaryDirectory() as dossier:
            app = Path(dossier)
            (app / "m.py").write_text(source, encoding="utf-8")
            essayer_pieges.appliquer(app, essayer_pieges.SansRefus("m.py", "f"))
            texte = (app / "m.py").read_text(encoding="utf-8")
            self.assertNotIn("raise ", texte)
            self.assertIn("    if x < 0:\n        pass\n    if x > 9: pass\n", texte)
            self.assertIn("    except TypeError as e:\n        pass\n", texte)
            ast.parse(texte)
            self.assertIn("    raise_ = x\n    return raise_\n", texte)
            with self.assertRaisesRegex(essayer_pieges.MutationPerimee, "aucun « raise"):
                essayer_pieges.appliquer(app, essayer_pieges.SansRefus("m.py", "g"))

    def test_neutralisations(self) -> None:
        gardes = {g.identifiant: g for g in essayer_pieges.gardes_du_socle()}
        essais = {
            identifiant: [d for d, _ in essayer_pieges.neutralisations(gardes[identifiant])]
            for identifiant in (
                "socle/portee.py::Portee.verifier_nouveau",  # ne rend rien
                "socle/http.py::_verifier",  # rend une valeur et lève
                "socle/portee.py::_Sources.verifier_chargement",  # relais
                "socle/portee.py::_morceau_brut",  # décideur bool
            )
        }
        self.assertEqual(essais, {
            "socle/portee.py::Portee.verifier_nouveau": ["return None"],
            "socle/http.py::_verifier": ["refus retirés"],
            "socle/portee.py::_Sources.verifier_chargement": ["return None"],
            "socle/portee.py::_morceau_brut": ["return True", "return False"],
        })
        exemptees = essayer_pieges.exemptees()
        self.assertIn("socle/base.py::_verifier_url", exemptees)
        self.assertNotIn("socle/portee.py::_Sources.verifier_options", exemptees)
        for arguments in (["--balayer-exemptions"], ["--garde", "x"],
                          ["--local", "--python", "p", "--balayer-exemptions", "--mutants"]):
            with self.subTest(arguments), self.assertRaises(SystemExit), unittest.mock.patch(
                "sys.stderr"
            ):
                essayer_pieges.analyser_arguments(arguments)


IMPOSE ="tests/socle/test_get_n_ecrit_pas.py::test_parcourir_les_pages_ne_change_pas_la_base"
MOTIF_111 = (
    "Pages GET en erreur ou qui écrivent : … -> 500 (RequeteRefusee: requête refusée : valeurs "
    "de paramètres imposées"
)
PAGES_D_AUTRE = "tests/socle/test_objets_autrui.py::test_rien_d_essai_dans_les_pages_d_autre"


class TestMotifs(unittest.TestCase):
    """Le motif d'une ligne « tests » désigne UN assert du test nommé, par au
    moins 10 caractères du texte écrit dans son message (lu dans la source du test)."""

    def defaut(self, identifiant: str, motif: str, issue: str = "echec") -> str | None:
        attente = essayer_pieges.Attente(identifiant, issue, motif)
        return essayer_pieges.defaut_du_motif(attente)

    def test_score_fixe(self) -> None:
        score = essayer_pieges.score_fixe
        gabarit = ("Objets d'essai vus par ", None, " :\n", None)
        self.assertEqual(score("Objets d'essai vus", gabarit), 18)
        self.assertEqual(score("vus par autre@exemple.fr :", gabarit), 10)  # valeur au milieu
        self.assertEqual(score("autre@exemple.fr", gabarit), 0)  # valeur seule
        self.assertEqual(score("Objets vus", gabarit), 0)  # tout entier dans une valeur
        self.assertEqual(score("Objets vus", ("Objets d'essai vus",)), -1)  # n'en sort pas
        self.assertEqual(score("a?b", ("a\tb",)), 3)  # non imprimable : « ? » (junit)
        self.assertEqual(score("x", ()), -1)

    def test_motifs_generiques_refuses(self) -> None:
        for motif in (
            "AssertionError",  # préfixe de tout échec
            "GET",
            ":",
            "GET /demandes : ",  # valeurs et ponctuation : 3 caractères fixes
            "LigneJournal",  # une valeur (nom d'un modèle), pas un texte du test
            "Texte qui n'est dans aucun assert de ce test",
        ):
            with self.subTest(motif=motif):
                self.assertIsNotNone(self.defaut(IMPOSE, motif))

    def test_motif_de_deux_asserts_refuse(self) -> None:
        """« @exemple.fr » est écrit dans deux asserts du test : il n'en désigne aucun."""
        defaut = self.defaut(PAGES_D_AUTRE, "@exemple.fr")
        self.assertIsNotNone(defaut)
        assert defaut is not None
        self.assertIn("2 asserts", defaut)
        attente = essayer_pieges.Attente(PAGES_D_AUTRE, "echec", "@exemple.fr")
        self.assertIsNone(essayer_pieges.defaut_du_motif(attente, unique=False))  # mutants
        self.assertIsNone(self.defaut(PAGES_D_AUTRE, "vus par autre@exemple.fr"))

    def test_motifs_admis(self) -> None:
        for identifiant, motif in (
            (IMPOSE, MOTIF_111),
            (IMPOSE, "GET /demandes/nouvelle écrit : INSERT INTO demandes"),
            # Assert sans message : l'expression telle que pytest la réécrit.
            (essayer_pieges.MOTEUR_DE_LECTURE, "assert 0 == 1"),
            (PAGES_D_AUTRE, "Objets d'essai@exemple.fr vus par autre@exemple.fr"),
        ):
            with self.subTest(motif=motif):
                self.assertIsNone(self.defaut(identifiant, motif))

    def test_tests_erreur_ancre_dans_un_message_du_socle(self) -> None:
        nom = "tests/socle/test_roles.py::test_roles_exiges_tous_declares"
        self.assertIsNone(self.defaut(nom, "RuntimeError: rôle exigé mais absent", "erreur"))
        for motif in ("RuntimeError: refus", "RuntimeError", "rôle exigé mais absent de rien"):
            with self.subTest(motif=motif):
                self.assertIsNotNone(self.defaut(nom, motif, "erreur"))

    def test_test_introuvable(self) -> None:
        defaut = self.defaut("tests/socle/test_get_n_ecrit_pas.py::test_absent", "motif de dix")
        self.assertIn("introuvable", str(defaut))

    def test_attendu_refuse_et_piege_non_detecte(self) -> None:
        """lire_attendu refuse un motif générique ; essayer() rend le piège NON DÉTECTÉ (code
        1), sans le lancer : un test imposé vidé de son assert le provoque aussi."""
        with tempfile.TemporaryDirectory() as dossier:
            piege = Path(dossier, "199-essai")
            piege.mkdir()
            (piege / "ATTENDU").write_text(f"tests {IMPOSE} AssertionError\n", "utf-8")
            with self.assertRaisesRegex(essayer_pieges.MotifRefuse, "AssertionError"):
                essayer_pieges.lire_attendu(piege)
            mode = essayer_pieges.Mode(local=essayer_pieges.Local(Path(sys.executable), ()))
            with unittest.mock.patch.object(essayer_pieges, "assembler") as assembler:
                resultat = essayer_pieges.essayer(piege, Path(dossier), Path(dossier), mode)
            assembler.assert_not_called()
            self.assertFalse(resultat.detecte)
            self.assertIn("NON DÉTECTÉ", resultat.verdict)
            (piege / "ATTENDU").write_text(f"tests {IMPOSE} {MOTIF_111}\n", "utf-8")
            self.assertEqual(len(essayer_pieges.lire_attendu(piege)), 1)

    def test_un_test_vide_de_ses_asserts_ne_designe_plus_rien(self) -> None:
        """Le motif est lu dans la source : un test imposé vidé de ses assert (copie du socle)
        rend chaque motif qui le nomme invalide, pièges et mutants compris."""
        fichier, nom = IMPOSE.split("::")
        source = (RACINE / "python" / fichier).read_text(encoding="utf-8")
        corps = sans_assertions(source, nom)
        with tempfile.TemporaryDirectory() as dossier:
            copie = Path(dossier, fichier)
            copie.parent.mkdir(parents=True)
            copie.write_text(source, encoding="utf-8")
            essayer_pieges.appliquer(Path(dossier), essayer_pieges.Mutation(fichier, nom, corps))
            essayer_pieges._arbre.cache_clear()
            with unittest.mock.patch.object(
                essayer_pieges, "_source_du_test", return_value=copie
            ):
                defaut = self.defaut(IMPOSE, MOTIF_111)
            essayer_pieges._arbre.cache_clear()
        self.assertIsNotNone(defaut)

    def test_joker(self) -> None:
        """« … » (entouré d'espaces) vaut n'importe quel texte ; le score est
        celui du meilleur morceau seul (des bouts fixes épars ne désignent rien)."""
        trouve, score = essayer_pieges.motif_trouve, essayer_pieges.score_fixe
        self.assertTrue(trouve("Pages … -> 500 (Requete", "Pages GET : x -> 500 (RequeteRefusee"))
        self.assertFalse(trouve("Pages … -> 500 (Requete", "-> 500 (RequeteRefusee Pages"))
        self.assertFalse(trouve("Pages … -> 500 (Requete", "Pages -> 500 (AttributeError"))
        gabarit = ("Pages GET en erreur ou qui écrivent :\n", None)
        self.assertEqual(score("Pages GET en erreur ou qui écrivent : … -> 500 (X", gabarit), 37)
        self.assertEqual(score("Pages GET … écrivent", ("Pages GET : écrivent",)), 9)
        self.assertEqual(score("Pages … rien", ("Pages GET",)), -1)  # n'en sort pas
        # Bouts fixes épars : « GET » d'un côté, « -> » de l'autre ne font pas 10 caractères.
        epars = ("Parcours :\n", None, " GET ", None, " -> ", None, " (", None)
        self.assertLess(score("x GET y … z -> 500 (R", epars), essayer_pieges.MOTIF_MIN)

    def test_assert_de_toute_erreur_exige_le_refus_du_socle(self) -> None:
        """Un motif qui reprend « Pages GET en erreur ou qui écrivent » (ou
        « Saisies impossibles ou en erreur ») vaut pour toute exception d'une page ; il doit
        aller jusqu'au refus du socle (20 caractères d'un texte de python/socle)."""
        for motif in (
            "Pages GET en erreur ou qui écrivent",  # ancien motif du piège 111
            "Pages GET en erreur ou qui écrivent : … -> 500 (AttributeError: 'Select' object",
            "Pages GET en erreur ou qui écrivent : … -> 500 (",
        ):
            with self.subTest(motif=motif):
                defaut = self.defaut(IMPOSE, motif)
                self.assertIsNotNone(defaut)
                self.assertIn("vaut pour toute exception", str(defaut))
        self.assertIsNone(self.defaut(IMPOSE, MOTIF_111))
        saisies = "tests/socle/test_saisies.py::test_saisies_ni_recopiees_ni_montrees_a_autrui"
        self.assertIsNotNone(self.defaut(saisies, "Saisies impossibles ou en erreur"))
        self.assertIsNone(self.defaut(
            saisies,
            "Saisies impossibles ou en erreur : … -> 500 (RuntimeError: écriture refusée sur ",
        ))
        # Un motif qui ne reprend pas ce texte générique n'est pas concerné (101 : « écrit : »).
        self.assertIsNone(self.defaut(IMPOSE, "GET /demandes/nouvelle écrit : INSERT INTO"))

    def test_asserts_de_toute_erreur_existent(self) -> None:
        """Chaque texte de ASSERTS_DE_TOUTE_ERREUR est le texte fixe d'un assert d'un test
        imposé : renommé dans le test, la règle ne s'appliquerait plus à rien."""
        fixes = {
            morceau
            for a in junit.lire_attendus(RACINE / "python/tests/socle")
            for gabarits in essayer_pieges.asserts_du_test(essayer_pieges.identifiant_impose(a))
            for gabarit in gabarits
            for morceau in gabarit
            if morceau
        }
        for texte in essayer_pieges.ASSERTS_DE_TOUTE_ERREUR:
            with self.subTest(texte=texte):
                self.assertTrue(any(f.startswith(texte) for f in fixes), texte)


class TestInventaire(unittest.TestCase):
    """Chaque test imposé a son mutant, son piège ou une exemption écrite."""

    def test_inventaire_a_jour(self) -> None:
        self.assertEqual(essayer_pieges.defauts_de_l_inventaire(), [])

    def test_tous_les_tests_imposes_ont_un_mutant_ou_un_piege(self) -> None:
        """Les exemptions restent l'exception : chacune est relue ici."""
        with essayer_pieges.INVENTAIRE.open("rb") as fichier:
            donnees = tomllib.load(fichier)
        exemptes = sorted(
            nom
            for fichier, tests in donnees.items()
            if isinstance(tests, dict) and fichier != essayer_pieges.SECTION_GARDES
            for nom, entree in tests.items() if "exemption" in entree
        )
        # Deux tests des aides des tests imposés (test_saisies.py) et le composant de
        # pagination (gabarit du socle, qu'aucune altération du banc ne vise), relus ici.
        self.assertEqual(
            exemptes,
            [
                "test_entier_positif_essaie_les_identifiants_existants",
                "test_methodes_non_declarees_jamais_servies",
                "test_pagination_garde_les_filtres",
                "test_raison_du_refus_lue_dans_la_page",
            ],
        )

    def ecarts(self, transformer: Callable[[str], str]) -> list[str]:
        texte = essayer_pieges.INVENTAIRE.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier, "INVENTAIRE.toml")
            chemin.write_text(transformer(texte), encoding="utf-8")
            return essayer_pieges.defauts_de_l_inventaire(chemin)

    def test_ecarts_refuses(self) -> None:
        retirer = "test_rafale_d_ecritures_sans_blocage = "
        for nom, transformer, attendu in (
            (
                "test imposé absent",
                lambda t: "\n".join(
                    ligne for ligne in t.splitlines() if not ligne.startswith(retirer)
                ),
                "absent de l'inventaire",
            ),
            (
                "mutant déclaré qui ne nomme pas le test",
                lambda t: t.replace('["validations-sans-reserve-de-fils"]',
                                    '["validations-sans-reserve-de-fils", "parcours-vide"]'),
                "mutants déclarés",
            ),
            (
                "mutant qui nomme le test, non déclaré",
                lambda t: t.replace(
                    'test_matrice_des_roles = { mutants = ["admin-de-l-app-ignore", ',
                    "test_matrice_des_roles = { mutants = [",
                ),
                "test_matrice_des_roles : mutants déclarés",
            ),
            (
                "exemption d'un test couvert",
                lambda t: t.replace(
                    '{ mutants = ["validations-sans-reserve-de-fils"] }',
                    '{ exemption = "' + "raison " * 12 + '" }',
                ),
                "exempté, mais couvert",
            ),
            (
                "exemption sans raison",
                lambda t: t.replace(
                    t[t.index('test_methodes_non_declarees_jamais_servies = '):].split("\n")[0],
                    'test_methodes_non_declarees_jamais_servies = { exemption = "Starlette" }',
                ),
                "sans raison écrite",
            ),
            (
                "entrée qui n'est pas un test imposé",
                lambda t: t + '\n["test_inconnu.py"]\ntest_x = { exemption = "' + "r" * 70
                + '" }\n',
                "pas un test imposé",
            ),
            ("version absente", lambda t: t.replace("version = 1", ""), "version = 1"),
            ("illisible", lambda t: t + "\n[[", "illisible"),
        ):
            with self.subTest(nom):
                ecarts = self.ecarts(transformer)
                self.assertTrue(any(attendu in e for e in ecarts), ecarts)


class TestGardes(unittest.TestCase):
    """Chaque garde du socle (fonction qui lève un refus qu'elle crée, qu'elle
    rende une valeur ou non) a son mutant, son piège ou une exemption écrite (section
    [gardes] d'INVENTAIRE.toml)."""

    def test_gardes_relevees_dans_l_ast(self) -> None:
        gardes = {g.identifiant: g for g in essayer_pieges.gardes_du_socle()}
        for identifiant in (
            "socle/app.py::_Garde._verifier_route",  # méthodes admises
            "socle/portee.py::_refus_des_valeurs_imposees",  # .params(), entrée
            "socle/portee.py::verifier_parametres",  # .params(), exécution
            "socle/portee.py::_Controle.verifier_valeurs",  # .params(), résultat
            "socle/portee.py::enregistrer",
            "socle/roles.py::_emails",
            "socle/identite.py::_Garde.__call__",  # async
            "socle/portee.py::SessionProtegee.connection",  # -> NoReturn
        ):
            with self.subTest(identifiant):
                self.assertIn(identifiant, gardes)
        # Rendre une valeur n'en fait pas moins une garde. socle.http._verifier
        # (seule garde des sorties réseau) rend l'adresse lue, identite._email l'e-mail.
        for identifiant in (
            "socle/http.py::_verifier",
            "socle/identite.py::_email",
            "socle/objets.py::Depot.agreger",
            "socle/fichiers.py::lire_envoi",
        ):
            with self.subTest(identifiant):
                self.assertEqual(gardes[identifiant].genre, essayer_pieges.GARDE)
        self.assertTrue(any(
            "sorties_reseau" in m for m in gardes["socle/http.py::_verifier"].messages
        ))
        # Ne lève rien qu'elle crée : pas une garde.
        self.assertNotIn("socle/reglages.py::reglages", gardes)
        self.assertGreaterEqual(len(gardes), 100)
        message = gardes["socle/portee.py::_refus_des_valeurs_imposees"].messages
        self.assertTrue(any("valeurs de paramètres imposées" in m for m in message), message)

    def test_decideurs_releves(self) -> None:
        """Les fonctions qui décident d'un refus sans lever (bool,
        str | None, list[str], ou relais -> None) sont relevées de proche en proche depuis les
        gardes ; celles qu'une ancienne vérification neutralisait sans signal en sont."""
        gardes = {g.identifiant: g for g in essayer_pieges.gardes_du_socle()}
        decideur = essayer_pieges.DECIDEUR
        for identifiant in (
            "socle/portee.py::_type_admis",
            "socle/portee.py::_Sources.verifier_chargement",
            "socle/portee.py::_morceau_brut",
            "socle/objets.py::Depot.peut_modifier",
            "socle/portee.py::_cle_json_admise",
            "socle/portee.py::_motif_refuse",
            "socle/app.py::_figer_dependant",
            "socle/figer.py::classes_modifiees",
        ):
            with self.subTest(identifiant):
                self.assertIn(identifiant, gardes)
                self.assertEqual(gardes[identifiant].genre, decideur)
                # Relevé de proche en proche : celle qui l'appelle est une garde ou un décideur.
                self.assertIn(gardes[identifiant].appelee_par, gardes)
        for garde in gardes.values():
            self.assertEqual(garde.genre == decideur, bool(garde.appelee_par), garde.identifiant)
        # Un refus rendu (str | None) est un message que le motif d'un piège peut citer.
        self.assertTrue(any(
            "motif de like/contains" in m for m in gardes["socle/portee.py::_motif_refuse"].messages
        ))
        # Rend un objet (pas une décision), ou n'est appelée par aucune garde : pas un décideur.
        for identifiant in ("socle/portee.py::_brute", "socle/portee.py::_nom",
                            "socle/reglages.py::reglages"):
            self.assertNotIn(identifiant, gardes)
        self.assertGreaterEqual(sum(g.genre == decideur for g in gardes.values()), 40)

    def test_decideur_ajoute_au_socle_sans_entree(self) -> None:
        """Un décideur ajouté (appelé dans la condition d'une garde) sans entrée est refusé, avec
        la garde qui l'appelle ; une fonction qui rend un objet n'en est pas un."""
        with tempfile.TemporaryDirectory() as dossier:
            racine = Path(dossier)
            for chemin in (RACINE / "python/socle").glob("*.py"):
                shutil.copyfile(chemin, racine / chemin.name)
            with (racine / "roles.py").open("a", encoding="utf-8") as fichier:
                fichier.write(
                    "\n\ndef _nom_admis(nom: str) -> bool:\n    return bool(nom)\n\n\n"
                    "def _nettoye(nom: str) -> str:\n    return nom.strip()\n\n\n"
                    "def _verifier_nom_court(nom: str) -> None:\n"
                    "    if not _nom_admis(_nettoye(nom)):\n"
                    "        raise ValueError(\"nom refusé\")\n\n\n"
                    # Méthodes appelées par un nom local dont la source dit la classe.
                    "class _Juge:\n"
                    "    def refus(self, nom: str) -> str | None:\n"
                    "        return None if nom else \"nom vide\"\n\n\n"
                    "class _Arbitre:\n"
                    "    def admis(self, nom: str) -> bool:\n"
                    "        return bool(nom)\n\n\n"
                    "def _arbitre() -> _Arbitre:\n"
                    "    return _Arbitre()\n\n\n"
                    "def _verifier_nom_long(nom: str, juge: _Juge | None) -> None:\n"
                    "    arbitre = _arbitre()\n"
                    "    if juge is not None and juge.refus(nom) or not arbitre.admis(nom):\n"
                    "        raise ValueError(\"nom refusé\")\n"
                )
            gardes = {g.identifiant: g for g in essayer_pieges.gardes_du_socle(racine)}
            ajoute = gardes["socle/roles.py::_nom_admis"]
            self.assertEqual(
                (ajoute.genre, ajoute.appelee_par),
                (essayer_pieges.DECIDEUR, "socle/roles.py::_verifier_nom_court"),
            )
            self.assertNotIn("socle/roles.py::_nettoye", gardes)
            self.assertNotIn("socle/roles.py::_arbitre", gardes)  # rend un objet
            for methode in ("socle/roles.py::_Juge.refus", "socle/roles.py::_Arbitre.admis"):
                self.assertEqual(
                    (gardes[methode].genre, gardes[methode].appelee_par),
                    (essayer_pieges.DECIDEUR, "socle/roles.py::_verifier_nom_long"),
                )
            with unittest.mock.patch.object(
                essayer_pieges, "gardes_du_socle", return_value=tuple(gardes.values())
            ):
                ecarts = essayer_pieges.defauts_de_l_inventaire()
        self.assertTrue(any(
            "socle/roles.py::_nom_admis : décideur absent de l'inventaire" in e
            and "appelé par socle/roles.py::_verifier_nom_court" in e
            for e in ecarts
        ), ecarts)

    def test_couches_de_params_et_methodes_couvertes(self) -> None:
        """Les gardes qu'on retirait sans signal ont chacune leur preuve."""
        couverture = essayer_pieges.couverture_des_gardes()
        for identifiant, genre, nom in (
            # Exemptions périmées remplacées par leurs mutants.
            ("socle/portee.py::Portee.verifier_nouveau", "mutants", "creation-hors-portee"),
            ("socle/portee.py::Portee.verifier_modification", "mutants",
             "modification-hors-portee"),
            # Gardes autrefois sans mutant.
            ("socle/portee.py::_motif_refuse", "mutants", "motif-like-libre"),
            ("socle/portee.py::_cle_json_admise", "mutants", "cle-json-libre"),
            ("socle/app.py::_figer_dependant", "mutants", "dependant-libre"),
            ("socle/portee.py::_refus_des_valeurs_imposees", "mutants", "params-entree"),
            ("socle/portee.py::verifier_parametres", "mutants", "params-execution"),
            ("socle/app.py::_Garde._verifier_route", "pieges", "112-methode-non-admise"),
            ("socle/roles.py::_emails", "pieges", "113-role-elargi-a-l-execution"),
            ("socle/portee.py::enregistrer", "pieges", "114-deux-depots-en-desaccord"),
            ("socle/reglages.py::_verifier_deploiement", "pieges", "115-base-rechargee"),
        ):
            with self.subTest(identifiant):
                self.assertIn(nom, couverture[identifiant][genre])

    def test_piege_rattache_par_le_refus_qu_il_cite(self) -> None:
        """Un motif ne rattache un piège à une garde que s'il reprend 20 caractères d'un de
        ses messages, hors du texte que l'assert du test écrit lui-même."""
        garde = essayer_pieges.Garde("socle/x.py::g", ("requête refusée : valeurs imposées",))
        cite = essayer_pieges.cite_la_garde
        self.assertTrue(cite("Pages … (RequeteRefusee: requête refusée : valeurs", garde))
        self.assertFalse(cite("refusée : val", garde))  # moins de 20 caractères
        self.assertFalse(cite("requête refusée : valeurs", garde, ["requête refusée : valeurs"]))

    def ecarts(self, transformer: Callable[[str], str]) -> list[str]:
        texte = essayer_pieges.INVENTAIRE.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier, "INVENTAIRE.toml")
            chemin.write_text(transformer(texte), encoding="utf-8")
            return [
                e for e in essayer_pieges.defauts_de_l_inventaire(chemin) if "socle/" in e
                and "tests/socle/" not in e or "[gardes" in e
            ]

    def test_ecarts_refuses(self) -> None:
        ligne_params = "_refus_des_valeurs_imposees = { mutants = ["
        for nom, transformer, attendu in (
            (
                "garde absente",
                lambda t: "\n".join(
                    ligne for ligne in t.splitlines() if not ligne.startswith(ligne_params)
                ),
                "garde absente de l'inventaire",
            ),
            (
                "mutant déclaré qui ne la vise pas",
                lambda t: t.replace(
                    '"Portee.verifier_suppression" = { mutants = ["suppression-hors-portee"] }',
                    '"Portee.verifier_suppression" = { mutants = ["parcours-vide"] }',
                ),
                "mutants déclarés",
            ),
            (
                "piège qui la cite, non déclaré",
                lambda t: t.replace(
                    'enregistrer = { pieges = ["114-deux-depots-en-desaccord"] }',
                    'enregistrer = { exemption = "' + "raison " * 12 + '" }',
                ),
                "exempté, mais couvert",
            ),
            (
                "entrée qui n'est pas une garde",
                lambda t: t.replace(
                    '[gardes."roles.py"]',
                    '[gardes."roles.py"]\nroles = { exemption = "' + "r" * 70 + '" }',
                ),
                "pas une garde du socle",
            ),
            (
                "section absente",
                lambda t: t[: t.index("# Gardes du socle")],
                "[gardes] absente",
            ),
        ):
            with self.subTest(nom):
                ecarts = self.ecarts(transformer)
                self.assertTrue(any(attendu in e for e in ecarts), ecarts)

    def test_garde_ajoutee_au_socle_sans_entree(self) -> None:
        """Une fonction de vérification ajoutée au socle (lève un refus, qu'elle rende une valeur
        ou non) est une garde de plus : sans entrée dans l'inventaire, refusée."""
        with tempfile.TemporaryDirectory() as dossier:
            racine = Path(dossier)
            for chemin in (RACINE / "python/socle").glob("*.py"):
                shutil.copyfile(chemin, racine / chemin.name)
            with (racine / "roles.py").open("a", encoding="utf-8") as fichier:
                fichier.write(
                    "\n\ndef _verifier_nouveau(nom: str) -> None:\n"
                    "    if not nom:\n        raise ValueError(\"nom vide\")\n"
                    "\n\ndef _adresse_lue(adresse: str) -> str:\n"
                    "    if not adresse.startswith(\"https://\"):\n"
                    "        raise ValueError(\"https seulement\")\n"
                    "    return adresse\n"
                )
            gardes = essayer_pieges.gardes_du_socle(racine)
            for nom in ("_verifier_nouveau", "_adresse_lue"):
                self.assertIn(f"socle/roles.py::{nom}", {g.identifiant for g in gardes})
            with unittest.mock.patch.object(
                essayer_pieges, "gardes_du_socle", return_value=gardes
            ):
                ecarts = essayer_pieges.defauts_de_l_inventaire()
        for nom in ("_verifier_nouveau", "_adresse_lue"):
            self.assertTrue(
                any(f"socle/roles.py::{nom} : garde absente" in e for e in ecarts), ecarts
            )


class TestAsserts(unittest.TestCase):
    """Chaque assert d'un test imposé est désigné par un motif (mutant ou piège)
    ou rangé dans une catégorie de [asserts] avec sa raison écrite."""

    RAFALE = (
        "test_ecritures_simultanees.py::test_rafale_d_ecritures_sans_blocage : Statuts de la "
        "rafale"
    )

    def ecarts(self, transformer: Callable[[str], str]) -> list[str]:
        texte = essayer_pieges.INVENTAIRE.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier, "INVENTAIRE.toml")
            chemin.write_text(transformer(texte), encoding="utf-8")
            return essayer_pieges.defauts_de_l_inventaire(chemin)

    def test_etiquettes(self) -> None:
        etiquettes = [
            e for e, _g in essayer_pieges.asserts_etiquetes(
                "tests/socle/test_get_n_ecrit_pas.py::test_le_moteur_de_lecture_refuse_d_ecrire"
            )
        ]
        # Ordre de la source ; assert sans message : son expression ; pytest.raises(…).
        self.assertEqual(len(etiquettes), 2, etiquettes)
        self.assertTrue(etiquettes[0].startswith("assert connexion.exec_driver_sql("), etiquettes)
        self.assertEqual(etiquettes[1], "pytest.raises(DBAPIError)")
        self.assertIn(self.RAFALE.split(" : ", 1)[1], [
            e for e, _g in essayer_pieges.asserts_etiquetes(
                "tests/socle/" + self.RAFALE.split(" : ", 1)[0]
            )
        ])

    def test_ecarts_refuses(self) -> None:
        bac = (
            '    "test_integrite.py::test_cadre_intact_apres_le_demarrage : Bac à sable '
            'remplacé.",\n'
        )
        for nom, transformer, attendu in (
            ("assert sans motif non rangé", lambda t: t.replace(bac, ""), "absent de [asserts]"),
            (
                "assert désigné rangé quand même",
                lambda t: t.replace(bac, bac + f'    "{self.RAFALE}",\n'),
                "mais désigné par un motif",
            ),
            (
                "rangé deux fois",
                lambda t: t + "\n[asserts.encore]\nraison = \"" + "r" * 70
                + '"\nasserts = [\n' + bac + "]\n",
                "rangé deux fois",
            ),
            (
                "raison trop courte",
                lambda t: t.replace(
                    t[t.index("[asserts.filets]\nraison = "):].split("\n")[1],
                    'raison = "filet"',
                ),
                "raison écrite d'au moins",
            ),
            (
                "section absente",
                lambda t: t[: t.index("# Asserts des tests imposés qu'aucun motif")],
                "[asserts] absente",
            ),
        ):
            with self.subTest(nom):
                ecarts = self.ecarts(transformer)
                self.assertTrue(any(attendu in e for e in ecarts), ecarts)

    def test_mutant_retire_son_assert_apparait(self) -> None:
        """Le mutant validations-sans-reserve-de-fils retiré : « Statuts de la rafale » n'est
        plus désigné par aucun motif, et l'inventaire le refuse."""
        mutants = tuple(
            m for m in essayer_pieges.MUTANTS if m.nom != "validations-sans-reserve-de-fils"
        )
        with unittest.mock.patch.object(essayer_pieges, "MUTANTS", mutants):
            self.assertIn(self.RAFALE, essayer_pieges.asserts_sans_motif())
            ecarts = essayer_pieges.defauts_des_asserts(
                tomllib.loads(essayer_pieges.INVENTAIRE.read_text(encoding="utf-8"))["asserts"]
            )
        self.assertIn(self.RAFALE, " ".join(ecarts))

    def test_assert_ajoute_sans_motif(self) -> None:
        origine = essayer_pieges.asserts_etiquetes
        nouveau = ("Nouvel assert du socle sans motif", [("Nouvel assert du socle sans motif",)])

        def avec_un_assert(identifiant: str) -> list[tuple[str, list[essayer_pieges.Gabarit]]]:
            ajout = [nouveau] if identifiant.endswith("::test_routeurs_figes") else []
            return origine(identifiant) + ajout

        with unittest.mock.patch.object(
            essayer_pieges, "asserts_etiquetes", side_effect=avec_un_assert
        ):
            ecarts = essayer_pieges.defauts_de_l_inventaire()
        self.assertEqual(
            [e for e in ecarts if "Nouvel assert" in e],
            [
                "test_declarations_figees.py::test_routeurs_figes : Nouvel assert du socle sans "
                "motif : assert qu'aucun motif de mutant ou de piège ne désigne, absent de "
                "[asserts] ; écris le mutant ou le piège qui le fait échouer, ou range-le dans "
                "une catégorie avec sa raison"
            ],
        )


def sans_assertions(source: str, nom: str) -> str:
    """Corps de la fonction `nom`, chaque assert remplacé par « pass » (le reste tourne)."""

    class SansAssert(ast.NodeTransformer):
        def visit_Assert(self, noeud: ast.Assert) -> ast.stmt:  # noqa: N802 - API d'ast
            return ast.copy_location(ast.Pass(), noeud)

    fonction = next(
        n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == nom
    )
    fonction = SansAssert().visit(fonction)
    return "\n".join(ast.unparse(instruction) for instruction in fonction.body)


class TestTemoin(unittest.TestCase):
    def colonnes_des_modeles(self) -> dict[str, set[str]]:
        """Colonnes de chaque table des modèles du témoin : celles du socle (selon la base du
        modèle), chaque mapped_column(…) et chaque colonne_fichier() (socle.fichiers, D3 :
        une colonne différée) ; une relation (relationship) n'en est pas une."""
        tables: dict[str, set[str]] = {}
        for chemin in sorted((TEMOIN / "app/modeles").glob("*.py")):
            for classe in ast.parse(chemin.read_text(encoding="utf-8")).body:
                if not isinstance(classe, ast.ClassDef):
                    continue
                bases = {b.id for b in classe.bases if isinstance(b, ast.Name)}
                nom = next(
                    (
                        n.value.value for n in classe.body
                        if isinstance(n, ast.Assign)
                        and [ast.unparse(c) for c in n.targets] == ["__tablename__"]
                        and isinstance(n.value, ast.Constant)
                    ),
                    None,
                )
                if not isinstance(nom, str):
                    continue
                socle = COLONNES_PROPRIETAIRE if "ModeleProprietaire" in bases else COLONNES_COMMUN
                tables[nom] = socle | {
                    n.target.id
                    for n in classe.body
                    if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
                    and isinstance(n.value, ast.Call)
                    and ast.unparse(n.value.func) in {"mapped_column", "colonne_fichier"}
                }
        return tables

    def test_migration_conforme_au_modele(self) -> None:
        texte = (TEMOIN / "migrations/versions/0001_demandes.py").read_text(encoding="utf-8")
        migration = {
            table: set(re.findall(r'sa\.Column\("([a-z_]+)"', corps))
            for table, corps in re.findall(
                r'op\.create_table\(\s*"([a-z_]+)",(.*?)\n    \)', texte, re.DOTALL
            )
        }
        self.assertIn("demandes", migration)
        self.assertEqual(migration, self.colonnes_des_modeles())
        self.assertIn('revision: str = "0001"', texte)
        self.assertIn("down_revision: str | Sequence[str] | None = None", texte)
        index = set(re.findall(r'op\.f\("(ix_demandes_[a-z_]+)"\), "demandes"', texte))
        self.assertLessEqual({"ix_demandes_proprietaire", "ix_demandes_statut"}, index)

    def test_deploy_et_donnees_fictives(self) -> None:
        self.assertIn('"nom": "temoin"', (TEMOIN / "deploy.json").read_text(encoding="utf-8"))
        generer = (TEMOIN / "tests/donnees_fictives/generer.py").read_text(encoding="utf-8")
        self.assertNotIn("random", generer)
        for chemin in TEMOIN.rglob("*"):
            if chemin.is_file():
                texte = chemin.read_text(encoding="utf-8")
                adresses = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", texte)
                # app/acces.py liste des personnes : domaine réservé .test (S13 refuse exemple.fr
                # dans app/, réservé aux essais).
                fin = ".test" if chemin.name == "acces.py" else "@exemple.fr"
                with self.subTest(chemin=chemin.name):
                    self.assertTrue(all(a.endswith(fin) for a in adresses), adresses)


if __name__ == "__main__":
    unittest.main()
