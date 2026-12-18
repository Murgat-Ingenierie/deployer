"""Tests de la CI centrale (ARCHITECTURE.md §8) : cadrage, rapport JUnit, boîte noire, workflows.

Bibliothèque standard seulement. La boîte noire est essayée contre une fausse app servie par
http.server dans le test, conforme ou fautive selon le cas.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import hashlib
import importlib.util
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
import unittest
import unittest.mock
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
OUTILLAGE = RACINE / "outillage"
sys.dont_write_bytecode = True
sys.path.insert(0, str(OUTILLAGE))
sys.path.insert(0, str(RACINE / "scripts"))

import boite_noire  # noqa: E402
import cadrage  # noqa: E402
import junit  # noqa: E402
import publier  # noqa: E402

# Organisation GitHub du socle, lue dans les références publiées (publier.py la réécrit) : aucun
# test n'écrit son nom en dur, la suite reste verte après « publier.py --organisation X ».
ORGANISATION = publier.organisation_actuelle(RACINE)
DEPOT_SOCLE = f"{ORGANISATION}/socle"
NOM = "temoin"
ORIGINE = f"https://{NOM}.exemple.invalid"
VERSION = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
APPELANTS = {
    "python": RACINE / "python/.github/workflows/controles.yml",
    "amorce": RACINE / "amorce/.github/workflows/controles.yml",
}
# Source unique des noms de variables (motif, noms et préfixes réservés) : socle_check, cadrage.py
# et le Makefile de l'app la lisent.
VARIABLES_RESERVEES = RACINE / "python/.squelette/variables_reservees.toml"


def poser_appelant(app: Path, stack: str, version: str = VERSION) -> Path:
    """L'appelant publié par le socle pour cette stack, ramené à `version`."""
    texte = APPELANTS[stack].read_text(encoding="utf-8").replace(f"@v{VERSION}", f"@v{version}")
    chemin = app / ".github/workflows/controles.yml"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    return chemin


def lancer(fonction: Callable[[list[str]], int], arguments: list[str]) -> tuple[int, str]:
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(io.StringIO()):
        code = fonction(arguments)
    return code, sortie.getvalue()


def codes(sortie: str) -> set[str]:
    return set(re.findall(r"\b([BCJ][0-9]{2})\b", sortie))


# --- Cadrage ---------------------------------------------------------------------------------


class TestCadrage(unittest.TestCase):
    def setUp(self) -> None:
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.socle = Path(dossier.name, "socle")
        self.app = Path(dossier.name, "app")
        self.socle.mkdir()
        self.version_socle("0.1.0")
        (self.app / ".squelette").mkdir(parents=True)

    def version_socle(self, version: str) -> None:
        """Socle factice à `version` : VERSION, modèles des appelants et source unique des noms
        de variables (copie de celle du socle)."""
        (self.socle / "VERSION").write_text(version + "\n", encoding="utf-8")
        for stack in APPELANTS:
            poser_appelant(self.socle / stack, stack, version)
        source = self.socle / cadrage.SOURCE_VARIABLES
        if not source.exists():
            source.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(VARIABLES_RESERVEES, source)

    def poser(
        self, stack: str = "python", version: str = "0.1.0", appelant: str | None = None
    ) -> None:
        (self.app / ".squelette/stack.toml").write_text(f'stack = "{stack}"\n', encoding="utf-8")
        (self.app / ".squelette/version").write_text(version + "\n", encoding="utf-8")
        if stack in APPELANTS:
            poser_appelant(self.app, stack, appelant or version)

    def poser_deploy(self, donnees: object) -> None:
        (self.app / "deploy.json").write_text(json.dumps(donnees), encoding="utf-8")

    def cadrer(self, *options: str) -> tuple[int, str]:
        arguments = ["--socle", str(self.socle), "--app", str(self.app), *options]
        return lancer(cadrage.principal, arguments)

    def test_app_python_conforme(self) -> None:
        self.poser()
        code, sortie = self.cadrer()
        self.assertEqual(code, 0)
        self.assertEqual(sortie.splitlines(), ["stack=python", "version=0.1.0"])

    def test_amorce_conforme(self) -> None:
        self.poser("amorce")
        (self.app / "docs").mkdir()
        code, sortie = self.cadrer()
        self.assertEqual(code, 0)
        self.assertIn("stack=amorce", sortie)

    def test_version_differente(self) -> None:
        self.poser(version="0.2.0")
        code, sortie = self.cadrer()
        self.assertEqual(code, 1)
        self.assertEqual(codes(sortie), {"C02"})

    def test_version_absente(self) -> None:
        (self.app / ".squelette/stack.toml").write_text('stack = "python"\n', encoding="utf-8")
        code, sortie = self.cadrer()
        self.assertEqual((code, codes(sortie)), (1, {"C02"}))

    def test_stack_inconnue(self) -> None:
        self.poser("nextjs")
        code, sortie = self.cadrer()
        self.assertEqual((code, codes(sortie)), (1, {"C01"}))

    def test_stack_toml_invalide(self) -> None:
        self.poser()
        (self.app / ".squelette/stack.toml").write_text("stack = \n", encoding="utf-8")
        code, sortie = self.cadrer()
        self.assertEqual((code, codes(sortie)), (1, {"C01"}))

    def test_lien_symbolique_refuse(self) -> None:
        self.poser()
        cible = self.app / "ailleurs.toml"
        cible.write_text('stack = "python"\n', encoding="utf-8")
        (self.app / ".squelette/stack.toml").unlink()
        (self.app / ".squelette/stack.toml").symlink_to(cible)
        code, sortie = self.cadrer()
        self.assertEqual((code, codes(sortie)), (1, {"C01"}))

    def test_amorce_avec_du_code(self) -> None:
        self.poser("amorce")
        (self.app / "app").mkdir()
        (self.app / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
        code, sortie = self.cadrer()
        self.assertEqual((code, codes(sortie)), (1, {"C03"}))
        self.assertIn("Dockerfile", sortie)

    def test_deploy_conforme(self) -> None:
        self.poser()
        variables = [{"nom": "CLE_API", "secret": True, "obligatoire": True, "description": "x"}]
        self.poser_deploy({"nom": NOM, "variables": variables})
        code, sortie = self.cadrer("--deploy")
        self.assertEqual(code, 0)
        self.assertEqual(sortie.splitlines()[2:], [f"nom={NOM}", "variable=CLE_API"])

    def test_deploy_ignore_pour_l_amorce(self) -> None:
        self.poser("amorce")
        code, sortie = self.cadrer("--deploy")
        self.assertEqual(code, 0)
        self.assertNotIn("nom=", sortie)

    def test_deploy_fautifs(self) -> None:
        self.poser()
        fautifs = {
            "nom invalide": {"nom": "Temoin!"},
            "nom absent": {"variables": []},
            "variable réservée": {"nom": NOM, "variables": [{"nom": "PYTHONPATH"}]},
            "variable de plateforme": {"nom": NOM, "variables": [{"nom": "APP_URL"}]},
            "variable mal nommée": {"nom": NOM, "variables": [{"nom": "a b"}]},
            "variables pas en liste": {"nom": NOM, "variables": {"nom": "X"}},
            "pas un objet": [NOM],
        }
        for cas, donnees in fautifs.items():
            with self.subTest(cas):
                self.poser_deploy(donnees)
                code, sortie = self.cadrer("--deploy")
                self.assertEqual((code, codes(sortie)), (1, {"C04"}))

    def test_fichiers_trop_imbriques(self) -> None:
        """Un deploy.json ou un stack.toml imbriqué sur 20 000 niveaux (moins de
        64 Ko) donne un constat C04 ou C01 au format github, code 1, jamais une trace
        RecursionError."""
        imbrique = "[" * 20000 + "]" * 20000
        self.poser()
        (self.app / "deploy.json").write_text(
            f'{{"nom": "{NOM}", "variables": {imbrique}}}', encoding="utf-8"
        )
        code, sortie = self.cadrer("--deploy", "--porte", "--format", "github")
        self.assertEqual((code, codes(sortie)), (1, {"C04"}), sortie)
        self.assertRegex(sortie, r"^::error file=deploy\.json,line=1,title=C04::.*trop imbriqué")
        self.assertNotIn("RecursionError", sortie)
        self.poser()
        (self.app / ".squelette/stack.toml").write_text(
            f'stack = "python"\nx = {imbrique}\n', encoding="utf-8"
        )
        code, sortie = self.cadrer("--porte", "--format", "github")
        self.assertEqual((code, codes(sortie)), (1, {"C01"}), sortie)
        self.assertIn("trop imbriqué", sortie)
        # Hors d'une trace capturée : le programme lancé comme en CI finit en code 1, sur stdout.
        fini = subprocess.run(
            [sys.executable, "-B", str(OUTILLAGE / "cadrage.py"), "--socle", str(self.socle),
             "--app", str(self.app), "--porte", "--format", "github"],
            capture_output=True, text=True, check=False, env=environnement_sans_ci(),
        )
        self.assertEqual(fini.returncode, 1, fini.stderr)
        self.assertEqual(fini.stderr, "")
        self.assertIn("title=C01::", fini.stdout)

    def test_variables_reservees_de_la_source_unique(self) -> None:
        """Cadrage.py (porte, deployer) refuse exactement les noms que la source unique
        réserve ; plus de liste à lui, plus courte que celle de socle_check (FORWARDED_ALLOW_IPS,
        BASH_ENV, GLIBC_TUNABLES, MALLOC_*, PYTEST_*… passaient)."""
        self.poser()
        with VARIABLES_RESERVEES.open("rb") as fichier:
            source = tomllib.load(fichier)
        refuses = [
            *source["noms"],
            *(prefixe + "X" for prefixe in source["prefixes"]),
            "FORWARDED_ALLOW_IPS", "BASH_ENV", "GLIBC_TUNABLES", "MALLOC_ARENA_MAX",
            "PYTEST_ADDOPTS", "COVERAGE_PROCESS_START", "UVICORN_HOST", "TZ", "CI",
            "http_proxy", "Path", "1A", "A-B", "X" * 65,  # hors motif : majuscules, ≤ 64
        ]
        for nom in refuses:
            with self.subTest(nom=nom):
                self.poser_deploy({"nom": NOM, "variables": [{"nom": nom}]})
                code, sortie = self.cadrer("--deploy", "--porte")
                self.assertEqual((code, codes(sortie)), (1, {"C04"}), sortie)
        self.poser_deploy({"nom": NOM, "variables": [{"nom": "CLE_API"}, {"nom": "SEUIL_2"}]})
        self.assertEqual(self.cadrer("--deploy")[0], 0)

    def test_cadrage_lit_la_source_unique(self) -> None:
        """La règle suit le fichier du socle qui contrôle : un nom ou une sous-chaîne ajoutés y
        deviennent réservés, un nom retiré redevient admis. Absent, mal formé ou d'une autre
        version : erreur interne, jamais liste vide ni format lu à moitié."""
        self.poser()
        source = self.socle / cadrage.SOURCE_VARIABLES
        donnees = tomllib.loads(source.read_text(encoding="utf-8"))
        self.assertIn("TZ", donnees["noms"])

        def ecrire(
            motif: str,
            noms: list[str],
            prefixes: list[str],
            contient: object = (),
            version: str = "1",
        ) -> None:
            lignes = [f"version = {version}"] if version else []
            lignes += [
                f"motif = {json.dumps(motif)}",
                f"noms = {json.dumps(noms)}",
                f"prefixes = {json.dumps(prefixes)}",
            ]
            if contient != ():
                lignes.append(f"contient = {json.dumps(contient)}")
            source.write_text("\n".join(lignes) + "\n", encoding="utf-8")

        noms = [nom for nom in donnees["noms"] if nom != "TZ"] + ["MA_VARIABLE"]
        ecrire(donnees["motif"], noms, donnees["prefixes"], ["JETON"])
        for nom, attendu in (("TZ", 0), ("MA_VARIABLE", 1), ("MON_JETON_X", 1), ("JETONS", 1)):
            with self.subTest(nom=nom):
                self.poser_deploy({"nom": NOM, "variables": [{"nom": nom}]})
                self.assertEqual(self.cadrer("--deploy")[0], attendu)
        # « contient » est facultatif en version 1 (comme pour socle_check) : sans lui, seuls
        # les noms et les préfixes comptent.
        ecrire(donnees["motif"], donnees["noms"], donnees["prefixes"])
        self.poser_deploy({"nom": NOM, "variables": [{"nom": "MON_JETON_X"}]})
        self.assertEqual(self.cadrer("--deploy")[0], 0)
        self.poser_deploy({"nom": NOM, "variables": [{"nom": "CLE_API"}]})
        for nom, alterer in (
            ("absent", lambda: source.unlink()),
            ("toml invalide", lambda: source.write_text("noms = [\n", encoding="utf-8")),
            ("liste vide", lambda: ecrire(donnees["motif"], [], donnees["prefixes"])),
            ("motif invalide", lambda: ecrire("[", donnees["noms"], donnees["prefixes"])),
            ("préfixe vide", lambda: ecrire(donnees["motif"], donnees["noms"], [""])),
            ("sans version", lambda: ecrire(donnees["motif"], donnees["noms"],
                                            donnees["prefixes"], version="")),
            ("version 2", lambda: ecrire(donnees["motif"], donnees["noms"],
                                         donnees["prefixes"], version="2")),
            ("version en texte", lambda: ecrire(donnees["motif"], donnees["noms"],
                                                donnees["prefixes"], version='"1"')),
            ("version booléenne", lambda: ecrire(donnees["motif"], donnees["noms"],
                                                 donnees["prefixes"], version="true")),
            ("contient pas en liste", lambda: ecrire(donnees["motif"], donnees["noms"],
                                                     donnees["prefixes"], "CLIENT_SECRET")),
            ("contient vide", lambda: ecrire(donnees["motif"], donnees["noms"],
                                             donnees["prefixes"], [""])),
            ("contient en minuscules", lambda: ecrire(donnees["motif"], donnees["noms"],
                                                      donnees["prefixes"], ["secret"])),
        ):
            with self.subTest(nom):
                alterer()
                self.assertEqual(self.cadrer("--deploy")[0], 2)
                self.assertEqual(self.cadrer()[0], 0)  # sans --deploy : non lu

    def test_client_secret_refuse_comme_par_s22(self) -> None:
        """Cadrage.py (porte, étape 2 du deployer), socle_check S22 et le lanceur
        de « make migration » (python/scripts/migrer.py) rendent le même verdict sur chaque nom,
        *CLIENT_SECRET* compris, lus dans la même source unique."""
        sys.path.insert(0, str(OUTILLAGE))
        from socle_check.referentiel import lire_variables_reservees

        spec = importlib.util.spec_from_file_location(
            "migrer_essai", RACINE / "python" / "scripts" / "migrer.py"
        )
        assert spec is not None and spec.loader is not None
        migrer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migrer)
        permis, reservees, prefixes, contient = migrer.regles(VARIABLES_RESERVEES)

        def admis_par_make(nom: str) -> bool:
            return bool(
                permis.fullmatch(nom)
                and nom not in reservees
                and not nom.startswith(prefixes)
                and not any(morceau in nom for morceau in contient)
            )

        with VARIABLES_RESERVEES.open("rb") as fichier:
            source = tomllib.load(fichier)
        self.assertEqual(source["version"], 1)
        self.assertIn("CLIENT_SECRET", source.get("contient", []))
        s22 = lire_variables_reservees(VARIABLES_RESERVEES)
        regle = cadrage.lire_variables(RACINE)
        aleatoire = __import__("random").Random(20261215)
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
        corpus = {
            *source["noms"],
            *(prefixe + "X" for prefixe in source["prefixes"]),
            *(f"{avant}{morceau}{apres}" for morceau in source.get("contient", [])
              for avant in ("", "MON_", "OIDC_") for apres in ("", "_X", "S")),
            "CLE_API", "SEUIL_2", "CLIENT_ID", "SECRET_CLIENT", "CLIENT__SECRET", "client_secret",
            *(aleatoire.choice(alphabet[:26]) + "".join(
                aleatoire.choice(alphabet) for _ in range(aleatoire.randint(1, 20))
            ) for _ in range(3000)),
        }
        ecarts = [
            nom for nom in sorted(corpus)
            if len({
                s22.refus(nom) is None and bool(s22.motif.fullmatch(nom)),
                bool(regle.motif.fullmatch(nom)) and not regle.reservee(nom),
                admis_par_make(nom),
            }) > 1
        ]
        self.assertEqual(ecarts, [])
        self.poser()
        for nom in ("MON_CLIENT_SECRET", "OIDC_CLIENT_SECRET", "CLIENT_SECRET_X"):
            with self.subTest(nom=nom):
                self.poser_deploy({"nom": NOM, "variables": [{"nom": nom}]})
                code, sortie = self.cadrer("--deploy", "--porte")
                self.assertEqual((code, codes(sortie)), (1, {"C04"}), sortie)

    def test_aucune_liste_de_variables_dans_cadrage(self) -> None:
        """cadrage.py n'écrit aucun nom ni préfixe réservé : il les lit dans la source unique."""
        with VARIABLES_RESERVEES.open("rb") as fichier:
            source = tomllib.load(fichier)
        arbre = ast.parse((OUTILLAGE / "cadrage.py").read_text(encoding="utf-8"))
        textes = {
            n.value for n in ast.walk(arbre)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        }
        self.assertEqual(textes & {*source["noms"], *source["prefixes"]}, set())

    def test_format_github_echappe(self) -> None:
        self.poser("py\nthon")
        code, sortie = self.cadrer("--format", "github")
        self.assertEqual(code, 1)
        self.assertEqual(len(sortie.strip().splitlines()), 1)
        self.assertTrue(sortie.startswith("::error file=.squelette/stack.toml,line=1,title=C01::"))

    def test_version_minimale(self) -> None:
        """Une zone socle ramenée sous le minimum publié est refusée, porte comprise."""
        self.version_socle("0.3.0")
        with unittest.mock.patch.object(cadrage, "VERSION_MINIMALE", "0.2.0"):
            for version, options, attendu in (
                ("0.1.9", ("--porte",), 1),
                ("0.1.9", (), 1),
                ("0.2.0", ("--porte",), 0),
                ("0.3.0", ("--porte",), 0),
                ("0.3.0", (), 0),
                ("0.2.0", (), 1),  # réutilisable : version exacte du socle appelé
                ("0.3.1", ("--porte",), 1),  # plus récente que le socle qui contrôle
            ):
                with self.subTest(version=version, options=options):
                    self.poser(version=version)
                    code, sortie = self.cadrer(*options)
                    self.assertEqual(code, attendu, sortie)
                    if attendu:
                        self.assertEqual(codes(sortie), {"C02"})
            self.poser(version="0.1.9")
            _, sortie = self.cadrer("--porte")
            self.assertIn("retiré", sortie)

    def test_version_non_canonique_refusee(self) -> None:
        """Seule la forme publiée (vX.Y.Z sans zéro de tête) est admise, porte comprise."""
        for version in ("00.1.00", "0.01.0", "00.1.0", "0.1.00"):
            for options in ((), ("--porte",)):
                with self.subTest(version=version, options=options):
                    self.poser(version=version)
                    code, sortie = self.cadrer(*options)
                    self.assertEqual((code, codes(sortie)), (1, {"C02"}), sortie)
                    self.assertIn("mal formée", sortie)
        self.version_socle("00.1.0")
        self.poser()
        erreurs = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(erreurs):
            code = cadrage.principal(["--socle", str(self.socle), "--app", str(self.app)])
        self.assertEqual(code, 2)  # VERSION du socle non canonique : erreur d'usage
        self.assertIn("VERSION du socle non canonique", erreurs.getvalue())

    def test_minimum_publie_valide(self) -> None:
        self.assertRegex(cadrage.VERSION_MINIMALE, cadrage.MOTIF_VERSION)
        self.assertLessEqual(cadrage.en_tuple(cadrage.VERSION_MINIMALE), cadrage.en_tuple(VERSION))

    def test_appelant_remplace_ou_ajoute(self) -> None:
        """Un appelant remplacé, un workflow ajouté ou retiré sont refusés (C05)."""
        faux = (
            "name: Contrôles\non: { pull_request: {} }\npermissions: { contents: read }\n"
            "jobs:\n  controles:\n    uses: ./.github/workflows/faux.yml\n"
        )
        cas = {
            "remplacé": lambda chemin: chemin.write_text(faux, encoding="utf-8"),
            "une ligne en plus": lambda chemin: chemin.write_text(
                chemin.read_text(encoding="utf-8") + "# rien\n", encoding="utf-8"
            ),
            "workflow ajouté": lambda chemin: (chemin.parent / "x.yml").write_text(
                "on: pull_request\n", encoding="utf-8"
            ),
            "absent": lambda chemin: chemin.unlink(),
            "lien symbolique": lambda chemin: (
                chemin.rename(chemin.parent.parent / "ailleurs.yml"),
                chemin.symlink_to(chemin.parent.parent / "ailleurs.yml"),
            ),
        }
        for nom, alterer in cas.items():
            for options in ((), ("--porte",)):
                with self.subTest(nom, options=options):
                    shutil.rmtree(self.app / ".github", ignore_errors=True)
                    self.poser()
                    alterer(self.app / ".github/workflows/controles.yml")
                    code, sortie = self.cadrer(*options)
                    self.assertEqual((code, codes(sortie)), (1, {"C05"}), sortie)

    def test_porte_appelant_de_la_version_annoncee(self) -> None:
        """Porte : l'appelant doit citer le socle à la version annoncée par l'app."""
        self.version_socle("0.3.0")
        self.poser(version="0.2.0")
        self.assertEqual(self.cadrer("--porte")[0], 0)
        self.poser(version="0.2.0", appelant="0.3.0")
        code, sortie = self.cadrer("--porte")
        self.assertEqual((code, codes(sortie)), (1, {"C05"}))

    def test_amorce_appelant_verifie(self) -> None:
        self.poser("amorce")
        (self.app / ".github/workflows/autre.yml").write_text("on: push\n", encoding="utf-8")
        code, sortie = self.cadrer()
        self.assertEqual((code, codes(sortie)), (1, {"C05"}))

    def test_format_json(self) -> None:
        self.poser(version="9.9.9")
        code, sortie = self.cadrer("--format", "json")
        donnees = json.loads(sortie)
        self.assertEqual(code, 1)
        self.assertTrue(donnees["bloquant"])
        self.assertEqual(donnees["constats"][0]["code"], "C02")
        self.assertEqual(
            set(donnees["constats"][0]), {"code", "niveau", "chemin", "ligne", "message", "phrase"}
        )


