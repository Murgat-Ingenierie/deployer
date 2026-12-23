"""Vérifie un rapport JUnit de pytest ou de Node (ARCHITECTURE.md §8.2, job « tests »).

Usage :
    python3 junit.py --rapport junit-socle.xml --attendus <socle>/<technique>/tests/socle
    python3 junit.py --rapport junit-metier.xml --metier
                     [--format texte|github|json]

La CI lance deux processus de tests séparés, chacun avec son rapport :
- tests imposés (`--attendus`) : le processus ne collecte que tests/socle ; chaque test imposé
  (fonction `test_*` de chaque fichier test_*.py du dossier, ou ligne `test('…'` de chaque fichier
  *.test.ts, lu dans le socle et non dans l'app) doit figurer dans CE rapport, et aucun autre cas
  n'y est admis ;
- tests métier (`--metier`) : aucun cas de tests/socle n'y est admis.
Dans les deux cas : au moins un test, aucun échec, aucune erreur, aucun test sauté.
Constats au format du §7.1 ; codes : 0 rapport conforme, 1 constat bloquant, 2 erreur d'usage
ou interne.

Le rapport est écrit dans un conteneur où tourne le code de l'app : il est lu comme une donnée
non fiable (taille bornée, DOCTYPE et entités refusés).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

TAILLE_MAX = 50 * 1024 * 1024
NOMS_AFFICHES = 15
PHRASE_TESTS = "Des tests automatiques de l'app ne passent pas ; Claude corrige."
MODULE_SOCLE = "tests.socle"
# Début du message d'un échec venu d'un assert (et non d'une exception quelconque du code testé).
DEBUTS_ASSERTION = ("AssertionError", "assert ")
# pytest (9.2) raccourcit l'attribut message de <failure> et <error> : lignes entières tant
# qu'elles tiennent dans 500 caractères, puis cette note ; le rapport complet est le texte de
# l'élément. Un message de plusieurs lignes dont la deuxième est longue n'y garde que sa première
# ligne (« Saisies impossibles ou en erreur : ») : le refus qui suit, celui qu'un piège attend, est
# relu dans le texte de l'élément.
NOTE_DE_PYTEST = re.compile(
    r"\n\[(?:\+[0-9]+ more lines?|truncated); full report in element text\]\Z"
)
# Lignes de l'exception finale dans le rapport de pytest : « E » suivi du retrait de la source.
LIGNE_E = re.compile(r"E(?: +|$)")
# Node donne le fichier en chemin absolu, et ne le nomme pas dans classname.
FICHIER_NODE = re.compile(r"/(?:.*/)?(tests/[^/]+/[^/]+\.test\.ts)")
TEST_NODE = re.compile(r"^test\('([^'\\]+)'", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class Constat:
    code: str
    niveau: str
    chemin: str
    ligne: int
    message: str
    phrase: str


@dataclass(frozen=True, slots=True)
class Cas:
    classe: str
    nom: str
    fichier: str
    issue: str  # "succes" | "echec" (pendant le test) | "erreur" (collecte, fixture) | "saute"
    message: str = ""  # attribut message de <failure> ou <error>, nettoyé

    @property
    def par_assertion(self) -> bool:
        """Échec venu d'un assert du test, et non d'une exception (code muté, page cassée)."""
        return self.issue == "echec" and self.message.startswith(DEBUTS_ASSERTION)

    @property
    def identifiant(self) -> str:
        return nettoyer(f"{self.classe}::{self.nom}" if self.classe else self.nom)


@dataclass(frozen=True, slots=True)
class Totaux:
    tests: int = 0
    echecs: int = 0
    erreurs: int = 0
    sautes: int = 0


def nettoyer(texte: str, limite: int = 200) -> str:
    """Rend affichable sur une ligne une valeur venue de l'app."""
    propre = "".join(c if c.isprintable() else "?" for c in texte)
    return propre if len(propre) <= limite else propre[:limite] + "…"


class RapportInvalide(Exception):
    pass


def lire_rapport(chemin: Path) -> tuple[list[Cas], Totaux]:
    if chemin.is_symlink() or not chemin.is_file():
        raise RapportInvalide("rapport absent : les tests ne sont pas allés au bout")
    if chemin.stat().st_size > TAILLE_MAX:
        raise RapportInvalide("rapport trop volumineux")
    contenu = chemin.read_bytes()
    majuscules = contenu.upper()
    if b"<!DOCTYPE" in majuscules or b"<!ENTITY" in majuscules:
        raise RapportInvalide("rapport avec DOCTYPE ou entités, refusé")
    try:
        racine = ET.fromstring(contenu)
    except ET.ParseError as exc:
        raise RapportInvalide(f"XML invalide ({exc})") from exc
    if racine.tag not in ("testsuites", "testsuite"):
        raise RapportInvalide(f"racine inattendue <{nettoyer(racine.tag)}>")

    cas = [lire_cas(element) for element in racine.iter("testcase")]
    suites = [racine] if racine.tag == "testsuite" else list(racine.iter("testsuite"))
    totaux = Totaux(
        tests=somme(suites, "tests"),
        echecs=somme(suites, "failures"),
        erreurs=somme(suites, "errors"),
        sautes=somme(suites, "skipped") + somme(suites, "skips"),
    )
    return cas, totaux


