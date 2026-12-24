"""Tests des scripts du socle : pose, référentiel, assemblage, publication, make page (dont son
écriture tout ou rien), gabarit des migrations (§10), .gitignore du dépôt.

Bibliothèque standard seulement. Chaque script est lancé comme en CI (sous-processus) dans des
dossiers temporaires ; le dépôt socle n'est jamais modifié. Rien n'y fige la version du socle :
elle se lit dans le dépôt, pour que la suite reste verte après chaque publication.

Essais optionnels (comme tests/test_pieges.py) : SOCLE_RUFF=<ruff 0.17.7> lance le vrai ruff sur
le code inscrit par make page ; avec en plus SOCLE_PYTHON_ESSAIS=<interpréteur qui a les
dépendances de l'app>, test_flux_complet déroule app vierge + pages + migration + contrôles, et
SOCLE_OPTION_PYTEST=<une option de pytest> (par exemple un filtre -W pour un environnement d'essai
qui n'a pas httpx2) est passée à son pytest.
"""

from __future__ import annotations

import ast
import configparser
import errno
import fcntl
import hashlib
import io
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import tokenize
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
RACINE = Path(__file__).resolve().parents[1]
SCRIPTS = RACINE / "scripts"
OUTILLAGE = RACINE / "outillage"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(OUTILLAGE))

import poser_socle  # noqa: E402
import publier  # noqa: E402

sys.path.insert(0, str(RACINE / "python" / "scripts"))
import nouvelle_page  # noqa: E402
from socle_check.manifeste import calculer_manifeste  # noqa: E402
from socle_check.structure import charger_structure  # noqa: E402

VERSION = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
MARGE = 0.7  # make page : le code généré tient sous 70 % des seuils
LOCAL = ".claude/settings.local.json"


def version_suivante(version: str, rang: int = 1) -> str:
    """Version mineure postérieure de `rang` crans à `version` (X.Y.Z → X.Y+rang.0)."""
    majeure, mineure, _ = publier.lire_version(version)
    return f"{majeure}.{mineure + rang}.0"


def verrou_fictif(pyproject: Path) -> str:
    """uv.lock minimal qui suit pyproject.toml : le projet et chaque épingle, à sa version, depuis
    l'index public, avec un fichier et une empreinte (forme d'un vrai uv.lock, que S24 accepte).

    Seul uv peut produire un vrai verrou (réseau) : ces tests ne le font pas.
    """
    donnees = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    projet = donnees["project"]
    paquets = [
        f'[[package]]\nname = "{projet["name"]}"\nversion = "{projet.get("version", "0.1.0")}"\n'
        'source = { virtual = "." }\n'
    ]
    for exigence in sorted([*projet["dependencies"], *donnees["dependency-groups"]["tests"]]):
        nom, version = exigence.split("==")
        empreinte = hashlib.sha256(exigence.encode()).hexdigest()
        chemin = f"{empreinte[:2]}/{empreinte[2:4]}/{empreinte[4:]}"
        fichier = f"{nom.replace('-', '_')}-{version}-py3-none-any.whl"
        roue = f"https://files.pythonhosted.org/packages/{chemin}/{fichier}"
        paquets.append(
            f'[[package]]\nname = "{nom}"\nversion = "{version}"\n'
            'source = { registry = "https://pypi.org/simple" }\n'
            f'wheels = [{{ url = "{roue}", hash = "sha256:{empreinte}" }}]\n'
        )
    entete = 'version = 1\nrevision = 3\nrequires-python = "==3.13.*"\n'
    return entete + "".join(f"\n{paquet}" for paquet in paquets)


def copier_socle(cible: Path) -> Path:
    """Copie du dépôt socle (sans .git ni caches) pour un essai qui le modifie."""
    ignores = shutil.ignore_patterns(".git", "__pycache__", "*.pyc", "node_modules", ".next")
    shutil.copytree(RACINE, cible, ignore=ignores)
    return cible


def lancer(*arguments: str | Path, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    environnement = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, "-B", *map(str, arguments)],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        env=environnement,
        timeout=120,
    )


def socle_check(referentiel: Path, app: Path) -> dict[str, object]:
    environnement = {**os.environ, "PYTHONPATH": str(OUTILLAGE), "PYTHONDONTWRITEBYTECODE": "1"}
    fini = subprocess.run(
        [sys.executable, "-B", "-m", "socle_check", "verifier", "--referentiel", str(referentiel),
         "--app", str(app), "--format", "json"],
        capture_output=True, text=True, check=False, env=environnement, cwd=app.parent,
        timeout=120,
    )
    resultat: dict[str, object] = json.loads(fini.stdout)
    return resultat


class AvecDossier(unittest.TestCase):
    def setUp(self) -> None:
        temporaire = tempfile.TemporaryDirectory(prefix="socle-essai-")
        self.addCleanup(temporaire.cleanup)
        self.dossier = Path(temporaire.name)

    def poser(self, *options: str, nom: str = "mon-app") -> subprocess.CompletedProcess[str]:
        return lancer(
            SCRIPTS / "poser_socle.py", "--app", self.dossier / "app", "--nom", nom, *options
        )

    def referentiel(self, stack: str = "python") -> Path:
        sortie = self.dossier / f"referentiel-{stack}"
        fini = lancer(SCRIPTS / "referentiel.py", "--stack", stack, "--sortie", sortie)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        return sortie