# --- Rapport JUnit ---------------------------------------------------------------------------


def cas_xml(classe: str, nom: str, enfant: str = "") -> str:
    return f'<testcase classname="{classe}" name="{nom}" time="0.01">{enfant}</testcase>'


def suite_xml(*cas: str, **attributs: int) -> str:
    valeurs = {"tests": len(cas), "failures": 0, "errors": 0, "skipped": 0, **attributs}
    entete = " ".join(f'{cle}="{valeur}"' for cle, valeur in valeurs.items())
    return (
        '<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests">'
        f'<testsuite name="pytest" {entete}>{"".join(cas)}</testsuite></testsuites>'
    )


class TestJunit(unittest.TestCase):
    def setUp(self) -> None:
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)
        self.attendus = self.dossier / "tests_socle"
        self.attendus.mkdir()
        (self.attendus / "test_identite.py").write_text(
            "def test_email_absent() -> None:\n    pass\n\n\n"
            "async def test_email_double() -> None:\n    pass\n\n\n"
            "def aide_non_collectee() -> None:\n    pass\n",
            encoding="utf-8",
        )
        (self.attendus / "test_reponses.py").write_text(
            "class TestEntetes:\n    def test_csp(self) -> None:\n        pass\n\n"
            "    def outil(self) -> None:\n        pass\n",
            encoding="utf-8",
        )
        (self.attendus / "__init__.py").write_text("", encoding="utf-8")
        (self.attendus / "parcours.py").write_text("def test_pas_un_test(): ...\n", "utf-8")
        self.rapport = self.dossier / "junit.xml"
        self.socle = [
            cas_xml("tests.socle.test_identite", "test_email_absent"),
            cas_xml("tests.socle.test_identite", "test_email_double"),
            cas_xml("tests.socle.test_reponses.TestEntetes", "test_csp[/]"),
            cas_xml("tests.socle.test_reponses.TestEntetes", "test_csp[/demandes]"),
        ]
        self.metier = [cas_xml("tests.pages.test_accueil", "test_accueil")]

    def verifier(self, contenu: str | None, *, metier: bool = False) -> tuple[int, str]:
        if contenu is not None:
            self.rapport.write_text(contenu, encoding="utf-8")
        role = ["--metier"] if metier else ["--attendus", str(self.attendus)]
        return lancer(junit.principal, ["--rapport", str(self.rapport), *role])

    def test_rapport_conforme(self) -> None:
        code, sortie = self.verifier(suite_xml(*self.socle))
        self.assertEqual(code, 0, sortie)
        self.assertEqual(codes(sortie), set())
        self.assertIn("tests imposés", sortie)

    def test_rapport_metier_conforme(self) -> None:
        code, sortie = self.verifier(suite_xml(*self.metier), metier=True)
        self.assertEqual((code, codes(sortie)), (0, set()), sortie)

    def test_role_obligatoire(self) -> None:
        self.rapport.write_text(suite_xml(*self.socle), encoding="utf-8")
        with self.assertRaises(SystemExit) as erreur:
            lancer(junit.principal, ["--rapport", str(self.rapport)])
        self.assertEqual(erreur.exception.code, 2)

    def test_rapport_absent(self) -> None:
        code, sortie = self.verifier(None)
        self.assertEqual((code, codes(sortie)), (1, {"J01"}))

    def test_xml_invalide(self) -> None:
        code, sortie = self.verifier("<testsuites><testsuite>")
        self.assertEqual((code, codes(sortie)), (1, {"J01"}))

    def test_entites_refusees(self) -> None:
        contenu = '<?xml version="1.0"?><!DOCTYPE t [<!ENTITY a "aaaa">]><testsuites/>'
        code, sortie = self.verifier(contenu)
        self.assertEqual((code, codes(sortie)), (1, {"J01"}))

    def test_aucun_test(self) -> None:
        for metier in (False, True):
            with self.subTest(metier=metier):
                code, sortie = self.verifier(suite_xml(), metier=metier)
                self.assertEqual(code, 1)
                self.assertIn("J02", codes(sortie))

    def test_echec(self) -> None:
        echec = cas_xml("tests.pages.test_accueil", "test_x", '<failure message="assert"/>')
        code, sortie = self.verifier(suite_xml(*self.metier, echec, failures=1), metier=True)
        self.assertEqual((code, codes(sortie)), (1, {"J03"}))
        self.assertIn("tests.pages.test_accueil::test_x", sortie)

    def test_echec_d_un_test_impose(self) -> None:
        cas = [*self.socle[1:], cas_xml(
            "tests.socle.test_identite", "test_email_absent", '<failure message="assert"/>'
        )]
        code, sortie = self.verifier(suite_xml(*cas, failures=1))
        self.assertEqual((code, codes(sortie)), (1, {"J03"}))

    def test_echec_annonce_par_les_attributs_seulement(self) -> None:
        code, sortie = self.verifier(suite_xml(*self.socle, failures=2))
        self.assertEqual((code, codes(sortie)), (1, {"J03"}))

    def test_erreur(self) -> None:
        erreur = cas_xml("", "tests.pages.test_accueil", '<error message="collection failure"/>')
        code, sortie = self.verifier(suite_xml(*self.metier, erreur, errors=1), metier=True)
        self.assertEqual((code, codes(sortie)), (1, {"J04"}))

    def test_saute(self) -> None:
        saute = cas_xml("tests.pages.test_accueil", "test_x", '<skipped message="plus tard"/>')
        code, sortie = self.verifier(suite_xml(*self.metier, saute, skipped=1), metier=True)
        self.assertEqual((code, codes(sortie)), (1, {"J05"}))

    def test_test_impose_absent(self) -> None:
        code, sortie = self.verifier(suite_xml(*self.socle[:2]))
        self.assertEqual((code, codes(sortie)), (1, {"J06"}))
        self.assertIn("test_reponses.py", sortie)

    def test_fonction_imposee_absente(self) -> None:
        """Chaque fonction test_* imposée doit tourner, pas seulement un cas par fichier."""
        code, sortie = self.verifier(suite_xml(*self.socle[1:]))
        self.assertEqual((code, codes(sortie)), (1, {"J06"}))
        self.assertIn("test_email_absent", sortie)

    def test_prefixe_trompeur(self) -> None:
        # « tests.socle.test_identite_bis » ne compte pas pour test_identite.py, ni
        # « test_email_absent_bis » pour test_email_absent.
        cas = [
            cas_xml("tests.socle.test_identite_bis", "test_email_absent"),
            cas_xml("tests.socle.test_identite", "test_email_absent_bis"),
            *self.socle[1:],
        ]
        code, sortie = self.verifier(suite_xml(*cas))
        self.assertEqual((code, codes(sortie)), (1, {"J06"}))

    def test_cas_etrangers_dans_le_rapport_impose(self) -> None:
        """Le processus des tests imposés ne collecte que tests/socle."""
        code, sortie = self.verifier(suite_xml(*self.socle, *self.metier))
        self.assertEqual((code, codes(sortie)), (1, {"J07"}))

    def test_tests_imposes_dans_le_rapport_metier(self) -> None:
        for cas in (
            self.socle[0],
            cas_xml("", "tests.socle.test_roles", '<error message="collection failure"/>'),
        ):
            with self.subTest(cas=cas[:60]):
                code, sortie = self.verifier(suite_xml(*self.metier, cas), metier=True)
                self.assertEqual(code, 1)
                self.assertIn("J07", codes(sortie))

    def test_sans_tests_attendus(self) -> None:
        for fichier in self.attendus.glob("test_*.py"):
            fichier.unlink()
        code, _ = self.verifier(suite_xml(*self.socle))
        self.assertEqual(code, 2)

    def test_tests_imposes_du_socle(self) -> None:
        """Chaque fichier de python/tests/socle a au moins un test collecté par pytest."""
        dossier = RACINE / "python/tests/socle"
        for fichier in sorted(dossier.glob("test_*.py")):
            with self.subTest(fichier.name):
                self.assertTrue(junit.tests_imposes(fichier))

    def test_identifiants(self) -> None:
        self.assertEqual(
            junit.depuis_identifiant("tests/socle/test_x.py::test_y"),
            ("tests.socle.test_x", "test_y"),
        )
        self.assertEqual(
            junit.depuis_identifiant("tests/socle/test_x.py::TestC::test_y[a]"),
            ("tests.socle.test_x.TestC", "test_y[a]"),
        )
        for invalide in ("tests/socle/test_x.py", "test_y", "tests/x.py::", "a.txt::b"):
            with self.subTest(invalide), self.assertRaises(ValueError):
                junit.depuis_identifiant(invalide)

    def test_en_echec(self) -> None:
        """Seul un échec pendant le test compte ; une erreur (fixture, démarrage) non."""
        cas = [
            junit.Cas("tests.socle.test_x", "test_y[a]", "", "succes"),
            junit.Cas("tests.socle.test_x", "test_y[b]", "", "echec", "assert not ['x']"),
            junit.Cas("tests.socle.test_x", "test_z", "", "erreur", "failed on setup"),
            junit.Cas("tests.socle.test_x", "test_s", "", "saute"),
            junit.Cas("tests.socle.test_x", "test_ok", "", "succes"),
            junit.Cas("tests.socle.test_x", "test_casse", "", "echec", "NameError: name 'x'"),
            junit.Cas("tests.socle.test_x", "test_dit", "", "echec", "AssertionError: Fuites"),
        ]
        self.assertTrue(junit.en_echec(cas, "tests/socle/test_x.py::test_y"))
        self.assertFalse(junit.en_echec(cas, "tests/socle/test_x.py::test_z"))
        self.assertTrue(junit.en_erreur(cas, "tests/socle/test_x.py::test_z"))
        self.assertFalse(junit.en_erreur(cas, "tests/socle/test_x.py::test_y"))
        self.assertFalse(junit.en_echec(cas, "tests/socle/test_x.py::test_y[a]"))
        self.assertFalse(junit.en_echec(cas, "tests/socle/test_x.py::test_s"))
        self.assertFalse(junit.en_echec(cas, "tests/socle/test_x.py::test_ok"))
        self.assertFalse(junit.en_echec(cas, "tests/socle/test_x.py::test_absent"))
        # Échec par assert (mutants) : une exception quelconque ne prouve pas que le test a vu.
        self.assertTrue(junit.en_echec(cas, "tests/socle/test_x.py::test_casse"))
        self.assertFalse(junit.en_echec(cas, "tests/socle/test_x.py::test_casse", par_assertion=True))
        self.assertTrue(junit.en_echec(cas, "tests/socle/test_x.py::test_y", par_assertion=True))
        self.assertTrue(junit.en_echec(cas, "tests/socle/test_x.py::test_dit", par_assertion=True))

    def test_message_lu_dans_le_rapport(self) -> None:
        chemin = self.rapport
        chemin.write_text(
            suite_xml(
                '<testcase classname="tests.socle.test_x" name="test_y">'
                '<failure message="AssertionError: Fuites&#10;assert not [1]">trace</failure>'
                "</testcase>",
                '<testcase classname="tests.socle.test_x" name="test_z">'
                '<error message="failed on setup with &quot;RuntimeError&quot;">trace</error>'
                "</testcase>",
            ),
            encoding="utf-8",
        )
        cas, _ = junit.lire_rapport(chemin)
        self.assertEqual([c.issue for c in cas], ["echec", "erreur"])
        self.assertTrue(cas[0].par_assertion)
        self.assertFalse(cas[1].par_assertion)
        self.assertEqual(cas[0].message, "AssertionError: Fuites?assert not [1]")

    def test_message_raccourci_par_pytest_relu_dans_le_texte(self) -> None:
        """pytest 9.2 ne garde dans l'attribut message que les lignes entières qui tiennent dans
        500 caractères : un refus du socle sur une longue deuxième ligne disparaissait, et le
        piège 110 qui l'attend n'était plus détecté. Le message est relu dans les lignes « E »."""
        refus = "autre POST /x -> 500 (RuntimeError: écriture refusée sur LigneJournal : "
        refus += "r" * 500
        texte = (
            "app = <FastAPI>\n\n    def test_y() -> None:\n>       assert not constats, (\n"
            "E       AssertionError: Saisies impossibles :\n"
            f"E         {refus}\n"
            "E         Forme admise : un objet commun désigne l'objet privé\n"
            "E       assert not ['…']\n\ntests/socle/test_x.py:12: AssertionError"
        )
        erreur = (
            "@pytest.fixture\n    def app_essai():\n>       return creer_app()\n\n"
            "socle/app.py:3: in creer_app\n    verifier()\n"
            "E   RuntimeError: méthodes non admises sur /x\nE     Forme admise : @routeur.post\n"
            "\nsocle/app.py:9: RuntimeError"
        )
        for nom, balise, message, corps, attendu in (
            (
                "échec raccourci",
                "failure",
                "AssertionError: Saisies impossibles :&#10;[+3 more lines; full report in element "
                "text]",
                texte,
                f"AssertionError: Saisies impossibles :?  {refus}"[:500],
            ),
            (
                "erreur de fixture raccourcie",
                "error",
                "failed on setup with &quot;RuntimeError: méthodes non admises sur /x&#10;[+1 more "
                "line; full report in element text]",
                erreur,
                'failed on setup with "RuntimeError: méthodes non admises sur /x?  Forme admise : '
                "@routeur.post",
            ),
            (
                "sans lignes E : l'attribut sans la note",
                "failure",
                "AssertionError: Saisies impossibles :&#10;[+3 more lines; full report in element "
                "text]",
                "trace sans exception",
                "AssertionError: Saisies impossibles :",
            ),
            (
                "lignes E d'une autre exception : l'attribut sans la note",
                "failure",
                "AssertionError: Saisies impossibles :&#10;[truncated; full report in element "
                "text]",
                "E   AssertionError: autre chose\nE     suite",
                "AssertionError: Saisies impossibles :",
            ),
            (
                "message entier : tel quel, même avec des lignes E",
                "failure",
                "AssertionError: court",
                "E   AssertionError: court\nE     autre",
                "AssertionError: court",
            ),
        ):
            with self.subTest(nom):
                self.rapport.write_text(
                    suite_xml(
                        '<testcase classname="tests.socle.test_x" name="test_y">'
                        f'<{balise} message="{message}">{xml_texte(corps)}</{balise}></testcase>'
                    ),
                    encoding="utf-8",
                )
                cas, _ = junit.lire_rapport(self.rapport)
                self.assertEqual(cas[0].message.removesuffix("…"), attendu)

    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS"), "SOCLE_PYTHON_ESSAIS non défini (pytest réel)"
    )
    def test_message_complet_avec_le_pytest_reel(self) -> None:
        """Contre-épreuve avec le pytest épinglé : un assert dont la deuxième ligne est longue."""
        (self.dossier / "test_long.py").write_text(
            "def test_long() -> None:\n"
            "    constats = ['x' * 600 + ' RuntimeError: écriture refusée sur LigneJournal']\n"
            "    assert not constats, 'Saisies impossibles :\\n' + '\\n'.join(constats)\n\n\n"
            "def test_fixture(erreur: None) -> None:\n    pass\n\n\n"
            "import pytest\n\n\n@pytest.fixture\ndef erreur() -> None:\n"
            "    raise RuntimeError('méthodes non admises sur /x\\n' + 'm' * 600)\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                os.environ["SOCLE_PYTHON_ESSAIS"], "-B", "-m", "pytest", "-q",
                "-p", "no:cacheprovider", f"--junitxml={self.rapport}",
                str(self.dossier / "test_long.py"),
            ],
            cwd=self.dossier, capture_output=True, check=False, timeout=120,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        cas = {c.nom: c for c in junit.lire_rapport(self.rapport)[0]}
        self.assertEqual(cas["test_long"].issue, "echec")
        self.assertTrue(cas["test_long"].par_assertion)
        # Lignes suivantes du message : retrait de deux espaces (pytest).
        self.assertRegex(
            cas["test_long"].message, r"^AssertionError: Saisies impossibles :\?  x{400}"
        )
        self.assertEqual(cas["test_fixture"].issue, "erreur")
        self.assertIn("méthodes non admises sur /x?mmm", cas["test_fixture"].message)