def somme(suites: Iterable[ET.Element], attribut: str) -> int:
    total = 0
    for suite in suites:
        valeur = suite.get(attribut, "0")
        try:
            total += max(int(valeur), 0)
        except ValueError as exc:
            raise RapportInvalide(f"attribut {attribut} non entier") from exc
    return total


def message_complet(element: ET.Element) -> str:
    """Attribut message d'un <failure> ou <error>, complété par le texte de l'élément quand pytest
    l'a raccourci (NOTE_DE_PYTEST). Les lignes « E » du dernier bloc sont l'exception finale,
    ligne à ligne ; le début de l'attribut (« failed on setup with "… ») est gardé. Faute de les
    retrouver, l'attribut sans la note : un motif qui n'y est pas reste introuvable (fermé)."""
    message = element.get("message", "")
    note = NOTE_DE_PYTEST.search(message)
    if note is None:
        return message
    garde = message[: note.start()]
    blocs: list[list[str]] = [[]]
    for ligne in (element.text or "").splitlines():
        if LIGNE_E.match(ligne):
            blocs[-1].append(ligne)
        elif blocs[-1]:
            blocs.append([])
    lignes = next((b for b in reversed(blocs) if b), [])
    if not lignes:
        return garde
    retrait = len(lignes[0]) - len(lignes[0][1:].lstrip(" "))
    exception = "\n".join(
        ligne[retrait:] if ligne[1:retrait].strip() == "" else ligne[1:].lstrip(" ")
        for ligne in lignes
    )
    debut = exception.split("\n", 1)[0]
    position = garde.find(debut) if debut else -1
    if position < 0 or not exception.startswith(garde[position:]):
        return garde
    return garde[:position] + exception


def lire_cas(element: ET.Element) -> Cas:
    enfants = {enfant.tag: enfant for enfant in element}
    message = ""
    if "error" in enfants:
        issue = "erreur"
        message = message_complet(enfants["error"])
    elif "failure" in enfants:
        issue = "echec"
        message = message_complet(enfants["failure"])
    elif "skipped" in enfants:
        issue = "saute"
    else:
        issue = "succes"
    classe, fichier = element.get("classname", ""), element.get("file", "")
    if node := FICHIER_NODE.fullmatch(fichier):
        classe = fichier = node[1]
    return Cas(
        classe=classe,
        nom=element.get("name", ""),
        fichier=fichier,
        issue=issue,
        message=nettoyer(message, 500),
    )


def module_de(chemin: str) -> str:
    """tests/socle/test_x.py → tests.socle.test_x (classname des cas JUnit de pytest)."""
    return chemin.removesuffix(".py").replace("/", ".")


def du_socle(c: Cas) -> bool:
    """Cas d'un module de tests/socle, erreur de collecte d'un de ces fichiers comprise."""
    if c.fichier.startswith("tests/socle/"):
        return True
    # Erreur de collecte : classname vide, nom = module ou chemin du fichier.
    noms = (c.classe,) if c.classe else (c.nom, module_de(c.nom))
    return any(nom == MODULE_SOCLE or nom.startswith(MODULE_SOCLE + ".") for nom in noms)


@dataclass(frozen=True, slots=True)
class Attendu:
    """Un test imposé : classname JUnit (module ou module.Classe ; pour Node, le fichier) et nom."""

    fichier: str
    classe: str
    nom: str


def tests_imposes(fichier: Path) -> list[Attendu]:
    """Tests d'un fichier de tests imposés : lignes test('…' (Node), ou fonctions test_* (collecte
    par défaut de pytest), où une classe Test* compte par ses méthodes test_*.

    Lu dans le socle (source sûre), jamais dans l'app.
    """
    relatif = f"tests/socle/{fichier.name}"
    source = fichier.read_text(encoding="utf-8")
    if fichier.suffix == ".ts":
        return [Attendu(relatif, relatif, nom) for nom in TEST_NODE.findall(source)]
    module = module_de(relatif)
    arbre = ast.parse(source, filename=relatif)
    trouves: list[Attendu] = []
    for noeud in arbre.body:
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
            if noeud.name.startswith("test"):
                trouves.append(Attendu(relatif, module, noeud.name))
        elif isinstance(noeud, ast.ClassDef) and noeud.name.startswith("Test"):
            trouves.extend(
                Attendu(relatif, f"{module}.{noeud.name}", methode.name)
                for methode in noeud.body
                if isinstance(methode, ast.FunctionDef | ast.AsyncFunctionDef)
                and methode.name.startswith("test")
            )
    return trouves