class TestPoserSocle(AvecDossier):
    def test_pose_python_propre(self) -> None:
        fini = self.poser("--stack", "python")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        app = self.dossier / "app"
        deploy = json.loads((app / "deploy.json").read_text(encoding="utf-8"))
        self.assertEqual(deploy["nom"], "mon-app")
        self.assertIn('name = "mon-app"', (app / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual((app / ".squelette/version").read_text(encoding="utf-8").strip(), VERSION)
        self.assertTrue((app / ".squelette/outils/socle_check/__main__.py").is_file())
        self.assertTrue((app / ".squelette/outils/configs/ruff.toml").is_file())
        resultat = socle_check(self.referentiel(), app)
        self.assertEqual(resultat["constats"], [])

    def test_manifeste_de_la_pose(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        manifeste = json.loads((app / ".squelette/manifeste.json").read_text(encoding="utf-8"))
        structure = charger_structure(RACINE / "python/.squelette/structure.toml")
        self.assertEqual(manifeste["version"], VERSION)
        self.assertEqual(manifeste["stack"], "python")
        self.assertEqual(manifeste["fichiers"], calculer_manifeste(app, structure))

    def test_commun_hors_de_sa_place(self) -> None:
        """Un fichier de commun/ que la stack pose aussi, ou hors de sa zone socle : refus."""
        socle = copier_socle(self.dossier / "socle")
        for relatif, raison in (("Dockerfile", "déjà écrit"), ("README.md", "déjà écrit"),
                                ("docs/aide.md", "pas sa place"), ("autre.txt", "pas sa place"),
                                (".squelette/version", "déjà écrit")):  # fmt: skip
            with self.subTest(relatif=relatif):
                fichier = socle / "commun" / relatif
                fichier.parent.mkdir(exist_ok=True)
                fichier.write_text("x\n", encoding="utf-8")
                fini = lancer(
                    socle / "scripts/poser_socle.py", "--stack", "python",
                    "--app", self.dossier / "app", "--nom", "mon-app",
                )  # fmt: skip
                fichier.unlink()
                self.assertEqual(fini.returncode, 1, fini.stdout)
                self.assertIn(raison, fini.stderr)
                self.assertFalse((self.dossier / "app").exists())

    def test_mise_a_jour_retire_l_ancien_appelant(self) -> None:
        """Une app posée avec un socle qui avait un appelant de workflow et dependabot : la mise
        à jour les retire (zone socle hors du nouveau plan), et le cadrage ne dit plus C05."""
        for stack in poser_socle.STACKS:
            with self.subTest(stack=stack):
                shutil.rmtree(self.dossier / "app", ignore_errors=True)
                self.assertEqual(self.poser("--stack", stack).returncode, 0)
                app = self.dossier / "app"
                porte = ("--socle", RACINE, "--app", app, "--porte", "--en-ligne", stack)
                anciens = (".github/workflows/controles.yml", ".github/dependabot.yml")
                for relatif in anciens:
                    (app / relatif).parent.mkdir(parents=True, exist_ok=True)
                    (app / relatif).write_text("on: push\n", encoding="utf-8")
                cadre = lancer(OUTILLAGE / "cadrage.py", *porte)
                self.assertEqual(cadre.returncode, 1, cadre.stdout)
                self.assertIn("C05", cadre.stdout)
                fini = self.poser("--stack", stack, "--mise-a-jour")
                self.assertEqual(fini.returncode, 0, fini.stderr)
                for relatif in anciens:
                    self.assertIn(f"retiré : {relatif}", fini.stdout)
                    self.assertFalse((app / relatif).exists())
                cadre = lancer(OUTILLAGE / "cadrage.py", *porte)
                self.assertEqual(cadre.returncode, 0, cadre.stdout)

    def test_reposer_ne_touche_pas_au_metier(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        readme = self.dossier / "app/README.md"
        readme.write_text("# Mon app\n", encoding="utf-8")
        fini = self.poser("--stack", "python")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual(readme.read_text(encoding="utf-8"), "# Mon app\n")

    def test_exemple_retire_ne_revient_pas(self) -> None:
        """Une première pose interrompue (manifeste, écrit en dernier, absent) se termine ; ensuite,
        un fichier métier que l'app a retiré ne revient pas, mise à jour comprise."""
        exemples = {"python": "app/pages/accueil.py", "nextjs": "src/metier/depots/demandes.ts"}
        for stack, exemple in exemples.items():
            with self.subTest(stack=stack):
                shutil.rmtree(self.dossier / "app", ignore_errors=True)
                self.assertEqual(self.poser("--stack", stack).returncode, 0)
                fichier = self.dossier / "app" / exemple
                fichier.unlink()
                for options in ((), ("--mise-a-jour",)):
                    self.assertEqual(self.poser("--stack", stack, *options).returncode, 0)
                    self.assertFalse(fichier.exists())
                (self.dossier / "app/.squelette/manifeste.json").unlink()
                self.assertEqual(self.poser("--stack", stack).returncode, 0)
                self.assertTrue(fichier.is_file())

    def test_zone_socle_modifiee_exige_la_mise_a_jour(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        dockerfile = self.dossier / "app/Dockerfile"
        origine = dockerfile.read_text(encoding="utf-8")
        dockerfile.write_text(origine + "# modifié\n", encoding="utf-8")
        self.assertEqual(self.poser("--stack", "python").returncode, 1)
        self.assertNotEqual(dockerfile.read_text(encoding="utf-8"), origine)
        fini = self.poser("--stack", "python", "--mise-a-jour")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual(dockerfile.read_text(encoding="utf-8"), origine)

    def test_dossier_peu_plausible_refuse(self) -> None:
        app = self.dossier / "app"
        app.mkdir()
        (app / "photo.jpg").write_bytes(b"\xff\xd8")
        self.assertEqual(self.poser("--stack", "python").returncode, 1)
        self.assertEqual(sorted(p.name for p in app.iterdir()), ["photo.jpg"])

    def test_cibles_interdites(self) -> None:
        for cible in (Path.home(), Path("/"), RACINE, RACINE / "python", RACINE.parent):
            with self.subTest(cible=cible), self.assertRaises(poser_socle.Refus):
                poser_socle.examiner(cible)

    def test_nom_different_refuse(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        self.assertEqual(self.poser("--stack", "python", nom="autre-app").returncode, 1)
        self.assertEqual(self.poser("--stack", "python", nom="Mauvais_Nom").returncode, 1)

    def test_version_du_socle_canonique(self) -> None:
        """La pose et le référentiel refusent une VERSION que la CI (cadrage) refuserait."""
        for version, admise in (("0.1.0", True), ("12.0.3", True), ("00.1.0", False),
                                ("0.1.00", False), ("0.1", False), ("v0.1.0", False)):  # fmt: skip
            with self.subTest(version=version):
                (self.dossier / "VERSION").write_text(f"{version}\n", encoding="utf-8")
                if admise:
                    self.assertEqual(poser_socle.lire_version(self.dossier), version)
                else:
                    with self.assertRaisesRegex(poser_socle.Refus, "sans zéro de tête"):
                        poser_socle.lire_version(self.dossier)

    def test_lien_ignore_refuse_avant_toute_ecriture(self) -> None:
        """Un dossier en lien que git ignore (donc absent de la liste vue) : refus avant la
        première écriture, rien n'est écrit ni dans l'app ni hors d'elle."""
        if shutil.which("git") is None:
            self.skipTest("git absent")
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        subprocess.run(["git", "init", "-q", str(app)], check=True, timeout=60)
        dehors = self.dossier / "dehors"
        configs = app / poser_socle.COPIE_CONFIGS
        shutil.move(configs, dehors)
        configs.symlink_to(dehors, target_is_directory=True)
        exclusions = app / ".git/info/exclude"
        exclusions.write_text(f"/{poser_socle.COPIE_CONFIGS}\n", encoding="utf-8")
        (dehors / "ruff.toml").write_text("# modifié\n", encoding="utf-8")
        dockerfile = app / "Dockerfile"  # rangé avant .squelette/ : écrit d'abord sans le contrôle
        dockerfile.write_text("# modifié\n", encoding="utf-8")
        fini = self.poser("--stack", "python", "--mise-a-jour")
        self.assertEqual(fini.returncode, 1, fini.stdout)
        self.assertIn("lien symbolique", fini.stderr)
        self.assertEqual(dockerfile.read_text(encoding="utf-8"), "# modifié\n")
        self.assertEqual((dehors / "ruff.toml").read_text(encoding="utf-8"), "# modifié\n")


class TestNextjs(AvecDossier):
    """App Next.js posée puis contrôlée par la porte et par socle_check."""

    def setUp(self) -> None:
        super().setUp()
        self.app, self.ref = self.dossier / "app", self.dossier / "referentiel"
        self.pose = self.reussir(
            "scripts/poser_socle.py", "--stack", "nextjs", "--app", self.app, "--nom", "mon-app"
        )
        self.reussir("scripts/referentiel.py", "--stack", "nextjs", "--sortie", self.ref)

    def reussir(self, script: str, *arguments: str | Path) -> str:
        fini = lancer(RACINE / script, *arguments)
        self.assertEqual(fini.returncode, 0, fini.stdout + fini.stderr)
        return fini.stdout

    def cadrer(self, app: Path, *options: str) -> subprocess.CompletedProcess[str]:
        """La porte ; « --en-ligne nextjs » pour une app sans réponses dans docs/cadrage.toml."""
        communes = ("--socle", RACINE, "--app", app, "--porte", "--deploy", *options)
        return lancer(OUTILLAGE / "cadrage.py", *communes)

    def test_pose_propre(self) -> None:
        self.assertEqual(socle_check(self.ref, self.app)["constats"], [])
        cadre = self.cadrer(self.app, "--en-ligne", "nextjs")
        self.assertEqual(cadre.returncode, 0, cadre.stdout + cadre.stderr)
        self.assertEqual(cadre.stdout, f"stack=nextjs\nversion={VERSION}\nnom=mon-app\n")
        self.assertNotIn("À faire", self.pose)
        self.assertTrue((self.app / ".squelette/outils/socle_check/__main__.py").is_file())
        self.assertFalse((self.app / poser_socle.COPIE_CONFIGS).exists())
        for nom in ("seuils.toml", "structure.toml"):
            source = RACINE / "nextjs/.squelette" / nom
            self.assertEqual((self.ref / nom).read_bytes(), source.read_bytes())
        relance = self.reussir(
            "scripts/poser_socle.py", "--stack", "nextjs", "--app", self.app, "--nom", "mon-app"
        )
        self.assertIn(" 0 fichier(s) du socle écrit(s), 0 fichier(s) métier posé(s)", relance)

    def test_temoin_admis(self) -> None:
        """Le témoin assemblé comme en CI : aucun constat, et ses réponses donnent Next.js."""
        temoin = self.dossier / "temoin"
        self.reussir(
            "scripts/assembler.py", "--stack", "nextjs", "--sortie", temoin, "--nom", "temoin",
            "--surcouche", RACINE / "temoins/nextjs", "--exiger-verrou",
        )  # fmt: skip
        self.assertEqual(socle_check(self.ref, temoin)["constats"], [])
        cadre = self.cadrer(temoin)
        self.assertEqual(cadre.returncode, 0, cadre.stdout + cadre.stderr)

    def test_fautes_vues(self) -> None:
        """Chaque faute est refusée, sans remède qui n'existe qu'en Python (make)."""
        attendus = {
            ("S01", "docs/clients.csv"), ("S01", "src/metier/eslint.config.mjs"),
            ("S02", "tests/services/utils.test.ts"), ("S03", "src/proxy.ts"),
            ("S05", "src/metier/eslint.config.mjs"), ("S22", "deploy.json"),
        }  # fmt: skip
        for chemin in {chemin for _, chemin in attendus}:
            (self.app / chemin).parent.mkdir(parents=True, exist_ok=True)
            (self.app / chemin).write_text("{}\n", encoding="utf-8")
        constats = socle_check(self.ref, self.app)["constats"]
        assert isinstance(constats, list)
        self.assertEqual({(c["code"], c["chemin"]) for c in constats}, attendus)
        self.assertEqual([c["message"] for c in constats if "make" in c["message"]], [])

    def test_aucune_variable(self) -> None:
        deploy = self.app / "deploy.json"
        donnees = json.loads(deploy.read_text(encoding="utf-8"))
        donnees["variables"] = [{"nom": "CLE_API"}]
        deploy.write_text(json.dumps(donnees), encoding="utf-8")
        cadre = self.cadrer(self.app, "--en-ligne", "nextjs")
        self.assertEqual(cadre.returncode, 1, cadre.stderr)
        self.assertIn("C04 [bloquant] deploy.json : « variables » reste vide", cadre.stdout)
        constats = socle_check(self.ref, self.app)["constats"]
        assert isinstance(constats, list)
        self.assertEqual([c["code"] for c in constats], ["S22"])


class TestFichiersLocaux(AvecDossier):
    """Un fichier local ignoré par git (permissions de la personne) n'est ni une
    différence de la zone socle, ni retiré, ni compté dans le manifeste."""

    def verifier_local_garde(self, app: Path) -> None:
        local = app / LOCAL
        local.write_text('{"permissions": {"allow": ["Bash(make verifier)"]}}\n', encoding="utf-8")
        fini = self.poser("--stack", "python")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn(f"laissé en place (fichier local, ignoré par git) : {LOCAL}", fini.stdout)
        self.assertIn("0 fichier(s) du socle écrit(s)", fini.stdout)
        fini = self.poser("--stack", "python", "--mise-a-jour")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertNotIn("retiré :", fini.stdout)
        self.assertTrue(local.is_file())
        manifeste = json.loads((app / ".squelette/manifeste.json").read_text(encoding="utf-8"))
        self.assertNotIn(LOCAL, manifeste["fichiers"])
        attendu = json.loads((self.referentiel() / "manifeste.json").read_text(encoding="utf-8"))
        self.assertEqual(manifeste["fichiers"], attendu["fichiers"])

    def test_sans_git(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        self.verifier_local_garde(self.dossier / "app")

    def test_avec_git(self) -> None:
        if shutil.which("git") is None:
            self.skipTest("git absent")
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        subprocess.run(["git", "init", "-q", str(app)], check=True, timeout=60)
        self.verifier_local_garde(app)
        # Ignoré par le .gitignore du socle, donc invisible pour la pose comme pour la CI.
        journal = app / ".claude" / "session.log"
        journal.write_text("trace locale\n", encoding="utf-8")
        fini = self.poser("--stack", "python", "--mise-a-jour")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertTrue(journal.is_file())
        # Un fichier non ignoré ajouté en zone socle reste une différence.
        (app / ".claude" / "ajout.md").write_text("consigne\n", encoding="utf-8")
        self.assertEqual(self.poser("--stack", "python").returncode, 1)

    def test_git_sans_fsmonitor_ni_variables(self) -> None:
        """La liste git de l'app ne lance aucun programme de l'app (core.fsmonitor, crochets) et
        ne suit pas un GIT_DIR de l'environnement (même réglage que socle_check)."""
        if shutil.which("git") is None:
            self.skipTest("git absent")
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        subprocess.run(["git", "init", "-q", str(app)], check=True, timeout=60)
        marqueur = self.dossier / "moniteur-lance"
        moniteur = self.dossier / "moniteur.sh"
        moniteur.write_text(f"#!/bin/sh\ntouch {marqueur}\nexit 1\n", encoding="utf-8")
        moniteur.chmod(0o755)
        subprocess.run(
            ["git", "-C", str(app), "config", "core.fsmonitor", str(moniteur)],
            check=True,
            timeout=60,
        )
        # Contre-épreuve : git ls-files sans le réglage lance bien le moniteur.
        subprocess.run(["git", "-C", str(app), "ls-files"], capture_output=True, timeout=60)
        self.assertTrue(marqueur.exists(), "contre-épreuve : fsmonitor non lancé par git")
        marqueur.unlink()
        fini = self.poser("--stack", "python", "--mise-a-jour")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertFalse(marqueur.exists(), "core.fsmonitor de l'app lancé par la pose")
        # Un dépôt vide désigné par l'environnement cacherait le fichier périmé à retirer.
        autre = self.dossier / "autre"
        subprocess.run(["git", "init", "-q", str(autre)], check=True, timeout=60)
        (app / ".claude" / "perime.md").write_text("ancienne consigne\n", encoding="utf-8")
        variables = {"GIT_DIR": str(autre / ".git"), "GIT_WORK_TREE": str(autre)}
        fini = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "poser_socle.py"), "--stack", "python",
             "--app", str(app), "--nom", "mon-app", "--mise-a-jour"],
            capture_output=True, text=True, check=False, timeout=120,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **variables},
        )  # fmt: skip
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("retiré : .claude/perime.md", fini.stdout)

    def test_premiere_pose_garde_le_local(self) -> None:
        app = self.dossier / "app"
        shutil.copytree(RACINE / "amorce", app)
        (app / LOCAL).parent.mkdir()
        (app / LOCAL).write_text("{}\n", encoding="utf-8")
        fini = self.poser("--stack", "python")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual((app / LOCAL).read_text(encoding="utf-8"), "{}\n")

    def test_locaux_ignores_par_le_socle(self) -> None:
        for stack in poser_socle.STACKS:
            lignes = (RACINE / stack / ".gitignore").read_text(encoding="utf-8").splitlines()
            for local in poser_socle.LOCAUX:
                with self.subTest(stack=stack, local=local):
                    self.assertIn(local, lignes)


class TestEpingles(AvecDossier):
    """--mise-a-jour suit les épingles du socle dans pyproject.toml."""

    EPINGLES = poser_socle.Epingles(
        "==3.13.*",
        {"fastapi": "9.9.9", "starlette": "1.10.0", "nouveau-paquet": "1.0.0"},
        {"httpx2": "2.18.1", "pytest": "9.9.9"},
    )

    def test_reecriture_sur_place(self) -> None:
        texte = textwrap.dedent('''\
            # Mon app
            [project]
            name = "factures"  # nom
            requires-python = "==3.12.*"
            dependencies = [
                # le socle
                "FastAPI==0.168.1",   # cadre web
                "starlette==1.10.0",
                'openpyxl==3.1.5'  # métier
            ]

            [dependency-groups]
            tests = [
              "httpx2==2.18.1",
              "pytest==9.2.0",  # tests
            ]
            ''')
        nouveau, changements = poser_socle.mettre_a_jour_epingles(texte, self.EPINGLES)
        self.assertEqual(len(changements), 4, changements)
        donnees = tomllib.loads(nouveau)
        self.assertEqual(donnees["project"]["requires-python"], "==3.13.*")
        self.assertEqual(
            donnees["project"]["dependencies"],
            ["fastapi==9.9.9", "starlette==1.10.0", "openpyxl==3.1.5", "nouveau-paquet==1.0.0"],
        )
        self.assertEqual(donnees["dependency-groups"]["tests"], ["httpx2==2.18.1", "pytest==9.9.9"])
        for garde in ("# Mon app", "# le socle", "# cadre web", "'openpyxl==3.1.5',  # métier"):
            self.assertIn(garde, nouveau)

    def test_rien_a_changer(self) -> None:
        texte = (
            '[project]\nname = "x"\nrequires-python = "==3.13.*"\n'
            'dependencies = ["fastapi==9.9.9", "starlette==1.10.0", "nouveau-paquet==1.0.0",'
            ' "openpyxl==3.1.5"]\n\n'
            '[dependency-groups]\ntests = ["pytest==9.9.9", "httpx2==2.18.1"]\n'
        )
        self.assertEqual(poser_socle.mettre_a_jour_epingles(texte, self.EPINGLES), (texte, []))

    def test_mise_en_forme_inattendue_refusee(self) -> None:
        for texte in (
            '[project]\nname = "x"\ndependencies = [\n  """fastapi==0.1""",\n]\n',
            '[project\nname = "x"\n',
            'project = { name = "x", dependencies = ["fastapi==0.1"] }\n',
        ):
            with self.subTest(texte=texte), self.assertRaises(poser_socle.Refus):
                poser_socle.mettre_a_jour_epingles(texte, self.EPINGLES)

    def monter_les_epingles(self, socle: Path) -> None:
        """Simule une version du socle qui monte une épingle d'exécution et une de tests."""
        for relatif, avant, apres in (
            ("outillage/configs/dependances.toml", 'fastapi = "', 'fastapi = "9.'),
            ("outillage/configs/dependances.toml", 'pytest = "', 'pytest = "9.'),
            ("python/pyproject.toml", '"fastapi==', '"fastapi==9.'),
            ("python/pyproject.toml", '"pytest==', '"pytest==9.'),
        ):
            chemin = socle / relatif
            texte = chemin.read_text(encoding="utf-8")
            self.assertEqual(texte.count(avant), 1, (relatif, avant))
            chemin.write_text(texte.replace(avant, apres), encoding="utf-8")

    def refaire_le_verrou(self, app: Path, fini: subprocess.CompletedProcess[str]) -> None:
        """La pose n'écrase pas uv.lock : elle dit de le refaire (« make verrou »), fait ici."""
        self.assertIn("À faire : uv.lock à produire", fini.stdout)
        self.assertIn("make verrou", fini.stdout)
        (app / "uv.lock").write_text(verrou_fictif(app / "pyproject.toml"), encoding="utf-8")

    def test_mise_a_jour_suit_le_socle(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        pyproject = app / "pyproject.toml"
        pyproject.write_text(
            pyproject.read_text(encoding="utf-8").replace(
                '"alembic==', '"openpyxl==3.1.5",\n    "alembic=='
            ),
            encoding="utf-8",
        )
        socle = copier_socle(self.dossier / "socle")
        self.monter_les_epingles(socle)
        fini = lancer(
            socle / "scripts/poser_socle.py", "--stack", "python", "--app", app,
            "--nom", "mon-app", "--mise-a-jour",
        )
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("épingle du socle mise à jour dans pyproject.toml : fastapi==", fini.stdout)
        self.assertIn("groupe « tests »", fini.stdout)
        self.refaire_le_verrou(app, fini)
        donnees = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        self.assertIn("openpyxl==3.1.5", donnees["project"]["dependencies"])
        sortie = self.dossier / "referentiel-maj"
        self.assertEqual(
            lancer(socle / "scripts/referentiel.py", "--stack", "python", "--sortie", sortie)
            .returncode,
            0,
        )
        self.assertEqual(socle_check(sortie, app)["constats"], [])

    def test_retrait_sur_place(self) -> None:
        """Une épingle abandonnée par le socle part avec sa ligne ; le
        reste (commentaires, épingles métier, ajouts) suit les règles habituelles."""
        abandonnes = frozenset({"python-multipart"})
        multiligne = textwrap.dedent('''\
            [project]
            name = "x"
            requires-python = "==3.13.*"
            dependencies = [
                "fastapi==9.9.9",  # cadre web
                "python-multipart==0.0.34",  # formulaires
                "openpyxl==3.1.5",
                "starlette==1.10.0",
                "Python_Multipart==0.0.34"
            ]

            [dependency-groups]
            tests = ["httpx2==2.18.1", "pytest==9.9.9"]
            ''')
        nouveau, changements = poser_socle.mettre_a_jour_epingles(
            multiligne, self.EPINGLES, abandonnes
        )
        donnees = tomllib.loads(nouveau)
        self.assertEqual(
            donnees["project"]["dependencies"],
            ["fastapi==9.9.9", "openpyxl==3.1.5", "starlette==1.10.0", "nouveau-paquet==1.0.0"],
        )
        self.assertIn("retiré : python-multipart==0.0.34 (le socle ne l'admet plus)", changements)
        self.assertEqual(sum(c.startswith("retiré : ") for c in changements), 2)
        self.assertIn('"fastapi==9.9.9",  # cadre web', nouveau)
        self.assertNotIn("# formulaires", nouveau)
        sur_une_ligne = (
            '[project]\nname = "x"\nrequires-python = "==3.13.*"\n'
            "dependencies = ['python-multipart==0.0.34', \"fastapi==9.9.9\", 'openpyxl==3.1.5',"
            ' "starlette==1.10.0", "nouveau-paquet==1.0.0"]\n\n'
            '[dependency-groups]\ntests = ["httpx2==2.18.1", "pytest==9.9.9"]\n'
        )
        nouveau, changements = poser_socle.mettre_a_jour_epingles(
            sur_une_ligne, self.EPINGLES, abandonnes
        )
        self.assertEqual(len(changements), 1, changements)
        self.assertIn(
            "dependencies = [\"fastapi==9.9.9\", 'openpyxl==3.1.5', \"starlette==1.10.0\", "
            '"nouveau-paquet==1.0.0"]',
            nouveau,
        )
        # Rien d'abandonné : texte inchangé ; épingle à retirer qui partage sa ligne : refus.
        self.assertEqual(
            poser_socle.mettre_a_jour_epingles(nouveau, self.EPINGLES, abandonnes), (nouveau, [])
        )
        partage = multiligne.replace(
            '"python-multipart==0.0.34",  # formulaires\n    "openpyxl==3.1.5",',
            '"python-multipart==0.0.34", "openpyxl==3.1.5",',
        )
        with self.assertRaises(poser_socle.Refus):
            poser_socle.mettre_a_jour_epingles(partage, self.EPINGLES, abandonnes)

    def test_abandonnes_depuis(self) -> None:
        """Part de dependencies un paquet que l'ancien socle imposait ([socle]) et que le nouveau
        n'y admet plus (ni [socle] ni [metier]) ; passé dans [tests], il en part aussi
        (S24 n'admet pas [tests] dans dependencies)."""
        ancien = poser_socle.Epingles(
            "==3.13.*",
            {"fastapi": "1", "python-multipart": "1", "openpyxl": "1", "pytest": "1"},
            {"httpx2": "1"},
        )
        nouveau = poser_socle.Epingles(
            "==3.13.*", {"fastapi": "2"}, {"httpx2": "1", "pytest": "2"}, frozenset({"openpyxl"})
        )
        self.assertEqual(
            nouveau.abandonnes_depuis(ancien), frozenset({"python-multipart", "pytest"})
        )
        self.assertEqual(nouveau.abandonnes_depuis(None), frozenset())
        self.assertIn("openpyxl", poser_socle.lire_epingles().metier)

    def test_paquet_abandonne_retire(self) -> None:
        """De bout en bout : le socle retire python-multipart de [socle] ;
        --mise-a-jour le retire de pyproject.toml et socle_check ne relève plus S24."""
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        socle = copier_socle(self.dossier / "socle")
        for relatif, ligne in (
            ("outillage/configs/dependances.toml", 'python-multipart = "'),
            ("python/pyproject.toml", '"python-multipart=='),
        ):
            chemin = socle / relatif
            lignes = chemin.read_text(encoding="utf-8").splitlines(keepends=True)
            gardees = [texte for texte in lignes if ligne not in texte]
            self.assertEqual(len(gardees), len(lignes) - 1, relatif)
            chemin.write_text("".join(gardees), encoding="utf-8")
        fini = lancer(
            socle / "scripts/poser_socle.py", "--stack", "python", "--app", app,
            "--nom", "mon-app", "--mise-a-jour",
        )
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("retiré : python-multipart==0.0.34", fini.stdout)
        donnees = tomllib.loads((app / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertNotIn("python-multipart", " ".join(donnees["project"]["dependencies"]))
        self.refaire_le_verrou(app, fini)
        sortie = self.dossier / "referentiel-maj"
        fini = lancer(socle / "scripts/referentiel.py", "--stack", "python", "--sortie", sortie)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        constats = socle_check(sortie, app)["constats"]
        self.assertEqual(constats, [])
        # Relancée, la pose ne change plus rien.
        fini = lancer(
            socle / "scripts/poser_socle.py", "--stack", "python", "--app", app,
            "--nom", "mon-app", "--mise-a-jour",
        )
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("0 épingle(s)", fini.stdout)

    def socle_modifie(self, *, vers_tests: bool) -> Path:
        """Copie du socle où python-multipart quitte [socle] : retiré, ou passé dans [tests]."""
        socle = copier_socle(self.dossier / "socle")
        for relatif, ligne, fin_tests, ajout in (
            ("outillage/configs/dependances.toml", 'python-multipart = "', 'mypy = "2.4.1"',
             '\npython-multipart = "0.0.34"'),
            ("python/pyproject.toml", '"python-multipart==', '"mypy==2.4.1"',
             ', "python-multipart==0.0.34"'),
        ):  # fmt: skip
            chemin = socle / relatif
            lignes = chemin.read_text(encoding="utf-8").splitlines(keepends=True)
            texte = "".join(ligne_lue for ligne_lue in lignes if ligne not in ligne_lue)
            self.assertEqual(len(texte.splitlines()), len(lignes) - 1, relatif)
            if vers_tests:
                self.assertEqual(texte.count(fin_tests), 1, relatif)
                texte = texte.replace(fin_tests, fin_tests + ajout)
            chemin.write_text(texte, encoding="utf-8")
        return socle.resolve()

    def test_paquet_passe_dans_tests(self) -> None:
        """De bout en bout : python-multipart passe de [socle] à
        [tests] ; --mise-a-jour le retire de dependencies, il est dans le groupe « tests » et
        socle_check ne relève plus S24."""
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        socle = self.socle_modifie(vers_tests=True)
        commande = (socle / "scripts/poser_socle.py", "--stack", "python", "--app", app,
                    "--nom", "mon-app", "--mise-a-jour")  # fmt: skip
        fini = lancer(*commande)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("retiré : python-multipart==0.0.34 (le socle le met désormais", fini.stdout)
        donnees = tomllib.loads((app / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertNotIn("python-multipart", " ".join(donnees["project"]["dependencies"]))
        self.assertIn("python-multipart==0.0.34", donnees["dependency-groups"]["tests"])
        sortie = self.dossier / "referentiel-maj"
        fini = lancer(socle / "scripts/referentiel.py", "--stack", "python", "--sortie", sortie)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual(socle_check(sortie, app)["constats"], [])
        fini = lancer(*commande)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("0 épingle(s)", fini.stdout)

    def test_reprise_apres_interruption(self) -> None:
        """--mise-a-jour interrompue (disque plein) au moment
        d'écrire pyproject.toml, la copie de dependances.toml ou le manifeste, puis relancée :
        le paquet abandonné est retiré et socle_check ne relève rien."""
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        modele = self.dossier / "app"
        socle = self.socle_modifie(vers_tests=False)
        sortie = self.dossier / "referentiel-maj"
        fini = lancer(socle / "scripts/referentiel.py", "--stack", "python", "--sortie", sortie)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        vraie = poser_socle.ecrire
        interruptions = (
            "pyproject.toml",
            f"{poser_socle.COPIE_CONFIGS}/dependances.toml",
            poser_socle.EXCLU_DU_MANIFESTE,
        )
        for rang, interrompu in enumerate(interruptions):
            with self.subTest(interrompu=interrompu):
                app = self.dossier / f"app-{rang}"
                shutil.copytree(modele, app)

                def ecrire(
                    racine: Path, relatif: str, octets: bytes,
                    source: poser_socle.Source | None = None, cible: str = interrompu,
                ) -> bool:  # fmt: skip
                    if relatif == cible:
                        raise OSError(28, "No space left on device (essai)")
                    return vraie(racine, relatif, octets, source)

                with mock.patch.object(poser_socle, "ecrire", ecrire), self.assertRaises(OSError):
                    poser_socle.poser(app, "python", "mon-app", mise_a_jour=True, socle=socle)
                fini = lancer(
                    socle / "scripts/poser_socle.py", "--stack", "python", "--app", app,
                    "--nom", "mon-app", "--mise-a-jour",
                )  # fmt: skip
                self.assertEqual(fini.returncode, 0, fini.stderr)
                donnees = tomllib.loads((app / "pyproject.toml").read_text(encoding="utf-8"))
                self.assertNotIn("python-multipart", " ".join(donnees["project"]["dependencies"]))
                self.refaire_le_verrou(app, fini)
                self.assertEqual(socle_check(sortie, app)["constats"], [])

    def test_ecriture_d_un_coup(self) -> None:
        """Une écriture interrompue laisse l'ancien contenu entier, sans fichier temporaire ;
        les droits suivent la source, sinon le fichier remplacé."""
        racine = self.dossier / "ecritures"
        racine.mkdir()
        fichier = racine / "a.txt"
        fichier.write_text("ancien\n", encoding="utf-8")
        fichier.chmod(0o755)
        erreur = OSError(28, "No space left on device (essai)")
        with mock.patch.object(poser_socle.os, "replace", side_effect=erreur):
            with self.assertRaises(OSError):
                poser_socle.ecrire(racine, "a.txt", b"nouveau\n")
        self.assertEqual(fichier.read_text(encoding="utf-8"), "ancien\n")
        self.assertEqual(sorted(p.name for p in racine.iterdir()), ["a.txt"])
        self.assertTrue(poser_socle.ecrire(racine, "a.txt", b"nouveau\n"))
        self.assertEqual(fichier.read_text(encoding="utf-8"), "nouveau\n")
        self.assertEqual(fichier.stat().st_mode & 0o777, 0o755)
        source = racine / "source"
        source.write_bytes(b"source\n")
        source.chmod(0o640)
        self.assertTrue(poser_socle.ecrire(racine, "b/c.txt", b"source\n", source))
        self.assertEqual((racine / "b/c.txt").stat().st_mode & 0o777, 0o640)
        self.assertFalse(poser_socle.ecrire(racine, "b/c.txt", b"source\n", source))

    def test_pyproject_illisible_rien_n_est_ecrit(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        (app / "pyproject.toml").write_text('[project\nname = "x"\n', encoding="utf-8")
        dockerfile = app / "Dockerfile"
        dockerfile.write_text("# modifié\n", encoding="utf-8")
        fini = self.poser("--stack", "python", "--mise-a-jour")
        self.assertEqual(fini.returncode, 1)
        self.assertIn("pyproject.toml", fini.stderr)
        self.assertEqual(dockerfile.read_text(encoding="utf-8"), "# modifié\n")

    def test_epingles_du_depot_coherentes(self) -> None:
        """Squelette et témoin épinglent exactement dependances.toml (S24 les lit)."""
        epingles = poser_socle.lire_epingles()
        for dossier in (RACINE / "python", RACINE / "temoins/python"):
            pyproject = dossier / "pyproject.toml"
            with self.subTest(pyproject=pyproject):
                texte = pyproject.read_text(encoding="utf-8")
                self.assertEqual(poser_socle.mettre_a_jour_epingles(texte, epingles)[1], [])


class TestVerrou(AvecDossier):
    """Le socle fournit uv.lock ; absent ou périmé, c'est dit tout de suite, avec la commande."""

    def test_verrou_fourni(self) -> None:
        """Le verrou du socle suit son pyproject.toml ; l'app le reçoit à son nom, et celui du
        témoin est le même : une épingle relevée d'un seul côté échoue ici."""
        self.assertEqual(poser_socle.ecarts_verrou(RACINE / "python"), [])
        self.assertEqual(poser_socle.ecarts_verrou(RACINE / "temoins/python"), [])
        initial, temoin = (
            {p["name"]: p for p in tomllib.loads(lu.read_text(encoding="utf-8"))["package"]}
            for lu in (RACINE / "python/uv.lock", RACINE / "temoins/python/uv.lock")
        )
        projet = initial.pop(poser_socle.NOM_INITIAL)
        self.assertEqual({**projet, "name": "temoin"}, temoin.pop("temoin"))
        self.assertEqual(initial, temoin)
        fini = self.poser("--stack", "python")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertNotIn("À faire", fini.stdout)
        app = self.dossier / "app"
        self.assertEqual(poser_socle.ecarts_verrou(app), [])
        nom = tomllib.loads((app / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]
        self.assertEqual(
            (app / "uv.lock").read_text(encoding="utf-8"),
            (RACINE / "python/uv.lock").read_text(encoding="utf-8").replace(
                f'name = "{poser_socle.NOM_INITIAL}"', f'name = "{nom}"', 1
            ),
        )
        self.assertEqual(socle_check(self.referentiel(), app)["constats"], [])

    def test_verrou_de_l_app_jamais_ecrase(self) -> None:
        """Ni à la première pose, ni ensuite, ni à la mise à jour : périmé, il est seulement dit."""
        app = self.dossier / "app"
        app.mkdir()
        (app / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        for options in ((), (), ("--mise-a-jour",)):
            fini = self.poser("--stack", "python", *options)
            self.assertEqual(fini.returncode, 0, fini.stderr)
            self.assertEqual((app / "uv.lock").read_text(encoding="utf-8"), "version = 1\n")
            self.assertIn("À faire : uv.lock à produire", fini.stdout)

    def test_ecarts(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        (app / "uv.lock").unlink()
        self.assertEqual(poser_socle.ecarts_verrou(app), ["uv.lock absent"])
        (app / "uv.lock").write_text(verrou_fictif(app / "pyproject.toml"), encoding="utf-8")
        self.assertEqual(poser_socle.ecarts_verrou(app), [])
        pyproject = app / "pyproject.toml"
        texte = pyproject.read_text(encoding="utf-8")
        pyproject.write_text(texte.replace('"fastapi==', '"fastapi==9.'), encoding="utf-8")
        self.assertEqual(len(poser_socle.ecarts_verrou(app)), 1)
        (app / "uv.lock").write_text("pas du toml [", encoding="utf-8")
        self.assertIn("illisible", poser_socle.ecarts_verrou(app)[0])

    def test_paquet_retire_encore_dans_le_verrou(self) -> None:
        """Un uv.lock qui exige encore un paquet retiré de pyproject.toml est périmé."""
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        verrou = verrou_fictif(app / "pyproject.toml").replace(
            'source = { virtual = "." }\n',
            'source = { virtual = "." }\ndependencies = [{ name = "fastapi" }, '
            '{ name = "python-multipart" }]\n\n[package.metadata]\n'
            'requires-dist = [{ name = "Python_Multipart", specifier = "==0.0.34" }]\n',
            1,
        )
        (app / "uv.lock").write_text(verrou, encoding="utf-8")
        self.assertEqual(poser_socle.ecarts_verrou(app), [])
        pyproject = app / "pyproject.toml"
        texte = pyproject.read_text(encoding="utf-8")
        pyproject.write_text(texte.replace('    "python-multipart==0.0.34",\n', ""), "utf-8")
        self.assertEqual(
            poser_socle.ecarts_verrou(app), ["python-multipart encore exigé par uv.lock"]
        )

    def test_la_pose_le_dit(self) -> None:
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        app = self.dossier / "app"
        pyproject = app / "pyproject.toml"
        texte = pyproject.read_text(encoding="utf-8")
        pyproject.write_text(
            texte.replace("dependencies = [\n", 'dependencies = [\n    "openpyxl==3.1.5",\n', 1),
            encoding="utf-8",
        )
        fini = self.poser("--stack", "python")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn(
            "À faire : uv.lock à produire (openpyxl==3.1.5 absent de uv.lock)", fini.stdout
        )
        self.assertIn("make verrou", fini.stdout)
        (app / "uv.lock").write_text(verrou_fictif(app / "pyproject.toml"), encoding="utf-8")
        self.assertNotIn("À faire", self.poser("--stack", "python").stdout)


class TestReferentiel(AvecDossier):
    def test_contenu(self) -> None:
        sortie = self.referentiel()
        for nom in ("structure.toml", "seuils.toml", "stack.toml", "manifeste.json"):
            self.assertTrue((sortie / nom).is_file(), nom)
        self.assertTrue((sortie / "configs/ruff.toml").is_file())
        manifeste = json.loads((sortie / "manifeste.json").read_text(encoding="utf-8"))
        self.assertEqual((manifeste["version"], manifeste["stack"]), (VERSION, "python"))
        self.assertIn("Dockerfile", manifeste["fichiers"])
        self.assertIn(".squelette/outils/socle_check/__init__.py", manifeste["fichiers"])
        self.assertNotIn("deploy.json", manifeste["fichiers"])
        empreintes = manifeste["fichiers"].values()
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", h) for h in empreintes))

    def test_variables_reservees(self) -> None:
        """Le référentiel porte la copie exacte de la source unique
        (commun/.squelette/variables_reservees.toml), pour chaque stack, et S22 lit cette copie
        plutôt que le fichier du socle d'où tourne socle_check."""
        from socle_check.referentiel import charger_referentiel, lire_variables_reservees

        source = RACINE / "commun/.squelette/variables_reservees.toml"
        for stack in poser_socle.STACKS:
            with self.subTest(stack=stack):
                copie = self.referentiel(stack) / "variables_reservees.toml"
                self.assertEqual(copie.read_bytes(), source.read_bytes())
                lus = lire_variables_reservees(copie), lire_variables_reservees(source)
                for nom in ("PATH", "LD_PRELOAD", "MON_CLIENT_SECRET", "NOM_METIER", "x"):
                    self.assertEqual(lus[0].refus(nom), lus[1].refus(nom), nom)
        # Une copie du socle dont la source refuse un nom de plus : son référentiel le refuse,
        # alors que le socle d'où tourne socle_check l'admet.
        socle = copier_socle(self.dossier / "socle")
        variables = socle / "commun/.squelette/variables_reservees.toml"
        variables.write_text(
            variables.read_text(encoding="utf-8").replace('"APP_URL",', '"APP_URL", "NOM_EXPRES",'),
            encoding="utf-8",
        )
        sortie = self.dossier / "referentiel-copie"
        fini = lancer(socle / "scripts/referentiel.py", "--stack", "python", "--sortie", sortie)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIsNotNone(charger_referentiel(sortie).variables_reservees().refus("NOM_EXPRES"))
        self.assertIsNone(lire_variables_reservees(source).refus("NOM_EXPRES"))
        # Source mal formée : le référentiel n'est pas produit sans erreur (jamais en silence).
        variables.write_text("version = 1\n", encoding="utf-8")
        fini = lancer(
            socle / "scripts/referentiel.py", "--stack", "python", "--sortie", self.dossier / "mal"
        )
        self.assertEqual(fini.returncode, 2, fini.stdout)
        self.assertIn("variables_reservees.toml", fini.stderr)

    def test_sortie_non_vide_refusee(self) -> None:
        sortie = self.dossier / "plein"
        sortie.mkdir()
        (sortie / "ancien.txt").write_text("x", encoding="utf-8")
        fini = lancer(SCRIPTS / "referentiel.py", "--stack", "python", "--sortie", sortie)
        self.assertEqual(fini.returncode, 1)


class TestAssembler(AvecDossier):
    def assembler(self, *surcouches: Path | str) -> subprocess.CompletedProcess[str]:
        options = [
            part
            for s in surcouches
            for part in (("--surcouche", str(s)) if isinstance(s, Path) else (s,))
        ]
        return lancer(
            SCRIPTS / "assembler.py", "--sortie", self.dossier / "app", "--nom", "essai", *options
        )

    def test_surcouche_et_suppression(self) -> None:
        surcouche = self.dossier / "surcouche"
        (surcouche / "docs").mkdir(parents=True)
        (surcouche / "docs/besoin.md").write_text("# Besoin\n", encoding="utf-8")
        (surcouche / "A_SUPPRIMER").write_text("# commentaire\napp/static/css/accueil.css\n")
        (surcouche / "ATTENDU").write_text("S01\n", encoding="utf-8")
        fini = self.assembler(surcouche)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        app = self.dossier / "app"
        self.assertTrue((app / "docs/besoin.md").is_file())
        self.assertFalse((app / "app/static/css/accueil.css").exists())
        self.assertFalse((app / "ATTENDU").exists())
        self.assertFalse((app / "A_SUPPRIMER").exists())

    def test_suppression_d_un_chemin_absent(self) -> None:
        surcouche = self.dossier / "surcouche"
        surcouche.mkdir()
        (surcouche / "A_SUPPRIMER").write_text("app/absent.py\n", encoding="utf-8")
        self.assertEqual(self.assembler(surcouche).returncode, 1)

    def test_temoin_sans_constat(self) -> None:
        fini = self.assembler(RACINE / "temoins/python")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        app = self.dossier / "app"
        deploy = json.loads((app / "deploy.json").read_text(encoding="utf-8"))
        self.assertEqual(deploy["nom"], "temoin")
        self.assertEqual(socle_check(self.referentiel(), app)["constats"], [])

    def test_exiger_verrou(self) -> None:
        """Sans verrou à jour, refus immédiat avec la commande, avant docker."""
        surcouche = self.dossier / "surcouche"
        surcouche.mkdir()
        shutil.copyfile(RACINE / "temoins/python/pyproject.toml", surcouche / "pyproject.toml")
        fini = self.assembler(surcouche, "--exiger-verrou")
        self.assertEqual(fini.returncode, 1)
        self.assertIn(f"cd {surcouche} && uv lock --no-config --no-build", fini.stderr)
        (surcouche / "uv.lock").write_text(
            verrou_fictif(surcouche / "pyproject.toml"), encoding="utf-8"
        )
        shutil.rmtree(self.dossier / "app")
        fini = self.assembler(surcouche, "--exiger-verrou")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        # Le socle seul a le sien ; périmé dans le socle, la commande vise le socle.
        shutil.rmtree(self.dossier / "app")
        fini = self.assembler("--exiger-verrou")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        socle = copier_socle(self.dossier / "socle")
        (socle / "python/uv.lock").write_text("version = 1\n", encoding="utf-8")
        fini = lancer(
            socle / "scripts/assembler.py", "--sortie", self.dossier / "autre", "--nom", "essai",
            "--exiger-verrou",
        )
        self.assertEqual(fini.returncode, 1)
        self.assertIn(f"cd {socle / 'python'} && uv lock --no-config --no-build", fini.stderr)


class TestPublier(AvecDossier):
    """La version visée se lit dans la copie, jamais figée ; la publication est rejouable ; le
    verrou du témoin est exigé ; aucune référence à une organisation ni à un workflow."""

    FICHIERS = (
        "VERSION",
        "CHANGELOG.md",
        publier.CONSTANTE,
        f"{publier.TEMOIN}/pyproject.toml",
    )

    def setUp(self) -> None:
        super().setUp()
        self.copie = self.dossier / "socle"
        for relatif in self.FICHIERS:
            cible = self.copie / relatif
            cible.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(RACINE / relatif, cible)
        temoin = self.copie / publier.TEMOIN
        (temoin / "uv.lock").write_text(verrou_fictif(temoin / "pyproject.toml"), encoding="utf-8")
        self.noter("Correctif d'essai.")
        self.actuelle = (self.copie / "VERSION").read_text(encoding="utf-8").strip()
        self.cible = version_suivante(self.actuelle)

    def noter(self, ligne: str) -> None:
        changelog = self.copie / "CHANGELOG.md"
        texte = changelog.read_text(encoding="utf-8")
        changelog.write_text(
            texte.replace("## Non publié\n", f"## Non publié\n\n- {ligne}\n", 1),
            encoding="utf-8",
        )

    def publier(self, version: str, *options: str) -> subprocess.CompletedProcess[str]:
        return lancer(
            SCRIPTS / "publier.py", "--version", version, "--date", "2027-01-15",
            "--racine", self.copie, *options,
        )

    def contenus(self) -> dict[str, bytes]:
        return {r: (self.copie / r).read_bytes() for r in self.FICHIERS}

    def test_publication(self) -> None:
        fini = self.publier(self.cible)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual((self.copie / "VERSION").read_text(encoding="utf-8"), f"{self.cible}\n")
        changelog = (self.copie / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(
            f"## Non publié\n\n## {self.cible} — 2027-01-15\n\n- Correctif d'essai.", changelog
        )
        constante = (self.copie / publier.CONSTANTE).read_text(encoding="utf-8")
        self.assertIn(f'VERSION = "{self.cible}"', constante)
        self.assertIn("poser_socle.py --mise-a-jour", fini.stdout)

    def test_aucune_organisation(self) -> None:
        """Plus d'option --organisation : les apps n'appellent aucun workflow du socle."""
        fini = self.publier(self.cible, "--organisation", "autre")
        self.assertEqual(fini.returncode, 2)
        self.assertIn("--organisation", fini.stderr)
        self.assertNotIn("organisation", (SCRIPTS / "publier.py").read_text(encoding="utf-8")
                         .split('"""', 2)[2])  # fmt: skip

    def test_rejeu(self) -> None:
        self.assertEqual(self.publier(self.cible).returncode, 0)
        publie = self.contenus()
        fini = self.publier(self.cible)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("déjà préparée", fini.stdout)
        self.assertEqual(self.contenus(), publie)

    def test_reprise_apres_interruption(self) -> None:
        avant = self.contenus()
        self.assertEqual(self.publier(self.cible).returncode, 0)
        publie = self.contenus()
        # Interruption après n'importe quel fichier : la relance termine, au même résultat.
        for ecrit in ("VERSION", "CHANGELOG.md", publier.CONSTANTE):
            with self.subTest(ecrit=ecrit):
                for relatif, octets in avant.items():
                    partiel = publie[ecrit] if relatif == ecrit else octets
                    (self.copie / relatif).write_bytes(partiel)
                fini = self.publier(self.cible)
                self.assertEqual(fini.returncode, 0, fini.stderr)
                self.assertEqual(self.contenus(), publie)

    def test_refus(self) -> None:
        avant = self.contenus()
        anterieure = "0.0.0" if self.actuelle != "0.0.0" else None
        # La version actuelle est déjà datée et « Non publié » a du contenu : refus.
        for version in (self.actuelle, anterieure, "1.2", "v1.0.0"):
            if version is None:
                continue
            with self.subTest(version=version):
                self.assertEqual(self.publier(version).returncode, 1)
        self.assertEqual(avant, self.contenus())

    def test_version_non_canonique_refusee(self) -> None:
        """Une version à zéro de tête (00.3.0) ou entourée d'espaces
        est refusée sans rien écrire, comme le fait le cadrage pour VERSION."""
        avant = self.contenus()
        parties = self.cible.split(".")
        variantes = [  # un zéro de tête sur chaque partie à son tour : 00.2.0, 0.02.0, 0.2.00
            ".".join(f"0{p}" if rang == choisi else p for rang, p in enumerate(parties))
            for choisi in range(3)
        ]
        for version in (*variantes, f" {self.cible}", f"{self.cible} "):
            with self.subTest(version=version):
                fini = self.publier(version)
                self.assertEqual(fini.returncode, 1, fini.stdout)
                self.assertIn("version invalide", fini.stderr)
                self.assertEqual(self.contenus(), avant)
        (self.copie / "VERSION").write_text(f"0{self.actuelle}\n", encoding="utf-8")
        fini = self.publier(self.cible)
        self.assertEqual(fini.returncode, 1, fini.stdout)
        self.assertIn("VERSION du socle non canonique", fini.stderr)

    def test_motif_de_version_comme_cadrage(self) -> None:
        """publier, poser_socle et cadrage (C02) admettent exactement les mêmes versions."""
        import cadrage  # outillage/cadrage.py (C02), importé ici seulement

        self.assertIs(publier.MOTIF_VERSION, poser_socle.MOTIF_VERSION)
        for version in ("0.0.0", "0.1.0", "1.2.3", "10.20.30", "9999.9999.9999", "00.3.0",
                        "0.01.0", "0.1.00", "10000.0.0", "1.2", "v1.0.0", "1.0.0 ", "1.0.0-rc1",
                        "1..0", "-1.0.0", "1.0.0\n", "١.٢.٣"):  # fmt: skip
            with self.subTest(version=version):
                self.assertEqual(
                    publier.MOTIF_VERSION.fullmatch(version) is not None,
                    cadrage.MOTIF_VERSION.fullmatch(version) is not None,
                )

    def test_rien_a_publier(self) -> None:
        self.assertEqual(self.publier(self.cible).returncode, 0)
        fini = self.publier(version_suivante(self.cible))
        self.assertEqual(fini.returncode, 1)
        self.assertIn("rien à publier", fini.stderr)

    def test_verrou_du_temoin_exige(self) -> None:
        verrou = self.copie / publier.TEMOIN / "uv.lock"
        verrou.unlink()
        avant = self.contenus()
        fini = self.publier(self.cible)
        self.assertEqual(fini.returncode, 1)
        self.assertIn(f"cd {publier.TEMOIN} && uv lock --no-config --no-build", fini.stderr)
        self.assertEqual(avant, self.contenus())
        pyproject = self.copie / publier.TEMOIN / "pyproject.toml"
        verrou.write_text(verrou_fictif(pyproject), encoding="utf-8")
        texte = pyproject.read_text(encoding="utf-8")
        pyproject.write_text(texte.replace('"fastapi==', '"fastapi==9.'), encoding="utf-8")
        self.assertEqual(self.publier(self.cible).returncode, 1)

    def test_depot_coherent(self) -> None:
        """La constante de socle_check suit VERSION ; aucun workflow d'app ni appel distant."""
        constante = (RACINE / publier.CONSTANTE).read_text(encoding="utf-8")
        self.assertIn(f'VERSION = "{VERSION}"', constante)
        for stack in poser_socle.STACKS:
            with self.subTest(stack=stack):
                self.assertFalse((RACINE / stack / ".github").exists())


class TestNouvellePage(AvecDossier):
    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.poser("--stack", "python").returncode, 0)
        self.app = self.dossier / "app"

    def page(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return lancer(self.app / "scripts/nouvelle_page.py", *arguments, cwd=self.app)

    def referentiel_avec_marge(self) -> Path:
        """Référentiel dont les seuils de taille et de complexité sont ramenés à 70 %."""
        sortie = self.referentiel()
        seuils = sortie / "seuils.toml"
        lignes, section = [], ""
        for ligne in seuils.read_text(encoding="utf-8").splitlines():
            if titre := re.fullmatch(r"\[(\w+)\].*", ligne):
                section = titre.group(1)
            valeur = re.fullmatch(r"(\w+)\s*=\s*([0-9]+)(.*)", ligne)
            if valeur and section in ("fichiers", "fonctions", "vues") and valeur[1] != "largeur":
                ligne = f"{valeur[1]} = {math.floor(int(valeur[2]) * MARGE)}{valeur[3]}"
            lignes.append(ligne)
        seuils.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        return sortie

    def test_tranche_complete_avec_marge(self) -> None:
        for nom in ("factures", "notes_de_frais", "abcdefghijklmnopqrstuvwx"):
            fini = self.page(nom)
            self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("NoteDeFrais", (self.app / "app/modeles/notes_de_frais.py").read_text())
        self.assertTrue((self.app / "tests/pages/test_factures.py").is_file())
        self.assertTrue((self.app / "tests/services/test_factures.py").is_file())
        resultat = socle_check(self.referentiel_avec_marge(), self.app)
        bloquants = [c for c in resultat["constats"] if c["niveau"] == "bloquant"]
        self.assertEqual(bloquants, [])
        for chemin in self.app.rglob("*.py"):
            if ".squelette" not in chemin.parts:
                compile(chemin.read_text(encoding="utf-8"), str(chemin), "exec")

    def instantane(self, app: Path | None = None) -> dict[str, bytes]:
        racine = app or self.app
        return {
            chemin.relative_to(racine).as_posix(): chemin.read_bytes()
            for chemin in sorted(racine.rglob("*"))
            if chemin.is_file() and "__pycache__" not in chemin.parts
        }

    def test_ne_reecrit_jamais(self) -> None:
        self.assertEqual(self.page("factures").returncode, 0)
        service = self.app / "app/services/factures.py"
        service.write_text('"""Modifié."""\n', encoding="utf-8")
        avant = self.instantane()
        # Relance sur une page complète et inscrite : rien n'est écrit, et ce n'est pas un refus.
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("déjà générée", fini.stdout)
        self.assertIn("Déjà inscrite", fini.stdout)
        self.assertEqual(self.instantane(), avant)
        # Page en partie présente, avec un fichier modifié : refus qui le nomme, rien n'est écrit.
        (self.app / "app/static/css/factures.css").unlink()
        avant = self.instantane()
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 1)
        self.assertIn(
            "ceux de make page : app/services/factures.py ; il manque : "
            "app/static/css/factures.css",
            fini.stderr,
        )
        self.assertEqual(self.instantane(), avant)
        self.assertEqual(service.read_text(encoding="utf-8"), '"""Modifié."""\n')

    def test_modele_ecrit_a_la_main(self) -> None:
        """Table écrite à la main, puis make page : le refus ne demande pas d'écrire les onze
        fichiers qui manquent ; il dit de retirer le modèle et de relancer avec classe=, et la
        commande donnée passe."""
        modele = self.app / "app/modeles/pieces.py"
        modele.write_text(
            '"""Pièces."""\n\nfrom sqlalchemy import String\n'
            "from sqlalchemy.orm import Mapped, mapped_column\n\n"
            "from socle.base import ModeleProprietaire\n\n\n"
            "class PieceJointe(ModeleProprietaire):\n"
            '    __tablename__ = "pieces"\n\n'
            "    libelle: Mapped[str] = mapped_column(String(200))\n",
            encoding="utf-8",
        )
        avant = self.instantane()
        remede = "relance « make page nom=pieces classe=PieceJointe »"
        for arguments in (("pieces",), ("pieces", "--modele", "PieceJointe")):
            with self.subTest(arguments=arguments):
                fini = self.page(*arguments)
                self.assertEqual(fini.returncode, 1)
                self.assertIn(remede, fini.stderr)
                self.assertIn("retire app/modeles/pieces.py", fini.stderr)
                self.assertNotIn("ajoute à la main", fini.stderr)
                self.assertEqual(self.instantane(), avant)
        # Contre-épreuve : un module de app/modeles/ sans table garde le refus général.
        modele.write_text('"""Pièces."""\n\nLIBELLE = "pièce"\n', encoding="utf-8")
        fini = self.page("pieces")
        self.assertEqual(fini.returncode, 1)
        self.assertIn("ajoute à la main ce qui manque", fini.stderr)
        modele.unlink()
        fini = self.page("pieces", "--classe", "PieceJointe")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("class PieceJointe(ModeleProprietaire)", modele.read_text(encoding="utf-8"))

    # --- Make page transactionnel -----------------------------------------

    PILOTE = textwrap.dedent('''\
        """pilote.py APP FONCTION RANG ACTION ANNULATION ARGUMENTS... : make page de l'app, avec
        une panne au RANG-ième appel de os.FONCTION : « arret » (processus tué net, comme un
        arrêt brutal) ou « erreur » (disque plein). ANNULATION « impossible » : os.unlink et
        os.rmdir échouent aussi, l'annulation ne peut pas se faire."""
        import errno
        import os
        import sys

        sys.dont_write_bytecode = True
        app, fonction, rang, action, annulation, *arguments = sys.argv[1:]
        sys.path.insert(0, os.path.join(app, "scripts"))
        import nouvelle_page

        vraie = getattr(os, fonction)
        appels = 0


        def panne(*args, **kwargs):
            global appels
            appels += 1
            if appels == int(rang):
                if action == "arret":
                    os._exit(9)
                raise OSError(errno.ENOSPC, "disque plein (simulé)", args[-1])
            return vraie(*args, **kwargs)


        def refus(*args, **kwargs):
            raise OSError(errno.EIO, "annulation impossible (simulée)", args[0])


        setattr(os, fonction, panne)
        if annulation == "impossible":
            os.unlink = os.rmdir = refus
        raise SystemExit(nouvelle_page.principal(arguments))
        ''')

    def arbre(self, racine: Path) -> dict[str, bytes | None]:
        """Fichiers (contenu) et dossiers (None) sous `racine` : un dossier laissé compte."""
        return {
            chemin.relative_to(racine).as_posix(): chemin.read_bytes() if chemin.is_file() else None
            for chemin in sorted(racine.rglob("*"))
            if "__pycache__" not in chemin.parts
        }

    def reference(self, *arguments: str) -> dict[str, bytes | None]:
        """Arbre d'une copie de l'app vierge après make page `arguments` d'un seul coup."""
        copie = self.dossier / f"reference-{len(list(self.dossier.iterdir()))}"
        shutil.copytree(self.app, copie, symlinks=True)
        fini = lancer(copie / "scripts/nouvelle_page.py", *arguments, cwd=copie)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        return self.arbre(copie)

    def piloter(
        self, app: Path, fonction: str, rang: int, action: str, *arguments: str,
        annulation: str = "possible",
    ) -> subprocess.CompletedProcess[str]:  # fmt: skip
        pilote = self.dossier / "pilote.py"
        if not pilote.exists():
            pilote.write_text(self.PILOTE, encoding="utf-8")
        return lancer(
            pilote, app, fonction, str(rang), action, annulation, *arguments, cwd=self.dossier
        )

    # --- Écritures concurrentes -------------------------------------

    PILOTE_COURSE = textwrap.dedent('''\
        """pilote_course.py APP MODE CIBLE ARGUMENTS... : make page de l'app, avec une écriture
        concurrente simulée. MODE « ecrire » : une ligne est ajoutée à CIBLE (chemin dans l'app,
        créé s'il manque) juste avant que make page ne l'y pose. « retenir » ou
        « retenir-sans-verrou » : make page s'arrête après ses calculs (avant toute écriture),
        pose CIBLE/pret, puis attend CIBLE/reprendre ; « sans-verrou » : sans le verrou de make
        page, comme sur un système de fichiers qui n'en a pas."""
        import contextlib
        import os
        import sys
        import time

        sys.dont_write_bytecode = True
        app, mode, cible, *arguments = sys.argv[1:]
        sys.path.insert(0, os.path.join(app, "scripts"))
        import nouvelle_page

        if mode == "ecrire":
            vraie_creation = nouvelle_page._creer_dossiers

            def avant_la_pose(racine, relatif, crees):
                vraie_creation(racine, relatif, crees)
                if relatif == cible:
                    with open(os.path.join(racine, relatif), "a", encoding="utf-8") as fichier:
                        fichier.write("# écrit pendant make page\\n")

            nouvelle_page._creer_dossiers = avant_la_pose
        else:
            vraie_preparation = nouvelle_page._preparer_tout

            def retenue(*args, **kwargs):
                open(os.path.join(cible, "pret"), "x").close()
                fin = time.monotonic() + 60
                while not os.path.exists(os.path.join(cible, "reprendre")):
                    if time.monotonic() > fin:
                        os._exit(3)
                    time.sleep(0.02)
                return vraie_preparation(*args, **kwargs)

            nouvelle_page._preparer_tout = retenue
            if mode == "retenir-sans-verrou":
                nouvelle_page.verrou = lambda app: contextlib.nullcontext()
        raise SystemExit(nouvelle_page.principal(arguments))
        ''')
    ECRIT_PENDANT = b"# \xc3\xa9crit pendant make page\n"

    def pilote_course(self) -> Path:
        pilote = self.dossier / "pilote_course.py"
        if not pilote.exists():
            pilote.write_text(self.PILOTE_COURSE, encoding="utf-8")
        return pilote

    def retenir(
        self, app: Path, *arguments: str, sans_verrou: bool = False
    ) -> tuple[subprocess.Popen[str], Path]:
        """make page `arguments` lancé, puis retenu après ses calculs, avant toute écriture."""
        signal = Path(tempfile.mkdtemp(prefix="signal-", dir=self.dossier))
        mode = "retenir-sans-verrou" if sans_verrou else "retenir"
        processus = subprocess.Popen(
            [sys.executable, "-B", str(self.pilote_course()), str(app), mode, str(signal),
             *arguments],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.dossier,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )  # fmt: skip
        self.addCleanup(processus.kill)
        fin = time.monotonic() + 60
        while not (signal / "pret").exists():
            if processus.poll() is not None or time.monotonic() > fin:
                sortie, erreurs = processus.communicate()
                self.fail(f"make page n'a pas atteint son point d'arrêt : {sortie}{erreurs}")
            time.sleep(0.02)
        return processus, signal

    def relacher(self, processus: subprocess.Popen[str], signal: Path) -> tuple[int, str, str]:
        (signal / "reprendre").touch()
        sortie, erreurs = processus.communicate(timeout=120)
        return processus.returncode, sortie, erreurs

    def test_deux_make_page_en_meme_temps(self) -> None:
        """Le scénario du restant : une app qui a déjà une page, A (factures) retenu après ses
        calculs, B (clients) lancé pendant ce temps. Avec le verrou, B est refusé sans rien
        écrire et A finit : l'app est celle de A seul. Sans verrou (système de fichiers qui n'en
        a pas), B finit, puis A est arrêté par la comparaison avant échange (code 2) : l'app est
        exactement celle de B seul, aucune inscription n'est perdue."""
        self.assertEqual(self.page("notes").returncode, 0)
        base = self.dossier / "base"
        shutil.copytree(self.app, base, symlinks=True)
        reference_a = self.reference("factures")
        reference_b = self.reference("clients")
        processus, signal = self.retenir(self.app, "factures")
        avant = self.arbre(self.app)
        autre = lancer(self.app / "scripts/nouvelle_page.py", "clients", cwd=self.app)
        self.assertEqual(autre.returncode, 1, autre.stdout + autre.stderr)
        self.assertIn(
            "make page : refus : un autre make page tourne dans cette app : rien n'est écrit. "
            "Attends qu'il ait fini, puis relance la même commande",
            autre.stderr,
        )
        self.assertEqual(self.arbre(self.app), avant)
        code, sortie, erreurs = self.relacher(processus, signal)
        self.assertEqual(code, 0, erreurs)
        self.assertEqual(self.arbre(self.app), reference_a)
        # Le verrou tombe avec le processus : la page suivante passe.
        self.assertEqual(self.page("clients").returncode, 0)
        # Sans verrou : la comparaison avant échange arrête A, l'app est celle de B seul.
        app = self.dossier / "sans-verrou"
        shutil.copytree(base, app, symlinks=True)
        processus, signal = self.retenir(app, "factures", sans_verrou=True)
        autre = lancer(app / "scripts/nouvelle_page.py", "clients", cwd=app)
        self.assertEqual(autre.returncode, 0, autre.stderr)
        code, sortie, erreurs = self.relacher(processus, signal)
        self.assertEqual(code, 2, sortie + erreurs)
        self.assertNotIn("Traceback", erreurs)
        self.assertIn(
            "écriture interrompue (fichier changé pendant l'écriture : app/modeles/__init__.py) "
            ": ce qu'elle avait écrit est retiré. Un autre programme écrivait dans l'app en même "
            "temps",
            erreurs,
        )
        self.assertEqual(self.arbre(app), reference_b)

    # --- Sans verrou, chaque lancement ne pose que ses propres copies -------

    PILOTE_ETAPES = textwrap.dedent('''\
        """pilote_etapes.py APP SIGNAUX POINTS RELECTURE ARGUMENTS... : make page de l'app SANS
        verrou (système de fichiers sans flock), qui s'arrête à chaque point de POINTS (liste
        séparée par des virgules : avant_preparer, avant_appliquer) : pose SIGNAUX/<point>.pret
        puis attend SIGNAUX/<point>.go. RELECTURE « sans » : le journal relu juste avant le
        nettoyage semble absent (posé par un autre juste après cette relecture)."""
        import contextlib
        import os
        import sys
        import time

        sys.dont_write_bytecode = True
        app, signaux, points, relecture, *arguments = sys.argv[1:]
        sys.path.insert(0, os.path.join(app, "scripts"))
        import nouvelle_page

        POINTS = set(points.split(","))


        def attendre(point):
            if point not in POINTS:
                return
            open(os.path.join(signaux, f"{point}.pret"), "x").close()
            fin = time.monotonic() + 60
            while not os.path.exists(os.path.join(signaux, f"{point}.go")):
                if time.monotonic() > fin:
                    os._exit(3)
                time.sleep(0.02)


        vraie_preparation = nouvelle_page._preparer_tout
        vraie_application = nouvelle_page._appliquer_tout
        vraie_lecture = nouvelle_page.page_interrompue
        lectures = []


        def preparation(*args, **kwargs):
            attendre("avant_preparer")
            return vraie_preparation(*args, **kwargs)


        def application(*args, **kwargs):
            attendre("avant_appliquer")
            return vraie_application(*args, **kwargs)


        def lecture(racine):
            lectures.append(racine)
            return vraie_lecture(racine) if len(lectures) == 1 else None


        nouvelle_page._preparer_tout = preparation
        nouvelle_page._appliquer_tout = application
        nouvelle_page.verrou = lambda app: contextlib.nullcontext()
        if relecture == "sans":
            nouvelle_page.page_interrompue = lecture
        raise SystemExit(nouvelle_page.principal(arguments))
        ''')

    def lancer_par_etapes(
        self, app: Path, points: str, *arguments: str, relecture: str = "avec"
    ) -> tuple[subprocess.Popen[str], Path]:
        """make page `arguments` sans verrou, retenu à chacun des `points`."""
        pilote = self.dossier / "pilote_etapes.py"
        if not pilote.exists():
            pilote.write_text(self.PILOTE_ETAPES, encoding="utf-8")
        signaux = Path(tempfile.mkdtemp(prefix="signaux-", dir=self.dossier))
        processus = subprocess.Popen(
            [sys.executable, "-B", str(pilote), str(app), str(signaux), points, relecture,
             *arguments],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.dossier,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )  # fmt: skip
        self.addCleanup(processus.kill)
        return processus, signaux

    def au_point(self, processus: subprocess.Popen[str], signaux: Path, point: str) -> None:
        """Attend que `processus` soit retenu à `point`."""
        fin = time.monotonic() + 60
        while not (signaux / f"{point}.pret").exists():
            if processus.poll() is not None or time.monotonic() > fin:
                sortie, erreurs = processus.communicate()
                self.fail(f"make page n'a pas atteint {point} : {sortie}{erreurs}")
            time.sleep(0.02)

    def test_sans_verrou_jamais_deux_pages_melees(self) -> None:
        """Le scénario du restant, sans verrou : A (factures) et B (clients) retenus avant leur
        préparation, puis A pose ses copies et son journal.
        (a) B prépare ensuite : il relit le journal, voit celui de A et s'arrête (code 2, « un
        autre programme écrivait », rien retiré) ; A finit : l'app est celle de A seul.
        (b) Le journal de A apparaît juste après la relecture de B : B retire le dossier de
        travail de A, puis finit. A ne pose jamais les copies de B (elles sont dans un dossier
        propre à B) : il s'arrête (code 2, « dossier de travail retiré », la copie nommée) ;
        l'app est celle de B seul.
        Dans les deux cas, l'autre commande relancée donne l'app des deux pages."""
        base = self.dossier / "base"
        shutil.copytree(self.app, base, symlinks=True)
        reference_a, reference_b = self.reference("factures"), self.reference("clients")
        deux: dict[str, dict[str, bytes | None]] = {}
        for premier, second in (("factures", "clients"), ("clients", "factures")):
            copie = self.dossier / f"deux-{premier}"
            shutil.copytree(base, copie, symlinks=True)
            for nom in (premier, second):
                fini = lancer(copie / "scripts/nouvelle_page.py", nom, cwd=copie)
                self.assertEqual(fini.returncode, 0, fini.stderr)
            deux[premier] = self.arbre(copie)
        autre_programme = (
            ") : ce qu'elle avait écrit est retiré. Un autre programme écrivait dans l'app en "
            "même temps (un autre make page, un éditeur) : attends qu'il ait fini, puis relance "
            "la même commande"
        )
        for cas, relecture in (("a", "avec"), ("b", "sans")):
            with self.subTest(cas=cas):
                app = self.dossier / f"course-{cas}"
                shutil.copytree(base, app, symlinks=True)
                a, signaux_a = self.lancer_par_etapes(
                    app, "avant_preparer,avant_appliquer", "factures"
                )
                self.au_point(a, signaux_a, "avant_preparer")
                b, signaux_b = self.lancer_par_etapes(
                    app, "avant_preparer", "clients", relecture=relecture
                )
                self.au_point(b, signaux_b, "avant_preparer")
                (signaux_a / "avant_preparer.go").touch()
                self.au_point(a, signaux_a, "avant_appliquer")
                self.assertTrue((app / nouvelle_page.EN_COURS / nouvelle_page.JOURNAL).is_file())
                (signaux_b / "avant_preparer.go").touch()
                sortie_b, erreurs_b = b.communicate(timeout=120)
                (signaux_a / "avant_appliquer.go").touch()
                sortie_a, erreurs_a = a.communicate(timeout=120)
                self.assertNotIn("Traceback", erreurs_a + erreurs_b)
                if cas == "a":
                    self.assertEqual(b.returncode, 2, sortie_b + erreurs_b)
                    self.assertIn(
                        "make page : écriture impossible (journal d'un autre make page apparu "
                        "pendant l'écriture : .page-en-cours/journal.json) : l'app n'a pas été "
                        "touchée. Un autre programme écrivait dans l'app en même temps",
                        erreurs_b,
                    )
                    self.assertEqual(a.returncode, 0, erreurs_a)
                    self.assertEqual(self.arbre(app), reference_a)
                    relance, attendu = "clients", deux["factures"]
                else:
                    self.assertEqual(b.returncode, 0, erreurs_b)
                    self.assertEqual(a.returncode, 2, sortie_a + erreurs_a)
                    self.assertIn(
                        "make page : écriture interrompue (dossier de travail retiré pendant "
                        "l'écriture : .page-en-cours/copies-",
                        erreurs_a,
                    )
                    self.assertIn(autre_programme, erreurs_a)
                    self.assertEqual(self.arbre(app), reference_b)
                    relance, attendu = "factures", deux["clients"]
                fini = lancer(app / "scripts/nouvelle_page.py", relance, cwd=app)
                self.assertEqual(fini.returncode, 0, fini.stderr)
                self.assertEqual(self.arbre(app), attendu)

    def test_journal_jamais_ecrit_par_dessus(self) -> None:
        """Le journal d'un autre make page, posé entre la relecture et la pose du sien : jamais
        remplacé, rien n'est retiré de ce que l'autre a posé, l'app n'est pas touchée."""
        en_cours = self.app / nouvelle_page.EN_COURS
        autre = '{"version": 2, "nom": "clients", "classe": "Client", "copies": "copies-x"}\n'
        vraie_preparation = nouvelle_page.preparer

        def preparation(
            dossier: Path, travail: Path, page: dict[str, str], textes: list[str], *,
            reprise: bool,
        ) -> list[Path]:  # fmt: skip
            (dossier / "copies-x").mkdir()
            (dossier / nouvelle_page.JOURNAL).write_text(autre, encoding="utf-8")
            return vraie_preparation(dossier, travail, page, textes, reprise=reprise)

        avant = self.arbre(self.app)
        with mock.patch.object(nouvelle_page, "preparer", preparation):
            with self.assertRaisesRegex(
                nouvelle_page.InterruptionError,
                r"journal d'un autre make page apparu pendant l'écriture : \.page-en-cours/journal"
                r"\.json\) : l'app n'a pas été touchée\. Un autre programme écrivait",
            ):
                nouvelle_page.generer(self.app, "factures")
        self.assertEqual(sorted(p.name for p in en_cours.iterdir()), ["copies-x", "journal.json"])
        self.assertEqual((en_cours / nouvelle_page.JOURNAL).read_text(encoding="utf-8"), autre)
        self.assertEqual(
            {k: v for k, v in self.arbre(self.app).items() if not k.startswith(".page")}, avant
        )

    # --- La forme de make, jamais --classe ----------------------------------

    def test_relance_sans_la_classe(self) -> None:
        """make page nom=factures classe=Piece, puis make page nom=factures : refus qui donne la
        commande de make (classe=), jamais --classe que make lirait comme une de ses options."""
        self.assertEqual(self.page("factures", "--classe", "Piece").returncode, 0)
        avant = self.instantane()
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 1, fini.stdout)
        self.assertIn(
            "app/modeles/factures.py ne définit pas la classe Facture : relance avec « make page "
            "nom=factures classe=<nom de la classe du modèle> »",
            fini.stderr,
        )
        self.assertNotIn("--classe", fini.stderr)
        self.assertEqual(self.instantane(), avant)

    def test_classe_prise_par_une_table(self) -> None:
        """Make page nom=validations classe=Piece, alors que Piece est la table
        de la page factures. Le refus propose d'abord une page sur cette table (modele=Piece),
        puis une nouvelle table (classe=<AutreNom>) ; la commande proposée passe. Une classe
        de app/modeles/ qui n'est pas une table (StrEnum, classe imbriquée) : seulement
        classe=<AutreNom>."""
        self.assertEqual(self.page("factures", "--classe", "Piece").returncode, 0)
        self.refus_sans_ecriture(
            "validations", "--classe", "Piece",
            attendu="« Piece » est déjà pris dans app/modeles/factures.py, rien n'est écrit : pour "
            "une page sur cette table, relance avec « make page nom=validations modele=Piece » ; "
            "pour une nouvelle table, avec « make page nom=validations classe=<AutreNom> » (un "
            "singulier qui n'est pas déjà pris)",
        )  # fmt: skip
        fini = self.page("validations", "--modele", "Piece")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        (self.app / "app/modeles/references.py").write_text(
            '"""États."""\n\nfrom enum import StrEnum\n\nfrom socle.base import ModeleCommun\n\n\n'
            'class Etat(StrEnum):\n    OUVERT = "ouvert"\n\n\n'
            'class Registre(ModeleCommun):\n    __tablename__ = "registres"\n\n'
            '    class Ligne:\n        pass\n',
            encoding="utf-8",
        )
        for nom, classe in (("etats", "Etat"), ("lignes", "Ligne")):
            with self.subTest(classe=classe):
                avant = self.instantane()
                fini = self.page(nom)
                self.assertEqual(fini.returncode, 1, fini.stdout)
                self.assertIn(
                    f"« {classe} » est déjà pris dans app/modeles/references.py, rien n'est "
                    f"écrit : relance avec « make page nom={nom} classe=<AutreNom> »",
                    fini.stderr,
                )
                self.assertNotIn("modele=", fini.stderr)
                self.assertEqual(self.instantane(), avant)

    def test_raison_du_refus_de_classe(self) -> None:
        """Make page nom=services devine Service, le nom de la dépendance de
        chaque page. Le refus le dit et propose deux classes, que make page accepte ; chaque nom
        refusé donne sa vraie raison (nom importé et son module, nom de Python, forme). Une classe
        donnée par classe= (pas devinée) ne reçoit que la forme, sans classes proposées."""
        for arguments, attendu in (
            (("services",),
             "nom de classe « Service » refusé : il est réservé, c'est le nom de la dépendance que "
             "déclare chaque page (Service = Annotated[…, Depends(fabriquer_service)]). Relance "
             "avec « make page nom=services classe=Pole » ou « make page nom=services "
             "classe=Departement » (ou un autre nom au singulier)"),
            (("pages",),
             "nom de classe « Page » refusé : il est réservé, le code que make page produit "
             "importe déjà ce nom (de socle.objets). Relance avec « make page nom=pages "
             "classe=Feuillet »"),
            (("factures", "--classe", "Page"),
             "nom de classe « Page » refusé : il est réservé, le code que make page produit "
             "importe déjà ce nom (de socle.objets). Relance avec « make page nom=factures "
             "classe=<NomAuSingulier> »\n"),
            (("reunions", "--classe", "Session"),
             "« Session » refusé : il est réservé, le code que make page produit importe déjà ce "
             "nom (de sqlalchemy.orm). Relance avec « make page nom=reunions "
             "classe=<NomAuSingulier> »"),
            (("exceptions",),
             "nom de classe « Exception » refusé : c'est un nom de Python. Relance avec « make "
             "page nom=exceptions classe=<NomAuSingulier> »"),
            (("notes", "--classe", "None"),
             "nom de classe « None » refusé : c'est un nom de Python"),
            (("notes", "--classe", "Pièce"),
             "nom de classe « Pièce » refusé : il faut une majuscule au début, puis des lettres "
             "sans accent et des chiffres, 24 caractères au plus"),
        ):  # fmt: skip
            with self.subTest(arguments=arguments):
                self.refus_sans_ecriture(*arguments, attendu=attendu)
        for nom, classe in (("services", "Pole"), ("unites", "Departement")):
            with self.subTest(classe=classe):
                fini = self.page(nom, "--classe", classe)
                self.assertEqual(fini.returncode, 0, fini.stderr)

    def test_classes_prises_et_proposees(self) -> None:
        """Les noms de CLASSES_PRISES sont exactement ceux que le code d'une page complète importe
        (du module que dit le refus), plus la dépendance Service qu'il définit : la raison donnée
        est vraie, et rien n'est refusé sans cause. Chaque classe proposée à la place est admise."""
        self.assertEqual(self.page("factures").returncode, 0)
        importes: dict[str, str] = {}
        for chemin in nouvelle_page.chemins_de("complete", "factures"):
            if chemin.endswith(".py"):
                arbre = ast.parse((self.app / chemin).read_text(encoding="utf-8"))
                for noeud in ast.walk(arbre):
                    if isinstance(noeud, ast.ImportFrom) and noeud.module:
                        for alias in noeud.names:
                            if nouvelle_page.MOTIF_CLASSE.fullmatch(alias.name) and not (
                                noeud.module.startswith("app.")
                            ):
                                importes[alias.name] = noeud.module
        pages = (self.app / "app/pages/factures.py").read_text(encoding="utf-8")
        self.assertIn(f"\n{nouvelle_page.DEPENDANCE} = Annotated[", pages)
        self.assertEqual(
            dict(nouvelle_page.CLASSES_PRISES),
            {**importes, nouvelle_page.DEPENDANCE: ""},
        )
        for prise, proposees in nouvelle_page.AUTRES_CLASSES.items():
            self.assertIn(prise, nouvelle_page.CLASSES_PRISES)
            for proposee in proposees:
                with self.subTest(proposee=proposee):
                    self.assertIsNone(nouvelle_page._raison_du_refus(proposee, prises=True))

    # --- Page sur une table qui existe, page sans table ----

    def ajoutes_et_changes(self, *arguments: str) -> tuple[list[str], list[str], str]:
        """make page `arguments` (code 0) : (fichiers ajoutés, fichiers changés, sortie)."""
        avant = self.instantane()
        fini = self.page(*arguments)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        apres = self.instantane()
        changes = sorted(c for c in avant if c in apres and avant[c] != apres[c])
        return sorted(set(apres) - set(avant)), changes, fini.stdout

    def morts(self, ajoutes: list[str]) -> list[str]:
        """Feuilles de style et composants ajoutés qu'aucun gabarit de page ajouté n'emploie."""
        gabarits = "".join(
            (self.app / chemin).read_text(encoding="utf-8")
            for chemin in ajoutes
            if chemin.startswith("app/templates/pages/")
        )
        morts = []
        for chemin in ajoutes:
            if chemin.startswith("app/static/"):
                emploi = f"statique('{chemin.removeprefix('app/static/')}')"
            elif chemin.startswith("app/templates/composants/"):
                emploi = f'"{chemin.removeprefix("app/templates/")}"'
            else:
                continue
            if emploi not in gabarits:
                morts.append(chemin)
        return morts

    def test_page_sur_un_modele_existant(self) -> None:
        """Make page nom=validations modele=Note. Service, pages (liste, fiche),
        gabarits et tests sur le dépôt de Note ; ni modèle, ni formulaire, ni dépôt, ni
        migration, ni données fictives : rien à supprimer à la main. Ni
        composant, ni feuille de style en double : la page reprend la feuille de la table
        (css/notes.css) ; une table sans feuille (Archive) reçoit la sienne, employée par ses
        gabarits. Seul app/principal.py est complété. Relance : rien ne change. socle_check, sous
        70 % des seuils : aucun constat bloquant."""
        self.assertEqual(self.page("notes").returncode, 0)
        ajoutes, changes, sortie = self.ajoutes_et_changes("validations", "--modele", "Note")
        sans_feuille = [
            chemin
            for chemin in nouvelle_page.chemins_de("modele", "validations")
            if chemin != "app/static/css/validations.css"
        ]
        self.assertEqual(ajoutes, sorted(sans_feuille))
        self.assertEqual(self.morts(ajoutes), [])
        self.assertFalse([c for c in ajoutes if "/composants/" in c or c.endswith(".css")])
        for vue in ("liste", "fiche"):
            gabarit = (self.app / f"app/templates/pages/validations/{vue}.html").read_text("utf-8")
            self.assertIn("{{ statique('css/notes.css') }}", gabarit)
            self.assertIn(f'class="notes-{"tableau" if vue == "liste" else "fiche"}"', gabarit)
            self.assertNotIn('"composants/', gabarit)
            self.assertNotIn("validations-", gabarit)
        self.assertEqual(changes, [nouvelle_page.PRINCIPAL])
        for dossier in ("modeles", "depots", "formulaires", "migrations", "donnees_fictives"):
            self.assertFalse([c for c in ajoutes if f"/{dossier}/" in f"/{c}"], dossier)
        service = (self.app / "app/services/validations.py").read_text(encoding="utf-8")
        self.assertIn(
            "from app.depots.notes import DepotNotes\nfrom app.modeles.notes import Note\n", service
        )
        self.assertIn("    def __init__(self, depot: DepotNotes) -> None:\n", service)
        fiche = (self.app / "app/templates/pages/validations/fiche.html").read_text("utf-8")
        self.assertIn("Saisie par {{ ligne.proprietaire }}", fiche)
        tests = (self.app / "tests/services/test_validations.py").read_text(encoding="utf-8")
        self.assertIn("def test_fiche_d_autrui_introuvable", tests)
        self.assertIn("Inscrite dans :\n  app/principal.py\nReste à faire :\n", sortie)
        self.assertIn("pas de migration : la table existe", sortie)
        self.assertNotIn("make migration", sortie)
        resultat = socle_check(self.referentiel_avec_marge(), self.app)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])
        inscrit = self.instantane()
        fini = self.page("validations", "--modele", "Note")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("« validations » déjà générée", fini.stdout)
        self.assertIn("Déjà inscrite dans app/principal.py.", fini.stdout)
        self.assertEqual(self.instantane(), inscrit)
        (self.app / "app/modeles/archives.py").write_text(
            '"""Archives."""\n\nfrom socle.base import ModeleCommun\n\n\n'
            'class Archive(ModeleCommun):\n    __tablename__ = "archives"\n',
            encoding="utf-8",
        )
        (self.app / "app/depots/archives.py").write_text(
            '"""Archives."""\n\nfrom app.modeles.archives import Archive\n'
            "from socle.objets import Depot\n\n\nclass DepotArchives(Depot[Archive]):\n"
            "    modele = Archive\n",
            encoding="utf-8",
        )
        ajoutes, _, _ = self.ajoutes_et_changes("registres", "--modele", "Archive")
        self.assertEqual(ajoutes, sorted(nouvelle_page.chemins_de("modele", "registres")))
        self.assertEqual(self.morts(ajoutes), [])
        self.assertIn(
            "{{ statique('css/registres.css') }}",
            (self.app / "app/templates/pages/registres/liste.html").read_text(encoding="utf-8"),
        )
        self.assertFalse((self.app / "app/templates/composants/registres.html").exists())

    def test_page_sur_un_modele_avec_voir_tout(self) -> None:
        """modele= sur un dépôt qui a un voir_tout : la page lit tout pour ces rôles. « Reste à
        faire » et la docstring du service le disent, et un test de périmètre par rôle (nom de
        rôle à tiret compris) échoue tant que le rôle n'est pas tranché. voir_tout qui n'est pas
        écrit en clair : lu dans une constante du module (ou importée de app/) ; sinon, un test qui
        échoue toujours. Rôle de 31 caractères : lignes à la largeur. Sans voir_tout : rien."""
        self.assertEqual(self.page("notes").returncode, 0)
        depot = self.app / "app/depots/notes.py"
        texte = depot.read_text(encoding="utf-8")
        self.assertNotIn("    voir_tout =", texte)
        _, _, sortie = self.ajoutes_et_changes("syntheses", "--modele", "Note")
        self.assertNotIn("voir_tout", sortie)
        sans = (self.app / "tests/services/test_syntheses.py").read_text(encoding="utf-8")
        self.assertNotIn("test_perimetre_du_role", sans)
        self.assertNotIn("voir_tout", (self.app / "app/services/syntheses.py").read_text("utf-8"))
        entete = "class DepotNotes(Depot[Note]):\n    modele = Note\n"
        self.assertIn(entete, texte)
        long = "chef-de-service-regional-du-nord"[:31]
        roles = f'    voir_tout = ("chef", "direction-generale", "{long}")\n'
        depot.write_text(texte.replace(entete, entete + roles), encoding="utf-8")
        _, _, sortie = self.ajoutes_et_changes("validations", "--modele", "Note")
        self.assertIn(
            "1. le dépôt de Note donne toutes les lignes à chef, direction-generale, "
            f"{long} (voir_tout)",
            sortie,
        )
        service = (self.app / "app/services/validations.py").read_text(encoding="utf-8")
        self.assertIn(
            "Le dépôt DepotNotes donne toutes les lignes à chef, direction-generale", service
        )
        tests = (self.app / "tests/services/test_validations.py").read_text(encoding="utf-8")
        for role in ("chef", "direction-generale", long):
            fonction = f"test_perimetre_du_role_{role.replace('-', '_')}"
            self.assertIn(f"def {fonction}(session: Session) -> None:", tests)
            self.assertIn(f'    role = "{role}"\n', tests)
        self.assertEqual(tests.count("def _voit("), 1)
        self.assertIn("if any(ligne.id == ident for ligne in lecteur.page(1).elements):", tests)
        largeur = nouvelle_page.largeur_ruff(self.app)
        for chemin in ("app/services/validations.py", "tests/services/test_validations.py"):
            lignes = (self.app / chemin).read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(max(len(ligne) for ligne in lignes), largeur, chemin)
        resultat = socle_check(self.referentiel_avec_marge(), self.app)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])
        constante = texte.replace(entete, entete + "    voir_tout = VALIDEURS\n").replace(
            "PAR_PAGE = 20\n", 'PAR_PAGE = 20\nVALIDEURS = ("valideur", "compta")\n'
        )
        depot.write_text(constante, encoding="utf-8")
        _, _, sortie = self.ajoutes_et_changes("suivis", "--modele", "Note")
        self.assertIn("toutes les lignes à valideur, compta (voir_tout)", sortie)
        suivis = (self.app / "tests/services/test_suivis.py").read_text(encoding="utf-8")
        self.assertIn("def test_perimetre_du_role_valideur(", suivis)
        depot.write_text(
            texte.replace(entete, entete + "    voir_tout = tuple(sorted(ROLES))\n"),
            encoding="utf-8",
        )
        _, _, sortie = self.ajoutes_et_changes("controles", "--modele", "Note")
        self.assertIn("toutes les lignes aux rôles de son voir_tout (voir_tout)", sortie)
        controles = (self.app / "tests/services/test_controles.py").read_text(encoding="utf-8")
        self.assertNotIn("test_perimetre_du_role", controles)
        self.assertIn("def test_perimetre_des_roles_de_voir_tout() -> None:", controles)

    def test_page_sur_un_modele_refus(self) -> None:
        """modele= : classe absente, classe qui n'est pas une table, table sans dépôt, nom de
        classe mal formé, options qui ne vont pas ensemble : code 1, rien n'est écrit, et le
        message dit la forme admise."""
        self.assertEqual(self.page("notes").returncode, 0)
        (self.app / "app/modeles/etats.py").write_text(
            '"""États."""\n\nfrom enum import StrEnum\n\n\nclass Etat(StrEnum):\n'
            '    OUVERT = "ouvert"\n',
            encoding="utf-8",
        )
        (self.app / "app/modeles/archives.py").write_text(
            '"""Archives."""\n\nfrom socle.base import ModeleCommun\n\n\n'
            'class Archive(ModeleCommun):\n    __tablename__ = "archives"\n',
            encoding="utf-8",
        )
        for arguments, attendu in (
            (("validations", "--modele", "Inconnue"),
             "modele=Inconnue : aucune classe « Inconnue » dans app/modeles/, rien n'est écrit. "
             "modele= prend le nom d'une table qui existe"),
            (("validations", "--modele", "Etat"),
             "« Etat » (app/modeles/etats.py) n'est pas une table, rien n'est écrit ; modele= "
             "prend une classe qui hérite de ModeleProprietaire ou de ModeleCommun"),
            (("validations", "--modele", "Archive"),
             "modele=Archive : aucun dépôt de Archive dans app/depots/"),
            (("validations", "--modele", "note"), "modele=note : nom de classe refusé"),
            (("validations", "--modele", "Note", "--classe", "Note"),
             "classe= et modele= ne vont pas ensemble"),
            (("validations", "--modele", "Note", "--sans-table", "1"),
             "sans_table=1 ne prend ni classe= ni modele="),
        ):  # fmt: skip
            with self.subTest(arguments=arguments):
                self.refus_sans_ecriture(*arguments, attendu=attendu)

    def test_page_sur_une_classe_au_nom_pris(self) -> None:
        """modele= sur une table dont la classe porte un nom refusé pour une page complète :
        Service (la dépendance des pages) passe, car le code d'une page sur une table n'importe
        jamais la classe là où Service est défini ; Page (importé par le service, de
        socle.objets) est refusé avant toute écriture, avec la vraie raison et le remède."""
        for module, classe, table in (("equipes", "Service", "equipes"),
                                      ("feuillets", "Page", "feuillets")):  # fmt: skip
            (self.app / f"app/modeles/{module}.py").write_text(
                f'"""Modèle."""\n\nfrom socle.base import ModeleCommun\n\n\n'
                f'class {classe}(ModeleCommun):\n    __tablename__ = "{table}"\n',
                encoding="utf-8",
            )
            (self.app / f"app/depots/{module}.py").write_text(
                f'"""Dépôt."""\n\nfrom app.modeles.{module} import {classe}\n'
                f"from socle.objets import Depot\n\n\nclass Depot{classe}(Depot[{classe}]):\n"
                f"    modele = {classe}\n",
                encoding="utf-8",
            )
        fini = self.page("affectations", "--modele", "Service")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.refus_sans_ecriture(
            "lectures", "--modele", "Page",
            attendu="« Page » est déjà pris dans app/services/lectures.py, rien n'est écrit : make "
            "page ne fait pas de page sur une table dont la classe s'appelle Page ; renomme la "
            "classe du modèle (le nom de sa table ne change pas), puis relance",
        )  # fmt: skip
        resultat = socle_check(self.referentiel(), self.app)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])

    def test_pages_sur_les_modeles_du_temoin(self) -> None:
        """Témoin : une page sur Demande (dépôt avec voir_tout) et une sur Budget (objet commun :
        ses tests vérifient que tous voient les mêmes lignes, la fiche ne montre pas cree_par) ;
        socle_check sans constat bloquant."""
        temoin = self.dossier / "temoin"
        fini = lancer(
            SCRIPTS / "assembler.py", "--sortie", temoin, "--nom", "temoin",
            "--surcouche", RACINE / "temoins/python",
        )  # fmt: skip
        self.assertEqual(fini.returncode, 0, fini.stderr)
        for nom, modele, depot, feuille in (
            ("suivis", "Demande", "DepotDemandes", "demandes"),
            ("plafonds", "Budget", "DepotBudgets", "budgets"),
        ):
            with self.subTest(modele=modele):
                fini = lancer(temoin / "scripts/nouvelle_page.py", nom, "--modele", modele,
                              cwd=temoin)  # fmt: skip
                self.assertEqual(fini.returncode, 0, fini.stderr)
                service = (temoin / f"app/services/{nom}.py").read_text(encoding="utf-8")
                self.assertIn(f"    def __init__(self, depot: {depot}) -> None:\n", service)
                liste = (temoin / f"app/templates/pages/{nom}/liste.html").read_text("utf-8")
                self.assertIn(f"{{{{ statique('css/{feuille}.css') }}}}", liste)
                self.assertFalse((temoin / f"app/static/css/{nom}.css").exists())
                self.assertFalse((temoin / f"app/templates/composants/{nom}.html").exists())
        commun = (temoin / "tests/services/test_plafonds.py").read_text(encoding="utf-8")
        self.assertIn("def test_tout_le_monde_voit_les_memes_lignes", commun)
        self.assertNotIn("proprietaire", commun)
        fiche = (temoin / "app/templates/pages/plafonds/fiche.html").read_text(encoding="utf-8")
        self.assertIn("<p>Saisie le {{ ligne.cree_le | date_fr }}</p>", fiche)
        self.assertNotIn("cree_par", fiche)
        resultat = socle_check(self.referentiel(), temoin)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])

    def test_page_sans_table(self) -> None:
        """Make page nom=syntheses sans_table=1. Service, page, gabarit, CSS
        et tests ; ni modèle, ni formulaire, ni dépôt, ni composant ; seul app/principal.py est
        complété. Un nom dont le singulier serait pris (pages : Page) est admis : aucune classe
        n'est créée. sans_table=0 : erreur d'usage (code 2), rien n'est écrit."""
        ajoutes, changes, sortie = self.ajoutes_et_changes("syntheses", "--sans-table", "1")
        self.assertEqual(
            ajoutes, sorted([*nouvelle_page.chemins_de("sans_table", "syntheses"),
                             *nouvelle_page.PAQUETS]),
        )  # fmt: skip
        self.assertEqual(changes, [nouvelle_page.PRINCIPAL])
        self.assertIn("Resume et resume() dans app/services/syntheses.py", sortie)
        self.assertNotIn("make migration", sortie)
        self.assertEqual(self.page("pages", "--sans-table", "1").returncode, 0)
        resultat = socle_check(self.referentiel_avec_marge(), self.app)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])
        avant = self.instantane()
        fini = self.page("tableaux", "--sans-table", "0")
        self.assertEqual(fini.returncode, 2, fini.stdout)
        self.assertIn("sans_table=0 : seule la valeur 1 est admise", fini.stderr)
        self.assertEqual(self.instantane(), avant)

    def test_reprise_des_autres_sortes(self) -> None:
        """Arrêt brutal d'une page modele= puis d'une page sans_table=1 : le journal nomme la
        sorte (modele, sans_table ; aucune classe), une autre page est refusée avec la commande
        exacte et ce qu'il faut retirer (app/principal.py seulement) ; la même commande termine
        la page, comme une génération d'un seul coup."""
        self.assertEqual(self.page("notes").returncode, 0)
        vierge = self.dossier / "vierge"
        shutil.copytree(self.app, vierge, symlinks=True)
        for arguments, commande, journal in (
            (("validations", "--modele", "Note"), "make page nom=validations modele=Note",
             {"nom": "validations", "classe": None, "modele": "Note", "sans_table": False}),
            (("syntheses", "--sans-table", "1"), "make page nom=syntheses sans_table=1",
             {"nom": "syntheses", "classe": None, "modele": None, "sans_table": True}),
        ):  # fmt: skip
            with self.subTest(commande=commande):
                reference = self.reference(*arguments)
                app = self.dossier / f"arret-{arguments[0]}"
                shutil.copytree(vierge, app, symlinks=True)
                fini = self.piloter(app, "replace", 3, "arret", *arguments)
                self.assertEqual(fini.returncode, 9, fini.stderr)
                lu = json.loads((app / ".page-en-cours/journal.json").read_text(encoding="utf-8"))
                self.assertEqual(lu.pop("copies")[:7], "copies-")
                self.assertEqual(lu, {"version": 2, **journal})
                autre = lancer(app / "scripts/nouvelle_page.py", "clients", cwd=app)
                self.assertEqual(autre.returncode, 1, autre.stdout)
                arrete = f"« {commande} » a été arrêté en cours d'écriture"
                self.assertIn(arrete, autre.stderr)
                self.assertIn(") et ce qui la nomme dans app/principal.py\n", autre.stderr)
                autre = lancer(app / "scripts/nouvelle_page.py", arguments[0], cwd=app)
                self.assertEqual(autre.returncode, 1, autre.stdout)
                self.assertIn(f"« {commande} » a été arrêté", autre.stderr)
                fini = lancer(app / "scripts/nouvelle_page.py", *arguments, cwd=app)
                self.assertEqual(fini.returncode, 0, fini.stderr)
                self.assertIn(f"Reprise de « {commande} »", fini.stdout)
                self.assertEqual(self.arbre(app), reference)

    def test_largeur_du_code_produit(self) -> None:
        """Chaque sorte de page avec les noms les plus longs admis (ressource et classe de 24
        caractères, module de 40, dépôt de 48) : aucune ligne produite au-delà de 100
        caractères (E501 de ruff, S20 des gabarits). Avec SOCLE_RUFF, le vrai ruff."""
        classe, module, depot = "C" + "x" * 23, "m" * 40, "D" + "x" * 47
        (self.app / f"app/modeles/{module}.py").write_text(
            f'"""Modèle."""\n\nfrom socle.base import ModeleProprietaire\n\n\n'
            f'class {classe}(ModeleProprietaire):\n    __tablename__ = "longs"\n',
            encoding="utf-8",
        )
        (self.app / f"app/depots/{module}.py").write_text(
            f'"""Dépôt."""\n\nfrom app.modeles.{module} import {classe}\n'
            f"from socle.objets import Depot\n\n\nclass {depot}(Depot[{classe}]):\n"
            f"    modele = {classe}\n",
            encoding="utf-8",
        )
        # Page sur la table du module de 40 caractères sans feuille de style (feuille propre),
        # puis avec la sienne (reprise : classes et lien au nom du module).
        noms = ("a" * 24, "b" * 24, "c" * 24, "d" * 24)
        for arguments in ((noms[0], "--classe", "Y" * 24), (noms[1], "--modele", classe),
                          (noms[2], "--sans-table", "1"),
                          (noms[3], "--modele", classe)):  # fmt: skip
            if arguments[0] == noms[3]:
                (self.app / f"app/static/css/{module}.css").write_text("", encoding="utf-8")
            ajoutes, _, _ = self.ajoutes_et_changes(*arguments)
            self.assertEqual(self.morts(ajoutes), [], arguments)
        produits = [c for c in self.app.rglob("*") if c.is_file() and any(n in c.name or
                    n in c.parent.name for n in noms)]  # fmt: skip
        self.assertEqual(len(produits), 12 + 7 + 6 + 6)
        self.assertIn(
            f"{{{{ statique('css/{module}.css') }}}}",
            (self.app / f"app/templates/pages/{noms[3]}/liste.html").read_text(encoding="utf-8"),
        )
        for chemin in [*produits, self.app / nouvelle_page.PRINCIPAL]:
            for numero, ligne in enumerate(chemin.read_text(encoding="utf-8").splitlines(), 1):
                self.assertLessEqual(len(ligne), 100, f"{chemin.name}:{numero} : {ligne}")
        if ruff := os.environ.get("SOCLE_RUFF"):
            configuration = self.app / nouvelle_page.RUFF
            python = [str(c.relative_to(self.app)) for c in produits if c.suffix == ".py"]
            for commande in (["check", "--ignore-noqa"], ["format", "--check"]):
                fini = subprocess.run(
                    [ruff, *commande, "--config", str(configuration), "--no-cache", *python,
                     nouvelle_page.PRINCIPAL],
                    capture_output=True, text=True, check=False, cwd=self.app, timeout=300,
                )  # fmt: skip
                self.assertEqual(fini.returncode, 0, fini.stdout[-3000:] + fini.stderr)

    def test_verrou(self) -> None:
        """Le verrou tenu par un autre make page (ici une autre ouverture du dossier) : refus
        avant toute lecture ; rendu à la sortie, même après un refus."""
        descripteur = os.open(self.app, os.O_RDONLY)
        self.addCleanup(os.close, descripteur)
        fcntl.flock(descripteur, fcntl.LOCK_EX | fcntl.LOCK_NB)
        avant = self.instantane()
        with self.assertRaisesRegex(ValueError, "un autre make page tourne dans cette app"):
            nouvelle_page.generer(self.app, "factures")
        self.assertEqual(self.instantane(), avant)
        fcntl.flock(descripteur, fcntl.LOCK_UN)
        # Refus pris sous le verrou (journal d'une autre page) : le verrou est rendu.
        en_cours = self.app / nouvelle_page.EN_COURS
        en_cours.mkdir()
        (en_cours / "journal.json").write_text(
            '{"version": 1, "nom": "clients", "classe": "Client"}', encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "« make page nom=clients » a été arrêté"):
            nouvelle_page.generer(self.app, "factures")
        fcntl.flock(descripteur, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(descripteur, fcntl.LOCK_UN)
        # Pas de verrou possible (système de fichiers, sandbox) : make page n'est pas empêché.
        with mock.patch.object(fcntl, "flock", side_effect=OSError(errno.ENOLCK, "sans verrou")):
            with nouvelle_page.verrou(self.app):
                pass

    def test_fichier_apparu_ou_change(self) -> None:
        """Un fichier apparu à la place d'un nouveau fichier juste avant sa
        pose n'est jamais écrasé ; un fichier complété changé depuis sa lecture n'est pas
        remplacé. Code 2, ce qui a été écrit est retiré, l'écriture concurrente reste intacte."""
        vierge = self.dossier / "vierge"
        shutil.copytree(self.app, vierge, symlinks=True)
        for cible, bilan in (
            ("app/static/css/factures.css", "fichier apparu pendant l'écriture"),
            ("tests/services/__init__.py", "fichier apparu pendant l'écriture"),
            (nouvelle_page.PRINCIPAL, "fichier changé pendant l'écriture"),
            (nouvelle_page.DONNEES, "fichier changé pendant l'écriture"),
        ):
            with self.subTest(cible=cible):
                app = self.dossier / f"course-{len(list(self.dossier.iterdir()))}"
                shutil.copytree(vierge, app, symlinks=True)
                attendu = self.arbre(app)
                attendu[cible] = (attendu.get(cible) or b"") + self.ECRIT_PENDANT
                # Un dossier créé par make page, où l'autre programme a écrit, reste.
                for parent in Path(cible).parents[:-1]:
                    attendu.setdefault(parent.as_posix(), None)
                attendu = dict(sorted(attendu.items()))
                fini = lancer(self.pilote_course(), app, "ecrire", cible, "factures",
                              cwd=self.dossier)  # fmt: skip
                self.assertEqual(fini.returncode, 2, fini.stdout + fini.stderr)
                self.assertNotIn("Traceback", fini.stderr)
                self.assertIn(f"écriture interrompue ({bilan} : {cible}) : ce qu'elle avait écrit "
                              "est retiré. Un autre programme écrivait", fini.stderr)  # fmt: skip
                self.assertEqual(self.arbre(app), attendu)

    def test_droits_gardes(self) -> None:
        """Un fichier complété garde ses droits, après une génération
        réussie comme après une annulation (panne au dernier renommage). Les droits choisis ont
        un bit d'exécution : jamais ceux d'un fichier créé, quel que soit le umask."""
        droits = {nouvelle_page.MODELES: 0o700, nouvelle_page.PRINCIPAL: 0o740,
                  nouvelle_page.DONNEES: 0o750}  # fmt: skip
        for relatif, mode in droits.items():
            (self.app / relatif).chmod(mode)
        vierge = self.dossier / "vierge"
        shutil.copytree(self.app, vierge, symlinks=True)

        def lus(app: Path) -> dict[str, int]:
            return {relatif: stat.S_IMODE((app / relatif).stat().st_mode) for relatif in droits}

        fini = self.page("factures")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual(lus(self.app), droits)
        # 13 nouveaux fichiers, puis 3 inscriptions (le journal est créé, pas renommé) : le 16e
        # est le dernier (generer.py) ; app/modeles/__init__.py et app/principal.py sont alors
        # rétablis.
        avant = self.arbre(vierge)
        fini = self.piloter(vierge, "replace", 16, "erreur", "factures")
        self.assertEqual(fini.returncode, 2, fini.stdout + fini.stderr)
        self.assertIn("ce qu'elle avait écrit est retiré", fini.stderr)
        self.assertEqual(self.arbre(vierge), avant)
        self.assertEqual(lus(vierge), droits)

    def test_journal_et_renommages_sur_le_disque(self) -> None:
        """Le journal (créé, jamais écrit par-dessus un autre) et ses dossiers sont écrits
        jusqu'au disque avant le premier renommage dans l'app ; les copies sont dans un dossier
        propre à ce lancement ; les dossiers touchés sont écrits avant que le journal soit
        retiré."""
        evenements: list[tuple[str, str]] = []
        vrai_replace, vrai_durable = os.replace, nouvelle_page._durable
        vraie_ecriture = nouvelle_page._ecrire_sur_disque

        def renommer(source: str | os.PathLike[str], cible: str | os.PathLike[str]) -> None:
            evenements.append(("replace", Path(cible).relative_to(self.app).as_posix()))
            vrai_replace(source, cible)

        def durable(dossier: Path) -> None:
            evenements.append(("durable", dossier.relative_to(self.app).as_posix()))
            vrai_durable(dossier)

        def ecrire(chemin: Path, texte: str) -> None:
            evenements.append(("ecrit", chemin.relative_to(self.app).as_posix()))
            vraie_ecriture(chemin, texte)

        with mock.patch.object(nouvelle_page.os, "replace", renommer), \
                mock.patch.object(nouvelle_page, "_durable", durable), \
                mock.patch.object(nouvelle_page, "_ecrire_sur_disque", ecrire):  # fmt: skip
            nouvelle_page.generer(self.app, "factures")
        journal = evenements.index(("ecrit", ".page-en-cours/journal.json"))
        copies = {Path(chemin).parent.as_posix() for quoi, chemin in evenements[:journal]}
        self.assertEqual(len(copies), 1, copies)
        dossier = copies.pop()
        self.assertRegex(dossier, r"\.page-en-cours/copies-\w+")
        self.assertNotIn("replace", [quoi for quoi, _ in evenements[:journal]])
        self.assertEqual(
            evenements[journal + 1 : journal + 4],
            [("durable", dossier), ("durable", ".page-en-cours"), ("durable", ".")],
        )
        dernier = max(i for i, (quoi, _) in enumerate(evenements) if quoi == "replace")
        apres = {chemin for quoi, chemin in evenements[dernier + 1 :] if quoi == "durable"}
        for dossier in ("app/templates/pages/factures", "app/templates/pages", "app/templates",
                        "app/static/css", "app", "tests/services", "tests", "."):  # fmt: skip
            self.assertIn(dossier, apres)
        self.assertFalse((self.app / nouvelle_page.EN_COURS).exists())
        nouvelle_page._durable(self.app)  # un vrai dossier : aucune erreur
        nouvelle_page._durable(self.app / "absent")  # au mieux : rien

    def test_reprise_apres_erreur_d_ecriture(self) -> None:
        """Le scénario du restant : app/static/css non inscriptible (comme un disque plein). Code 2
        sans trace, l'app reste telle qu'avant (fichiers et dossiers) ; la relance, une fois la
        cause corrigée, donne exactement l'app d'une génération faite d'un seul coup."""
        if os.geteuid() == 0:
            self.skipTest("root écrit dans un dossier sans droit d'écriture")
        reference = self.reference("factures")
        css = self.app / "app/static/css"
        avant = self.arbre(self.app)
        css.chmod(0o555)
        self.addCleanup(css.chmod, 0o755)
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 2, fini.stdout)
        self.assertNotIn("Traceback", fini.stderr)
        self.assertIn("écriture interrompue (", fini.stderr)
        self.assertIn(
            " : app/static/css/factures.css) : ce qu'elle avait écrit est retiré", fini.stderr
        )
        self.assertEqual(self.arbre(self.app), avant)
        css.chmod(0o755)
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual(self.arbre(self.app), reference)

    def test_panne_pendant_l_ecriture(self) -> None:
        """Disque plein à chaque étape (copies, journal, renommages, inscriptions) : code 2, tout
        est retiré, rien n'est laissé (pas même .page-en-cours) ; la relance termine."""
        reference = self.reference("factures")
        vierge = self.dossier / "vierge"
        shutil.copytree(self.app, vierge, symlinks=True)
        # 13 copies (12 fichiers et tests/services/__init__.py) et 3 inscriptions, puis le
        # journal (créé : 17e fsync) ; os.replace : 16 renommages.
        for fonction, rang, bilan in (
            ("fsync", 1, "l'app n'a pas été touchée"),
            ("fsync", 16, "l'app n'a pas été touchée"),
            ("fsync", 17, "l'app n'a pas été touchée"),  # journal
            ("replace", 1, "ce qu'elle avait écrit est retiré"),
            ("replace", 8, "ce qu'elle avait écrit est retiré"),
            ("replace", 14, "ce qu'elle avait écrit est retiré"),  # app/modeles/__init__.py
            ("replace", 16, "ce qu'elle avait écrit est retiré"),  # generer.py
        ):
            with self.subTest(fonction=fonction, rang=rang):
                app = self.dossier / f"panne-{fonction}-{rang}"
                shutil.copytree(vierge, app, symlinks=True)
                avant = self.arbre(app)
                fini = self.piloter(app, fonction, rang, "erreur", "factures")
                self.assertEqual(fini.returncode, 2, fini.stdout + fini.stderr)
                self.assertNotIn("Traceback", fini.stderr)
                self.assertIn("disque plein (simulé)", fini.stderr)
                self.assertIn(bilan, fini.stderr)
                self.assertEqual(self.arbre(app), avant)
                fini = lancer(app / "scripts/nouvelle_page.py", "factures", cwd=app)
                self.assertEqual(fini.returncode, 0, fini.stderr)
                self.assertEqual(self.arbre(app), reference)
                shutil.rmtree(app)

    def test_arret_brutal(self) -> None:
        """Processus tué net à chaque étape : la relance de la même commande termine le travail
        (l'app est alors celle d'une génération d'un seul coup) ; avant le journal, l'app n'est
        pas touchée et une autre page passe ; après, une autre page est refusée, avec la commande
        qui termine la première."""
        reference = self.reference("factures", "--classe", "Piece")
        vierge = self.dossier / "vierge"
        shutil.copytree(self.app, vierge, symlinks=True)
        # fsync n° 16 : dernière copie, avant le journal ; os.replace : 16 renommages.
        for fonction, rang in (("fsync", 16), *(("replace", r) for r in (1, 5, 13, 14, 15, 16))):
            with self.subTest(fonction=fonction, rang=rang):
                app = self.dossier / f"arret-{fonction}-{rang}"
                shutil.copytree(vierge, app, symlinks=True)
                avant = self.arbre(app)
                fini = self.piloter(app, fonction, rang, "arret", "factures", "--classe", "Piece")
                self.assertEqual(fini.returncode, 9, fini.stderr)
                self.assertTrue((app / nouvelle_page.EN_COURS).is_dir())
                if fonction == "fsync":  # arrêté avant le journal : l'app n'a pas été touchée
                    self.assertFalse((app / nouvelle_page.EN_COURS / "journal.json").exists())
                    self.assertEqual(
                        {k: v for k, v in self.arbre(app).items() if not k.startswith(".page")},
                        avant,
                    )
                    autre = lancer(app / "scripts/nouvelle_page.py", "clients", cwd=app)
                    self.assertEqual(autre.returncode, 0, autre.stderr)
                    self.assertFalse((app / nouvelle_page.EN_COURS).exists())
                    shutil.rmtree(app)
                    continue
                # Une autre page attend que celle-ci soit terminée, et dit comment.
                arrete = self.arbre(app)
                autre = lancer(app / "scripts/nouvelle_page.py", "clients", cwd=app)
                self.assertEqual(autre.returncode, 1, autre.stdout)
                self.assertIn("« make page nom=factures classe=Piece » a été arrêté", autre.stderr)
                self.assertIn("relance-le d'abord, il termine le travail ou dit ce qui l'en "
                              "empêche ; puis relance celle-ci", autre.stderr)  # fmt: skip
                tranche = nouvelle_page.contenus_de(nouvelle_page.valeurs("factures", "Piece"))
                poses = sorted(relatif for relatif in tranche if (app / relatif).is_file())
                self.assertIn(
                    "Pour abandonner cette page-là, supprime le dossier .page-en-cours/"
                    + (f", ses fichiers déjà posés ({', '.join(poses)})" if poses else "")
                    + " et ce qui la nomme dans app/modeles/__init__.py, app/principal.py, "
                    "tests/donnees_fictives/generer.py",
                    autre.stderr,
                )
                self.assertEqual(self.arbre(app), arrete)
                # La même page sans la même classe : refus, avec la commande exacte.
                autre = lancer(app / "scripts/nouvelle_page.py", "factures", cwd=app)
                self.assertEqual(autre.returncode, 1, autre.stdout)
                self.assertIn("make page nom=factures classe=Piece", autre.stderr)
                fini = lancer(
                    app / "scripts/nouvelle_page.py", "factures", "--classe", "Piece", cwd=app
                )
                self.assertEqual(fini.returncode, 0, fini.stderr)
                self.assertIn("Reprise de « make page nom=factures classe=Piece »", fini.stdout)
                self.assertEqual(self.arbre(app), reference)
                shutil.rmtree(app)

    def test_annulation_impossible(self) -> None:
        """Panne pendant les renommages, puis annulation impossible : code 2, le journal reste et
        le message donne la commande ; relancée, elle termine le travail. Une panne pendant la
        reprise ne retire pas le journal hérité."""
        reference = self.reference("factures")
        fini = self.piloter(self.app, "replace", 8, "erreur", "factures", annulation="impossible")
        self.assertEqual(fini.returncode, 2, fini.stdout + fini.stderr)
        self.assertNotIn("Traceback", fini.stderr)
        self.assertIn("et son annulation aussi (annulation impossible (simulée)", fini.stderr)
        self.assertIn("relance « make page nom=factures », qui termine le travail", fini.stderr)
        self.assertTrue((self.app / nouvelle_page.EN_COURS / "journal.json").is_file())
        # Reprise elle-même en panne (annulée) : l'app reste où elle était, le journal aussi.
        def sans_copies() -> dict[str, bytes | None]:
            return {
                relatif: contenu for relatif, contenu in self.arbre(self.app).items()
                if not relatif.startswith(f"{nouvelle_page.EN_COURS}/{nouvelle_page.COPIES}")
            }  # fmt: skip

        partiel = sans_copies()
        fini = self.piloter(self.app, "replace", 3, "erreur", "factures")
        self.assertEqual(fini.returncode, 2, fini.stdout + fini.stderr)
        self.assertIn(
            "ce qu'elle avait écrit est retiré ; la page commencée avant l'arrêt reste où elle en "
            "était. Corrige la cause (place sur le disque, droits), puis relance la même commande",
            fini.stderr,
        )
        self.assertEqual(sans_copies(), partiel)
        # Panne pendant la préparation d'une reprise. L'app n'est pas
        # « intacte » (la page commencée y est) : le message le dit, le journal reste.
        for rang in (1, 4):
            with self.subTest(fsync=rang):
                fini = self.piloter(self.app, "fsync", rang, "erreur", "factures")
                self.assertEqual(fini.returncode, 2, fini.stdout + fini.stderr)
                self.assertNotIn("Traceback", fini.stderr)
                self.assertNotIn("n'a pas été touchée", fini.stderr)
                self.assertIn("écriture impossible ([Errno 28] disque plein (simulé)", fini.stderr)
                self.assertIn(
                    ") : rien de plus n'est écrit, la page commencée avant l'arrêt reste où elle "
                    "en était. Corrige la cause (place sur le disque, droits), puis relance la "
                    "même commande",
                    fini.stderr,
                )
                self.assertEqual(sans_copies(), partiel)
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("Reprise de « make page nom=factures »", fini.stdout)
        self.assertEqual(self.arbre(self.app), reference)

    def test_reprise_apres_retouche(self) -> None:
        """Arrêt brutal après 6 fichiers posés, puis le modèle est
        retouché. La relance de la même commande termine la page : elle garde la retouche et le
        dit. Si la retouche a renommé la classe que make page inscrit, le refus dit de lui rendre
        son nom (pas de --classe, que le journal refuserait) et comment abandonner la page."""
        reference = self.reference("factures", "--classe", "Piece")
        vierge = self.dossier / "vierge"
        shutil.copytree(self.app, vierge, symlinks=True)
        modele = "app/modeles/factures.py"
        fini = self.piloter(self.app, "replace", 7, "arret", "factures", "--classe", "Piece")
        self.assertEqual(fini.returncode, 9, fini.stderr)
        arrete = self.dossier / "arrete"
        shutil.copytree(self.app, arrete, symlinks=True)
        retouche = (reference[modele] or b"") + b"# retouche\n"
        (self.app / modele).write_bytes(retouche)
        fini = self.page("factures", "--classe", "Piece")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn("Reprise de « make page nom=factures classe=Piece »", fini.stdout)
        self.assertIn(f"Gardés tels quels (retouchés après l'arrêt) :\n  {modele}\n", fini.stdout)
        self.assertEqual(self.arbre(self.app), {**reference, modele: retouche})
        # La retouche renomme la classe inscrite : refus clair, rien n'est écrit.
        (arrete / modele).write_bytes((reference[modele] or b"").replace(b"Piece", b"Facture"))
        avant = self.instantane(arrete)
        fini = lancer(arrete / "scripts/nouvelle_page.py", "factures", "--classe", "Piece",
                      cwd=arrete)  # fmt: skip
        self.assertEqual(fini.returncode, 1, fini.stdout)
        self.assertIn(
            f"{modele} ne définit plus la classe Piece, que make page a commencé d'inscrire : "
            "redonne ce nom à la classe du modèle, puis relance la même commande. « make page "
            "nom=factures classe=Piece » avait été arrêté en cours d'écriture : une fois ce refus "
            "corrigé, la même commande termine la page. Pour l'abandonner (ou prendre un autre "
            "nom, une autre classe), supprime le dossier .page-en-cours/, ses fichiers déjà posés "
            "(",
            fini.stderr,
        )
        self.assertNotIn("--classe", fini.stderr)
        self.assertEqual(self.instantane(arrete), avant)
        # Sans journal (pas de reprise), la même retouche reste un refus : rien ne dit que ces
        # fichiers viennent de make page.
        shutil.rmtree(arrete / nouvelle_page.EN_COURS)
        self.refus_sans_ecriture(
            "factures", "--classe", "Piece", app=arrete,
            attendu=f"ceux de make page : {modele} ; il manque :",
        )  # fmt: skip

    def test_tranche_partielle_terminee(self) -> None:
        """Tranche laissée en partie (par exemple par une version d'avant) : les fichiers présents
        identiques à ceux de make page comptent comme écrits, la relance ajoute le reste.
        Contre-épreuve : un fichier présent modifié à la main est refusé, rien n'est écrit."""
        reference = self.reference("factures")
        tranche = re.compile(r"app/(modeles|pages|templates)/.*factures.*")
        for relatif, contenu in reference.items():
            if contenu is not None and tranche.fullmatch(relatif):
                chemin = self.app / relatif
                chemin.parent.mkdir(parents=True, exist_ok=True)
                chemin.write_bytes(contenu)
        modele = self.app / "app/modeles/factures.py"
        modele.write_text(modele.read_text(encoding="utf-8") + "# retouche\n", encoding="utf-8")
        self.refus_sans_ecriture(
            "factures", attendu="ceux de make page : app/modeles/factures.py ; il manque :"
        )
        modele.write_bytes(reference["app/modeles/factures.py"] or b"")
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertNotIn("app/modeles/factures.py", fini.stdout.split("Inscrite dans")[0])
        self.assertIn("app/static/css/factures.css", fini.stdout)
        self.assertEqual(self.arbre(self.app), reference)

    def test_dossier_de_travail_piege(self) -> None:
        """.page-en-cours/ n'est jamais suivi hors de l'app : un lien à sa place ou à celle du
        journal est refusé ; un lien ou un journal mal formé dedans est retiré sans être suivi."""
        dehors = self.dossier / "dehors"
        dehors.mkdir()
        (dehors / "garde.txt").write_text("à garder", encoding="utf-8")
        en_cours = self.app / nouvelle_page.EN_COURS
        en_cours.symlink_to(dehors)
        self.refus_sans_ecriture("factures", attendu="lien symbolique (.page-en-cours)")
        en_cours.unlink()
        en_cours.mkdir()
        (en_cours / "journal.json").symlink_to(dehors / "garde.txt")
        self.refus_sans_ecriture("factures", attendu="lien symbolique (.page-en-cours/journal")
        (en_cours / "journal.json").unlink()
        (en_cours / "copies").symlink_to(dehors)
        (en_cours / "journal.json").write_text('{"nom": "../x", "classe": "X"}', encoding="utf-8")
        self.assertIsNone(nouvelle_page.page_interrompue(self.app))
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertFalse(en_cours.exists())
        self.assertEqual((dehors / "garde.txt").read_text(encoding="utf-8"), "à garder")

    def test_inscription(self) -> None:
        """make page inscrit la page (modèle, routeur sous la forme S19, données fictives) ;
        une relance complète une inscription retirée et ne change rien d'autre."""
        for nom in ("factures", "notes_de_frais"):
            fini = self.page(nom)
            self.assertEqual(fini.returncode, 0, fini.stderr)
            self.assertIn("Inscrite dans :", fini.stdout)
            self.assertIn(f"  {nouvelle_page.PRINCIPAL}", fini.stdout)
        docstring = (RACINE / "python/app/modeles/__init__.py").read_text(encoding="utf-8")
        self.assertEqual(
            (self.app / nouvelle_page.MODELES).read_text(encoding="utf-8"),
            f"{docstring.strip()}\n\nfrom app.modeles.factures import Facture\n"
            "from app.modeles.notes_de_frais import NoteDeFrais\n\n"
            '__all__ = ["Facture", "NoteDeFrais"]\n',
        )
        self.assertEqual(
            (self.app / nouvelle_page.PRINCIPAL).read_text(encoding="utf-8"),
            "from app.acces import ROLES\n"
            "from app.pages import accueil, factures, notes_de_frais\n"
            "from socle.app import creer_app\n\n"
            "app = creer_app(\n"
            '    titre="Nouvelle app",\n'
            "    routeurs=[accueil.routeur, factures.routeur, notes_de_frais.routeur],\n"
            "    roles=ROLES,\n)\n",
        )
        donnees = (self.app / nouvelle_page.DONNEES).read_text(encoding="utf-8")
        self.assertIn(
            "from sqlalchemy.orm import Session\n\n"
            "from app.modeles.factures import Facture\n"
            "from app.modeles.notes_de_frais import NoteDeFrais\n\n\n",
            donnees,
        )
        self.assertIn(
            "    generer_factures(session, taille, emails)\n"
            "    generer_notes_de_frais(session, taille, emails)\n"
            "    session.flush()\n",
            donnees,
        )
        self.assertIn('titre=f"Notes de frais, ligne fictive n°{numero + 1:03d}",', donnees)
        self.assertIn("proprietaire=emails[numero % len(emails)],", donnees)
        fonctions = [n.name for n in ast.parse(donnees).body if isinstance(n, ast.FunctionDef)]
        self.assertEqual(fonctions, ["generer", "generer_factures", "generer_notes_de_frais"])
        resultat = socle_check(self.referentiel(), self.app)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])
        # Relance : rien ne change ; une inscription retirée à la main est refaite, seule.
        inscrit = self.instantane()
        self.assertEqual(self.page("factures").returncode, 0)
        self.assertEqual(self.instantane(), inscrit)
        principal = self.app / nouvelle_page.PRINCIPAL
        principal.write_text(
            principal.read_text(encoding="utf-8").replace(", notes_de_frais.routeur", ""), "utf-8"
        )
        fini = self.page("notes_de_frais")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertIn(f"Inscrite dans :\n  {nouvelle_page.PRINCIPAL}\n", fini.stdout)
        self.assertEqual(self.instantane(), inscrit)

    @staticmethod
    def pages_et_routeurs(texte: str) -> tuple[list[str], list[str], str]:
        """Pages de « from app.pages import … », routeurs de creer_app() et son titre."""
        arbre = ast.parse(texte)
        imports = next(
            n for n in arbre.body if isinstance(n, ast.ImportFrom) and n.module == "app.pages"
        )
        appel = next(n for n in ast.walk(arbre) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name) and n.func.id == "creer_app")  # fmt: skip
        arguments = {mot.arg: mot.value for mot in appel.keywords}
        routeurs = arguments["routeurs"]
        assert isinstance(routeurs, ast.List)
        return (
            [alias.name for alias in imports.names],
            [ast.unparse(element).removesuffix(".routeur") for element in routeurs.elts],
            ast.unparse(arguments["titre"]),
        )

    def test_inscription_dans_le_temoin(self) -> None:
        """Sur le témoin : docstrings, titre et ordre des routeurs gardés, imports rangés. Les
        attendus se lisent dans le témoin (ses pages, ses modèles) : le test suit son contenu ;
        la forme exacte des lignes est vue par socle_check (S19) et par le vrai ruff."""
        temoin = self.dossier / "temoin"
        fini = lancer(
            SCRIPTS / "assembler.py", "--sortie", temoin, "--nom", "temoin",
            "--surcouche", RACINE / "temoins/python",
        )  # fmt: skip
        self.assertEqual(fini.returncode, 0, fini.stderr)
        avant = {relatif: (temoin / relatif).read_text(encoding="utf-8")
                 for relatif in nouvelle_page.INSCRITS}  # fmt: skip
        fini = lancer(temoin / "scripts/nouvelle_page.py", "bons_de_commande", cwd=temoin)
        self.assertEqual(fini.returncode, 0, fini.stderr)
        apres = {relatif: (temoin / relatif).read_text(encoding="utf-8")
                 for relatif in nouvelle_page.INSCRITS}  # fmt: skip
        for relatif in nouvelle_page.INSCRITS:
            with self.subTest(docstring=relatif):
                self.assertEqual(
                    ast.get_docstring(ast.parse(apres[relatif])),
                    ast.get_docstring(ast.parse(avant[relatif])),
                )
        pages, routeurs, titre = self.pages_et_routeurs(avant[nouvelle_page.PRINCIPAL])
        self.assertIn("demandes", pages)
        self.assertEqual(
            self.pages_et_routeurs(apres[nouvelle_page.PRINCIPAL]),
            (sorted([*pages, "bons_de_commande"]), [*routeurs, "bons_de_commande"], titre),
        )

        def exportes(texte: str) -> list[str]:
            for noeud in ast.parse(texte).body:
                if isinstance(noeud, ast.Assign) and ast.unparse(noeud.targets[0]) == "__all__":
                    return list(ast.literal_eval(noeud.value))
            return []

        self.assertEqual(
            exportes(apres[nouvelle_page.MODELES]),
            sorted([*exportes(avant[nouvelle_page.MODELES]), "BonDeCommande"]),
        )

        def modeles_importes(texte: str) -> list[str]:
            return [n.module for n in ast.parse(texte).body if isinstance(n, ast.ImportFrom)
                    and (n.module or "").startswith("app.modeles.")]  # fmt: skip

        self.assertEqual(
            modeles_importes(apres[nouvelle_page.DONNEES]),
            sorted([*modeles_importes(avant[nouvelle_page.DONNEES]), "app.modeles.bons_de_commande"]),
        )
        self.assertIn(
            "from app.modeles.bons_de_commande import BonDeCommande\n", apres[nouvelle_page.DONNEES]
        )
        arbre = ast.parse(apres[nouvelle_page.DONNEES])
        generer = next(
            n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == "generer"
        )
        self.assertEqual(
            ast.unparse(generer.body[-1]), "generer_bons_de_commande(session, taille, emails)"
        )
        resultat = socle_check(self.referentiel(), temoin)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])

    def test_forme_inattendue_refusee(self) -> None:
        """Un fichier à compléter dans une forme inconnue : refus clair, rien n'est écrit."""
        principal = "from app.acces import ROLES\nfrom app.pages import accueil\n"
        cas = {
            nouvelle_page.PRINCIPAL: (
                principal + "# Pages\nfrom socle.app import creer_app\n\n"
                'app = creer_app(titre="X", routeurs=[accueil.routeur], roles=ROLES)\n',
                principal + "from socle.app import creer_app\n\n"
                'app = creer_app(titre="X", routeurs=[accueil.routeur], roles=ROLES)\n'
                "app.include_router(accueil.routeur)\n",
                principal + "from socle.app import creer_app\n\n"
                'app = creer_app(titre="X", routeurs=accueil.routeurs, roles=ROLES)\n',
            ),
            nouvelle_page.MODELES: (
                '"""Modèles."""\n\nfrom app.modeles.notes import Note\n\nNOTES = [Note]\n',
                "from app.modeles.notes import Note as Autre\n",
            ),
            nouvelle_page.DONNEES: (
                "from sqlalchemy.orm import Session\n\n\ndef remplir(session: Session) -> None:\n"
                "    session.flush()\n",
                "from collections.abc import Sequence\n\nfrom sqlalchemy.orm import Session\n\n\n"
                "def generer(session: Session, taille: int, emails: Sequence[str]) -> None:\n"
                "    generer_factures(session, taille, emails)\n",
                "from collections.abc import Sequence\n\nfrom sqlalchemy.orm import Session\n\n\n"
                "def generer(session: Session, taille: int, emails: Sequence[str]) -> None:\n"
                "    return None\n",
            ),
        }
        for relatif, textes in cas.items():
            chemin = self.app / relatif
            origine = chemin.read_text(encoding="utf-8")
            for texte in textes:
                with self.subTest(relatif=relatif, texte=texte):
                    chemin.write_text(texte, encoding="utf-8")
                    avant = self.instantane()
                    fini = self.page("factures")
                    self.assertEqual(fini.returncode, 1)
                    self.assertIn(f"{relatif} : forme inattendue", fini.stderr)
                    self.assertIn("Forme attendue", fini.stderr)
                    self.assertEqual(self.instantane(), avant)
            chemin.write_text(origine, encoding="utf-8")
        self.assertEqual(self.page("factures").returncode, 0)

    def refus_sans_ecriture(self, *arguments: str, attendu: str, app: Path | None = None) -> None:
        """make page `arguments` : code 1, `attendu` dans le message, aucun fichier changé."""
        racine = app or self.app
        avant = self.instantane(racine)
        fini = lancer(racine / "scripts/nouvelle_page.py", *arguments, cwd=racine)
        self.assertEqual(fini.returncode, 1, fini.stdout)
        self.assertIn(attendu, fini.stderr)
        self.assertEqual(self.instantane(racine), avant)

    def test_noms_deja_pris(self) -> None:
        """nouvelle_page-collision-de-noms : un nom déjà lié dans un fichier produit ou complété,
        une classe ou une table déjà définie par un autre modèle, un nom de Python : code 1 avant
        toute écriture, avec la consigne (--classe ou autre nom)."""
        donnees = nouvelle_page.DONNEES
        for arguments, attendu in (
            (("sequences",), f"« Sequence » est déjà pris dans {donnees}"),  # collections.abc
            (("creer_app",), "« creer_app » est réservé"),
            (("exceptions",), "nom de classe « Exception » refusé"),
            (("list",), "« list » est un nom de Python"),
            (("notes", "--classe", "True"), "nom de classe « True » refusé"),
            (("factures", "--classe", "DepotFactures"),
             "« DepotFactures » est déjà pris dans app/depots/factures.py"),
            (("factures", "--classe", "ServiceFactures"),
             "« ServiceFactures » est déjà pris dans app/services/factures.py"),
        ):  # fmt: skip
            with self.subTest(arguments=arguments):
                self.refus_sans_ecriture(*arguments, attendu=attendu)
        fini = self.page("sequences", "--classe", "Suite")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.assertEqual(self.page("factures").returncode, 0)
        self.refus_sans_ecriture("facture", attendu="« Facture » est déjà pris dans app/modeles/")
        self.refus_sans_ecriture(
            "facture",
            attendu="pour une page sur cette table, relance avec « make page nom=facture "
            "modele=Facture » ; pour une nouvelle table, avec « make page nom=facture "
            "classe=<AutreNom> »",
        )
        (self.app / "app/modeles/comptes.py").write_text(
            '"""Comptes."""\n\nfrom socle.base import ModeleProprietaire\n\n\n'
            'class Ecriture(ModeleProprietaire):\n    __tablename__ = "ecritures"\n',
            encoding="utf-8",
        )
        self.refus_sans_ecriture(
            "ecritures", "--classe", "Ligne", attendu="déclare déjà la table « ecritures »"
        )
        # Contrôle sur le texte produit, quel que soit le nom : app/principal.py.
        with self.assertRaisesRegex(ValueError, "« creer_app » est déjà pris dans app/principal"):
            nouvelle_page.inscrire(self.app, nouvelle_page.valeurs("creer_app", None))
        page = nouvelle_page.valeurs("notes", None)
        nouvelle_page.verifier_doublons("x.py", "A = 1\nA = 2\n", "A = 1\nA = 2\nB = 3\n", page)
        with self.assertRaisesRegex(ValueError, "« B » est déjà pris dans x.py"):
            nouvelle_page.verifier_doublons("x.py", "A = 1\n", "A = 1\nB = 2\nB = 3\n", page)

    def test_nom_deja_pris_dans_le_temoin(self) -> None:
        """Témoin + statuts : la classe Statut est déjà définie (app/modeles/demandes.py) et
        importée dans generer.py ; refus, rien n'est écrit ; --classe EtatDeDemande passe.
        Statut n'est pas une table : le refus ne propose pas modele= ; Budget en est une
        (ModeleCommun) : le refus de classe=Budget propose modele=Budget."""
        temoin = self.dossier / "temoin"
        fini = lancer(
            SCRIPTS / "assembler.py", "--sortie", temoin, "--nom", "temoin",
            "--surcouche", RACINE / "temoins/python",
        )  # fmt: skip
        self.assertEqual(fini.returncode, 0, fini.stderr)
        self.refus_sans_ecriture(
            "statuts", attendu="« Statut » est déjà pris dans app/modeles/demandes.py", app=temoin
        )
        fini = lancer(temoin / "scripts/nouvelle_page.py", "statuts", cwd=temoin)
        self.assertIn("relance avec « make page nom=statuts classe=<AutreNom> »", fini.stderr)
        self.assertNotIn("modele=", fini.stderr)
        self.refus_sans_ecriture(
            "validations", "--classe", "Budget",
            attendu="« Budget » est déjà pris dans app/modeles/budgets.py, rien n'est écrit : pour "
            "une page sur cette table, relance avec « make page nom=validations modele=Budget »",
            app=temoin,
        )  # fmt: skip
        fini = lancer(temoin / "scripts/nouvelle_page.py", "statuts", "--classe", "EtatDeDemande",
                      cwd=temoin)  # fmt: skip
        self.assertEqual(fini.returncode, 0, fini.stderr)
        resultat = socle_check(self.referentiel(), temoin)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])

    def test_liens_symboliques_refuses(self) -> None:
        """nouvelle_page-liens-symboliques : un lien sur le chemin d'un fichier lu ou écrit
        (dossier ou fichier) : code 1, rien n'est écrit, ni dans l'app ni hors d'elle."""
        exterieur = self.dossier / "dehors"
        exterieur.mkdir()
        for relatif in ("tests/donnees_fictives", "app/static/css", "app/modeles", "tests/pages",
                        nouvelle_page.PRINCIPAL):  # fmt: skip
            with self.subTest(relatif=relatif):
                chemin = self.app / relatif
                dehors = exterieur / relatif.replace("/", "-")
                shutil.move(chemin, dehors)
                chemin.symlink_to(dehors)
                avant_dehors = self.instantane(exterieur)
                self.refus_sans_ecriture("factures", attendu=f"lien symbolique ({relatif})")
                self.assertEqual(self.instantane(exterieur), avant_dehors)
                chemin.unlink()
                shutil.move(dehors, chemin)
        fini = self.page("factures")
        self.assertEqual(fini.returncode, 0, fini.stderr)

    def test_liaisons(self) -> None:
        """Noms liés au niveau du module, blocs compris, sans les portées propres."""
        texte = textwrap.dedent("""\
            import os.path
            import a as b
            from c import d, e as f
            from g import *
            X = 1
            X: int = 2
            Y, (Z, *W) = 1, (2, 3)
            if X:
                def fonction():
                    V = 1
            else:
                class Classe:
                    U = 1
            try:
                pass
            except Exception as erreur:
                pass
            for indice in []:
                pass
            with open("x") as fichier:
                pass
            match X:
                case [premier, *reste]:
                    pass
                case {"a": 1, **autres}:
                    pass
                case Classe() as capture:
                    pass
            carres = [t for t in range(3)]
            rappel = lambda l: l
            type Alias = int
            """)
        attendu = {nom: 1 for nom in (
            "os", "b", "d", "f", "Y", "Z", "W", "fonction", "Classe", "erreur", "indice",
            "fichier", "premier", "reste", "autres", "capture", "carres", "rappel", "Alias",
        )}  # fmt: skip
        self.assertEqual(dict(nouvelle_page.liaisons(ast.parse(texte))), {**attendu, "X": 2})

    @unittest.skipUnless(os.environ.get("SOCLE_RUFF"), "SOCLE_RUFF non défini (ruff 0.17.7)")
    def test_ruff_sur_le_code_inscrit(self) -> None:
        """Le code inscrit passe le vrai ruff : imports (isort), __all__ (RUF022), largeur (E501)
        et ruff format, de part et d'autre de chaque coupure de ligne."""
        ruff = os.environ["SOCLE_RUFF"]
        configuration = self.app / nouvelle_page.RUFF
        for nom in ("factures", "notes_de_frais", "abcdefghijklmnopqrstuvwx"):
            self.assertEqual(self.page(nom).returncode, 0)
        # Comme dans l'app : ruff range un import dans la section de l'app quand le module
        # existe (chemin complet), d'où un modèle vide par page essayée.
        essais = self.dossier / "essais"
        (essais / "app/modeles").mkdir(parents=True)
        noms = {f"{lettre * longueur}" for lettre in "pqs" for longueur in range(1, 25)}
        for nom in [*noms, "r" * 20, "__init__"]:
            (essais / "app/modeles" / f"{nom}.py").write_text("", encoding="utf-8")
        principal = (RACINE / "python" / nouvelle_page.PRINCIPAL).read_text(encoding="utf-8")
        donnees = (RACINE / "python" / nouvelle_page.DONNEES).read_text(encoding="utf-8")
        longue = donnees.replace("Session", "sqlalchemy.orm.Session").replace(
            "from sqlalchemy.orm import sqlalchemy.orm.Session", "import sqlalchemy.orm"
        )
        for premier in range(1, 25):
            for second in range(1, 25):
                texte, modeles, generer = principal, "", longue if premier > 20 else donnees
                for rang, nom in enumerate(("p" * premier, "q" * second, "r" * 20, "s" * premier)):
                    classe = f"C{'x' * min(premier + second, 20)}{rang}"
                    page = nouvelle_page.valeurs(nom, classe)
                    texte = nouvelle_page.inscrire_routeur(texte, nom, 100)
                    modeles = nouvelle_page.inscrire_modele(modeles, nom, classe, 100)
                    generer = nouvelle_page.inscrire_donnees(generer, page, 100)
                for prefixe, contenu in (("principal", texte), ("modeles", modeles),
                                         ("generer", generer)):
                    (essais / f"{prefixe}_{premier}_{second}.py").write_text(contenu, "utf-8")
        for dossier, selection in ((self.app, ()), (essais, ("--select", "I,RUF022,E501,F"))):
            for commande in (["check", "--ignore-noqa", *selection], ["format", "--check"]):
                with self.subTest(dossier=dossier.name, commande=commande[0]):
                    fini = subprocess.run(
                        [ruff, *commande, "--config", str(configuration), "--no-cache", "."],
                        capture_output=True, text=True, check=False, cwd=dossier, timeout=300,
                    )  # fmt: skip
                    self.assertEqual(fini.returncode, 0, fini.stdout[-3000:] + fini.stderr)

    @unittest.skipUnless(
        os.environ.get("SOCLE_PYTHON_ESSAIS") and os.environ.get("SOCLE_RUFF"),
        "SOCLE_PYTHON_ESSAIS et SOCLE_RUFF non définis (interpréteur avec les paquets du socle)",
    )
    def test_flux_complet(self) -> None:
        """App vierge + 2 pages complètes, une page sur la table de l'une (modele=) et une page
        sans table (sans_table=1) + make migration (vrai alembic) : contrôles verts (ruff, mypy,
        tests imposés et tests produits) sans retouche."""
        python, ruff = os.environ["SOCLE_PYTHON_ESSAIS"], os.environ["SOCLE_RUFF"]
        option = os.environ.get("SOCLE_OPTION_PYTEST")  # par exemple un filtre -W
        for arguments in (("factures",), ("notes_de_frais",), ("suivis", "--modele", "Facture"),
                          ("syntheses", "--sans-table", "1")):  # fmt: skip
            fini = self.page(*arguments)
            self.assertEqual(fini.returncode, 0, fini.stderr)
        # « uv tool run ruff@… » des crochets d'alembic.ini : le ruff donné.
        outils = self.dossier / "outils"
        outils.mkdir()
        (outils / "uv").write_text(
            f'#!/bin/sh\n[ "$1" = tool ] && [ "$2" = run ] || exit 3\nshift 3\nexec {ruff} "$@"\n',
            encoding="utf-8",
        )
        (outils / "uv").chmod(0o755)
        environnement = {
            **os.environ,
            "PATH": f"{outils}{os.pathsep}{os.environ.get('PATH', '')}",
            "PYTHONDONTWRITEBYTECODE": "1",
            "APP_URL": "http://mon-app.localhost:8080",
            "DATA_DIR": str(self.dossier / "donnees"),
        }
        (self.dossier / "donnees").mkdir()
        configs = self.app / ".squelette/outils/configs"
        etapes = [
            [python, "-m", "alembic", "upgrade", "head"],
            [python, "-m", "alembic", "revision", "--autogenerate", "--rev-id", "0001",
             "-m", "ajout des pages"],
            [python, "-m", "alembic", "upgrade", "head"],
            [python, "-m", "alembic", "check"],
            [ruff, "check", "--ignore-noqa", "--config", str(configs / "ruff.toml"), "--no-cache"],
            [ruff, "format", "--check", "--config", str(configs / "ruff.toml"), "--no-cache"],
            [python, "-m", "mypy", "--config-file", str(configs / "mypy.ini"),
             "--cache-dir", str(self.dossier / "cache-mypy"), "app", "socle", "tests"],
            [python, "-m", "pytest", "-c", str(configs / "pytest.ini"), "--rootdir=.",
             "-p", "no:cacheprovider", "-q", *([option] if option else []), "tests"],
        ]  # fmt: skip
        for etape in etapes:  # la première étape en échec arrête l'essai
            fini = subprocess.run(
                etape, capture_output=True, text=True, check=False, cwd=self.app,
                env=environnement, timeout=900,
            )  # fmt: skip
            sortie = fini.stdout[-3000:] + fini.stderr[-3000:]
            self.assertEqual(fini.returncode, 0, f"{' '.join(etape[1:4])} :\n{sortie}")
        migrations = sorted((self.app / "migrations/versions").glob("0001_*.py"))
        self.assertEqual(len(migrations), 1)
        resultat = socle_check(self.referentiel(), self.app)
        self.assertEqual([c for c in resultat["constats"] if c["niveau"] == "bloquant"], [])

    def test_tri_et_coupure_comme_ruff(self) -> None:
        """Ordres et coupures relevés sur ruff 0.17.7 (isort, RUF022, ruff format)."""
        modules = ["app.modeles.ab", "app.modeles.a_b", "app.modeles.a10b", "app.modeles.A3",
                   "app.modeles.a9b", "app.modeles.a2", "app.modeles.Mb", "app.modeles.mA"]
        self.assertEqual(
            sorted(modules, key=nouvelle_page._cle_module),
            ["app.modeles.a2", "app.modeles.A3", "app.modeles.a9b", "app.modeles.a10b",
             "app.modeles.a_b", "app.modeles.ab", "app.modeles.mA", "app.modeles.Mb"],
        )
        noms = ["variable", "Classe", "CONSTANTE", "AZ", "Ab", "B2c", "B10c", "Ba", "AZc", "aB"]
        self.assertEqual(
            sorted(noms, key=nouvelle_page._cle_membre),
            ["AZ", "CONSTANTE", "Ab", "AZc", "B2c", "B10c", "Ba", "Classe", "aB", "variable"],
        )
        self.assertEqual(
            sorted(noms, key=nouvelle_page._cle_export),
            ["AZ", "CONSTANTE", "AZc", "Ab", "B2c", "B10c", "Ba", "Classe", "aB", "variable"],
        )
        noms = ["a" * 30, "b" * 30, "c" * 14]  # « from app.pages import … » : 100 caractères
        self.assertEqual(len(nouvelle_page._import_depuis("app.pages", noms, 100)), 101)
        self.assertEqual(
            nouvelle_page._import_depuis("app.pages", [*noms, "d"], 100),
            "from app.pages import (\n" + "".join(f"    {n},\n" for n in [*noms, "d"]) + ")\n",
        )
        a, b = "a" * 45, "b" * 45  # « x=[a, b], » en retrait de 4 : 101 caractères
        self.assertEqual(
            nouvelle_page._liste("x=", [a, b], ",", 100, "    "),
            f"    x=[\n        {a},\n        {b},\n    ],\n",
        )
        self.assertEqual(
            nouvelle_page._liste("x=", [a, b], ",", 101, "    "), f"    x=[{a}, {b}],\n"
        )

    def test_noms_refuses(self) -> None:
        for nom in ("utils", "notes_v2", "notes2", "Factures", "jetons_auth", "accueil", "import",
                    "a" * 25, "notes__frais", "notes_"):
            with self.subTest(nom=nom):
                self.assertEqual(self.page(nom).returncode, 1)
        self.assertEqual(self.page("pages").returncode, 1)
        self.assertEqual(self.page("pages", "--classe", "Feuillet").returncode, 0)

    def test_code_genere_dans_le_cadre(self) -> None:
        """Le code produit n'importe que des noms publics, sans dunder ni monkeypatch (§5)."""
        self.assertEqual(self.page("notes_de_frais").returncode, 0)
        autorises = re.compile(
            r"(app(\.\w+)*|socle\.(base|objets|formulaires|app|vues|erreurs|identite)"
            r"|fastapi(\.responses|\.testclient)?|pydantic|sqlalchemy(\.orm)?|pytest"
            r"|typing|collections\.abc|tests\.socle\.parcours)"
        )
        for chemin in sorted(self.app.glob("**/*notes_de_frais*.py")):
            arbre = ast.parse(chemin.read_text(encoding="utf-8"))
            importes: set[str] = set()
            for noeud in ast.walk(arbre):
                with self.subTest(chemin=chemin.name, ligne=getattr(noeud, "lineno", 0)):
                    if isinstance(noeud, ast.Import):
                        self.assertTrue(all(autorises.fullmatch(a.name) for a in noeud.names))
                        importes.update((a.asname or a.name).split(".")[0] for a in noeud.names)
                    if isinstance(noeud, ast.ImportFrom):
                        self.assertRegex(noeud.module or "", autorises)
                        self.assertNotEqual(noeud.module, "socle")
                        importes.update(a.asname or a.name for a in noeud.names)
                    if isinstance(noeud, ast.Attribute):
                        self.assertFalse(re.fullmatch(r"__\w+__", noeud.attr), noeud.attr)
            for noeud in ast.walk(arbre):
                cibles = getattr(noeud, "targets", [getattr(noeud, "target", None)])
                for cible in cibles:
                    base = cible
                    while isinstance(base, ast.Attribute | ast.Subscript):
                        base = base.value
                        self.assertFalse(
                            isinstance(base, ast.Name) and base.id in importes,
                            f"{chemin.name} : affectation sur un nom importé",
                        )