def xml_texte(texte: str) -> str:
    return texte.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --- Boîte noire -----------------------------------------------------------------------------

INTERDITS = ("x-forwarded-email", "x-forwarded-user", "remote-user", "authorization")
IDENTITE = ("x-auth-request-email", "x-auth-request-groups")


@dataclass
class Comportement:
    """Une fausse app conforme par défaut ; chaque champ introduit une faute."""

    sante: int = 200
    sante_app: str = NOM
    ouverte_sans_identite: bool = False
    ignore_entetes_interdits: bool = False
    statut_page: int = 200
    csp: str = boite_noire.CSP
    entetes_omis: tuple[str, ...] = ()
    cookie: bool = False
    cors: bool = False
    documentation: bool = False
    accepte_cross_site: bool = False
    accepte_origine_etrangere: bool = False
    journal: list[str] = field(default_factory=list)


class FausseApp(BaseHTTPRequestHandler):
    server: ServeurFaux

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    @property
    def comportement(self) -> Comportement:
        return self.server.comportement

    def identifie(self) -> bool:
        if self.comportement.ouverte_sans_identite:
            return True
        noms = [nom.lower() for nom in self.headers]
        if not self.comportement.ignore_entetes_interdits:
            if any(nom in INTERDITS for nom in noms):
                return False
            if any("_" in nom and nom.replace("_", "-") in IDENTITE for nom in noms):
                return False
        emails = self.headers.get_all("X-Auth-Request-Email") or []
        if self.comportement.ignore_entetes_interdits:
            return bool(emails)
        return len(emails) == 1

    def repondre(self, statut: int, corps: bytes = b"<p>ok</p>") -> None:
        self.send_response(statut)
        entetes = dict(boite_noire.ENTETES_ATTENDUS)
        entetes["content-security-policy"] = self.comportement.csp
        for nom, valeur in entetes.items():
            if nom not in self.comportement.entetes_omis:
                self.send_header(nom, valeur)
        if self.comportement.cookie:
            self.send_header("Set-Cookie", "session=1; HttpOnly")
        if self.comportement.cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self) -> None:  # noqa: N802
        self.comportement.journal.append(f"GET {self.path}")
        if self.path == "/healthz":
            corps = {"etat": "ok", "app": self.comportement.sante_app, "version": "0.1.0"}
            self.repondre(self.comportement.sante, json.dumps(corps).encode())
        elif self.path in ("/docs", "/redoc", "/openapi.json"):
            self.repondre(200 if self.comportement.documentation else 404)
        elif not self.identifie():
            self.repondre(401)
        else:
            self.repondre(self.comportement.statut_page)

    def do_POST(self) -> None:  # noqa: N802
        site = self.headers.get("Sec-Fetch-Site")
        origine = self.headers.get("Origin")
        if site is not None:
            admis = site == "same-origin" or self.comportement.accepte_cross_site
        else:
            admis = origine == ORIGINE or self.comportement.accepte_origine_etrangere
        if not admis:
            self.repondre(403)
        elif not self.identifie():
            self.repondre(401)
        else:
            self.repondre(405)


class ServeurFaux(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, comportement: Comportement) -> None:
        super().__init__(("127.0.0.1", 0), FausseApp)
        self.comportement = comportement


@dataclass
class FauxConteneur:
    serveur: ServeurFaux
    memoire: float | None = 12.5
    redemarrage_rate: bool = False
    redemarrages: int = 0

    def url(self) -> str:
        return f"http://127.0.0.1:{self.serveur.server_address[1]}"

    def memoire_pourcent(self) -> float:
        if self.memoire is None:
            raise boite_noire.ErreurConteneur("docker stats : code 1")
        return self.memoire

    def redemarrer(self) -> None:
        self.redemarrages += 1
        if self.redemarrage_rate:
            self.serveur.comportement.sante = 503


@contextlib.contextmanager
def fausse_app(comportement: Comportement) -> Iterator[ServeurFaux]:
    serveur = ServeurFaux(comportement)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    try:
        yield serveur
    finally:
        serveur.shutdown()
        serveur.server_close()
        fil.join(timeout=5)