def correspond(c: Cas, classe: str, nom: str) -> bool:
    """Le cas est ce test (ou l'un de ses jeux de paramètres, « nom[...] »)."""
    return c.classe == classe and (c.nom == nom or c.nom.startswith(nom + "["))


def depuis_identifiant(identifiant: str) -> tuple[str, str]:
    """Identifiant pytest → (classname, nom) JUnit.

    tests/socle/test_x.py::test_y → (tests.socle.test_x, test_y) ;
    tests/socle/test_x.py::TestC::test_y[a] → (tests.socle.test_x.TestC, test_y[a]).
    """
    parties = identifiant.split("::")
    if len(parties) < 2 or not parties[0].endswith(".py") or not all(parties):
        raise ValueError(f"identifiant de test invalide : {identifiant!r}")
    classe = ".".join([module_de(parties[0]), *parties[1:-1]])
    return classe, parties[-1]


def cas_du_test(cas: Iterable[Cas], identifiant: str) -> list[Cas]:
    """Les cas de ce test (un par jeu de paramètres)."""
    classe, nom = depuis_identifiant(identifiant)
    return [c for c in cas if correspond(c, classe, nom)]


def en_echec(cas: Iterable[Cas], identifiant: str, *, par_assertion: bool = False) -> bool:
    """Au moins un cas de ce test a échoué pendant son exécution.

    Une erreur (collecte, fixture, démarrage de l'app) ne compte pas : le test n'a pas tourné, il
    ne prouve rien (voir en_erreur). Avec par_assertion, l'échec doit venir d'un assert du test.
    """
    return any(
        c.par_assertion if par_assertion else c.issue == "echec"
        for c in cas_du_test(cas, identifiant)
    )


def en_erreur(cas: Iterable[Cas], identifiant: str) -> bool:
    """Au moins un cas de ce test a fini en erreur avant de tourner (collecte, fixture)."""
    return any(c.issue == "erreur" for c in cas_du_test(cas, identifiant))


def liste(cas: list[Cas]) -> str:
    noms = ", ".join(c.identifiant for c in cas[:NOMS_AFFICHES])
    return noms + (", …" if len(cas) > NOMS_AFFICHES else "")


def bloquant(code: str, message: str, chemin: str = "tests", ligne: int = 0) -> Constat:
    return Constat(code, "bloquant", chemin, ligne, message, PHRASE_TESTS)


def verifier_issues(cas: list[Cas], totaux: Totaux) -> list[Constat]:
    """Au moins un test ; ni échec, ni erreur, ni test sauté (cas ou totaux des suites)."""
    constats: list[Constat] = []
    if max(len(cas), totaux.tests) == 0:
        message = "Aucun test n'a tourné : regarde la sortie des tests."
        constats.append(bloquant("J02", message))
    echecs = [c for c in cas if c.issue == "echec"]
    if echecs or totaux.echecs:
        nombre = max(len(echecs), totaux.echecs)
        message = f"{nombre} test(s) en échec : {liste(echecs)}. Corrige le code ou le test."
        constats.append(bloquant("J03", message))
    erreurs = [c for c in cas if c.issue == "erreur"]
    if erreurs or totaux.erreurs:
        nombre = max(len(erreurs), totaux.erreurs)
        message = (
            f"{nombre} erreur(s) (collecte, fixture ou import) : {liste(erreurs)}. "
            "Lis la trace dans le journal."
        )
        constats.append(bloquant("J04", message))
    sautes = [c for c in cas if c.issue == "saute"]
    if sautes or totaux.sautes:
        nombre = max(len(sautes), totaux.sautes)
        message = (
            f"{nombre} test(s) sauté(s) ou xfail : {liste(sautes)}. Un test sauté compte comme "
            "un échec : fais-le passer, ne le saute pas."
        )
        constats.append(bloquant("J05", message))
    return constats


def verifier_imposes(cas: list[Cas], attendus: list[Attendu]) -> list[Constat]:
    """Rapport des tests imposés : tous présents, et rien d'autre."""
    constats: list[Constat] = []
    intrus = [c for c in cas if not du_socle(c)]
    if intrus:
        message = (
            f"Cas étrangers dans le rapport des tests imposés : {liste(intrus)}. Ce processus "
            "ne collecte que tests/socle."
        )
        constats.append(bloquant("J07", message))
    manquants: dict[str, list[str]] = {}
    for attendu in attendus:
        if not any(correspond(c, attendu.classe, attendu.nom) for c in cas):
            manquants.setdefault(attendu.fichier, []).append(attendu.nom)
    for fichier, noms in manquants.items():
        message = (
            f"Tests imposés absents du rapport ({fichier}) : {', '.join(noms[:NOMS_AFFICHES])}. "
            "Les tests imposés par le socle doivent tous tourner."
        )
        constats.append(bloquant("J06", message, chemin=fichier, ligne=1))
    return constats