class TestEcritureDePage(AvecDossier):
    """L'annulation de make page, essayée directement."""

    def test_dossiers_crees_puis_panne(self) -> None:
        """Deux dossiers à créer pour un fichier, panne au second : le premier est retiré aussi,
        comme le dossier de travail ; le message dit que tout est retiré."""
        racine = self.dossier / "app"
        copies = racine / nouvelle_page.EN_COURS / f"{nouvelle_page.COPIES}-essai"
        copies.mkdir(parents=True)
        (copies / "00").write_text("contenu\n", encoding="utf-8")
        vraie, appels = Path.mkdir, []

        def panne(chemin: Path, mode: int = 0o777, parents: bool = False,
                  exist_ok: bool = False) -> None:  # fmt: skip
            appels.append(chemin)
            if len(appels) == 2:
                raise OSError(28, "disque plein (simulé)", str(chemin))
            vraie(chemin, mode, parents, exist_ok)

        page = nouvelle_page.valeurs("notes", None)
        placements: list[nouvelle_page.Placement] = [("app/pages/notes/a.html", copies / "00", None)]
        with mock.patch.object(Path, "mkdir", panne):
            with self.assertRaises(nouvelle_page.InterruptionError) as refus:
                nouvelle_page._appliquer_tout(racine, page, copies, placements, False)
        self.assertEqual(appels, [racine / "app", racine / "app/pages"])
        self.assertIn("disque plein (simulé) : app/pages) : ce qu'elle avait écrit est retiré",
                      str(refus.exception))  # fmt: skip
        self.assertEqual(sorted(racine.iterdir()), [])


