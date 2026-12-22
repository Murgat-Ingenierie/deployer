"""Tests du choix de la technique et de sa pose (scripts/choisir.py, ARCHITECTURE.md §9).

Bibliothèque standard seulement. La règle est essayée directement sur des réponses ; la commande est
lancée comme le Claude de la personne la lance, sur une copie d'amorce/ dans un dossier temporaire,
avec de faux outils dans le PATH. Next.js n'existe pas encore : ses essais passent par une copie du
socle qui n'a de plus que ce que son arrivée demandera, un dossier nextjs/, son nom dans STACKS et
ses règles dans socle_check.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
RACINE = Path(__file__).resolve().parents[1]
AMORCE = RACINE / "amorce"
sys.path.insert(0, str(RACINE / "scripts"))
import choisir  # noqa: E402
import poser_socle  # noqa: E402

CLES = ("calcul", "fichiers", "automatique", "liens", "volume")
NON = dict.fromkeys(CLES, "non")


def cadrage(**reponses: str) -> str:
    """TOML des réponses données ; les absentes sont omises."""
    return "\n".join(f"[questions.{c}]\nreponse = {json.dumps(r)}" for c, r in reponses.items())


def lancer(*commande: object, **variables: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-B", *map(str, commande)], capture_output=True, text=True,
        encoding="utf-8", timeout=120, check=False, env={**os.environ, **variables},
    )  # fmt: skip


def socle_avec_nextjs(cible: Path) -> Path:
    """Copie du socle où Next.js existe, au plus court."""
    ignores = shutil.ignore_patterns("__pycache__", "tests", "pieges", "temoins")
    shutil.copytree(RACINE, cible, ignore=ignores)
    (cible / "nextjs/.squelette").mkdir(parents=True)
    for relatif, contenu in {
        ".squelette/stack.toml": 'stack = "nextjs"\n',
        ".squelette/structure.toml": 'version = 1\n[motifs]\ndoc = "[a-z.]+"\n[zones]\n'
        'socle = ["CLAUDE.md", ".squelette/**"]\nmetier = ["deploy.json", "docs/{doc}"]\n'
        "sensibles = []\n[noms]\n",
        "CLAUDE.md": "# App Next.js\n",
        "deploy.json": '{"nom": "nouvelle-app"}\n',
    }.items():
        (cible / "nextjs" / relatif).write_text(contenu, encoding="utf-8")
    for relatif in ("scripts/poser_socle.py", "outillage/socle_check/referentiel.py"):
        origine = (cible / relatif).read_text(encoding="utf-8")
        texte, vus = re.subn(r"(?m)^STACKS = \(", 'STACKS = ("nextjs", ', origine)
        assert vus == 1, relatif
        (cible / relatif).write_text(texte, encoding="utf-8")
    with (cible / "outillage/socle_check/controle.py").open("a", encoding="utf-8") as regles:
        regles.write('REGLES_PAR_STACK["nextjs"] = frozenset({"S01", "S03", "S05"})\n')
    return cible


class Regle(unittest.TestCase):
    def choix(self, *disponibles: str, **reponses: str) -> choisir.Choix:
        lues = choisir.lire_cadrage(cadrage(**reponses))
        return choisir.choisir(lues, disponibles or ("python", "nextjs"))

    def test_techniques(self) -> None:
        """Python seul, pour l'instant ; chaque technique a son dossier, son nom, ses outils."""
        self.assertEqual(poser_socle.STACKS, ("python",))
        for stack in poser_socle.STACKS:
            self.assertTrue((RACINE / stack / ".squelette/stack.toml").is_file())
        self.assertEqual(set(choisir.NOMS), set(choisir.OUTILS))
        self.assertLessEqual(set(poser_socle.STACKS), set(choisir.NOMS))

    def test_un_oui_suffit(self) -> None:
        for cle in CLES:
            with self.subTest(cle=cle):
                attendu = choisir.Choix("python", f"il lui faut {choisir.BESOINS[cle]}")
                self.assertEqual(self.choix(**{**NON, cle: "oui"}), attendu)

    def test_un_doute_suffit(self) -> None:
        choix = self.choix(**{**NON, "volume": "doute"})
        self.assertEqual(choix.stack, "python")
        self.assertTrue(choix.raison.startswith("il lui faut peut-être de la place"), choix.raison)

    def test_reponse_absente_ou_inconnue_comptee_comme_un_doute(self) -> None:
        for reponses in ({}, {**NON, "liens": "a-poser"}, {**NON, "calcul": "peut-etre"},
                         {cle: "non" for cle in CLES[:4]}):  # fmt: skip
            with self.subTest(reponses=reponses):
                choix = self.choix(**reponses)
                self.assertEqual(choix.stack, "python")
                self.assertIn("peut-être", choix.raison)

    def test_reponses_normalisees(self) -> None:
        reponses = {**NON, "calcul": " NON ", "fichiers": "Non"}
        self.assertEqual(self.choix(**reponses).stack, "nextjs")

    def test_cinq_non(self) -> None:
        self.assertEqual(self.choix(**NON).stack, "nextjs")
        sans = self.choix("python", **NON)
        self.assertEqual(sans.stack, "python")
        self.assertIn("pas encore disponible", sans.raison)

    def test_phrase_a_plusieurs_raisons(self) -> None:
        choix = self.choix(**{**NON, "calcul": "oui", "automatique": "oui", "liens": "doute"})
        self.assertEqual(
            choix.raison,
            "il lui faut des calculs poussés, des actions sans clic et peut-être un lien avec un "
            "autre logiciel, une machine ou l'annuaire",
        )

    def test_blocs_mal_formes(self) -> None:
        for texte in ("questions = 3", "[questions]\ncalcul = 3", "[questions.calcul]\nmots = 3"):
            with self.subTest(texte=texte):
                self.assertEqual(choisir.choisir(choisir.lire_cadrage(texte)).stack, "python")
        with self.assertRaises(tomllib.TOMLDecodeError):
            choisir.lire_cadrage("[questions.calcul\n")