def verifier_metier(cas: list[Cas]) -> list[Constat]:
    """Rapport des tests métier : aucun cas des tests imposés."""
    intrus = [c for c in cas if du_socle(c)]
    if not intrus:
        return []
    message = (
        f"Cas des tests imposés dans le rapport des tests métier : {liste(intrus)}. Les tests "
        "imposés tournent dans leur propre processus ; un test métier n'importe ni ne relance "
        "tests/socle."
    )
    return [bloquant("J07", message)]


def verifier(cas: list[Cas], totaux: Totaux, attendus: list[Attendu] | None) -> list[Constat]:
    """Constats d'un rapport ; `attendus` : tests imposés (rapport du socle), None : métier."""
    role = verifier_metier(cas) if attendus is None else verifier_imposes(cas, attendus)
    return verifier_issues(cas, totaux) + role


def echapper_donnee(texte: str) -> str:
    return texte.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def echapper_propriete(texte: str) -> str:
    return echapper_donnee(texte).replace(":", "%3A").replace(",", "%2C")


def formater(constats: list[Constat], format_sortie: str) -> str:
    """Constats au format du §7.1 (une ligne chacun, ou un objet JSON)."""
    if format_sortie == "json":
        bloquant = any(c.niveau == "bloquant" for c in constats)
        return json.dumps(
            {"constats": [asdict(c) for c in constats], "bloquant": bloquant}, ensure_ascii=False
        )
    lignes = []
    for c in constats:
        if format_sortie == "github":
            commande = "error" if c.niveau == "bloquant" else "warning"
            proprietes = f"title={echapper_propriete(c.code)}"
            if c.ligne > 0:
                proprietes = (
                    f"file={echapper_propriete(c.chemin)},line={c.ligne},{proprietes}"
                )
            message = f"{c.message} — Pour la personne : {c.phrase}"
            lignes.append(f"::{commande} {proprietes}::{echapper_donnee(message)}")
        else:
            lignes.append(
                f"{c.chemin}:{c.ligne}: {c.code} [{c.niveau}] {c.message} "
                f"— Pour la personne : {c.phrase}"
            )
    return "\n".join(lignes)


def analyser_arguments(arguments: list[str] | None) -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(description="Vérifie un rapport JUnit.")
    analyseur.add_argument("--rapport", required=True, type=Path, help="fichier junit.xml")
    role = analyseur.add_mutually_exclusive_group(required=True)
    role.add_argument(
        "--attendus", type=Path, help="dossier tests/socle du socle : rapport des tests imposés"
    )
    role.add_argument("--metier", action="store_true", help="rapport des tests métier")
    analyseur.add_argument("--format", choices=("texte", "github", "json"), default="texte")
    return analyseur.parse_args(arguments)


def lire_attendus(dossier: Path) -> list[Attendu]:
    attendus: list[Attendu] = []
    for fichier in sorted([*dossier.glob("test_*.py"), *dossier.glob("*.test.ts")]):
        attendus.extend(tests_imposes(fichier))
    return attendus


def principal(arguments: list[str] | None = None) -> int:
    options = analyser_arguments(arguments)
    attendus: list[Attendu] | None = None
    if options.attendus is not None:
        try:
            attendus = lire_attendus(options.attendus)
        except (OSError, SyntaxError, UnicodeDecodeError) as exc:
            print(f"Tests imposés illisibles dans {options.attendus} : {exc}", file=sys.stderr)
            return 2
        if not attendus:
            print(f"Aucun test imposé dans {options.attendus} : chemin erroné ?", file=sys.stderr)
            return 2
    try:
        cas, totaux = lire_rapport(options.rapport)
    except (RapportInvalide, OSError) as exc:
        constat = Constat(
            "J01",
            "bloquant",
            "tests",
            0,
            f"Rapport JUnit inutilisable : {nettoyer(str(exc))}. Regarde la sortie des tests.",
            PHRASE_TESTS,
        )
        print(formater([constat], options.format))
        return 1
    constats = verifier(cas, totaux, attendus)
    if constats:
        print(formater(constats, options.format))
        return 1
    if options.format == "json":
        print(formater([], "json"))
    else:
        quoi = "tests imposés" if attendus is not None else "tests métier"
        print(f"Rapport JUnit conforme ({quoi}) : {len(cas)} test(s), tous passés.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