@unittest.skipUnless(
    (RACINE / ".git").exists() and shutil.which("git"), "dépôt socle sans git (copie)"
)
class TestGitignore(unittest.TestCase):
    """Le .gitignore racine (et celui de python/, qui vaut aussi dans
    le dépôt) n'ignore que des produits d'outils, jamais un fichier voulu."""

    CACHE = re.compile(
        r"(.*/)?(__pycache__/.*|[^/]*\.py[cod]|\.(pytest|mypy|ruff)_cache/.*|\.coverage(\..*)?)"
        r"|(python/)?(\.cache/.*|\.venv/.*|coverage\.json|htmlcov/.*)"
    )

    def git(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        environnement = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
             "-c", "core.excludesFile=/dev/null", *arguments],
            capture_output=True, text=True, check=False, cwd=RACINE, env=environnement,
            timeout=60,
        )  # fmt: skip

    def ignore(self, chemin: str) -> bool:
        fini = self.git("check-ignore", "-q", "--no-index", chemin)
        self.assertIn(fini.returncode, (0, 1), fini.stderr)
        return fini.returncode == 0

    def test_rien_de_voulu_n_est_ignore(self) -> None:
        fini = self.git("ls-files", "--others", "--ignored", "--exclude-standard", "-z")
        self.assertEqual(fini.returncode, 0, fini.stderr)
        ignores = [chemin for chemin in fini.stdout.split("\0") if chemin]
        self.assertEqual([c for c in ignores if not self.CACHE.fullmatch(c)], [])

    def test_caches_ignores_pieges_gardes(self) -> None:
        for chemin in ("scripts/__pycache__/poser_socle.cpython-313.pyc", "outillage/x.pyc",
                       ".ruff_cache/0", "temoins/python/.pytest_cache/v", ".mypy_cache/3.13/x",
                       ".coverage", ".coverage.poste.1", ".cache/x", ".venv/bin/python",
                       "python/.cache/uv/x", "python/.venv/bin/python"):  # fmt: skip
            with self.subTest(chemin=chemin):
                self.assertTrue(self.ignore(chemin))
        # Un piège ou une fixture peut contenir exprès un fichier caché : jamais ignoré.
        for chemin in ("pieges/python/001-x/.coveragerc", "pieges/python/001-x/.cache/CLAUDE.md",
                       "pieges/python/101-x/.venv/lib/AGENTS.md", "tests/fixtures/x/.cache/a.py",
                       "temoins/python/.cache/x", "python/.gitignore", ".gitignore",
                       "python/migrations/versions/.gitkeep"):  # fmt: skip
            with self.subTest(chemin=chemin):
                self.assertFalse(self.ignore(chemin))