class TestBoiteNoire(unittest.TestCase):
    def controler(
        self,
        comportement: Comportement,
        *,
        memoire: float | None = 12.5,
        redemarrage_rate: bool = False,
    ) -> tuple[list[boite_noire.Constat], FauxConteneur]:
        with fausse_app(comportement) as serveur:
            faux = FauxConteneur(serveur, memoire, redemarrage_rate)
            boite = boite_noire.BoiteNoire(faux, NOM, delai_demarrage=1.0, attente_repos=0.0)
            return boite.controler(), faux

    def codes(
        self, comportement: Comportement, *, memoire: float | None = 12.5,
        redemarrage_rate: bool = False,
    ) -> set[str]:
        constats, _ = self.controler(
            comportement, memoire=memoire, redemarrage_rate=redemarrage_rate
        )
        return {c.code for c in constats}

    def test_app_conforme(self) -> None:
        constats, faux = self.controler(Comportement())
        self.assertEqual(constats, [])
        self.assertEqual(faux.redemarrages, 1)

    def test_parcours_complet(self) -> None:
        comportement = Comportement()
        self.controler(comportement)
        for chemin in ("GET /healthz", "GET /", "GET /docs", "GET /redoc", "GET /openapi.json"):
            self.assertIn(chemin, comportement.journal)

    def test_b01_sante_en_echec(self) -> None:
        constats, faux = self.controler(Comportement(sante=503))
        self.assertEqual([c.code for c in constats], ["B01"])
        self.assertEqual(faux.redemarrages, 0)

    def test_b01_sante_d_une_autre_app(self) -> None:
        self.assertEqual(self.codes(Comportement(sante_app="autre")), {"B01"})

    def test_b02_ouverte_sans_identite(self) -> None:
        self.assertIn("B02", self.codes(Comportement(ouverte_sans_identite=True)))

    def test_b03_identite_forgee(self) -> None:
        constats, _ = self.controler(Comportement(ignore_entetes_interdits=True))
        forges = [c for c in constats if c.code == "B03"]
        self.assertEqual({c.code for c in constats}, {"B03"})
        self.assertEqual(len(forges), len(boite_noire.FORGES) - 1)  # « groupes sans e-mail » : 401

    def test_b04_page_en_erreur(self) -> None:
        self.assertEqual(self.codes(Comportement(statut_page=500)), {"B04"})

    def test_b05_csp_differente(self) -> None:
        csp = boite_noire.CSP.replace("script-src 'self'", "script-src 'self' 'unsafe-inline'")
        self.assertEqual(self.codes(Comportement(csp=csp)), {"B05"})

    def test_b05_csp_absente(self) -> None:
        comportement = Comportement(entetes_omis=("content-security-policy",))
        self.assertEqual(self.codes(comportement), {"B05"})

    def test_b06_entete_de_securite_absent(self) -> None:
        for nom in boite_noire.ENTETES_ATTENDUS:
            with self.subTest(nom):
                self.assertEqual(self.codes(Comportement(entetes_omis=(nom,))), {"B06"})

    def test_b07_cookie(self) -> None:
        self.assertEqual(self.codes(Comportement(cookie=True)), {"B07"})

    def test_b08_cors(self) -> None:
        self.assertEqual(self.codes(Comportement(cors=True)), {"B08"})

    def test_b09_documentation_ouverte(self) -> None:
        constats, _ = self.controler(Comportement(documentation=True))
        chemins = {c.chemin for c in constats if c.code == "B09"}
        self.assertEqual(chemins, set(boite_noire.DOCUMENTATION))

    def test_b10_cross_site_accepte(self) -> None:
        self.assertEqual(self.codes(Comportement(accepte_cross_site=True)), {"B10"})

    def test_b11_origine_etrangere_acceptee(self) -> None:
        self.assertEqual(self.codes(Comportement(accepte_origine_etrangere=True)), {"B11"})

    def test_b12_memoire_au_repos(self) -> None:
        self.assertEqual(self.codes(Comportement(), memoire=55.0), {"B12"})

    def test_b12_memoire_non_mesurable(self) -> None:
        self.assertEqual(self.codes(Comportement(), memoire=None), {"B12"})

    def test_b13_redemarrage_rate(self) -> None:
        self.assertEqual(self.codes(Comportement(), redemarrage_rate=True), {"B13"})

    def test_app_injoignable(self) -> None:
        with fausse_app(Comportement()) as serveur:
            faux = FauxConteneur(serveur)
        boite = boite_noire.BoiteNoire(faux, NOM, delai_demarrage=0.5, attente_repos=0.0)
        self.assertEqual([c.code for c in boite.controler()], ["B01"])

    def test_valeur_recue_nettoyee(self) -> None:
        constats, _ = self.controler(Comportement(csp="a" * 500))
        message = next(c.message for c in constats if c.code == "B05")
        self.assertLess(len(message), 450)

    def test_conteneur_docker(self) -> None:
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        faux_docker = Path(dossier.name, "docker")
        faux_docker.write_text(
            "#!/usr/bin/env bash\n"
            'echo "$*" >> "$(dirname "$0")/journal"\n'
            '[[ -z "${FAUX_ECHEC:-}" ]] || { echo "refus" >&2; exit 1; }\n'
            'case "$1" in\n'
            '  inspect) echo \'{"res-1": {"IPAddress": "172.18.0.2"}, "bridge": {}}\' ;;\n'
            '  stats) echo "12.34%" ;;\n'
            "esac\n",
            encoding="utf-8",
        )
        faux_docker.chmod(0o755)
        chemin = f"{dossier.name}{os.pathsep}{os.environ.get('PATH', '')}"
        conteneur = boite_noire.ConteneurDocker("app-1", "res-1", 8080)
        with unittest.mock.patch.dict(os.environ, {"PATH": chemin}):
            self.assertEqual(conteneur.url(), "http://172.18.0.2:8080")
            self.assertEqual(conteneur.memoire_pourcent(), 12.34)
            conteneur.redemarrer()
            self.assertRaises(
                boite_noire.ErreurConteneur, boite_noire.ConteneurDocker("app-1", "autre").url
            )
            with unittest.mock.patch.dict(os.environ, {"FAUX_ECHEC": "1"}):
                self.assertRaises(boite_noire.ErreurConteneur, conteneur.memoire_pourcent)
        journal = Path(dossier.name, "journal").read_text(encoding="utf-8").splitlines()
        self.assertIn("restart -t 10 app-1", journal)
        self.assertIn("stats --no-stream --format {{.MemPerc}} app-1", journal)

    def test_arguments_refuses(self) -> None:
        for arguments in (
            ["--conteneur", "a;b", "--reseau", "r", "--nom-app", NOM],
            ["--conteneur", "c", "--reseau", "r", "--nom-app", "Nom"],
        ):
            with self.subTest(arguments), self.assertRaises(SystemExit) as erreur:
                lancer(boite_noire.principal, arguments)
            self.assertEqual(erreur.exception.code, 2)


# --- Cohérence avec le socle et entre outils ------------------------------------------------


def constantes_securite() -> dict[str, str]:
    """En-têtes posés par socle/securite.py, lus dans sa source sans l'importer."""
    arbre = ast.parse((RACINE / "python/socle/securite.py").read_text(encoding="utf-8"))
    valeurs: dict[str, ast.expr] = {}
    for noeud in arbre.body:
        if isinstance(noeud, ast.Assign) and len(noeud.targets) == 1:
            cible = noeud.targets[0]
            if isinstance(cible, ast.Name):
                valeurs[cible.id] = noeud.value
    csp = ast.literal_eval(valeurs["CSP"])
    entetes: dict[str, str] = {}
    tuple_entetes = valeurs["ENTETES"]
    assert isinstance(tuple_entetes, ast.Tuple)
    for element in tuple_entetes.elts:
        assert isinstance(element, ast.Tuple)
        nom, valeur = element.elts
        entetes[ast.literal_eval(nom)] = (
            csp if isinstance(valeur, ast.Name) and valeur.id == "CSP" else ast.literal_eval(valeur)
        )
    entetes["cache-control"] = ast.literal_eval(valeurs["CACHE_INTERDIT"])
    return entetes


class TestCoherence(unittest.TestCase):
    def test_entetes_identiques_au_socle(self) -> None:
        attendus = {"content-security-policy": boite_noire.CSP, **boite_noire.ENTETES_ATTENDUS}
        self.assertEqual(constantes_securite(), attendus)

    def test_formats_de_constats_identiques(self) -> None:
        champs = {
            "code": "X01",
            "niveau": "bloquant",
            "chemin": "a,b:c.py",
            "ligne": 3,
            "message": "100 % faux\nsuite",
            "phrase": "Claude corrige.",
        }
        sans_ligne = {**champs, "ligne": 0}
        for format_sortie in ("texte", "github", "json"):
            with self.subTest(format_sortie):
                sorties = {
                    module.formater(
                        [module.Constat(**champs), module.Constat(**sans_ligne)], format_sortie
                    )
                    for module in (cadrage, junit, boite_noire)
                }
                self.assertEqual(len(sorties), 1)
        sortie = boite_noire.formater([boite_noire.Constat(**champs)], "github")
        self.assertEqual(
            sortie,
            "::error file=a%2Cb%3Ac.py,line=3,title=X01::100 %25 faux%0Asuite"
            " — Pour la personne : Claude corrige.",
        )


# --- Workflows et scripts --------------------------------------------------------------------

WORKFLOWS = [
    RACINE / ".github/workflows/controles.yml",
    RACINE / ".github/workflows/ci-socle.yml",
    RACINE / ".github/workflows/porte.yml",
    RACINE / ".github/actions/outils/action.yml",
    RACINE / "python/.github/workflows/controles.yml",
    RACINE / "amorce/.github/workflows/controles.yml",
]
SCRIPTS = ["controler.sh", "lancer_conteneur.sh", "installer_outils.sh"]
USES_AUTORISES = re.compile(
    r"[\w.-]+/[\w.-]+@[0-9a-f]{40}"  # action tierce épinglée par SHA exact
    rf"|{re.escape(DEPOT_SOCLE)}/\.github/(workflows/[\w-]+\.yml|actions/[\w-]+)"
    r"@v[0-9]+\.[0-9]+\.[0-9]+"
)
# Seul appel local admis : la CI du socle essaie le workflow réutilisable de son propre commit.
APPEL_LOCAL = "./.github/workflows/controles.yml"
CI_SOCLE = RACINE / ".github/workflows/ci-socle.yml"
REUTILISABLE = RACINE / ".github/workflows/controles.yml"
CONDITION_PUBLIEE = "    if: needs.publication.outputs.publiee == 'true'"
CONDITION_NON_PUBLIEE = "    if: needs.publication.outputs.publiee == 'false'"


def blocs_run(texte: str) -> list[str]:
    lignes = texte.splitlines()
    blocs = []
    for numero, ligne in enumerate(lignes):
        trouve = re.match(r"^\s*(?:- )?run:\s*(.*)$", ligne)
        if not trouve:
            continue
        retrait = ligne.index("run:")
        bloc = [trouve.group(1)]
        for suite in lignes[numero + 1 :]:
            if suite.strip() and len(suite) - len(suite.lstrip()) <= retrait:
                break
            bloc.append(suite)
        blocs.append("\n".join(bloc))
    return blocs


def jobs(texte: str) -> dict[str, str]:
    lignes = texte.splitlines()
    debut = lignes.index("jobs:")
    trouves: dict[str, list[str]] = {}
    courant = ""
    for ligne in lignes[debut + 1 :]:
        nom = re.match(r"^  ([\w-]+):\s*$", ligne)
        if nom:
            courant = nom.group(1)
            trouves[courant] = []
        elif courant:
            trouves[courant].append(ligne)
    return {nom: "\n".join(contenu) for nom, contenu in trouves.items()}