class Amorce(unittest.TestCase):
    def test_seulement_de_quoi_recueillir_le_besoin(self) -> None:
        fichiers = [p.relative_to(AMORCE).as_posix() for p in AMORCE.rglob("*") if p.is_file()]
        self.assertEqual(sorted(fichiers), ["CLAUDE.md", "docs/besoin.md", "docs/cadrage.toml"])
        for fichier in fichiers:  # aucune technique n'y est nommée (python3 lance la commande)
            texte = (AMORCE / fichier).read_text(encoding="utf-8")
            self.assertNotRegex(texte, r"Python|(?i:next\.?js|node)")

    def test_cadrage_livre_tout_a_poser(self) -> None:
        texte = (AMORCE / "docs/cadrage.toml").read_text(encoding="utf-8")
        self.assertEqual(choisir.lire_cadrage(texte), dict.fromkeys(CLES, "a-poser"))
        self.assertEqual(tuple(tomllib.loads(texte)["questions"]), CLES)


class Commande(unittest.TestCase):
    """choisir.py lancé sur le dépôt d'une app neuve."""

    def setUp(self) -> None:
        dossier = tempfile.TemporaryDirectory(prefix="choisir-")
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)
        self.app = self.dossier / "app"
        shutil.copytree(AMORCE, self.app)
        self.repondre(**{**NON, "calcul": "oui"})

    def repondre(self, **reponses: str) -> None:
        (self.app / "docs/cadrage.toml").write_text(cadrage(**reponses), encoding="utf-8")

    def lancer(self, *options: str, outils: tuple[str, ...] = ("make", "uv", "node", "npm"),
               socle: Path = RACINE) -> subprocess.CompletedProcess[str]:  # fmt: skip
        faux = self.dossier / "bin"
        shutil.rmtree(faux, ignore_errors=True)
        faux.mkdir()
        for outil in outils:
            (faux / outil).touch(0o755)
        script = socle / "scripts/choisir.py"
        return lancer(script, "--app", self.app, "--nom", "mon-app", *options, PATH=str(faux))

    def cadrer(self, *options: str, socle: Path = RACINE) -> subprocess.CompletedProcess[str]:
        """La porte de la plateforme, sur la même app."""
        script = socle / "outillage/cadrage.py"
        arguments = ("--socle", socle, "--app", self.app, "--porte", "--format", "json")
        return lancer(script, *arguments, *options)

    def constats(self, *options: str, socle: Path = RACINE) -> list[tuple[str, str]]:
        fini = self.cadrer(*options, socle=socle)
        self.assertEqual(fini.stderr, "")
        if fini.returncode == 0:
            return []
        return [(c["code"], c["message"]) for c in json.loads(fini.stdout)["constats"]]

    def fichiers(self) -> set[str]:
        return {p.relative_to(self.app).as_posix() for p in self.app.rglob("*") if p.is_file()}

    def nom_pose(self) -> str:
        return str(json.loads((self.app / "deploy.json").read_text(encoding="utf-8"))["nom"])

    def refuse(self, motif: str, *options: str, **reglages: Any) -> None:
        avant = self.fichiers()
        fini = self.lancer(*options, **reglages)
        self.assertEqual((fini.returncode, fini.stdout), (1, ""), fini.stderr)
        self.assertTrue(fini.stderr.startswith("Rien n'est posé : "), fini.stderr)
        self.assertIn(motif, fini.stderr)
        self.assertEqual(self.fichiers(), avant)

    def test_choisit_pose_et_dit_pourquoi(self) -> None:
        besoin = (self.app / "docs/besoin.md").read_text(encoding="utf-8")
        self.assertEqual([code for code, _ in self.constats()], ["C03"])
        fini = self.lancer()
        self.assertEqual((fini.returncode, fini.stderr), (0, ""))
        phrase = "Ton app sera faite en Python : il lui faut des calculs poussés."
        self.assertEqual(fini.stdout.splitlines()[0], f"À dire à la personne : « {phrase} »")
        self.assertEqual((self.app / "docs/besoin.md").read_text(encoding="utf-8"), besoin)
        self.assertEqual(
            (self.app / "CLAUDE.md").read_bytes(), (RACINE / "python/CLAUDE.md").read_bytes()
        )
        self.assertEqual(self.nom_pose(), "mon-app")
        self.assertEqual(self.constats("--deploy"), [])
        avant = self.fichiers()
        self.assertEqual(self.lancer().returncode, 0)  # relancé : rien ne change
        self.assertEqual(self.fichiers(), avant)

    def test_besoin_pas_recueilli(self) -> None:
        shutil.copy(AMORCE / "docs/cadrage.toml", self.app / "docs/cadrage.toml")
        self.refuse("calcul, fichiers, automatique, liens, volume")
        self.repondre(**{**NON, "liens": "peut-être"})
        self.refuse("pour : liens")
        (self.app / "docs/cadrage.toml").write_text("[questions\n", encoding="utf-8")
        self.refuse("docs/cadrage.toml absent ou illisible")
        (self.app / "docs/cadrage.toml").unlink()
        self.refuse("docs/cadrage.toml absent ou illisible")

    def test_outils_de_la_technique_choisie_seulement(self) -> None:
        self.refuse("cet ordinateur : make, uv.", outils=("node", "npm"))
        self.refuse("cet ordinateur : uv.", outils=("make",))
        self.assertEqual(self.lancer("--sans-outils", outils=()).returncode, 0)

    def test_fichier_etranger(self) -> None:
        (self.app / "clients.xlsx").write_bytes(b"PK")
        self.refuse("clients.xlsx")

    def test_reponses_changees_apres_la_pose(self) -> None:
        """Python reste juste tant que Next.js n'existe pas ; un fichier abîmé se répare."""
        self.assertEqual(self.lancer().returncode, 0)
        self.repondre(**NON)
        self.assertEqual(self.constats(), [])
        (self.app / "docs/cadrage.toml").write_text("[questions\n", encoding="utf-8")
        self.assertEqual([code for code, _ in self.constats()], ["C03"])
        (self.app / "docs/cadrage.toml").unlink()
        self.assertEqual(self.constats(), [])

    def test_technique_ecrite_a_la_main(self) -> None:
        self.assertEqual(self.lancer().returncode, 0)
        (self.app / ".squelette/stack.toml").write_text('stack = "nextjs"\n', encoding="utf-8")
        self.assertEqual([code for code, _ in self.constats()], ["C01"])

    def test_nextjs(self) -> None:
        """Next.js arrivé (dossier et nom dans STACKS) : le parcours le choisit, le pose et le
        contrôle, sans autre changement."""
        socle = socle_avec_nextjs(self.dossier / "socle")
        self.repondre(**NON)
        self.refuse("cet ordinateur : node, npm.", outils=("make", "uv"), socle=socle)
        fini = self.lancer(outils=("node", "npm"), socle=socle)
        self.assertEqual((fini.returncode, fini.stderr), (0, ""))
        self.assertIn("« Ton app sera faite en Next.js : elle est simple", fini.stdout)
        self.assertEqual((self.app / "CLAUDE.md").read_text("utf-8"), "# App Next.js\n")
        self.assertEqual(self.nom_pose(), "mon-app")
        self.assertFalse((self.app / "pyproject.toml").exists())
        self.assertEqual(self.constats("--deploy", socle=socle), [])

    def test_nextjs_a_la_porte(self) -> None:
        """Réponses changées après la pose, technique forcée : la plateforme refait le choix, dit
        quoi faire, et laisse sa technique à une app en ligne."""
        socle = socle_avec_nextjs(self.dossier / "socle")
        for reponses, posee, autre in (
            (NON, "nextjs", {**NON, "fichiers": "oui"}),
            ({**NON, "calcul": "oui"}, "python", NON),
        ):
            with self.subTest(posee=posee):
                shutil.rmtree(self.app)
                shutil.copytree(AMORCE, self.app)
                self.repondre(**reponses)
                self.assertEqual(self.lancer(socle=socle).returncode, 0)
                (self.app / "docs/cadrage.toml").write_text(cadrage(**autre), encoding="utf-8")
                self.refuse("Redonner accès", socle=socle)
                constats = [c for c in self.constats(socle=socle) if c[0] == "C03"]
                self.assertEqual(len(constats), 1)
                self.assertIn("Une réponse est fausse : corrige-la", constats[0][1])
                self.assertIn("« l'app change de technique »", constats[0][1])
                for en_ligne in (posee, ""):  # vide : le commit en ligne est illisible
                    constats = self.constats("--en-ligne", en_ligne, socle=socle)
                    self.assertNotIn("C03", [code for code, _ in constats])
                self.repondre(**reponses)  # réponses justes, mais une autre technique est en ligne
                autre_posee = "python" if posee == "nextjs" else "nextjs"
                constats = self.constats("--en-ligne", autre_posee, socle=socle)
                self.assertIn("sa technique ne change plus", dict(constats)["C03"])


if __name__ == "__main__":
    unittest.main()