def _expression(expression: str) -> str:
    """${expression | filtre1, filtre2} de Mako en Python ; « n » retire le filtre str."""
    filtree = re.fullmatch(r"(.*?)\s*\|\s*(\w+(?:\s*,\s*\w+)*)", expression)
    if filtree is None:
        return f"str({expression})"
    filtres = [f.strip() for f in filtree[2].split(",")]
    code = f"({filtree[1]})"
    for filtre in filtres:
        code = code if filtre == "n" else f"{filtre}({code})"
    return code if "n" in filtres else f"str({code})"


def rendre_mako(gabarit: str, valeurs: dict[str, object]) -> str:
    """Rendu des seules constructions Mako du gabarit des migrations, sans Mako : blocs <%! %>
    et <% %>, lignes « % if / else / endif », ${expression} (filtre str de Mako), « \\ » en fin
    de ligne. Une variable absente vaut None (Mako : UNDEFINED, faux), comme sans --autogenerate.
    """
    espace: dict[str, object] = {}
    source, retrait, position = ["def _rendre(_s):"], 1, 0
    segments: list[tuple[str, str]] = []
    for bloc in re.finditer(r"<%(!?)(.*?)%>", gabarit, re.S):
        segments += [("texte", gabarit[position : bloc.start()]), (bloc[1] or "code", bloc[2])]
        position = bloc.end()
    segments.append(("texte", gabarit[position:]))
    for genre, contenu in segments:
        if genre == "!":
            exec(textwrap.dedent(contenu), espace)  # noqa: S102 - gabarit du dépôt
            continue
        if genre == "code":
            source += ["    " * retrait + ligne for ligne in textwrap.dedent(contenu).splitlines()]
            continue
        for ligne in contenu.replace("\\\n", "").splitlines(keepends=True):
            if controle := re.fullmatch(r"\s*%\s*(.*?)\s*", ligne):
                instruction = controle[1]
                retrait -= instruction.startswith(("end", "elif", "else"))
                if not instruction.startswith("end"):
                    source.append("    " * retrait + instruction)
                    retrait += 1
                continue
            morceaux = re.split(r"\$\{(.*?)\}", ligne)
            parties = [repr(m) if i % 2 == 0 else _expression(m) for i, m in enumerate(morceaux)]
            source.append("    " * retrait + "_s.append(" + " + ".join(parties) + ")")
    for nom in ("upgrades", "downgrades", "imports", "branch_labels", "depends_on"):
        espace.setdefault(nom, None)
    espace.update(valeurs)
    exec("\n".join(source), espace)  # noqa: S102 - gabarit du dépôt
    sortie: list[str] = []
    rendre = espace["_rendre"]
    assert callable(rendre)
    rendre(sortie)
    return "".join(sortie)