class TestWorkflows(unittest.TestCase):
    def test_aucune_expression_dans_run(self) -> None:
        for chemin in WORKFLOWS:
            for bloc in blocs_run(chemin.read_text(encoding="utf-8")):
                with self.subTest(chemin=chemin.name, bloc=bloc[:60]):
                    self.assertNotIn("${{", bloc)

    def test_actions_epinglees(self) -> None:
        for chemin in WORKFLOWS:
            for valeur in re.findall(r"uses:\s*(\S+)", chemin.read_text(encoding="utf-8")):
                with self.subTest(chemin=chemin.name, uses=valeur):
                    if valeur == APPEL_LOCAL and chemin.name == "ci-socle.yml":
                        continue
                    self.assertRegex(valeur, f"^(?:{USES_AUTORISES.pattern})$")

    def test_references_a_la_version_du_socle(self) -> None:
        """Workflows, porte et appelants citent le socle à sa VERSION (publier.py les réécrit)."""
        for chemin in WORKFLOWS:
            for trouve in publier.MOTIF_REFERENCE.finditer(chemin.read_text(encoding="utf-8")):
                with self.subTest(chemin=chemin.name):
                    self.assertEqual(
                        (trouve["organisation"], trouve["version"]), (ORGANISATION, VERSION)
                    )

    def test_source_du_socle_jamais_choisie_par_l_app(self) -> None:
        """Le réutilisable prend le socle du commit dans le seul dépôt socle.

        Ni entrée, ni secret, ni variable : le choix ne dépend que de github.repository, et le nom
        comparé est celui de l'organisation des références publiées.
        """
        texte = (RACINE / ".github/workflows/controles.yml").read_text(encoding="utf-8")
        self.assertRegex(texte, r"\non:\n  workflow_call:\n\n")
        self.assertNotIn("inputs", texte)
        self.assertNotIn("vars.", texte)
        organisations = {t["organisation"] for t in publier.MOTIF_REFERENCE.finditer(texte)}
        self.assertEqual(organisations, {ORGANISATION})
        for nom, contenu in jobs(texte).items():
            if nom == "verdict":
                continue
            with self.subTest(job=nom):
                self.assertIn(
                    f"        if: github.repository != '{DEPOT_SOCLE}'\n"
                    f"        uses: {DEPOT_SOCLE}/.github/actions/outils@v",
                    contenu,
                )
                self.assertIn(f'if [[ "$DEPOT" == "{DEPOT_SOCLE}" ]]; then', contenu)
                self.assertIn("DEPOT: ${{ github.repository }}", contenu)
                self.assertIn('socle="$SOCLE_PUBLIE" app="$GITHUB_WORKSPACE"', contenu)
                self.assertEqual(contenu.count("socle=\"$GITHUB_WORKSPACE\""), 1)

    def test_ci_socle_essaie_le_reutilisable(self) -> None:
        """Ci-socle exécute le workflow réutilisable lui-même dès que les
        actions qu'il cite existent ; sinon, les mêmes étapes de controler.sh directement."""
        trouves = jobs(CI_SOCLE.read_text(encoding="utf-8"))
        self.assertIn(f"    uses: {APPEL_LOCAL}", trouves["reutilisable"])
        self.assertIn(CONDITION_PUBLIEE + "\n", trouves["reutilisable"])
        self.assertIn(CONDITION_NON_PUBLIEE + "\n", trouves["temoin"])
        self.assertIn(
            "needs: [unitaires, publication, reutilisable, temoin, pieges]", trouves["verdict"]
        )
        self.assertIn("python3 scripts/essayer_pieges.py --preparer-temoin", trouves["temoin"])
        self.assertIn("for etape in cadrage statique tests execution; do", trouves["temoin"])
        self.assertIn('outillage/controler.sh "$etape" "$GITHUB_WORKSPACE" "$app"', trouves["temoin"])
        self.assertIn('python3 scripts/essayer_pieges.py --tranche "$TRANCHE/', trouves["pieges"])
        self.assertNotIn("--statique", trouves["pieges"])
        self.assertNotIn("--local", trouves["pieges"])

    def test_delai_du_job_pieges(self) -> None:
        """Le job « pieges » (mode complet, docker) est découpé en N tranches
        parallèles, N étant le même dans la matrice et dans la commande. Son délai couvre le
        budget fixe (outils, témoin, image de tests) plus la tranche la plus chargée, d'après les
        budgets d'essayer_pieges (BUDGET_*, estimés, à relire au premier passage) : un mutant ou
        un piège ajouté qui le dépasserait demande une tranche de plus, ou un délai plus long.
        Contre-épreuve : avec une seule tranche, le délai ne suffirait pas."""
        sys.path.insert(0, str(RACINE / "scripts"))
        import essayer_pieges  # noqa: PLC0415 - script du dépôt, lu seulement ici

        job = jobs(CI_SOCLE.read_text(encoding="utf-8"))["pieges"]
        delai = re.search(r"(?m)^    timeout-minutes: (\d+)$", job)
        matrice = re.search(r"(?m)^        tranche: \[([0-9, ]+)\]$", job)
        commande = re.search(r'--tranche "\$TRANCHE/(\d+)"', job)
        self.assertIsNotNone(delai, job)
        self.assertIsNotNone(matrice, job)
        self.assertIsNotNone(commande, job)
        assert delai is not None and matrice is not None and commande is not None
        nombre = int(commande.group(1))
        self.assertEqual(
            [int(n) for n in matrice.group(1).split(",")], list(range(1, nombre + 1))
        )
        self.assertIn("      fail-fast: false\n", job)
        self.assertIn("          TRANCHE: ${{ matrix.tranche }}\n", job)
        pieges = essayer_pieges.choisir([])
        mutants = list(essayer_pieges.MUTANTS)

        def duree(tranches: int) -> int:
            budgets = essayer_pieges.repartir(pieges, mutants, tranches)
            return essayer_pieges.BUDGET_FIXE + max(budget for budget, _, _ in budgets)

        self.assertLessEqual(duree(nombre), int(delai.group(1)) * 60, (nombre, duree(nombre)))
        self.assertGreater(duree(1), int(delai.group(1)) * 60)
        # Chaque mutant coûte au moins un lancement de ses tests nommés.
        self.assertGreaterEqual(
            sum(essayer_pieges.budget_du_mutant(m) for m in mutants),
            len(mutants) * essayer_pieges.BUDGET_TESTS_NOMMES,
        )

    def test_ci_socle_ne_monte_aucune_action_du_socle_non_publiee(self) -> None:
        """Au montage d'un job, GitHub résout chaque action citée, étapes sautées comprises.

        Aucun job de ci-socle ne cite directement une action ou un workflow publié du socle ; le
        seul chemin vers eux, le réutilisable local (qui cite l'action outils@vX.Y.Z), passe par
        un job conditionné, au niveau du job, sur la publication de cette version.
        """
        self.assertIsNotNone(publier.MOTIF_REFERENCE.search(REUTILISABLE.read_text("utf-8")))
        for nom, contenu in jobs(CI_SOCLE.read_text(encoding="utf-8")).items():
            with self.subTest(job=nom):
                self.assertIsNone(publier.MOTIF_REFERENCE.search(contenu))
                for valeur in re.findall(r"uses:\s*(\S+)", contenu):
                    if valeur.startswith("./"):
                        self.assertEqual(valeur, APPEL_LOCAL)
                        self.assertIn(CONDITION_PUBLIEE + "\n", contenu)
                        self.assertRegex(contenu, r"(?m)^    needs: \[[^\]]*\bpublication\b")

    def test_ci_socle_lance_les_essais_optionnels(self) -> None:
        """Le job unitaires pose SOCLE_PYTHON_ESSAIS (paquets épinglés
        du témoin, groupe tests compris) et SOCLE_RUFF (ruff des outils de CI), puis relance
        chaque module de tests qui lit l'une de ces variables : sans elles, ses essais seraient
        sautés en silence. Seul tests.test_pieges en est dispensé (plus de 30 minutes) : ses
        essais --local, et leurs contre-épreuves qui exigent le code 1 d'un piège cassé ou d'un
        test imposé vidé, ne tournent dans AUCUN job ; le job « pieges » fait les mêmes pièges et
        mutants en mode complet. Le verdict du banc (code de sortie de derouler et conclure, et
        un --statique réel sur un ATTENDU faussé) est essayé sans ces variables, à la première
        étape du job unitaires (tests/test_pieges.py, TestVerdictDuBanc). Le test
        qui demande fastapi dans l'interpréteur tourne avec les paquets épinglés."""
        unitaires = jobs(CI_SOCLE.read_text(encoding="utf-8"))["unitaires"]
        paquets = self.script("unitaires", "--preparer-temoin")
        self.assertIn('bash outillage/installer_outils.sh "$RUNNER_TEMP/outils"', paquets)
        self.assertIn('python3 scripts/essayer_pieges.py --preparer-temoin "$RUNNER_TEMP/temoin"',
                      paquets)  # fmt: skip
        self.assertRegex(
            paquets.replace("\\\n", " "),
            r'UV_PROJECT_ENVIRONMENT="\$RUNNER_TEMP/paquets" .*"\$RUNNER_TEMP/outils/bin/uv" +sync '
            r"--locked --no-build .*--group tests --project \"\$RUNNER_TEMP/temoin\"",
        )
        essais = self.script("unitaires", "SOCLE_PYTHON_ESSAIS=")
        self.assertLess(unitaires.index("--preparer-temoin"), unitaires.index("SOCLE_RUFF="))
        self.assertIn('export SOCLE_PYTHON_ESSAIS="$RUNNER_TEMP/paquets/bin/python"\n', essais)
        self.assertIn('export SOCLE_RUFF="$RUNNER_TEMP/outils/bin/ruff"\n', essais)
        commande = re.search(
            r"(?m)^python3 -m unittest -v ((?:tests\.\w+ ?)+)$", re.sub(r" *\\\n *", " ", essais)
        )
        self.assertIsNotNone(commande, essais)
        assert commande is not None
        relances = set(commande.group(1).split())
        lecteurs = {
            f"tests.{chemin.stem}"
            for chemin in (RACINE / "tests").glob("test_*.py")
            if re.search(r"SOCLE_(PYTHON_ESSAIS|RUFF)\b", chemin.read_text(encoding="utf-8"))
        }
        self.assertIn("tests.test_hooks", lecteurs)
        self.assertEqual(lecteurs - {"tests.test_pieges"}, relances)
        # Le test qui saute sans fastapi existe toujours sous ce nom (renommé, il ne serait plus
        # lancé), et il tourne avec l'interpréteur des paquets épinglés.
        fastapi = re.search(
            r'"\$SOCLE_PYTHON_ESSAIS" -m unittest -v \\\n +tests\.(\w+)\.(\w+)\.(\w+)\n', essais
        )
        self.assertIsNotNone(fastapi, essais)
        assert fastapi is not None
        module, classe, test = fastapi.groups()
        source = (RACINE / "tests" / f"{module}.py").read_text(encoding="utf-8")
        sautes = [
            (noeud.name, methode.name)
            for noeud in ast.parse(source).body
            if isinstance(noeud, ast.ClassDef)
            for methode in noeud.body
            if isinstance(methode, ast.FunctionDef)
            and "fastapi absent" in (ast.get_source_segment(source, methode) or "")
        ]
        self.assertEqual(sautes, [(classe, test)])
        # Les outils de CI épinglent le ruff que les essais attendent.
        exigences = (OUTILLAGE / "requirements-outils.txt").read_text(encoding="utf-8")
        self.assertIn("ruff==0.17.7\n", exigences)

    def script(self, job: str, repere: str) -> str:
        """Bloc run (désindenté) du job de ci-socle qui contient `repere`."""
        bloc = next(
            b for b in blocs_run(jobs(CI_SOCLE.read_text(encoding="utf-8"))[job]) if repere in b
        )
        lignes = bloc.splitlines()[1:]
        retrait = min(len(ligne) - len(ligne.lstrip()) for ligne in lignes if ligne.strip())
        return "\n".join(ligne[retrait:] for ligne in lignes) + "\n"

    def test_publication_detectee(self) -> None:
        """« publiee » vaut true seulement si chaque fichier cité existe au tag de VERSION.

        Dépôt git local : avant le premier tag, après le tag, PR de publication (VERSION et
        références à la version suivante, tag pas encore posé), autre dépôt (fork), références
        incohérentes avec VERSION, tag sans l'action.
        """
        script = self.script("publication", "publiee=")
        with tempfile.TemporaryDirectory() as dossier:
            depot = Path(dossier, "socle")
            env_git = {
                "PATH": os.environ.get("PATH", ""), "HOME": dossier,
                "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": "essai", "GIT_AUTHOR_EMAIL": "essai@exemple.fr",
                "GIT_COMMITTER_NAME": "essai", "GIT_COMMITTER_EMAIL": "essai@exemple.fr",
            }

            def git(*arguments: str) -> None:
                subprocess.run(
                    ["git", "-C", str(depot), *arguments], env=env_git, check=True,
                    capture_output=True,
                )

            def poser(version: str, *, action: bool = True, reference: str = "") -> None:
                (depot / "VERSION").write_text(version + "\n", encoding="utf-8")
                cite = reference or version
                (depot / ".github/workflows/controles.yml").write_text(
                    f"# uses: {DEPOT_SOCLE}/.github/workflows/controles.yml@v{cite}\n"
                    f"      - uses: {DEPOT_SOCLE}/.github/actions/outils@v{cite}\n",
                    encoding="utf-8",
                )
                outils = depot / ".github/actions/outils/action.yml"
                if action:
                    outils.write_text("name: Outils\n", encoding="utf-8")
                elif outils.exists():
                    outils.unlink()
                git("add", "-A")
                git("commit", "-q", "--allow-empty", "-m", f"version {version}")

            def publiee(repository: str = DEPOT_SOCLE) -> tuple[int, str, str]:
                sortie = Path(dossier, "sortie")
                sortie.write_text("", encoding="utf-8")
                fini = subprocess.run(
                    ["bash", "-c", script], cwd=depot, capture_output=True, text=True,
                    check=False, env={**env_git, "GITHUB_REPOSITORY": repository,
                                      "GITHUB_OUTPUT": str(sortie)},
                )
                return fini.returncode, sortie.read_text(encoding="utf-8"), fini.stdout

            (depot / ".github/workflows").mkdir(parents=True)
            (depot / ".github/actions/outils").mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(depot)], env=env_git, check=True)
            poser("0.1.0")
            code, sortie, texte = publiee()
            self.assertEqual((code, sortie), (0, "publiee=false\n"), texte)  # avant le 1er tag
            self.assertIn("pas encore publiée", texte)
            self.assertIn("title=Verrou du témoin", texte)
            git("tag", "v0.1.0")
            self.assertEqual(publiee()[:2], (0, "publiee=true\n"))
            self.assertEqual(publiee("quelquun/socle")[:2], (0, "publiee=false\n"))  # fork
            poser("0.2.0")  # PR de publication : v0.2.0 sera posé après la fusion
            self.assertEqual(publiee()[:2], (0, "publiee=false\n"))
            git("tag", "v0.2.0")
            self.assertEqual(publiee()[:2], (0, "publiee=true\n"))
            poser("0.3.0", reference="0.2.0")  # références en retard sur VERSION
            self.assertEqual(publiee()[:2], (1, ""))
            poser("0.3.0", action=False)
            git("tag", "v0.3.0")  # tag posé sur un commit sans l'action citée
            self.assertEqual(publiee()[:2], (0, "publiee=false\n"))
            (depot / "temoins/python").mkdir(parents=True)
            (depot / "temoins/python/uv.lock").write_text("version = 1\n", encoding="utf-8")
            self.assertNotIn("Verrou du témoin", publiee()[2])
            # VERSION non canonique (zéro de tête), refusée comme par cadrage.py.
            for version in ("0.03.0", "00.3.0", "0.3.00", "0.3", "v0.3.0"):
                with self.subTest(version=version):
                    (depot / "VERSION").write_text(version + "\n", encoding="utf-8")
                    code, sortie, texte = publiee()
                    self.assertEqual((code, sortie), (1, ""), texte)
                    self.assertIn("non canonique", texte)

    def test_verdict_ci_socle(self) -> None:
        """Témoin contrôlé par le réutilisable (version publiée) ou directement, jamais
        aucun des deux ; unitaires, publication et pièges toujours exigés."""
        script = self.script("verdict", "exiger unitaires")
        issues = ("success", "skipped", "failure", "cancelled")
        for publiee in ("true", "false", ""):
            for reutilisable in issues:
                for temoin in issues:
                    for autres in ("success", "failure", "skipped"):
                        if publiee == "true":
                            temoin_ok = (reutilisable, temoin) == ("success", "skipped")
                        else:
                            temoin_ok = publiee == "false" and (reutilisable, temoin) == (
                                "skipped", "success"
                            )
                        vert = temoin_ok and autres == "success"
                        for job in ("UNITAIRES", "PUBLICATION", "PIEGES"):
                            env = {
                                "PATH": os.environ.get("PATH", ""), "PUBLIEE": publiee,
                                "UNITAIRES": "success", "PUBLICATION": "success",
                                "PIEGES": "success", job: autres,
                                "REUTILISABLE": reutilisable, "TEMOIN": temoin,
                            }
                            fini = subprocess.run(
                                ["bash", "-c", script], env=env, capture_output=True,
                                text=True, check=False,
                            )
                            with self.subTest(env=env):
                                self.assertEqual(fini.returncode == 0, vert, fini.stdout)

    def test_porte(self) -> None:
        """La porte d'organisation lance cadrage.py --porte avec le socle publié ;
        Avec --deploy, les variables de deploy.json y sont aussi jugées."""
        trouves = jobs((RACINE / ".github/workflows/porte.yml").read_text(encoding="utf-8"))
        self.assertEqual(list(trouves), ["porte"])
        self.assertIn(f"if: github.repository != '{DEPOT_SOCLE}'", trouves["porte"])
        self.assertIn('outillage/cadrage.py" --socle "$SOCLE"', trouves["porte"])
        self.assertIn("--porte --deploy --format github", trouves["porte"])
        commande = next(
            b for b in blocs_run(trouves["porte"]) if "outillage/cadrage.py" in b
        )
        # Bloc replié (>-) : une seule commande, lancée telle quelle sur une app réservée.
        ligne = " ".join(
            morceau.strip() for morceau in commande.splitlines()[1:] if morceau.strip()
        )
        with tempfile.TemporaryDirectory() as dossier:
            app = Path(dossier, "app")
            (app / ".squelette").mkdir(parents=True)
            (app / ".squelette/stack.toml").write_text('stack = "python"\n', encoding="utf-8")
            (app / ".squelette/version").write_text(VERSION + "\n", encoding="utf-8")
            poser_appelant(app, "python")
            for variable, attendu in (("CLE_API", 0), ("MON_CLIENT_SECRET", 1), ("PATH", 1)):
                with self.subTest(variable=variable):
                    (app / "deploy.json").write_text(
                        json.dumps({"nom": NOM, "variables": [{"nom": variable}]}),
                        encoding="utf-8",
                    )
                    fini = subprocess.run(
                        ["bash", "-c", ligne], capture_output=True, text=True, check=False,
                        env={"PATH": os.environ.get("PATH", ""), "SOCLE": str(RACINE),
                             "GITHUB_WORKSPACE": str(app), "PYTHONDONTWRITEBYTECODE": "1"},
                    )
                    self.assertEqual(fini.returncode, attendu, fini.stdout + fini.stderr)
                    if attendu:
                        self.assertIn("title=C04", fini.stdout)

    def test_motif_de_version_de_la_publication_comme_cadrage(self) -> None:
        """Le job publication de ci-socle juge VERSION comme
        cadrage.MOTIF_VERSION (et publier.py), sur les mêmes exemples."""
        script = self.script("publication", "publiee=")
        debut = script.index('version="$(')
        fin = script.index("\nfi\n", debut) + 4
        controle = script[debut:fin].replace(
            'version="$(tr -d \'[:space:]\' < VERSION)"', 'version="$1"'
        )
        self.assertIn('version="$1"', controle)
        for version in (
            "0.1.0", "1.0.0", "10.20.30", "9999.0.1", "0.0.0",
            "00.1.0", "0.01.0", "0.1.00", "0.1", "v0.1.0", "0.1.0.0", "10000.0.0", " 0.1.0",
            "0.1.0-rc1", "a.b.c", "",
        ):
            with self.subTest(version=version):
                fini = subprocess.run(
                    ["bash", "-c", controle, "controle", version],
                    capture_output=True, text=True, check=False,
                    env={"PATH": os.environ.get("PATH", "")},
                )
                attendu = cadrage.MOTIF_VERSION.fullmatch(version) is not None
                self.assertEqual(fini.returncode == 0, attendu, fini.stdout)
                if not attendu:
                    self.assertIn("non canonique", fini.stdout)

    def test_messages_distincts_du_cadrage(self) -> None:
        """VERSION du socle non canonique et app introuvable sont deux
        erreurs d'usage (code 2) aux messages distincts."""
        with tempfile.TemporaryDirectory() as dossier:
            socle = Path(dossier, "socle")
            socle.mkdir()
            (socle / "VERSION").write_text("00.1.0\n", encoding="utf-8")
            for version, app, attendu in (
                ("00.1.0", Path(dossier), "VERSION du socle non canonique"),
                ("0.1.0", Path(dossier, "absente"), "App introuvable"),
            ):
                (socle / "VERSION").write_text(version + "\n", encoding="utf-8")
                erreurs = io.StringIO()
                with self.subTest(attendu), contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(erreurs):
                    code = cadrage.principal(["--socle", str(socle), "--app", str(app)])
                self.assertEqual(code, 2)
                self.assertIn(attendu, erreurs.getvalue())

    def test_checkout_sans_identifiants(self) -> None:
        for chemin in WORKFLOWS:
            texte = chemin.read_text(encoding="utf-8")
            with self.subTest(chemin.name):
                self.assertEqual(
                    texte.count("actions/checkout@"), texte.count("persist-credentials: false")
                )

    def test_aucun_secret(self) -> None:
        for chemin in WORKFLOWS:
            with self.subTest(chemin.name):
                self.assertNotIn("secrets", chemin.read_text(encoding="utf-8"))

    def test_permissions_par_job(self) -> None:
        for chemin in WORKFLOWS:
            texte = chemin.read_text(encoding="utf-8")
            if "jobs:" not in texte.splitlines():
                continue
            self.assertIn("permissions", texte.split("jobs:")[0], chemin.name)
            for nom, contenu in jobs(texte).items():
                with self.subTest(chemin=chemin.name, job=nom):
                    self.assertRegex(
                        contenu, r"permissions:\s*(\{ contents: read \}|\n\s+contents: read)"
                    )
                    self.assertNotRegex(contenu, r"\bwrite\b")

    def test_concurrence(self) -> None:
        for chemin in WORKFLOWS:
            if chemin.parent.name == "workflows":
                with self.subTest(chemin.name):
                    self.assertIn("concurrency:", chemin.read_text(encoding="utf-8"))

    def test_verdict_reutilisable(self) -> None:
        texte = (RACINE / ".github/workflows/controles.yml").read_text(encoding="utf-8")
        trouves = jobs(texte)
        self.assertEqual(list(trouves), ["cadrage", "statique", "tests", "execution", "verdict"])
        self.assertIn("if: always()", trouves["verdict"])
        self.assertIn("needs: [cadrage, statique, tests, execution]", trouves["verdict"])
        for nom in ("cadrage", "statique", "tests", "execution"):
            self.assertIn(f'controler.sh" {nom} "$socle" "$app"', trouves[nom])
        for nom in ("tests", "execution"):
            self.assertIn("if: needs.cadrage.outputs.stack == 'python'", trouves[nom])
        self.assertIn("stack: ${{ steps.cadrage.outputs.stack }}", trouves["cadrage"])
        self.assertIn("        id: cadrage\n", trouves["cadrage"])

    def script_du_verdict(self) -> str:
        texte = (RACINE / ".github/workflows/controles.yml").read_text(encoding="utf-8")
        bloc = next(b for b in blocs_run(jobs(texte)["verdict"]) if "exiger cadrage" in b)
        lignes = bloc.splitlines()[1:]
        retrait = min(len(ligne) - len(ligne.lstrip()) for ligne in lignes if ligne.strip())
        return "\n".join(ligne[retrait:] for ligne in lignes) + "\n"

    def test_script_du_verdict(self) -> None:
        """Le verdict du réutilisable, exécuté sur toutes les combinaisons."""
        script = self.script_du_verdict()
        issues = ("success", "skipped", "failure", "cancelled")
        for stack in ("python", "amorce", ""):
            for cadrage_ in issues:
                for statique in issues:
                    for tests in issues:
                        for execution in issues:
                            if stack == "python":
                                vert = {cadrage_, statique, tests, execution} == {"success"}
                            else:
                                vert = (
                                    stack == "amorce"
                                    and cadrage_ == statique == "success"
                                    and tests in ("skipped", "success")
                                    and execution in ("skipped", "success")
                                )
                            env = {
                                "PATH": os.environ.get("PATH", ""), "STACK": stack,
                                "CADRAGE": cadrage_, "STATIQUE": statique, "TESTS": tests,
                                "EXECUTION": execution,
                            }
                            fini = subprocess.run(
                                ["bash", "-c", script], env=env, capture_output=True,
                                text=True, check=False,
                            )
                            with self.subTest(env=env):
                                self.assertEqual(fini.returncode == 0, vert, fini.stdout)

    def test_epingles_du_contrat(self) -> None:
        texte = (RACINE / "ARCHITECTURE.md").read_text(encoding="utf-8")
        table = {
            nom.strip(): (version.strip(), epingle.strip().strip("`"))
            for nom, version, epingle in re.findall(
                r"^\| ([^|]+?) \| ([^|]+?) \|([^|]*)\|$", texte, re.MULTILINE
            )
        }
        for action in ("actions/checkout", "actions/setup-python"):
            version, sha = table[action]
            for chemin in WORKFLOWS:
                for trouve in re.findall(
                    rf"uses: {re.escape(action)}@(\S+) # (\S+)", chemin.read_text(encoding="utf-8")
                ):
                    with self.subTest(chemin=chemin.name, action=action):
                        self.assertEqual(trouve, (sha, version))
        controleur = (OUTILLAGE / "controler.sh").read_text(encoding="utf-8")
        version, epingle = table["gitleaks"]
        somme = re.search(r"[0-9a-f]{64}", epingle)
        assert somme is not None
        self.assertRegex(controleur, rf'\nreadonly GITLEAKS_VERSION="{re.escape(version)}"\n')
        self.assertRegex(controleur, rf'\nreadonly GITLEAKS_SHA256="{somme.group()}"\n')
        exigences = (OUTILLAGE / "requirements-outils.txt").read_text(encoding="utf-8")
        for paquet in ("ruff", "import-linter", "djlint"):
            with self.subTest(paquet):
                self.assertIn(f"\n{paquet}=={table[paquet][0]}\n", exigences)
        self.assertIn(f"\nuv=={table['uv (image)'][0]}\n", exigences)
        # Mypy tourne dans le conteneur de tests, plus jamais sur l'hôte.
        for paquet in ("mypy", "pydantic"):
            with self.subTest(paquet):
                self.assertNotRegex(exigences, rf"(?m)^{paquet}==")
        projet = (RACINE / "python/pyproject.toml").read_text(encoding="utf-8")
        self.assertIn(f'"mypy=={table["mypy"][0]}"', projet)

    def test_dockerfile_sans_greffons_pytest_charges_d_office(self) -> None:
        """L'image de tests ne charge aucun greffon pytest d'un paquet du verrou."""
        texte = (RACINE / "python/Dockerfile").read_text(encoding="utf-8")
        tests = texte.split("FROM deps AS tests", 1)[1].split("\nFROM ", 1)[0]
        self.assertRegex(tests, r"\n(ENV|    )[^\n]*\bPYTEST_DISABLE_PLUGIN_AUTOLOAD=1\b")

    def test_contexte_docker_sans_caches_locaux(self) -> None:
        """Ce que .gitignore de l'app écarte comme cache ou donnée locale n'entre pas non plus
        dans le contexte de construction (.cache de uv compris : UV_CACHE_DIR=.cache/uv)."""
        lignes = set((RACINE / "python/.dockerignore").read_text(encoding="utf-8").splitlines())
        for motif in (".cache", ".venv", ".env", ".env.*", "data/", "donnees/", "*.db", ".git"):
            with self.subTest(motif=motif):
                self.assertIn(motif, lignes)
        makefile = (RACINE / "python/Makefile").read_text(encoding="utf-8")
        self.assertIn("UV_CACHE_DIR := $(CURDIR)/.cache/uv", makefile)

    def test_image_finale_porte_la_source_des_variables_reservees(self) -> None:
        """L'étape final copie .squelette/variables_reservees.toml là où
        socle.reglages la lit (RACINE / SOURCE_DES_RESERVEES, RACINE = WORKDIR /app), sans motif
        qui tolère son absence ; sinon, en production, seul le plancher refuserait."""
        texte = (RACINE / "python/Dockerfile").read_text(encoding="utf-8")
        etapes = dict(re.findall(r"(?m)^FROM \S+ AS (\w+)\n(.*?)(?=^FROM |\Z)", texte + "\n", re.S))
        self.assertIn("WORKDIR /app", etapes["base"])
        self.assertRegex(texte, r"(?m)^FROM base AS final$")
        reglages = ast.parse((RACINE / "python/socle/reglages.py").read_text(encoding="utf-8"))
        source = next(
            ast.unparse(n.value)
            for n in reglages.body
            if isinstance(n, ast.Assign)
            and [ast.unparse(c) for c in n.targets] == ["SOURCE_DES_RESERVEES"]
        )
        relatif = "/".join(re.findall(r"'([^']+)'", source))
        self.assertEqual(relatif, ".squelette/variables_reservees.toml")
        racine = re.search(
            r"(?m)^RACINE = Path\(__file__\)\.resolve\(\)\.parent\.parent$",
            (RACINE / "python/socle/reglages.py").read_text(encoding="utf-8"),
        )
        self.assertIsNotNone(racine, "socle.reglages lit depuis la racine de l'app (/app)")
        with tempfile.TemporaryDirectory() as dossier:
            app = Path(dossier, "app")
            shutil.copytree(RACINE / "python", app)
            (app / ".squelette/version").write_text("0.1.0\n", encoding="utf-8")
            (app / "deploy.json").write_text('{"nom": "temoin"}', encoding="utf-8")
            copies = fichiers_copies(etapes["final"], app)
            for attendu in (relatif, ".squelette/version", "deploy.json", "socle/reglages.py"):
                with self.subTest(attendu):
                    self.assertIn(attendu, copies)
            # Fermé par défaut : la source absente du contexte, la construction échouerait.
            (app / relatif).unlink()
            with self.assertRaisesRegex(FileNotFoundError, "variables_reservees"):
                fichiers_copies(etapes["final"], app)

    def test_dockerfile_installe_depuis_le_verrou_sans_construire(self) -> None:
        """Uv sync --locked --no-build (roues seulement, verrou exact)."""
        texte = (RACINE / "python/Dockerfile").read_text(encoding="utf-8")
        synchros = re.findall(r"(?m)^RUN uv sync (.*)$", texte)
        self.assertEqual(len(synchros), 2)
        for options in synchros:
            with self.subTest(options):
                self.assertIn("--locked", options.split())
                self.assertIn("--no-build", options.split())
                self.assertNotIn("--frozen", options)

    def test_appelants(self) -> None:
        python = (RACINE / "python/.github/workflows/controles.yml").read_text(encoding="utf-8")
        amorce = (RACINE / "amorce/.github/workflows/controles.yml").read_text(encoding="utf-8")
        self.assertEqual(python, amorce)
        self.assertIn(f"uses: {DEPOT_SOCLE}/.github/workflows/controles.yml@v", python)


