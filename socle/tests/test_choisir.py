"""Tests de la règle de choix de l'amorce (amorce/.amorce/choisir.py, ARCHITECTURE.md §9).

Bibliothèque standard seulement. La règle est essayée directement sur des réponses, puis le script
est lancé comme « make proposer » sur une copie de l'amorce dans un dossier temporaire.
"""

from __future__ import annotations

import datetime
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from types import ModuleType

sys.dont_write_bytecode = True
RACINE = Path(__file__).resolve().parents[1]
AMORCE = RACINE / "amorce"
SCRIPT = AMORCE / ".amorce" / "choisir.py"
CLES = ("calcul", "fichiers", "automatique", "liens", "volume")


def charger() -> ModuleType:
    spec = importlib.util.spec_from_file_location("choisir_essai", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cadrage(**reponses: str | tuple[str, str]) -> str:
    """TOML de cadrage : cle="oui" ou cle=("oui", "mots de la personne") ; absentes omises."""
    lignes: list[str] = []
    for cle, valeur in reponses.items():
        reponse, mots = valeur if isinstance(valeur, tuple) else (valeur, "")
        lignes += [f"[questions.{cle}]", f"reponse = {json.dumps(reponse)}",
                   f"mots = {json.dumps(mots, ensure_ascii=False)}", ""]
    return "\n".join(lignes)


class Regle(unittest.TestCase):
    def setUp(self) -> None:
        self.module = charger()
        dossier = tempfile.TemporaryDirectory(prefix="choisir-")
        self.addCleanup(dossier.cleanup)
        self.fichier = Path(dossier.name) / "cadrage.toml"

    def choix(self, texte: str, disponibles: tuple[str, ...] = ("python",)) -> object:
        self.fichier.write_text(texte, encoding="utf-8")
        return self.module.choisir(self.module.lire_cadrage(self.fichier), disponibles)

    def test_disponibles_en_v0_1(self) -> None:
        self.assertEqual(self.module.DISPONIBLES, ("python",))
        self.assertEqual([cle for cle, _ in self.module.QUESTIONS], list(CLES))

    def test_cadrage_livre_tout_a_poser(self) -> None:
        reponses = self.module.lire_cadrage(AMORCE / "docs" / "cadrage.toml")
        self.assertEqual([r.valeur for r in reponses], ["a-poser"] * 5)
        choix = self.module.choisir(reponses)
        self.assertEqual(choix.stack, "python")
        self.assertEqual(len(choix.raisons), 5)
        self.assertTrue(all("Pas encore posée" in r for r in choix.raisons))

    def test_un_oui_suffit(self) -> None:
        choix = self.choix(cadrage(calcul=("oui", "calcul des primes au prorata"), fichiers="non",
                                   automatique="non", liens="non", volume="non"))
        self.assertEqual(choix.stack, "python")
        self.assertEqual(len(choix.raisons), 1)
        self.assertIn("1. Calcul", choix.raisons[0])
        self.assertIn("« calcul des primes au prorata »", choix.raisons[0])

    def test_un_doute_suffit(self) -> None:
        choix = self.choix(cadrage(calcul="non", fichiers="non", automatique="non", liens="non",
                                   volume=("doute", "peut-être 200 saisies le lundi")))
        self.assertEqual(choix.stack, "python")
        self.assertIn("Doute", choix.raisons[0])
        self.assertIn("peut-être 200 saisies", choix.raisons[0])

    def test_question_absente_ou_non_posee(self) -> None:
        choix = self.choix(cadrage(calcul="non", fichiers="non", automatique="non",
                                   liens="a-poser"))
        self.assertEqual(choix.stack, "python")
        self.assertEqual(len(choix.raisons), 2)
        self.assertIn("4. Lien", choix.raisons[0])
        self.assertIn("5. Plus de", choix.raisons[1])

    def test_reponse_inconnue_comptee_comme_doute(self) -> None:
        choix = self.choix(cadrage(calcul="peut-etre", fichiers="non", automatique="non",
                                   liens="non", volume="non"))
        self.assertEqual(choix.stack, "python")
        self.assertIn("non reconnue", choix.raisons[0])

    def test_reponses_normalisees(self) -> None:
        choix = self.choix(cadrage(calcul=" NON ", fichiers="Non", automatique="non",
                                   liens="non", volume="non"))
        self.assertIn("Next.js", choix.raisons[0])

    def test_cinq_non_sans_nextjs(self) -> None:
        choix = self.choix(cadrage(**dict.fromkeys(CLES, "non")))
        self.assertEqual(choix.stack, "python")
        self.assertEqual(len(choix.raisons), 1)
        self.assertIn("pas encore disponible", choix.raisons[0])

    def test_cinq_non_avec_nextjs(self) -> None:
        choix = self.choix(cadrage(**dict.fromkeys(CLES, "non")), ("python", "nextjs"))
        self.assertEqual(choix.stack, "nextjs")

    def test_un_oui_avec_nextjs_reste_python(self) -> None:
        reponses = dict.fromkeys(CLES, "non")
        reponses["liens"] = "oui"
        self.assertEqual(self.choix(cadrage(**reponses), ("python", "nextjs")).stack, "python")

    def test_toml_illisible(self) -> None:
        self.fichier.write_text("[questions.calcul\n", encoding="utf-8")
        with self.assertRaises(tomllib.TOMLDecodeError):
            self.module.lire_cadrage(self.fichier)

    def test_chaine_toml(self) -> None:
        texte = 'guillemet " barre \\ retour\nà la ligne, tab\t, suppr \x7f, é'
        valeur = tomllib.loads(f"x = {self.module.chaine_toml(texte)}")["x"]
        self.assertEqual(valeur, texte)


class Script(unittest.TestCase):
    """Le script lancé comme par « make proposer », sur une copie de l'amorce."""

    def setUp(self) -> None:
        dossier = tempfile.TemporaryDirectory(prefix="choisir-")
        self.addCleanup(dossier.cleanup)
        self.amorce = Path(dossier.name) / "amorce"
        (self.amorce / "docs").mkdir(parents=True)
        (self.amorce / ".amorce").mkdir()
        shutil.copy(SCRIPT, self.amorce / ".amorce" / "choisir.py")
        shutil.copy(AMORCE / "docs" / "cadrage.toml", self.amorce / "docs" / "cadrage.toml")

    def lancer(self, *options: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", "-B", str(self.amorce / ".amorce" / "choisir.py"), *options],
            capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
        )

    def test_sortie_texte(self) -> None:
        resultat = self.lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertTrue(resultat.stdout.startswith("Stack proposée : Python\nRaisons :\n- 1."))
        self.assertFalse((self.amorce / "docs" / "proposition.toml").exists())

    def test_sortie_json(self) -> None:
        (self.amorce / "docs" / "cadrage.toml").write_text(
            cadrage(calcul=("oui", "des « primes »"), fichiers="non", automatique="non",
                    liens="non", volume="non"), encoding="utf-8")
        resultat = self.lancer("--json")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        donnees = json.loads(resultat.stdout)
        self.assertEqual(donnees["stack"], "python")
        self.assertEqual(len(donnees["raisons"]), 1)
        self.assertEqual(donnees["reponses"]["calcul"], {"reponse": "oui",
                                                        "mots": "des « primes »"})
        self.assertEqual(set(donnees["reponses"]), set(CLES))

    def test_proposer(self) -> None:
        (self.amorce / "docs" / "cadrage.toml").write_text(
            cadrage(**dict.fromkeys(CLES, "non")), encoding="utf-8")
        resultat = self.lancer("--proposer")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("Suite : demande à un dev", resultat.stdout)
        self.assertIn("« Valider »", resultat.stdout)
        proposition = tomllib.loads(
            (self.amorce / "docs" / "proposition.toml").read_text(encoding="utf-8"))
        self.assertEqual(proposition["stack"], "python")
        self.assertIsInstance(proposition["date"], datetime.date)
        self.assertEqual(len(proposition["raisons"]), 1)

    def test_cadrage_absent_ou_illisible(self) -> None:
        cadre = self.amorce / "docs" / "cadrage.toml"
        cadre.write_text("[questions\n", encoding="utf-8")
        resultat = self.lancer()
        self.assertEqual(resultat.returncode, 2)
        self.assertIn("docs/cadrage.toml absent ou illisible", resultat.stderr)
        cadre.unlink()
        self.assertEqual(self.lancer("--json").returncode, 2)

    def test_usage(self) -> None:
        self.assertEqual(self.lancer("--json", "--proposer").returncode, 2)
        self.assertEqual(self.lancer("--inconnue").returncode, 2)


if __name__ == "__main__":
    unittest.main()