def separer_virgules(valeur: str | tuple[str, ...] | None) -> str:
    """alembic.util.format_as_comma."""
    if valeur is None:
        return ""
    return valeur if isinstance(valeur, str) else ", ".join(valeur)


class TestGabaritMigration(unittest.TestCase):
    """La migration produite par make migration passe ruff check et ruff format."""

    GABARIT = (RACINE / "python/migrations/script.py.mako").read_text(encoding="utf-8")
    CAS: dict[str, dict[str, object]] = {
        "premiere": {"up_revision": "0001", "down_revision": None, "message": "ajout factures "},
        "suivante": {
            "up_revision": "0002",
            "down_revision": "0001",
            "message": "ajout notes",
            "upgrades": 'op.add_column("factures", sa.Column("note", sa.String()))',
            "downgrades": 'op.drop_column("factures", "note")',
        },
        "op_seul": {
            "up_revision": "0003",
            "down_revision": "0002",
            "message": "retrait",
            "upgrades": 'op.drop_table("notes")',
            "downgrades": 'op.execute("SELECT 1")',
        },
        "fusion": {
            "up_revision": "0004",
            "down_revision": ("0002", "0003"),
            "message": "fusion",
            "branch_labels": ("factures",),
        },
    }

    def rendre(self, valeurs: dict[str, object]) -> str:
        communes = {"create_date": "2027-01-15 10:00:00.000000", "comma": separer_virgules}
        return rendre_mako(self.GABARIT, {**communes, **valeurs})

    def test_rendu_conforme(self) -> None:
        for nom, valeurs in self.CAS.items():
            with self.subTest(cas=nom):
                texte = self.rendre(valeurs)
                arbre = ast.parse(texte)
                lignes = texte.splitlines()
                finales = [n for n, ligne in enumerate(lignes) if ligne != ligne.rstrip()]
                self.assertEqual(finales, [], "espace en fin de ligne (W291)")
                self.assertTrue(all(len(ligne) <= 100 for ligne in lignes))
                self.assertTrue(texte.endswith("\n") and not texte.endswith("\n\n"))
                self.assertIn("\n\n\ndef upgrade() -> None:", texte)
                self.assertIn("\n\n\ndef downgrade() -> None:", texte)
                chaines = [
                    jeton.string
                    for jeton in tokenize.generate_tokens(io.StringIO(texte).readline)
                    if jeton.type == tokenize.STRING
                ]
                self.assertTrue(all(c.startswith('"') for c in chaines), chaines)
                importes = {
                    alias.asname or alias.name
                    for noeud in ast.walk(arbre)
                    if isinstance(noeud, ast.Import | ast.ImportFrom)
                    for alias in noeud.names
                }
                utilises = {n.id for n in ast.walk(arbre) if isinstance(n, ast.Name)}
                self.assertEqual(importes - utilises, set())
                self.assertIn("Précédente : ", texte)
        premiere = self.rendre(self.CAS["premiere"])
        self.assertIn("Précédente : aucune\n", premiere)
        self.assertIn('"""ajout factures\n', premiere)
        fusion = self.rendre(self.CAS["fusion"])
        self.assertIn('down_revision: str | Sequence[str] | None = ("0002", "0003")', fusion)

    def test_crochets_ruff_d_alembic(self) -> None:
        """alembic.ini range chaque migration écrite avec le ruff et la config du socle."""
        lecteur = configparser.ConfigParser(defaults={"here": "/app"})
        lecteur.read(RACINE / "python/alembic.ini", encoding="utf-8")
        crochets = lecteur["post_write_hooks"]
        noms = re.split(r", *| +", crochets["hooks"])
        self.assertEqual(noms, ["ruff_formater", "ruff_corriger"])
        exigences = (OUTILLAGE / "requirements-outils.txt").read_text(encoding="utf-8")
        version_ruff = re.search(r"^ruff==(\S+)$", exigences, re.M)
        makefile = (RACINE / "python/Makefile").read_text(encoding="utf-8")
        self.assertIsNotNone(version_ruff)
        assert version_ruff is not None
        self.assertIn(f"VERSION_RUFF := {version_ruff[1]}\n", makefile)
        for nom, commande in zip(noms, ("format", "check --fix"), strict=True):
            with self.subTest(crochet=nom):
                self.assertEqual(crochets[f"{nom}.type"], "exec")
                self.assertEqual(crochets[f"{nom}.executable"], "uv")
                self.assertEqual(crochets[f"{nom}.cwd"], "/app")
                options = crochets[f"{nom}.options"]
                self.assertTrue(
                    options.startswith(f"tool run ruff@{version_ruff[1]} {commande} "), options
                )
                self.assertIn("--config .squelette/outils/configs/ruff.toml", options)
                self.assertTrue(options.endswith(" REVISION_SCRIPT_FILENAME"), options)
        self.assertTrue((OUTILLAGE / "configs/ruff.toml").is_file())


if __name__ == "__main__":
    unittest.main()