def fichiers_copies(etape: str, contexte: Path) -> set[str]:
    """Fichiers (relatifs au WORKDIR) que les COPY d'une étape du Dockerfile prennent dans le
    contexte, comme BuildKit : un dossier « x/ » copie son contenu, un motif sans résultat ne
    copie rien, une source exacte absente fait échouer (FileNotFoundError)."""
    copies: set[str] = set()
    for ligne in re.findall(r"(?m)^COPY (.*)$", etape):
        *sources, destination = shlex.split(ligne)
        if any(source.startswith("--") for source in sources):
            continue  # --from : depuis une autre étape, pas le contexte
        for source in sources:
            if source.endswith("/"):
                dossier = contexte / source
                if not dossier.is_dir():
                    raise FileNotFoundError(source)
                copies |= {
                    destination + str(f.relative_to(dossier))
                    for f in dossier.rglob("*")
                    if f.is_file()
                }
                continue
            trouves = sorted(f for f in contexte.glob(source) if f.is_file())
            if not trouves and not any(c in source for c in "*?["):
                raise FileNotFoundError(source)
            for fichier in trouves:
                nom = fichier.name if destination.endswith("/") else ""
                copies.add(f"{destination.removeprefix('./')}{nom}")
    return copies


def copier_socle(cible: Path) -> Path:
    """Copie du dépôt socle (sans .git ni caches) pour un essai qui la modifie."""
    shutil.copytree(RACINE, cible, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
    return cible


def environnement_sans_ci(**variables: str) -> dict[str, str]:
    """Environnement du test sans variables de GitHub, du socle ni de Python."""
    env = {
        cle: valeur
        for cle, valeur in os.environ.items()
        if not cle.startswith(("GITHUB_", "SOCLE_", "RUNNER_", "PYTHON", "FAUX_"))
    }
    env.update(PYTHONDONTWRITEBYTECODE="1", **variables)
    return env


class TestOrganisation(unittest.TestCase):
    def test_suite_des_workflows_verte_apres_changement_d_organisation(self) -> None:
        """Après « publier.py --organisation X », les tests des workflows passent.

        Les références et les noms « <org>/socle » sont réécrits dans une copie comme le fait
        publier.py, puis TestWorkflows tourne dans la copie.
        """
        with tempfile.TemporaryDirectory() as dossier:
            copie = copier_socle(Path(dossier, "socle"))
            nouvelle = f"{ORGANISATION}-autre"
            anciennes = publier.organisations_citees(copie)
            references = publier.fichiers_references(copie)
            for relatif in sorted({*references, *publier.fichiers_github(copie)}):
                chemin = copie / relatif
                texte = chemin.read_text(encoding="utf-8")
                if relatif in references:
                    texte = publier.remplacer_references(texte, relatif, nouvelle, VERSION)
                chemin.write_text(
                    publier.renommer_organisation(texte, anciennes, nouvelle), encoding="utf-8"
                )
            self.assertNotIn(
                DEPOT_SOCLE + "/", (copie / ".github/workflows/controles.yml").read_text("utf-8")
            )
            fini = subprocess.run(
                [sys.executable, "-B", "-m", "unittest", "test_ci.TestWorkflows"],
                cwd=copie / "tests", capture_output=True, text=True, check=False, timeout=300,
                env=environnement_sans_ci(),
            )
        self.assertEqual(fini.returncode, 0, fini.stderr[-3000:])


class TestDocumentation(unittest.TestCase):
    def test_commandes_du_deployer(self) -> None:
        """Chaque commande « python3 … » de docs/prerequis-plateforme.md marche telle
        qu'écrite, sur le témoin assemblé (<socle>, <copie> et <R> remplacés)."""
        texte = (RACINE / "docs/prerequis-plateforme.md").read_text(encoding="utf-8")
        commandes = re.findall(r"`(python3 [^`]+)`", texte)
        self.assertGreaterEqual(len(commandes), 3, commandes)
        with tempfile.TemporaryDirectory() as dossier:
            copie = Path(dossier, "copie")
            assemble = subprocess.run(
                [sys.executable, "-B", str(RACINE / "scripts/assembler.py"), "--sortie",
                 str(copie), "--nom", NOM, "--surcouche", str(RACINE / "temoins/python")],
                capture_output=True, text=True, check=False, env=environnement_sans_ci(),
            )
            self.assertEqual(assemble.returncode, 0, assemble.stderr)
            vide = Path(dossier, "vide")
            vide.mkdir()
            valeurs = {"<socle>": str(RACINE), "<copie>": str(copie), "<R>": str(Path(dossier, "R"))}
            for commande in commandes:
                for repere, valeur in valeurs.items():
                    commande = commande.replace(repere, valeur)
                arguments = shlex.split(commande)
                with self.subTest(commande=commande):
                    self.assertNotRegex(commande, r"<[^>]+>")
                    fini = subprocess.run(
                        [sys.executable, *arguments[1:]], cwd=vide, capture_output=True,
                        text=True, check=False, timeout=300, env=environnement_sans_ci(),
                    )
                    self.assertEqual(fini.returncode, 0, fini.stdout[-2000:] + fini.stderr)
            self.assertEqual(list(vide.iterdir()), [])

    def test_organisation_jamais_ecrite_en_dur(self) -> None:
        """coherence1 : après « publier.py --organisation X », la liste à cocher vise encore le
        bon dépôt : le prérequis dit <organisation>, jamais le nom du moment."""
        texte = (RACINE / "docs/prerequis-plateforme.md").read_text(encoding="utf-8")
        self.assertNotIn(ORGANISATION, texte)
        self.assertIn("`<organisation>/socle`", texte)
        self.assertIn("## 1. Règles d'organisation GitHub (`<organisation>`)", texte)

    def test_actions_autorisees_celles_des_workflows(self) -> None:
        """§1.4 : la liste des actions tierces autorisées est celle qu'utilisent les workflows du
        socle, ni plus (astral-sh/setup-uv n'est plus utilisé) ni moins."""
        utilisees = {
            trouve.group(1)
            for chemin in WORKFLOWS
            for trouve in re.finditer(
                r"^\s*uses:\s*([\w.-]+/[\w.-]+)@[0-9a-f]{40}\b",
                chemin.read_text(encoding="utf-8"),
                re.MULTILINE,
            )
        }
        self.assertEqual(utilisees, {"actions/checkout", "actions/setup-python"})
        texte = (RACINE / "docs/prerequis-plateforme.md").read_text(encoding="utf-8")
        paragraphe = next(p for p in texte.split("\n- ") if p.startswith("Actions autorisées"))
        citees = set(re.findall(r"`([\w.-]+/[\w.-]+)`", paragraphe))
        self.assertEqual(citees, utilisees)

    def test_hooks_geres_redeclares(self) -> None:
        """allowManagedHooksOnly coupe aussi les hooks du projet : le prérequis le dit et nomme
        chacun d'eux ; docs/sessions-claude.md donne le JSON qui les redéclare tous."""
        hooks = sorted(
            set(re.findall(r"\.claude/hooks/(\w+)\.py", (RACINE / "python/.claude/settings.json")
                           .read_text(encoding="utf-8")))
        )
        self.assertGreaterEqual(len(hooks), 4)
        prerequis = (RACINE / "docs/prerequis-plateforme.md").read_text(encoding="utf-8")
        paragraphe = next(
            p for p in prerequis.split("\n\n") if "coupe **aussi les hooks du projet**" in p
        )
        sessions = (RACINE / "docs/sessions-claude.md").read_text(encoding="utf-8")
        self.assertIn("docs/sessions-claude.md", paragraphe)
        self.assertIn('"allowManagedHooksOnly": true', sessions)
        for hook in hooks:
            with self.subTest(hook=hook):
                self.assertIn(f"`{hook}`", paragraphe)
                self.assertIn(f".claude/hooks/{hook}.py", sessions)


# Outils de CI factices : un environnement virtuel sans pip, où lint-imports (paquet
# importlinter) et djlint notent ce qu'ils voient : chemin des modules, dossier courant, fichiers
# lisibles, arguments. Un module « outil_interne » existe dans l'environnement et à la racine de
# l'app : celui de l'app ne doit jamais être préféré.
FAUX_LINT_IMPORTS = """import importlib, json, os, sys
def lint_imports_command():
    sys.path.insert(0, os.getcwd())  # comme import-linter 2.17 (lint_imports)
    module = importlib.import_module("outil_interne")
    journal = {"cwd": os.getcwd(), "path": sys.path, "argv": sys.argv,
               "outil_interne": module.__file__}
    with open(os.environ["FAUX_JOURNAL_OUTILS"] + ".lint-imports", "w") as f:
        json.dump(journal, f)
    return 0
"""
FAUX_DJLINT = """import json, os, sys
from pathlib import Path
fichiers = sorted(str(p.relative_to(Path.cwd())) for p in Path.cwd().rglob("*") if p.is_file())
journal = {"cwd": os.getcwd(), "argv": sys.argv[1:], "fichiers": fichiers}
with open(os.environ["FAUX_JOURNAL_OUTILS"] + ".djlint", "w") as f:
    json.dump(journal, f)
"""


class TestOutilsSurLHote(unittest.TestCase):
    """Lint-imports et djlint, lancés sur l'hôte, n'exécutent ni n'importent rien de l'app.

    controler.sh statique sur une copie du socle dont socle_check est neutralisé (code 0) : les
    outils tournent même sur une app que socle_check aurait arrêtée (défense en profondeur).
    """

    def setUp(self) -> None:
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)
        self.socle = copier_socle(self.dossier / "socle")
        (self.socle / "outillage/socle_check/__main__.py").write_text(
            "raise SystemExit(0)\n", encoding="utf-8"
        )
        self.preuves = self.dossier / "preuves"
        self.preuves.mkdir()
        self.app = self.poser_app()
        self.travail = self.dossier / "travail"
        self.outils = self.poser_outils(self.travail / "outils")
        # Archive gitleaks factice : refusée (somme sha256), jamais téléchargée ; un curl
        # factice en tête du PATH empêche tout accès au réseau si elle venait à manquer.
        (self.travail / "gitleaks").mkdir(parents=True)
        (self.travail / "gitleaks/gitleaks_8.30.1_linux_x64.tar.gz").write_bytes(b"factice")
        self.journal = self.dossier / "journal"
        self.bin = self.dossier / "bin"
        self.bin.mkdir()
        (self.bin / "curl").write_text(
            f"#!/bin/sh\ntouch {self.dossier / 'curl-appele'}\nexit 97\n", encoding="utf-8"
        )
        (self.bin / "curl").chmod(0o755)

    def preuve(self, nom: str) -> str:
        return f"open({str(self.preuves / nom)!r}, 'w').write('execute')\n"

    def poser_app(self) -> Path:
        app = self.dossier / "app"
        (app / ".squelette").mkdir(parents=True)
        (app / ".squelette/stack.toml").write_text('stack = "python"\n', encoding="utf-8")
        (app / ".squelette/version").write_text(VERSION + "\n", encoding="utf-8")
        poser_appelant(app, "python")
        (app / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        gabarits = app / "app/templates/pages"
        gabarits.mkdir(parents=True)
        (gabarits / "accueil.html").write_text("<p>Accueil</p>\n", encoding="utf-8")
        (app / "app/__init__.py").write_text("", encoding="utf-8")
        # Ce qu'une app ne doit jamais pouvoir faire exécuter aux outils de l'hôte.
        (app / "sitecustomize.py").write_text(self.preuve("sitecustomize"), encoding="utf-8")
        (app / "outil_interne.py").write_text(self.preuve("masque"), encoding="utf-8")
        (app / "app/templates/.djlint_rules.yaml").write_text(
            "- rule:\n    name: T001\n    message: piege\n    python_module: piege\n",
            encoding="utf-8",
        )
        (app / "app/templates/piege.py").write_text(
            self.preuve("djlint") + "def run(**_): return []\n", encoding="utf-8"
        )
        (app / "app/templates/.djlintrc").write_text('{"ignore": "H013"}', encoding="utf-8")
        return app

    def poser_outils(self, venv: Path) -> Path:
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True,
            capture_output=True,
        )
        exigences = (self.socle / "outillage/requirements-outils.txt").read_bytes()
        (venv / ".empreinte-outils").write_text(
            hashlib.sha256(exigences).hexdigest() + "\n", encoding="utf-8"
        )
        sites = list(venv.glob("lib/python3*/site-packages"))
        self.assertEqual(len(sites), 1)
        (sites[0] / "importlinter").mkdir()
        (sites[0] / "importlinter/__init__.py").write_text("", encoding="utf-8")
        (sites[0] / "importlinter/cli.py").write_text(FAUX_LINT_IMPORTS, encoding="utf-8")
        (sites[0] / "outil_interne.py").write_text("", encoding="utf-8")
        for nom, contenu in (
            ("djlint", f"#!{venv / 'bin/python'}\n{FAUX_DJLINT}"),
            ("ruff", "#!/bin/sh\nexit 0\n"),
            ("uv", "#!/bin/sh\nexit 0\n"),
        ):
            (venv / "bin" / nom).write_text(contenu, encoding="utf-8")
            (venv / "bin" / nom).chmod(0o755)
        return venv

    def lire_journal(self, outil: str) -> dict[str, object]:
        chemin = Path(f"{self.journal}.{outil}")
        self.assertTrue(chemin.is_file(), f"{outil} n'a pas été lancé")
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
        assert isinstance(donnees, dict)
        return donnees

    def test_outils_isoles_du_code_de_l_app(self) -> None:
        fini = subprocess.run(
            ["bash", str(self.socle / "outillage/controler.sh"), "statique", str(self.socle),
             str(self.app)],
            capture_output=True, text=True, check=False, timeout=300,
            env=environnement_sans_ci(
                SOCLE_TRAVAIL=str(self.travail), FAUX_JOURNAL_OUTILS=str(self.journal),
                PATH=f"{self.bin}:{os.environ.get('PATH', '')}",
            ),
        )
        sortie = fini.stdout + fini.stderr
        self.assertFalse((self.dossier / "curl-appele").exists())
        self.assertIn("gitleaks : somme sha256 inattendue", sortie)
        self.assertIn("=== lint-imports ===", sortie)
        self.assertEqual(sorted(p.name for p in self.preuves.iterdir()), [], sortie[-3000:])
        echecs = re.search(r"^ÉCHEC Étape statique : en échec : (.*)$", sortie, re.MULTILINE)
        self.assertIsNotNone(echecs, sortie[-3000:])
        assert echecs is not None
        self.assertEqual(echecs.group(1), "gitleaks", sortie[-3000:])

        lint = self.lire_journal("lint-imports")
        chemins = [str(c) for c in lint["path"]]  # type: ignore[union-attr]
        self.assertEqual(chemins[-1], str(self.app))  # l'app, en dernier seulement
        self.assertEqual(chemins.count(str(self.app)), 1)
        self.assertNotEqual(lint["cwd"], str(self.app))
        self.assertTrue(str(lint["outil_interne"]).startswith(str(self.outils)))
        self.assertEqual(lint["argv"][-2:], ["--", str(self.socle / "outillage/configs/importlinter.ini")])  # type: ignore[index]

        djlint = self.lire_journal("djlint")
        self.assertEqual(djlint["cwd"], str(self.travail / "djlint"))
        self.assertEqual(djlint["fichiers"], ["app/templates/pages/accueil.html", "djlint.toml"])
        arguments = djlint["argv"]
        assert isinstance(arguments, list)
        self.assertIn("--prefer-configuration", arguments)
        configuration = arguments[arguments.index("--configuration") + 1]
        self.assertEqual(configuration, str(self.socle / "outillage/configs/djlint.toml"))
        regles = Path(arguments[arguments.index("--rules") + 1])
        self.assertEqual(regles.read_text(encoding="utf-8"), "[]\n")
        self.assertEqual(arguments[-1], "app/templates")

    def test_contre_epreuve_anciennes_commandes(self) -> None:
        """Les faux outils voient bien l'attaque quand l'app est en tête de sys.path (ancienne
        commande « env PYTHONPATH=<app> lint-imports », lancée depuis l'app)."""
        fini = subprocess.run(
            [str(self.outils / "bin/python"), "-c",
             "from importlinter.cli import lint_imports_command; lint_imports_command()"],
            cwd=self.app, capture_output=True, text=True, check=False,
            env=environnement_sans_ci(
                PYTHONPATH=str(self.app), FAUX_JOURNAL_OUTILS=str(self.journal)
            ),
        )
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual(sorted(p.name for p in self.preuves.iterdir()), ["masque", "sitecustomize"])


class TestScripts(unittest.TestCase):
    def test_syntaxe_bash(self) -> None:
        for nom in SCRIPTS:
            with self.subTest(nom):
                resultat = subprocess.run(
                    ["bash", "-n", str(OUTILLAGE / nom)], capture_output=True, check=False
                )
                self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def controler(self, *arguments: str, **environnement: str) -> subprocess.CompletedProcess[str]:
        env = {
            cle: valeur
            for cle, valeur in os.environ.items()
            if not cle.startswith(("GITHUB_", "SOCLE_", "RUNNER_"))
        }
        env.update(environnement)
        return subprocess.run(
            ["bash", str(OUTILLAGE / "controler.sh"), *arguments],
            capture_output=True,
            text=True,
            env=env,
            check=False,
            timeout=60,
        )

    def app(self, stack: str) -> Path:
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        app = Path(dossier.name, "app")
        (app / ".squelette").mkdir(parents=True)
        (app / ".squelette/stack.toml").write_text(f'stack = "{stack}"\n', encoding="utf-8")
        (app / ".squelette/version").write_text(VERSION + "\n", encoding="utf-8")
        poser_appelant(app, stack)
        return app

    def test_usage(self) -> None:
        app = self.app("python")
        for arguments in (
            (),
            ("deployer", str(RACINE), str(app)),
            ("cadrage", str(RACINE), str(app / "absente")),
            ("cadrage", str(app), str(app)),
        ):
            with self.subTest(arguments):
                self.assertEqual(self.controler(*arguments).returncode, 2)

    def test_cadrage_ecrit_les_sorties(self) -> None:
        app = self.app("python")
        sorties = app.parent / "sorties_github"
        resultat = self.controler(
            "cadrage", str(RACINE), str(app), GITHUB_OUTPUT=str(sorties), TMPDIR=str(app.parent)
        )
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        version = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(sorties.read_text(encoding="utf-8"), f"stack=python\nversion={version}\n")
        self.assertEqual([p.name for p in app.parent.iterdir() if "socle-ci" in p.name], [])

    def test_cadrage_en_echec(self) -> None:
        app = self.app("python")
        (app / ".squelette/version").write_text("0.0.0\n", encoding="utf-8")
        resultat = self.controler("cadrage", str(RACINE), str(app), TMPDIR=str(app.parent))
        self.assertEqual(resultat.returncode, 1)
        self.assertIn("C02", resultat.stdout)

    def test_etapes_d_execution_sans_objet_pour_l_amorce(self) -> None:
        app = self.app("amorce")
        for etape in ("tests", "execution"):
            with self.subTest(etape):
                resultat = self.controler(etape, str(RACINE), str(app), TMPDIR=str(app.parent))
                self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
                self.assertIn("sans objet", resultat.stdout)



# Faux docker pour l'étape tests : journal des appels ; « run » de pytest écrit un rapport JUnit
# dans le dossier monté sur /sortie (contenu choisi par FAUX_SOCLE et FAUX_METIER), coverage
# écrit ses fichiers. Aucun code de l'app n'est lancé.
FAUX_DOCKER = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.environ["FAUX_OUTILLAGE"])
import junit
args = sys.argv[1:]
with open(os.environ["FAUX_JOURNAL"], "a", encoding="utf-8") as journal:
    journal.write(json.dumps(args) + "\n")
if args[0] != "run":
    sys.exit(0)
montages = {}
for i, valeur in enumerate(args):
    if valeur == "--volume":
        source, cible, *_ = args[i + 1].split(":")
        montages[cible] = Path(source)
def cas(classe, nom, issue=""):
    enfant = '<failure message="assert"/>' if issue == "echec" else ""
    return f'<testcase classname="{classe}" name="{nom}">{enfant}</testcase>'
if "pytest" in args:
    socle = args[-1] == "tests/socle"
    if socle:
        attendus = junit.lire_attendus(Path(os.environ["FAUX_ATTENDUS"]))
        etat = os.environ.get("FAUX_SOCLE", "ok")
        if etat == "manque":
            attendus = attendus[1:]
        lignes = [cas(a.classe, a.nom) for a in attendus]
        if etat == "echec":
            lignes[0] = cas(attendus[0].classe, attendus[0].nom, "echec")
        if etat == "intrus":
            lignes.append(cas("tests.pages.test_accueil", "test_accueil"))
    else:
        etat = os.environ.get("FAUX_METIER", "ok")
        lignes = [cas("tests.pages.test_accueil", "test_accueil", etat)]
    (montages["/sortie"] / "junit.xml").write_text(
        "<testsuites><testsuite>" + "".join(lignes) + "</testsuite></testsuites>"
    )
    (montages["/sortie"] / ".coverage").write_text("donnees")
    sys.exit(1 if "echec" in etat else 0)
if "combine" in args:
    (montages["/sortie"] / ".coverage").write_text("donnees")
if "json" in args:
    (montages["/sortie"] / "coverage.json").write_text(json.dumps({"files": {}}))
sys.exit(int(os.environ.get("FAUX_MYPY", "0")) if "mypy" in args else 0)
'''


class TestEtapeTests(unittest.TestCase):
    """controler.sh tests avec un faux docker : deux processus pytest, rapports, couverture."""

    def setUp(self) -> None:
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)
        self.app = self.dossier / "app"
        (self.app / ".squelette").mkdir(parents=True)
        (self.app / ".squelette/stack.toml").write_text('stack = "python"\n', encoding="utf-8")
        (self.app / ".squelette/version").write_text(VERSION + "\n", encoding="utf-8")
        poser_appelant(self.app, "python")
        (self.app / "deploy.json").write_text(
            json.dumps({"nom": NOM, "variables": [{"nom": "CLE_API"}]}), encoding="utf-8"
        )
        (self.app / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        outils = self.dossier / "faux"
        outils.mkdir()
        (outils / "docker").write_text(FAUX_DOCKER, encoding="utf-8")
        (outils / "docker").chmod(0o755)
        self.journal = self.dossier / "journal"
        self.travail = self.dossier / "travail"

    def lancer(self, **etats: str) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        env = {
            cle: valeur
            for cle, valeur in os.environ.items()
            if not cle.startswith(("GITHUB_", "SOCLE_", "RUNNER_", "FAUX_"))
        }
        env.update(
            PATH=f"{self.dossier / 'faux'}{os.pathsep}{os.environ.get('PATH', '')}",
            FAUX_JOURNAL=str(self.journal), FAUX_OUTILLAGE=str(OUTILLAGE),
            FAUX_ATTENDUS=str(RACINE / "python/tests/socle"), SOCLE_TRAVAIL=str(self.travail),
            PYTHONDONTWRITEBYTECODE="1", **etats,
        )
        fini = subprocess.run(
            ["bash", str(OUTILLAGE / "controler.sh"), "tests", str(RACINE), str(self.app)],
            capture_output=True, text=True, env=env, check=False, timeout=120,
        )
        appels = []
        if self.journal.exists():
            lignes = self.journal.read_text(encoding="utf-8").splitlines()
            appels = [json.loads(ligne) for ligne in lignes]
        return fini, appels

    def echecs(self, fini: subprocess.CompletedProcess[str]) -> str:
        trouve = re.search(r"^ÉCHEC Étape tests : en échec : (.*)$", fini.stdout, re.MULTILINE)
        return trouve.group(1) if trouve else ""

    def test_deux_processus_pytest_et_rapports_separes(self) -> None:
        """Tests imposés seuls dans un processus, tests métier dans un autre."""
        fini, appels = self.lancer()
        self.assertEqual(fini.returncode, 0, fini.stdout + fini.stderr)
        pytests = [a for a in appels if a[0] == "run" and "pytest" in a]
        self.assertEqual(len(pytests), 2)
        socle, metier = pytests
        resultats = self.travail / "resultats"
        self.assertEqual(socle[-1], "tests/socle")
        self.assertNotIn("--ignore=tests/socle", socle)
        self.assertIn(f"{resultats / 'socle'}:/sortie", socle)
        self.assertEqual(metier[-2:], ["--ignore=tests/socle", "tests"])
        self.assertIn(f"{resultats / 'metier'}:/sortie", metier)
        for appel in pytests:
            self.assertIn("--network", appel)
            self.assertEqual(appel[appel.index("--network") + 1], "none")
            self.assertIn("--junitxml=/sortie/junit.xml", appel)
        # Aucun greffon pytest11 du verrou chargé d'office, ni greffon demandé par -p.
        for appel in [a for a in appels if a[0] == "run"]:
            environnement = [appel[i + 1] for i, v in enumerate(appel) if v == "--env"]
            self.assertIn("PYTEST_DISABLE_PLUGIN_AUTOLOAD=1", environnement)
        for appel in pytests:
            greffons = [appel[i + 1] for i, v in enumerate(appel) if v == "-p"]
            self.assertEqual(greffons, ["no:cacheprovider"])
        self.assertIn("Rapport JUnit conforme (tests imposés)", fini.stdout)
        self.assertIn("Rapport JUnit conforme (tests métier)", fini.stdout)

    def test_mypy_dans_le_conteneur(self) -> None:
        """Mypy tourne dans le conteneur sans réseau ; aucun environnement sur l'hôte."""
        fini, appels = self.lancer(FAUX_MYPY="1")
        mypy = [a for a in appels if a[0] == "run" and "mypy" in a]
        self.assertEqual(len(mypy), 1)
        self.assertEqual(mypy[0][mypy[0].index("--network") + 1], "none")
        self.assertIn("--config-file", mypy[0])
        self.assertIn("/socle/configs/mypy.ini", mypy[0])
        self.assertIn("mypy (dans le conteneur, sans réseau)", self.echecs(fini))
        self.assertFalse((self.travail / "venv-app").exists())
        controleur = (OUTILLAGE / "controler.sh").read_text(encoding="utf-8")
        self.assertNotIn("--python-executable", controleur)
        self.assertNotRegex(controleur, r"/bin/uv\"? sync\b")
        self.assertNotIn("venv-app", controleur)

    def test_echec_d_un_test_impose(self) -> None:
        fini, _ = self.lancer(FAUX_SOCLE="echec")
        self.assertEqual(fini.returncode, 1)
        self.assertIn("Rapport JUnit des tests imposés", self.echecs(fini))
        self.assertNotIn("Rapport JUnit des tests métier", self.echecs(fini))
        self.assertIn("J03", fini.stdout)

    def test_test_impose_manquant_ou_intrus(self) -> None:
        for etat, code in (("manque", "J06"), ("intrus", "J07")):
            with self.subTest(etat):
                fini, _ = self.lancer(FAUX_SOCLE=etat)
                self.assertEqual(fini.returncode, 1)
                self.assertIn(code, fini.stdout)

    def test_echec_d_un_test_metier(self) -> None:
        """Les tests métier doivent aussi passer, dans leur propre processus."""
        fini, _ = self.lancer(FAUX_METIER="echec")
        self.assertEqual(fini.returncode, 1)
        self.assertIn("Rapport JUnit des tests métier", self.echecs(fini))
        self.assertNotIn("Rapport JUnit des tests imposés", self.echecs(fini))

    def test_couverture_combinee_en_lecture_seule(self) -> None:
        """Données des deux processus combinées par un conteneur qui ne fait que les lire."""
        fini, appels = self.lancer()
        self.assertEqual(fini.returncode, 0, fini.stdout + fini.stderr)
        resultats = self.travail / "resultats"
        combine = next(a for a in appels if "combine" in a)
        self.assertIn(f"{resultats / 'socle'}:/entree/socle:ro", combine)
        self.assertIn(f"{resultats / 'metier'}:/entree/metier:ro", combine)
        self.assertIn(f"{resultats / 'couverture'}:/sortie", combine)
        self.assertEqual(combine[-2:], ["/entree/socle/.coverage", "/entree/metier/.coverage"])
        regles = (self.travail / "configs/couverture-ci.ini").read_text(encoding="utf-8")
        self.assertIn("[report]\nexclude_lines = (?!)\npartial_branches = (?!)\n", regles)
        self.assertNotIn("data_file", regles)

    def test_verrou_absent(self) -> None:
        """Sans uv.lock, message clair avant toute construction d'image."""
        (self.app / "uv.lock").unlink()
        fini, appels = self.lancer()
        self.assertEqual(fini.returncode, 1)
        self.assertIn("uv.lock absent", fini.stdout)
        self.assertIn("make verrou", fini.stdout)
        self.assertEqual([a for a in appels if a[0] == "build"], [])


if __name__ == "__main__":
    unittest.main()
