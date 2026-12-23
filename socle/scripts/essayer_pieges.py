#!/usr/bin/env python3
"""Essaie les pièges : le témoin passe, chaque piège échoue pour sa raison (ARCHITECTURE.md §10).

Usage :
    python3 scripts/essayer_pieges.py [--statique | --local --python PY] [--piege NOM ...]
                                      [--mutants | --mutant NOM ...] [--tranche I/N]
                                      [--travail DIR] [--option-pytest OPT ...]
    python3 scripts/essayer_pieges.py --preparer-temoin DIR
    python3 scripts/essayer_pieges.py --local --python PY --balayer-exemptions [--garde ID ...]

1. Le témoin (socle posé + temoins/python) doit passer socle_check sans aucun constat.
2. Chaque piège (pieges/python/<nnn-nom>/, surcouche sur le témoin) est assemblé puis contrôlé :
   - codes S.. statiques de son ATTENDU : socle_check verifier doit les relever en bloquant (au
     moins ceux-là) ;
   - piège d'exécution (ATTENDU sans code S.. statique) : socle_check ne doit rien bloquer, sinon
     le piège ne prouve rien sur les contrôles d'exécution ;
   - piège en profondeur (codes S.. statiques et lignes d'exécution) : un défaut que la lecture du
     code voit désormais, et que l'exécution doit voir aussi. socle_check relève les codes S..,
     puis l'exécution est essayée comme pour un piège d'exécution ;
   - « tests <identifiant pytest> <motif> » : ce test précis doit échouer PAR UN ASSERT pendant
     qu'il tourne (issue « échec » du rapport JUnit de son processus, message qui commence par
     AssertionError : celui des tests imposés pour tests/socle/…, celui des tests métier sinon),
     et le message de l'échec doit contenir <motif> (texte exact, sur une ligne, sans « # »).
     Le motif désigne UN assert du test : lu dans la source du test, il reprend au moins 10
     caractères du texte écrit dans le message de cet assert (une valeur {…} ne compte pas) et
     d'aucun autre assert du même test ; sinon l'ATTENDU est refusé (« AssertionError », « GET »,
     « : » ou le nom d'un modèle ne désignent rien). Un test vidé de cet assert rend le piège
     NON DÉTECTÉ. « … » entouré d'espaces vaut n'importe quel texte (morceaux dans l'ordre ;
     les 10 caractères comptent dans un seul morceau). Un assert qui recense toute erreur d'une
     page (ASSERTS_DE_TOUTE_ERREUR : « Pages GET en erreur ou qui écrivent », « Saisies
     impossibles ou en erreur ») ne désigne pas un défaut : le motif va alors jusqu'au refus du
     socle (« … -> 500 (RequeteRefusee: requête refusée : … »), 20 caractères d'un texte de
     python/socle ; une AttributeError d'un piège cassé ne le satisfait pas ;
     Ne suffisent pas : qu'un autre test échoue ; une erreur avant le test (collecte, fixture,
     démarrage refusé) ; une exception qui traverse le test (le test n'a rien vérifié : vidé de
     ses assert, il échouerait encore) ; un assert dont le message ne dit pas le défaut attendu ;
   - « tests-erreur <identifiant pytest> <motif> » : ce test doit finir en erreur avant de
     tourner, avec <motif> dans le message (ex. : « RuntimeError: route sans identité », le socle
     refuse de démarrer l'app). Le piège prouve alors une garde du socle, pas le test ; une autre
     erreur (AttributeError d'un piège cassé, API changée) ne compte pas. Le motif reprend au
     moins 10 caractères du texte fixe d'un message levé par le socle (le type ne compte pas) ;
   - codes de l'étape tests (S25, couverture) : relevés par socle_check couverture sur la
     couverture combinée des deux processus pytest, comme à l'étape tests de la CI ;
   - « migrations <motif> » (lot migrations) : le contrôle des migrations de l'étape tests
     (base vide, alembic upgrade head puis alembic check) échoue, et sa sortie contient <motif>.
     Le motif reprend au moins 10 caractères qui se suivent d'un texte écrit dans python/socle ou
     python/migrations (refus de la barrière d'exécution des migrations) : une migration cassée
     pour une autre raison ne compte pas. Le témoin, lui, passe ce contrôle (mode complet et
     --local : contre-épreuve, la barrière admet sa migration) ;
   - B.. : l'étape execution échoue et la boîte noire relève ces codes.
3. Mutants (MUTANTS, plus bas) : le témoin, parfois avec un piège, reçoit une mutation du code
   du paquet socle (une garde retirée) ou d'une aide de tests/socle (privée de son objet),
   repérée par son nom : corps remplacé (Mutation), texte exact remplacé dans la fonction
   (Substitution) ou classes de base changées (Heritage). Chaque test imposé nommé doit alors
   échouer par un assert dont le message contient son motif (même règle que les pièges, sans
   l'unicité : les asserts d'une boucle ont le même message). Un mutant prouve qu'un test
   imposé n'est pas vide : vidé, ou privé de ce qu'il cherche (est_fiche → False), il
   laisserait passer le défaut. Une mutation qui ne s'applique plus (fonction disparue, texte
   absent ou d'une autre forme) est un échec explicite.
   Contrôle du mutant : avec des surcouches, la même app SANS la mutation est essayée d'abord ;
   chaque test nommé doit y avoir l'issue du socle réel (passer, ou celle que l'ATTENDU de sa
   surcouche donne). Sinon le mutant est NON TUÉ (« contrôle du mutant ») : la garde du socle
   réel ne tient plus sur cette app, même si la mutation est ensuite vue. Sans surcouche, l'app
   sans mutation est le témoin, essayé avant tout.
4. Inventaire (pieges/python/INVENTAIRE.toml, vérifié par tests/test_pieges.py), exact dans les
   deux sens à chaque grain :
   - chaque test imposé a ses mutants, ses pièges ou une exemption écrite ;
   - section [gardes] : chaque GARDE du socle (fonction ou méthode de python/socle qui lève un
     refus qu'elle crée, qu'elle rende une valeur ou non, relevée dans l'AST) et chaque
     DÉCIDEUR (fonction du socle appelée par une garde ou un décideur, qui rend une décision :
     bool, str | None, list[str], ou rien sans lever) a les mutants qui la visent, les pièges
     dont un motif cite l'un de ses refus, ou une exemption écrite. Une garde ou un décideur
     ajouté au socle sans entrée est refusé ;
   - section [asserts] : chaque assert d'un test imposé (étiqueté par le plus long texte fixe de
     son message) est désigné par le motif d'un mutant ou d'un piège, ou rangé dans une
     catégorie dont la raison est écrite. Un assert ajouté sans motif est refusé.

Modes :
   - complet (défaut) : étapes tests et execution de outillage/controler.sh, avec docker ; le
     témoin doit d'abord les passer ; pièges puis mutants. L'étape tests complète (image, mypy,
     deux pytest sous coverage, couverture, migrations) tourne pour le témoin et pour les pièges
     qui attendent S25 ou « migrations » ; l'étape execution pour ceux qui attendent un B.. .
     Un mutant, et un piège qui ne nomme que des tests, lancent seulement pytest sur les tests
     nommés, dans l'image de tests du témoin construite une fois : app montée en
     lecture seule, options des conteneurs lues dans controler.sh. Si l'app n'a pas les mêmes
     pyproject.toml et uv.lock que le témoin, l'étape tests complète reprend ;
   - --statique : socle_check seulement (ni docker ni réseau) ; pas de mutant ;
   - --local --python PY : sans docker, les deux processus pytest de la CI (tests imposés seuls,
     puis tests métier) tournent sur l'hôte avec l'interpréteur PY, qui doit avoir les dépendances
     de l'app. Pour le témoin et les pièges qui attendent S25, chacun sous coverage avec la
     configuration de la CI (lue dans controler.sh), puis couverture combinée et socle_check
     couverture. Pour le témoin et les lignes « migrations », alembic upgrade head puis alembic
     check sur une base vide, variables de deploy.json à la valeur factice de controler.sh. Les
     codes B.. ne sont pas essayés. Pièges puis mutants. Réservé au socle et à ses pièges : le
     code de l'app s'exécute sur l'hôte.
   - --mutants : les mutants seulement (avec --local, ou en mode complet) ; --piege et --mutant
     restreignent l'essai aux pièges et mutants nommés.
   - --tranche I/N : la I-ème de N parts de la sélection (pièges et mutants), réparties de façon
     stable selon leur budget de durée (BUDGETS, plus bas) ; le témoin est essayé dans chaque
     tranche. La CI du socle lance les N tranches en parallèle (job « pieges », matrice) ;
     tests/test_ci.py relie son délai au budget de la tranche la plus chargée.
   - --balayer-exemptions (avec --local) : outil d'entretien, lancé à la main avant chaque
     version. Chaque garde ou décideur que [gardes] exempte est neutralisé à son
     tour (refus retirés, ou décision permissive), et tous les tests imposés tournent : ceux qui
     échouent alors sont listés, l'exemption est à remplacer par un mutant. --garde restreint
     le balayage. Code 1 si une exemption est vue par un test imposé.
   - --preparer-temoin DIR : assemble seulement le témoin dans DIR, avec son uv.lock (utilisé par
     le job « unitaires » de la CI du socle, qui en installe les paquets).
Les deux processus pytest tournent avec PYTEST_DISABLE_PLUGIN_AUTOLOAD=1, comme en CI.

uv.lock : l'image de l'app s'installe depuis ce verrou. Tant que temoins/python/uv.lock n'est pas
versionné (à générer par un dev), le mode complet et --preparer-temoin le produisent avec l'uv
épinglé des outils de CI (réseau nécessaire) et le signalent en avertissement.

Fichier ATTENDU : un code par ligne (S10, S25, B07, « tests tests/socle/test_x.py::test_y
<motif> », « tests-erreur tests/socle/test_x.py::test_y <motif> », « migrations <motif> »), « # »
pour un commentaire.
Codes de sortie : 0 tout est conforme ; 1 témoin en défaut, piège non détecté ou mutant non
tué ; 2 erreur.
"""

from __future__ import annotations

import argparse
import ast
import functools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from assembler import ATTENDU, assembler, lire_liste  # noqa: E402
from poser_socle import SOCLE, Refus  # noqa: E402
from referentiel import produire  # noqa: E402

sys.path.insert(0, str(SOCLE / "outillage"))

import junit  # noqa: E402
from socle_check.messages import CODES, REGLES_PAR_STACK  # noqa: E402

PIEGES = SOCLE / "pieges" / "python"
TEMOIN = SOCLE / "temoins" / "python"
OUTILLAGE = SOCLE / "outillage"
CONTROLER = OUTILLAGE / "controler.sh"
CONFIG_PYTEST = OUTILLAGE / "configs" / "pytest.ini"
TESTS_IMPOSES = SOCLE / "python" / "tests" / "socle"
NOM_APP = "temoin"
TESTS = "tests"
TESTS_ERREUR = "tests-erreur"
PREFIXE_TESTS = TESTS + " "
# Ligne d'ATTENDU qui nomme un test, et l'issue exigée dans le rapport JUnit : « echec » par un
# assert, ou « erreur » avant que le test ne tourne.
ISSUES_ATTENDUES = {TESTS: "echec", TESTS_ERREUR: "erreur"}
DOSSIER_SOCLE = "tests/socle/"
# Codes S.. de socle_check verifier (lecture du code) ; les autres (S25) se relèvent à l'étape
# tests, par socle_check couverture sur la couverture combinée des deux processus pytest.
CODES_STATIQUES = REGLES_PAR_STACK["python"]
CODES_DE_L_ETAPE_TESTS = CODES - CODES_STATIQUES
MOTIF_B = re.compile(r"B(0[1-9]|1[0-3])")
MOTIF_IDENTIFIANT = re.compile(r"tests/[a-z0-9_/]+\.py(::[A-Za-z_][\w\[\]-]*)+")
# « tests <identifiant> <motif> » : le motif (texte exact attendu dans le message de l'échec ou
# de l'erreur) est obligatoire.
MOTIF_LIGNE_TEST = re.compile(rf"({TESTS}|{TESTS_ERREUR}) +(\S+) +(\S.*)")
MOTIF_ABREGER = re.compile(rf"({TESTS}|{TESTS_ERREUR}) +(\S+)(?: .*)?")
MOTIF_CONSTAT_B = re.compile(r"\b(B[0-9]{2}) \[bloquant\]")
# Configuration de coverage de l'étape tests : écrite par controler.sh (source unique), relue ici
# pour le mode --local.
MOTIF_CONFIG_COUVERTURE = re.compile(
    r"^ecrire_config_couverture\(\) \{\n  cat <<'FIN'\n(.*?)\nFIN\n\}$", re.MULTILINE | re.DOTALL
)
MOTIF_ECHEC = re.compile(r"^ÉCHEC Étape (\w+) : en échec : (.*)$", re.MULTILINE)
# « migrations <motif> » : le contrôle des migrations de l'étape tests échoue, avec le motif.
MIGRATIONS = "migrations"
MOTIF_LIGNE_MIGRATIONS = re.compile(rf"{MIGRATIONS} +(\S.*)")
# Titre de ce contrôle dans controler.sh (étape tests) et valeur donnée aux variables de
# deploy.json : lus dans controler.sh, source unique (tests/test_pieges.py le vérifie).
MOTIF_TITRE_MIGRATIONS = re.compile(r'lancer "(Migrations : [^"]+)" docker run')
MOTIF_VALEUR_FACTICE = re.compile(r'readonly VALEUR_FACTICE="([^"]+)"')
# Processus pytest de la CI (outillage/controler.sh, etape_tests) : nom, cible.
PROCESSUS = (
    ("socle", ["tests/socle"]),
    ("metier", ["--ignore=tests/socle", "tests"]),
)
# Comme en CI (controler.sh) : aucun greffon pytest chargé d'office depuis les paquets installés.
SANS_GREFFONS = {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}


@dataclass
class Resultat:
    nom: str
    attendus: list[str]
    obtenus: list[str] = field(default_factory=list)
    defauts: list[str] = field(default_factory=list)
    reporte: str = ""  # ce qui n'a pas été lancé dans ce mode
    mutant: bool = False

    @property
    def detecte(self) -> bool:
        return not self.defauts

    @property
    def verdict(self) -> str:
        if self.defauts:
            rate = "NON TUÉ" if self.mutant else "NON DÉTECTÉ"
            return f"{rate} : " + " ; ".join(self.defauts)
        if self.mutant:
            return "tué"
        if self.reporte:
            return f"détecté ({self.reporte})" if self.obtenus else self.reporte
        return "détecté"


@dataclass(frozen=True)
class Attente:
    """Ligne « tests » ou « tests-erreur » d'un ATTENDU."""

    identifiant: str  # identifiant pytest, ex. « tests/socle/test_x.py::test_y »
    issue: str  # « echec » (par un assert, pendant le test) ou « erreur » (avant le test)
    motif: str  # texte exact attendu dans le message de l'échec ou de l'erreur


def attentes(codes: Sequence[str]) -> list[Attente]:
    """Attentes des lignes « tests <id> <motif> » et « tests-erreur <id> <motif> »."""
    trouves = []
    for code in codes:
        ligne = MOTIF_LIGNE_TEST.fullmatch(code.strip())
        if ligne is not None:
            issue = ISSUES_ATTENDUES[ligne.group(1)]
            trouves.append(Attente(ligne.group(2), issue, ligne.group(3).strip()))
    return trouves


def motifs_de_migration(codes: Sequence[str]) -> list[str]:
    """Motifs des lignes « migrations <motif> »."""
    return [
        trouve.group(1).strip()
        for code in codes
        if (trouve := MOTIF_LIGNE_MIGRATIONS.fullmatch(code.strip())) is not None
    ]


def tests_nommes(codes: Sequence[str]) -> list[str]:
    """Identifiants pytest des lignes « tests » et « tests-erreur »."""
    return [attente.identifiant for attente in attentes(codes)]


def processus_du_test(identifiant: str) -> str:
    """Processus pytest de la CI qui lance ce test : « socle » (tests/socle), sinon « metier »."""
    return "socle" if identifiant.startswith(DOSSIER_SOCLE) else "metier"


def cibles_des_processus(selection: Sequence[str]) -> list[tuple[str, list[str]]]:
    """Processus à lancer et leur cible : tous, chacun sur sa cible de la CI, sans sélection ;
    sinon ceux qui ont un test sélectionné, chacun sur ses seuls tests."""
    if not selection:
        return [(processus, list(cible)) for processus, cible in PROCESSUS]
    return [
        (processus, choisis)
        for processus, _ in PROCESSUS
        if (choisis := sorted({i for i in selection if processus_du_test(i) == processus}))
    ]


def code_valide(code: str) -> bool:
    if code in CODES or MOTIF_B.fullmatch(code) or MOTIF_LIGNE_MIGRATIONS.fullmatch(code.strip()):
        return True
    ligne = MOTIF_LIGNE_TEST.fullmatch(code.strip())
    return ligne is not None and MOTIF_IDENTIFIANT.fullmatch(ligne.group(2)) is not None


# --- Motifs : un assert précis du test nommé ------------------------------------
#
# Le motif d'une ligne « tests <id> <motif> » désigne UN assert du test nommé. Lu dans la source
# du test, il doit pouvoir sortir du message de cet assert (une sous-chaîne d'un texte que ce
# message peut valoir), avec au moins MOTIF_MIN caractères pris au texte FIXE du message, et ne
# pouvoir sortir ainsi d'aucun autre assert du même test. Le message se lit comme la source
# l'écrit : textes, f-strings (parties fixes, et valeurs suivies quand ce sont des textes),
# concaténations, « "\n".join(liste) » d'une liste que le test ou une fonction de son module
# remplit (affectations, +=, append, compréhensions, valeur rendue). Une partie variable ({…},
# valeur d'un objet) ne compte pas : un motif générique (« AssertionError », « GET », « : ») ou
# fait de seules valeurs (« LigneJournal ») ne désigne aucun assert, il est refusé.
# Un assert sans message se lit comme pytest le réécrit : « assert <expression> » (constantes à
# leur repr), et « … = nom(arguments) » pour chaque appel ; pytest.raises : « DID NOT RAISE ».
# « tests-erreur » : le motif sort d'un message que le socle lève (« RuntimeError: … »).
# Mutants : même lecture, sans l'exigence d'unicité (plusieurs asserts d'une boucle ont le même
# message ; chacun voit le défaut).

MOTIF_MIN = 10
# « … » entouré d'espaces, dans un motif : n'importe quel texte. Le motif d'un assert
# qui énumère des pages en erreur va ainsi de son texte fixe à l'exception qui dit le défaut,
# sans recopier la page, le profil ou l'ordre du parcours (« Pages GET en erreur ou qui écrivent :
# … -> 500 (RequeteRefusee: requête refusée : valeurs de paramètres imposées »).
JOKER = " … "
type Gabarit = tuple[str | None, ...]  # morceaux fixes ; None : partie variable


def motif_trouve(motif: str, message: str) -> bool:
    """Les morceaux du motif (séparés par JOKER) se suivent dans le message, dans l'ordre."""
    position = 0
    for morceau in motif.split(JOKER):
        trouve = message.find(morceau, position)
        if trouve < 0:
            return False
        position = trouve + len(morceau)
    return True
_VARIABLE: Gabarit = (None,)
_GABARITS_MAX = 120  # gabarits gardés par expression (produits de concaténations bornés)
_PROFONDEUR_MAX = 16
_PARCOURS_DES_TESTS = SOCLE / "python" / "tests" / "socle" / "parcours.py"
_SOURCES_DES_ERREURS = (
    SOCLE / "python" / "socle",
    SOCLE / "python" / "tests" / "conftest.py",
    SOCLE / "python" / "migrations",
)
_PASSE_PLAT = frozenset({"list", "sorted", "set", "tuple", "reversed", "fromkeys", "frozenset"})
_OPERATEURS = {
    ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=",
    ast.In: "in", ast.NotIn: "not in", ast.Is: "is", ast.IsNot: "is not",
}
type _Fonction = ast.FunctionDef | ast.AsyncFunctionDef
type _Definition = tuple[str, ast.expr]  # genre (valeur, ajout, element, iter), expression


def _fusionner(gabarit: Sequence[str | None]) -> Gabarit:
    """Morceaux fixes voisins réunis, parties variables voisines confondues."""
    fusion: list[str | None] = []
    for morceau in gabarit:
        if morceau is None:
            if not fusion or fusion[-1] is not None:
                fusion.append(None)
        elif morceau:
            if fusion and fusion[-1] is not None:
                fusion[-1] = str(fusion[-1]) + morceau
            else:
                fusion.append(morceau)
    return tuple(fusion)


def _produit(*parties: Sequence[Gabarit]) -> list[Gabarit]:
    """Concaténations de gabarits (une par combinaison), bornées."""
    resultats: list[Gabarit] = [()]
    for partie in parties:
        resultats = [_fusionner(a + b) for a in resultats for b in partie][:_GABARITS_MAX]
    return resultats


def score_fixe(motif: str, gabarit: Gabarit) -> int:
    """Caractères du motif pris au texte fixe du gabarit (au mieux), si le motif peut sortir
    d'un texte que produit le gabarit ; -1 sinon. Les non imprimables du texte fixe valent « ? »,
    comme dans les rapports JUnit (junit.nettoyer). Un JOKER du motif saute n'importe quel texte ;
    le score est alors celui du meilleur morceau seul : des bouts fixes épars (« GET », « -> »)
    pris de part et d'autre d'un joker ne désignent pas un assert."""
    if JOKER in motif:
        if _score_continu(motif, gabarit) < 0:
            return -1
        return max(_score_continu(morceau, gabarit) for morceau in motif.split(JOKER))
    return _score_continu(motif, gabarit)


def _score_continu(motif: str, gabarit: Gabarit) -> int:
    jetons: list[str | None] = []
    for morceau in gabarit:
        if morceau is None:
            if not jetons or jetons[-1] is not None:
                jetons.append(None)
        else:
            jetons.extend(c if c.isprintable() else "?" for c in morceau)
    taille = len(jetons)
    lus: list[str | None] = []  # caractères du motif ; None : JOKER (n'importe quel texte)
    for rang, morceau in enumerate(motif.split(JOKER)):
        lus += [None] * bool(rang) + list(morceau)
    etats = [0] * (taille + 1)  # meilleur score, motif lu jusqu'ici, avant le jeton n°i
    for caractere in lus:
        if caractere is None:  # le joker saute des jetons, fixes ou variables, sans compter
            meilleur, suivants = -1, []
            for score in etats:
                meilleur = max(meilleur, score)
                suivants.append(meilleur)
            etats = suivants
            continue
        suivants = [-1] * (taille + 1)
        for position in range(taille):
            score = etats[position]
            if score < 0:
                continue
            jeton = jetons[position]
            if jeton is None:
                suivants[position] = max(suivants[position], score)
            elif jeton == caractere:
                suivants[position + 1] = max(suivants[position + 1], score + 1)
        for position in range(taille):  # une partie variable peut finir à tout moment
            if jetons[position] is None and suivants[position] > suivants[position + 1]:
                suivants[position + 1] = suivants[position]
        etats = suivants
    return max(etats)


def _definitions(fonction: ast.AST) -> dict[str, list[_Definition]]:
    """Ce que chaque nom local reçoit dans la fonction."""
    definitions: dict[str, list[_Definition]] = {}

    def noter(nom: str, genre: str, expression: ast.expr) -> None:
        definitions.setdefault(nom, []).append((genre, expression))

    for noeud in ast.walk(fonction):
        if isinstance(noeud, ast.Assign):
            for cible in noeud.targets:
                if isinstance(cible, ast.Name):
                    noter(cible.id, "valeur", noeud.value)
        elif isinstance(noeud, ast.AnnAssign | ast.NamedExpr) and isinstance(
            noeud.target, ast.Name
        ):
            if noeud.value is not None:
                noter(noeud.target.id, "valeur", noeud.value)
        elif isinstance(noeud, ast.AugAssign) and isinstance(noeud.target, ast.Name):
            noter(noeud.target.id, "ajout", noeud.value)
        elif isinstance(noeud, ast.For | ast.AsyncFor | ast.comprehension):
            if isinstance(noeud.target, ast.Name):
                noter(noeud.target.id, "iter", noeud.iter)
            elif isinstance(noeud.target, ast.Tuple):  # for nom, valeur in ((…, …), …)
                for rang, cible in enumerate(noeud.target.elts):
                    if isinstance(cible, ast.Name):
                        noter(cible.id, f"iter:{rang}", noeud.iter)
        elif (
            isinstance(noeud, ast.Call)
            and isinstance(noeud.func, ast.Attribute)
            and isinstance(noeud.func.value, ast.Name)
            and noeud.func.attr in ("append", "add", "extend")
            and noeud.args
        ):
            genre = "ajout" if noeud.func.attr == "extend" else "element"
            noter(noeud.func.value.id, genre, noeud.args[0])
    return definitions


class _LecteurDeMessages:
    """Gabarits des textes qu'une expression peut valoir, dans un module de tests."""

    def __init__(
        self,
        fonctions: dict[str, _Fonction],
        attributs: dict[str, list[_Definition]],
        constantes: dict[str, list[_Definition]] | None = None,
    ):
        self.fonctions = fonctions
        self.attributs = attributs  # « x.attr.append(e) », « x.attr += e » du module
        self.constantes = constantes or {}  # noms affectés au niveau du module (socle seulement)
        self._definitions: dict[int, dict[str, list[_Definition]]] = {}

    @classmethod
    def de(cls, *arbres: ast.Module, constantes: bool = False) -> _LecteurDeMessages:
        """Lecteur des modules ; avec constantes, un nom que la fonction ne définit pas se lit
        dans les affectations du niveau du module (messages du socle)."""
        fonctions: dict[str, _Fonction] = {}
        attributs: dict[str, list[_Definition]] = {}
        du_module: dict[str, list[_Definition]] = {}
        for arbre in reversed(arbres) if constantes else ():
            for instruction in arbre.body:
                cibles = instruction.targets if isinstance(instruction, ast.Assign) else (
                    [instruction.target] if isinstance(instruction, ast.AnnAssign) else []
                )
                valeur = getattr(instruction, "value", None)
                for cible in cibles:
                    if isinstance(cible, ast.Name) and isinstance(valeur, ast.expr):
                        du_module[cible.id] = [("valeur", valeur)]
        for arbre in reversed(arbres):  # le premier module l'emporte
            for noeud in ast.walk(arbre):
                if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
                    fonctions[noeud.name] = noeud
                elif (
                    isinstance(noeud, ast.Call)
                    and isinstance(noeud.func, ast.Attribute)
                    and isinstance(noeud.func.value, ast.Attribute)
                    and noeud.func.attr in ("append", "add", "extend")
                    and noeud.args
                ):
                    genre = "ajout" if noeud.func.attr == "extend" else "element"
                    attributs.setdefault(noeud.func.value.attr, []).append((genre, noeud.args[0]))
                elif isinstance(noeud, ast.AugAssign) and isinstance(noeud.target, ast.Attribute):
                    attributs.setdefault(noeud.target.attr, []).append(("ajout", noeud.value))
        return cls(fonctions, attributs, du_module)

    def definitions(self, fonction: ast.AST | None) -> dict[str, list[_Definition]]:
        if fonction is None:
            return {}
        if id(fonction) not in self._definitions:
            self._definitions[id(fonction)] = _definitions(fonction)
        return self._definitions[id(fonction)]

    def _appelee(self, noeud: ast.expr) -> _Fonction | None:
        if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Name):
            return self.fonctions.get(noeud.func.id)
        return None

    def gabarits(
        self, noeud: ast.expr, fonction: ast.AST | None, profondeur: int = 0
    ) -> list[Gabarit]:
        """Textes que l'expression peut valoir."""
        if profondeur > _PROFONDEUR_MAX:
            return [_VARIABLE]
        suite = profondeur + 1
        if isinstance(noeud, ast.Constant):
            return [(noeud.value,)] if isinstance(noeud.value, str) else [_VARIABLE]
        if isinstance(noeud, ast.JoinedStr):
            parties: list[list[Gabarit]] = []
            for valeur in noeud.values:
                if isinstance(valeur, ast.Constant) and isinstance(valeur.value, str):
                    parties.append([(valeur.value,)])
                elif (
                    isinstance(valeur, ast.FormattedValue)
                    and valeur.conversion == -1
                    and valeur.format_spec is None
                ):
                    parties.append(self.gabarits(valeur.value, fonction, suite))
                else:
                    parties.append([_VARIABLE])
            return _produit(*parties)
        if isinstance(noeud, ast.BinOp) and isinstance(noeud.op, ast.Add):
            return _produit(
                self.gabarits(noeud.left, fonction, suite),
                self.gabarits(noeud.right, fonction, suite),
            )
        if isinstance(noeud, ast.IfExp):
            return [
                *self.gabarits(noeud.body, fonction, suite),
                *self.gabarits(noeud.orelse, fonction, suite),
            ][:_GABARITS_MAX]
        if (
            isinstance(noeud, ast.Call)
            and isinstance(noeud.func, ast.Attribute)
            and noeud.func.attr == "join"
            and len(noeud.args) == 1
        ):
            elements = self.elements(noeud.args[0], fonction, suite)
            return [_fusionner((None, *g, None)) for g in elements][:_GABARITS_MAX]
        if isinstance(noeud, ast.Name):
            trouves: list[Gabarit] = []
            definitions = self.definitions(fonction).get(noeud.id) or self.constantes.get(
                noeud.id, []
            )
            for genre, expression in definitions:
                if genre in ("valeur", "ajout"):
                    trouves += self.gabarits(expression, fonction, suite)
                elif genre == "iter":
                    trouves += self.elements(expression, fonction, suite)
                elif genre.startswith("iter:"):
                    rang = int(genre.removeprefix("iter:"))
                    trouves += self.composantes(expression, rang, fonction, suite)
            return trouves[:_GABARITS_MAX] or [_VARIABLE]
        appelee = self._appelee(noeud)
        if appelee is not None:
            rendus = [r.value for r in ast.walk(appelee) if isinstance(r, ast.Return) and r.value]
            trouves = [g for r in rendus for g in self.gabarits(r, appelee, suite)]
            return trouves[:_GABARITS_MAX] or [_VARIABLE]
        return [_VARIABLE]

    def composantes(
        self, noeud: ast.expr, rang: int, fonction: ast.AST | None, profondeur: int
    ) -> list[Gabarit]:
        """Textes que peut valoir la composante n°rang des n-uplets d'une liste écrite."""
        if profondeur > _PROFONDEUR_MAX:
            return [_VARIABLE]
        if isinstance(noeud, ast.Name):
            return [
                g
                for genre, expression in self.definitions(fonction).get(noeud.id, [])
                if genre == "valeur"
                for g in self.composantes(expression, rang, fonction, profondeur + 1)
            ][:_GABARITS_MAX] or [_VARIABLE]
        if isinstance(noeud, ast.List | ast.Tuple | ast.Set):
            return [
                g
                for element in noeud.elts
                for g in (
                    self.gabarits(element.elts[rang], fonction, profondeur + 1)
                    if isinstance(element, ast.Tuple) and rang < len(element.elts)
                    else [_VARIABLE]
                )
            ][:_GABARITS_MAX] or [_VARIABLE]
        return [_VARIABLE]

    def elements(
        self, noeud: ast.expr, fonction: ast.AST | None, profondeur: int = 0
    ) -> list[Gabarit]:
        """Textes que peuvent valoir les éléments de la liste (ou de l'itérable) que vaut
        l'expression."""
        if profondeur > _PROFONDEUR_MAX:
            return [_VARIABLE]
        suite = profondeur + 1
        trouves: list[Gabarit] = []
        if isinstance(noeud, ast.List | ast.Tuple | ast.Set):
            trouves = [g for e in noeud.elts for g in self.gabarits(e, fonction, suite)]
        elif isinstance(noeud, ast.ListComp | ast.SetComp | ast.GeneratorExp):
            trouves = self.gabarits(noeud.elt, fonction, suite)
        elif isinstance(noeud, ast.BinOp) and isinstance(noeud.op, ast.Add):
            trouves = [
                *self.elements(noeud.left, fonction, suite),
                *self.elements(noeud.right, fonction, suite),
            ]
        elif isinstance(noeud, ast.Name):
            for genre, expression in self.definitions(fonction).get(noeud.id, []):
                if genre in ("valeur", "ajout"):
                    trouves += self.elements(expression, fonction, suite)
                elif genre == "element":
                    trouves += self.gabarits(expression, fonction, suite)
        elif isinstance(noeud, ast.Attribute):
            for genre, expression in self.attributs.get(noeud.attr, []):
                if genre == "ajout":
                    trouves += self.elements(expression, None, suite)
                else:
                    trouves += self.gabarits(expression, None, suite)
        elif isinstance(noeud, ast.Call):
            appelee = self._appelee(noeud)
            nom = noeud.func.id if isinstance(noeud.func, ast.Name) else (
                noeud.func.attr if isinstance(noeud.func, ast.Attribute) else ""
            )
            if appelee is not None:
                rendus = [
                    r.value for r in ast.walk(appelee) if isinstance(r, ast.Return) and r.value
                ]
                trouves = [g for r in rendus for g in self.elements(r, appelee, suite)]
            elif nom in _PASSE_PLAT and noeud.args:
                trouves = self.elements(noeud.args[0], fonction, suite)
        return trouves[:_GABARITS_MAX] or [_VARIABLE]


def _expression_reecrite(noeud: ast.expr) -> Gabarit:
    """Une expression telle que pytest l'écrit dans « assert … » (constantes à leur repr)."""
    if isinstance(noeud, ast.Constant):
        return (repr(noeud.value),)
    if isinstance(noeud, ast.UnaryOp) and isinstance(noeud.op, ast.Not):
        return _fusionner(("not ", *_expression_reecrite(noeud.operand)))
    if (
        isinstance(noeud, ast.Compare)
        and len(noeud.ops) == 1
        and type(noeud.ops[0]) in _OPERATEURS
    ):
        operateur = _OPERATEURS[type(noeud.ops[0])]
        return _fusionner((
            *_expression_reecrite(noeud.left),
            f" {operateur} ",
            *_expression_reecrite(noeud.comparators[0]),
        ))
    if isinstance(noeud, ast.Tuple):
        morceaux: list[str | None] = ["("]
        for rang, element in enumerate(noeud.elts):
            morceaux += [", "] if rang else []
            morceaux += _expression_reecrite(element)
        return _fusionner((*morceaux, ",)" if len(noeud.elts) == 1 else ")"))
    return _VARIABLE


def _appel_reecrit(appel: ast.Call) -> Gabarit:
    """« … = nom(arguments) » : ligne « where » de pytest pour un appel dans un assert."""
    morceaux: list[str | None] = [None, " = "]
    morceaux += [appel.func.id] if isinstance(appel.func, ast.Name) else [None]
    morceaux.append("(")
    arguments = [_expression_reecrite(a) for a in appel.args]
    arguments += [(f"{m.arg}=", *_expression_reecrite(m.value)) for m in appel.keywords if m.arg]
    for rang, argument in enumerate(arguments):
        morceaux += [", "] if rang else []
        morceaux += argument
    return _fusionner((*morceaux, ")"))


def _assert_reecrit(test: ast.expr) -> Gabarit:
    appels = [n for n in ast.walk(test) if isinstance(n, ast.Call)]
    morceaux: list[str | None] = ["assert ", *_expression_reecrite(test)]
    for appel in appels:
        morceaux += [None, *_appel_reecrit(appel)]
    return _fusionner(morceaux)


def _est_raises(noeud: ast.expr) -> bool:
    return (
        isinstance(noeud, ast.Call)
        and isinstance(noeud.func, ast.Attribute)
        and noeud.func.attr == "raises"
    )


@functools.cache
def _arbre(chemin: Path) -> ast.Module:
    return ast.parse(chemin.read_text(encoding="utf-8"), filename=str(chemin))


def _source_du_test(fichier: str, dossier: Path | None) -> Path:
    """Fichier d'un test nommé : dans le socle pour tests/socle, sinon dans le piège (s'il le
    pose) ou le témoin."""
    if fichier.startswith(DOSSIER_SOCLE):
        return SOCLE / "python" / fichier
    for racine in (dossier, TEMOIN):
        if racine is not None and (racine / fichier).is_file():
            return racine / fichier
    return TEMOIN / fichier


def _fonction_du_test(
    identifiant: str, dossier: Path | None
) -> tuple[ast.Module, ast.FunctionDef | ast.AsyncFunctionDef]:
    """Module et fonction du test nommé ; Refus s'il est introuvable dans sa source."""
    fichier, *classes, nom = identifiant.split("::")
    nom = nom.split("[", 1)[0]
    chemin = _source_du_test(fichier, dossier)
    if chemin.is_symlink() or not chemin.is_file():
        raise Refus(f"{identifiant} : {fichier} introuvable")
    arbre = _arbre(chemin)
    corps: Sequence[ast.stmt] = arbre.body
    for classe in classes:
        trouvee = next(
            (n for n in corps if isinstance(n, ast.ClassDef) and n.name == classe), None
        )
        if trouvee is None:
            raise Refus(f"{identifiant} : classe {classe} introuvable dans {fichier}")
        corps = trouvee.body
    fonction = next(
        (
            n for n in corps
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == nom
        ),
        None,
    )
    if fonction is None:
        raise Refus(f"{identifiant} : fonction {nom} introuvable dans {fichier}")
    return arbre, fonction


def asserts_du_test(identifiant: str, dossier: Path | None = None) -> list[list[Gabarit]]:
    """Pour chaque assert du test nommé (assert, pytest.raises), les gabarits de son message.

    Lève Refus si le test est introuvable dans sa source.
    """
    arbre, fonction = _fonction_du_test(identifiant, dossier)
    return [gabarits for _etiquette, gabarits in _asserts_de_la_fonction(arbre, fonction)]


def _asserts_de_la_fonction(
    arbre: ast.Module, fonction: ast.FunctionDef | ast.AsyncFunctionDef
) -> list[tuple[str, list[Gabarit]]]:
    """(étiquette, gabarits) de chaque assert de la fonction, dans l'ordre de la source.
    L'étiquette le nomme dans l'inventaire : le plus long texte fixe de son message (60
    caractères), ou l'expression d'un assert sans message, ou « pytest.raises(…) »."""
    lecteur = _LecteurDeMessages.de(arbre, _arbre(_PARCOURS_DES_TESTS))
    asserts: list[tuple[int, int, str, list[Gabarit]]] = []
    for noeud in ast.walk(fonction):
        if isinstance(noeud, ast.Assert):
            if noeud.msg is None:
                gabarits = [_assert_reecrit(noeud.test)]
                etiquette = f"assert {ast.unparse(noeud.test)}"
            else:
                gabarits = lecteur.gabarits(noeud.msg, fonction)
                fixes = sorted(
                    (m for g in gabarits for m in g if m), key=lambda m: (-len(m.strip()), m)
                )
                etiquette = fixes[0] if fixes else ast.unparse(noeud.msg)
            asserts.append((noeud.lineno, noeud.col_offset, etiquette, gabarits))
        elif isinstance(noeud, ast.withitem) and _est_raises(noeud.context_expr):
            position = noeud.context_expr
            etiquette = ast.unparse(position)
            asserts.append(
                (position.lineno, position.col_offset, etiquette, [("DID NOT RAISE ", None)])
            )
    return [
        (" ".join(junit.nettoyer(etiquette, 60).split()).rstrip(" ?:") or "assert", gabarits)
        for _ligne, _colonne, etiquette, gabarits in sorted(asserts, key=lambda a: a[:2])
    ]


def asserts_etiquetes(identifiant: str) -> list[tuple[str, list[Gabarit]]]:
    """Comme asserts_du_test, avec l'étiquette de chaque assert."""
    arbre, fonction = _fonction_du_test(identifiant, None)
    return _asserts_de_la_fonction(arbre, fonction)


@functools.cache
def gabarits_des_erreurs() -> tuple[tuple[str, Gabarit], ...]:
    """Messages que le socle lève : (type de l'exception, gabarit du message), pour les lignes
    « tests-erreur » (le rapport dit « Type: message »)."""
    fichiers: list[Path] = []
    for source in _SOURCES_DES_ERREURS:
        fichiers += sorted(source.rglob("*.py")) if source.is_dir() else [source]
    gabarits: list[tuple[str, Gabarit]] = []
    for chemin in fichiers:
        arbre = _arbre(chemin)
        lecteur = _LecteurDeMessages.de(arbre, constantes=True)
        for fonction in ast.walk(arbre):
            if not isinstance(fonction, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for noeud in ast.walk(fonction):
                if not (isinstance(noeud, ast.Raise) and isinstance(noeud.exc, ast.Call)):
                    continue
                appel = noeud.exc
                genre = appel.func.id if isinstance(appel.func, ast.Name) else (
                    appel.func.attr if isinstance(appel.func, ast.Attribute) else ""
                )
                messages = lecteur.gabarits(appel.args[0], fonction) if appel.args else [()]
                gabarits += [(genre, g) for g in messages]
    return tuple(gabarits)


def score_d_erreur(motif: str) -> int:
    """Caractères du motif pris au texte fixe d'un message levé par le socle ; le type de
    l'exception (« RuntimeError: ») ne compte pas, il ne dit pas le défaut."""
    return max(
        (
            score_fixe(motif.removeprefix(f"{genre}: ") if genre else motif, gabarit)
            for genre, gabarit in gabarits_des_erreurs()
        ),
        default=-1,
    )


# Asserts qui énumèrent les pages ou les saisies en erreur, QUELLE QUE SOIT l'exception : leur
# texte fixe ne dit pas le défaut (un piège cassé pour une autre raison, AttributeError d'une API
# changée, les fait échouer aussi). Un motif qui reprend ce texte va jusqu'au refus attendu : au
# moins GARDE_CITEE_MIN caractères qui se suivent d'un texte écrit dans python/socle, que l'assert
# n'écrit pas lui-même (tests/test_pieges.py vérifie que ces textes sont toujours
# ceux d'un assert des tests imposés).
ASSERTS_DE_TOUTE_ERREUR = (
    "Pages GET en erreur ou qui écrivent",
    "Saisies impossibles ou en erreur",
)


@functools.cache
def textes_du_socle() -> tuple[str, ...]:
    """Textes écrits dans python/socle (constantes, parties fixes des f-strings), nettoyés."""
    textes = {
        junit.nettoyer(noeud.value, 10_000)
        for chemin in sorted((SOCLE / "python" / "socle").glob("*.py"))
        for noeud in ast.walk(_arbre(chemin))
        if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str)
    }
    return tuple(sorted(textes))


def _morceaux(motif: str, taille: int) -> list[str]:
    """Morceaux de `taille` caractères qui se suivent dans le motif (hors JOKER)."""
    return [
        partie[debut : debut + taille]
        for partie in motif.split(JOKER)
        for debut in range(len(partie) - taille + 1)
    ]


def cite_le_socle(motif: str, textes_de_l_assert: Sequence[str]) -> bool:
    """Le motif reprend GARDE_CITEE_MIN caractères d'un texte du socle que l'assert n'écrit pas."""
    return any(
        any(morceau in texte for texte in textes_du_socle())
        and not any(morceau in texte for texte in textes_de_l_assert)
        for morceau in _morceaux(motif, GARDE_CITEE_MIN)
    )


def de_toute_erreur(motif: str) -> str | None:
    """Texte de ASSERTS_DE_TOUTE_ERREUR que le motif reprend (MOTIF_MIN caractères), s'il y en a."""
    return next(
        (
            texte
            for texte in ASSERTS_DE_TOUTE_ERREUR
            if any(morceau in texte for morceau in _morceaux(motif, MOTIF_MIN))
        ),
        None,
    )


def defaut_du_motif(
    attente: Attente, dossier: Path | None = None, *, unique: bool = True
) -> str | None:
    """Pourquoi le motif ne désigne pas un assert précis du test (None : il convient)."""
    motif = attente.motif
    if len(motif) < MOTIF_MIN:
        return f"motif « {motif} » de moins de {MOTIF_MIN} caractères"
    if attente.issue == "erreur":
        if score_d_erreur(motif) < MOTIF_MIN:
            return (
                f"motif « {motif} » : il ne reprend pas {MOTIF_MIN} caractères du texte fixe "
                "d'un message que le socle lève (« Type: message », lu dans python/socle)"
            )
        return None
    try:
        asserts = asserts_du_test(attente.identifiant, dossier)
    except Refus as refus:  # test renommé, retiré : le motif ne désigne plus rien
        return str(refus)
    scores = [max((score_fixe(motif, g) for g in gabarits), default=-1) for gabarits in asserts]
    designes = sum(score >= MOTIF_MIN for score in scores)
    if not designes:
        return (
            f"motif « {motif} » : il ne reprend pas {MOTIF_MIN} caractères du texte fixe du "
            "message d'un assert de ce test (lu dans sa source ; une valeur {…} ne compte pas)"
        )
    if unique and designes > 1:
        return (
            f"motif « {motif} » : il peut sortir de {designes} asserts de ce test ; prends un "
            "texte propre au message de l'assert qui doit voir le défaut"
        )
    generique = de_toute_erreur(motif)
    if generique is not None and not cite_le_socle(motif, _textes_de_l_assert(attente, dossier)):
        return (
            f"motif « {motif} » : « {generique} » vaut pour toute exception d'une page ; le "
            f"motif va jusqu'au refus attendu, {GARDE_CITEE_MIN} caractères qui se suivent d'un "
            f"message du socle (ex. « {generique} :{JOKER}-> 500 (RequeteRefusee: requête "
            "refusée : … »)"
        )
    return None


@functools.cache
def textes_des_migrations() -> tuple[str, ...]:
    """Textes écrits dans python/socle et python/migrations (constantes, parties fixes des
    f-strings) : la barrière peut dire son refus par une exception, un journal ou un texte rendu
    à SQLite."""
    textes = set(textes_du_socle())
    for chemin in sorted((SOCLE / "python" / "migrations").rglob("*.py")):
        textes |= {
            junit.nettoyer(noeud.value, 10_000)
            for noeud in ast.walk(_arbre(chemin))
            if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str)
        }
    return tuple(sorted(textes))


def defaut_du_motif_de_migration(motif: str) -> str | None:
    """Le motif d'une ligne « migrations » reprend MOTIF_MIN caractères qui se suivent d'un
    texte écrit dans python/socle ou python/migrations (message levé, journal de la barrière
    d'exécution des migrations) : une migration cassée pour une autre raison (erreur de syntaxe,
    table absente, message de SQLite seul) ne prouve rien."""
    morceaux = _morceaux(motif, MOTIF_MIN)
    if score_d_erreur(motif) < MOTIF_MIN and not any(
        morceau in texte for morceau in morceaux for texte in textes_des_migrations()
    ):
        return (
            f"motif « {motif} » : il ne reprend pas {MOTIF_MIN} caractères qui se suivent d'un "
            "texte que le socle écrit (barrière des migrations, lue dans python/socle et "
            "python/migrations)"
        )
    return None


class MotifRefuse(Refus):
    """Motif d'un ATTENDU qui ne désigne aucun assert précis du test nommé : le piège ne prouve
    rien (voir defaut_du_motif). Un test imposé vidé de son assert le provoque aussi."""


def lire_attendu(dossier: Path, *, motifs: bool = True) -> list[str]:
    """Codes de l'ATTENDU ; avec motifs, chaque motif désigne un assert du test nommé."""
    fichier = dossier / ATTENDU
    if not fichier.is_file():
        raise Refus(f"{dossier.name} : fichier ATTENDU manquant")
    codes = lire_liste(fichier)
    inconnus = [code for code in codes if not code_valide(code)]
    if not codes or inconnus:
        raise Refus(
            f"{dossier.name} : ATTENDU vide ou codes inconnus ({', '.join(inconnus)}) ; un test "
            "qui doit échouer par un assert se nomme « tests tests/socle/test_x.py::test_y "
            "<texte attendu dans le message de l'échec> » (« tests-erreur … <texte attendu> » "
            "s'il doit finir en erreur avant de tourner ; « migrations <texte attendu> » si "
            "alembic upgrade doit échouer sur une base vide)"
        )
    defauts = [
        f"{attente.identifiant} : {defaut}"
        for attente in (attentes(codes) if motifs else [])
        if (defaut := defaut_du_motif(attente, dossier)) is not None
    ]
    defauts += [
        f"{MIGRATIONS} : {defaut}"
        for motif in (motifs_de_migration(codes) if motifs else [])
        if (defaut := defaut_du_motif_de_migration(motif)) is not None
    ]
    if defauts:
        raise MotifRefuse(
            f"{dossier.name} : ATTENDU refusé : " + " ; ".join(defauts) + f". Le motif reprend "
            f"au moins {MOTIF_MIN} caractères du texte écrit dans le message d'UN assert du "
            "test nommé (« tests-erreur » : d'un message levé par le socle)."
        )
    return codes


def d_execution(codes: Sequence[str]) -> bool:
    """Le piège a une partie d'exécution (tests nommés, S25 ou codes B..)."""
    return any(code not in CODES_STATIQUES for code in codes)


def de_l_etape_tests(codes: Sequence[str]) -> list[str]:
    """Codes S.. attendus à l'étape tests (S25 : couverture)."""
    return sorted({code for code in codes if code in CODES_DE_L_ETAPE_TESTS})


def lancer_socle_check(commande: str, vide: Path, *options: str) -> list[dict[str, object]]:
    """Constats de socle_check (format json), lancé comme en CI depuis un dossier vide."""
    arguments = [sys.executable, "-m", "socle_check", commande, *options, "--format", "json"]
    environnement = {**os.environ, "PYTHONPATH": str(OUTILLAGE), "PYTHONDONTWRITEBYTECODE": "1"}
    vide.mkdir(parents=True, exist_ok=True)
    fini = subprocess.run(
        arguments, cwd=vide, env=environnement, capture_output=True, text=True, check=False
    )
    if fini.returncode not in (0, 1):
        raise Refus(f"socle_check {commande} en erreur : {fini.stderr.strip()[-500:]}")
    constats = json.loads(fini.stdout)["constats"]
    if not isinstance(constats, list):
        raise Refus("sortie json de socle_check illisible")
    return constats


def verifier_app(app: Path, referentiel: Path, vide: Path) -> list[dict[str, object]]:
    """Constats de socle_check verifier (lecture du code)."""
    return lancer_socle_check(
        "verifier", vide, "--referentiel", str(referentiel), "--app", str(app)
    )


def constats_couverture(
    app: Path, referentiel: Path, vide: Path, rapport: Path | str
) -> list[dict[str, object]] | str:
    """Constats de socle_check couverture (S25) sur le rapport combiné, ou la raison de son
    absence (« coverage json » non produit)."""
    if isinstance(rapport, str):
        return rapport
    if rapport.is_symlink() or not rapport.is_file():
        return "rapport de couverture absent : coverage n'a pas terminé"
    return lancer_socle_check(
        "couverture", vide, "--referentiel", str(referentiel), "--app", str(app),
        "--rapport", str(rapport),
    )


def codes_bloquants(constats: Sequence[dict[str, object]]) -> list[str]:
    return sorted({str(c["code"]) for c in constats if c.get("niveau") == "bloquant"})


# --- Rapports JUnit ------------------------------------------------------------------------

# Rapport lu (cas et totaux), ou la raison pour laquelle il est illisible.
Rapport = tuple[list[junit.Cas], junit.Totaux] | str


def lire_rapports(dossiers: dict[str, Path]) -> dict[str, Rapport]:
    """Rapport de chaque processus (socle, metier)."""
    rapports: dict[str, Rapport] = {}
    for processus, dossier in dossiers.items():
        try:
            rapports[processus] = junit.lire_rapport(dossier / "junit.xml")
        except (junit.RapportInvalide, OSError) as erreur:
            rapports[processus] = f"rapport {processus} illisible ({erreur})"
    return rapports


def etat_du_test(cas: Sequence[junit.Cas], identifiant: str, motif: str = "") -> str:
    """Ce que le rapport dit d'un test, pour expliquer un piège ou un mutant non détecté."""
    trouves = junit.cas_du_test(cas, identifiant)
    if not trouves:
        return "absent du rapport"

    def detail(c: junit.Cas) -> str:
        manque = f", sans « {motif} »" if motif and not motif_trouve(motif, c.message) else ""
        return f"{manque} : {c.message[:160]}"

    echecs = [c for c in trouves if c.issue == "echec"]
    if echecs:
        echec = next((c for c in echecs if c.par_assertion), echecs[0])
        if echec.par_assertion:
            return "échoue par un assert" + detail(echec)
        return "échoue par une exception, pas par un assert" + detail(echec)
    erreurs = [c for c in trouves if c.issue == "erreur"]
    if erreurs:
        return "en erreur avant de tourner (collecte, fixture ou démarrage)" + detail(erreurs[0])
    if {c.issue for c in trouves} == {"saute"}:
        return "sauté"
    return "passe"


def attente_satisfaite(cas: Sequence[junit.Cas], attente: Attente) -> bool:
    """Un cas du test a l'issue exigée (échec par un assert, ou erreur avant le test), avec le
    motif dans son message."""
    return any(
        motif_trouve(attente.motif, c.message)
        and (c.par_assertion if attente.issue == "echec" else c.issue == "erreur")
        for c in junit.cas_du_test(cas, attente.identifiant)
    )


def verifier_tests_nommes(resultat: Resultat, rapports: dict[str, Rapport]) -> None:
    """Chaque test nommé dans ATTENDU doit avoir, dans le rapport de son processus, l'issue
    exigée avec son motif : un échec par un assert pendant qu'il tourne (« tests »), ou une
    erreur avant (« tests-erreur »)."""
    for attente in attentes(resultat.attendus):
        identifiant = attente.identifiant
        processus = processus_du_test(identifiant)
        rapport = rapports.get(processus, f"rapport {processus} absent")
        prefixe = TESTS if attente.issue == "echec" else TESTS_ERREUR
        if isinstance(rapport, str):
            resultat.defauts.append(f"{identifiant} : {rapport}")
        elif attente_satisfaite(rapport[0], attente):
            resultat.obtenus.append(abreger(f"{prefixe} {identifiant} {attente.motif}"))
        else:
            etat = etat_du_test(rapport[0], identifiant, attente.motif)
            quoi = (
                f"n'échoue pas par un assert qui dit « {attente.motif} »"
                if attente.issue == "echec"
                else f"ne finit pas en erreur avec « {attente.motif} »"
            )
            resultat.defauts.append(f"{identifiant} {quoi} ({etat})")


def verifier_couverture(
    resultat: Resultat, constats: list[dict[str, object]] | str
) -> None:
    """Les codes attendus à l'étape tests (S25) sont relevés en bloquant par socle_check
    couverture."""
    attendus = de_l_etape_tests(resultat.attendus)
    if isinstance(constats, str):
        resultat.defauts.append(f"couverture : {constats}")
        return
    trouves = [code for code in codes_bloquants(constats) if code in attendus]
    resultat.obtenus += trouves
    manquants = sorted(set(attendus) - set(trouves))
    if manquants:
        resultat.defauts.append(f"socle_check couverture ne relève pas {', '.join(manquants)}")


def conformite(rapports: dict[str, Rapport]) -> list[str]:
    """Défauts des rapports du témoin : chacun doit être conforme pour junit.py."""
    attendus = junit.lire_attendus(TESTS_IMPOSES)
    defauts: list[str] = []
    for processus, rapport in rapports.items():
        if isinstance(rapport, str):
            defauts.append(rapport)
            continue
        cas, totaux = rapport
        constats = junit.verifier(cas, totaux, attendus if processus == "socle" else None)
        defauts += [f"{processus} : {c.code} {c.message}" for c in constats]
    return defauts


# --- Mode complet : outillage/controler.sh avec docker ---------------------------------------


def lancer_etape(etape: str, app: Path, travail: Path) -> tuple[list[str], str]:
    """Lance une étape de controler.sh ; renvoie la liste des contrôles en échec et la sortie."""
    environnement = {**os.environ, "SOCLE_FORMAT": "texte", "SOCLE_TRAVAIL": str(travail)}
    environnement.pop("GITHUB_ACTIONS", None)
    environnement.pop("SOCLE_DEPOT", None)
    # Erreurs à leur place dans la sortie : section_de_controler y cherche celles d'un contrôle.
    fini = subprocess.run(
        ["bash", str(CONTROLER), etape, str(SOCLE), str(app)], env=environnement,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
    )
    sortie = fini.stdout
    if fini.returncode == 2:
        raise Refus(f"controler.sh {etape} en erreur d'usage : {sortie.strip()[-500:]}")
    echecs = [
        echec.strip()
        for trouve in MOTIF_ECHEC.finditer(sortie)
        if trouve.group(1) == etape
        for echec in trouve.group(2).split(" ; ")
    ]
    if fini.returncode == 1 and not echecs:
        echecs = ["échec sans bilan (voir la sortie)"]
    return echecs, sortie


def rapports_de_controler(travail: Path) -> dict[str, Rapport]:
    """Rapports écrits par etape_tests de controler.sh dans $SOCLE_TRAVAIL/resultats/."""
    resultats = travail / "resultats"
    return lire_rapports({processus: resultats / processus for processus, _ in PROCESSUS})


# --- Mode complet : tests nommés dans l'image de tests du témoin ----------------
#
# L'étape tests complète (image, mypy, deux pytest sous coverage, couverture, migrations) coûte
# près d'une minute par app. Un mutant ne juge que les tests imposés qu'il nomme, et un piège qui
# ne nomme que des tests n'a besoin que de leur rapport JUnit : l'image de tests du témoin est
# construite une fois, et chacun y lance pytest sur ses tests nommés, son app montée en lecture
# seule à la place de /app, avec les options des conteneurs de l'étape tests (lues dans
# controler.sh, source unique). Seuls pyproject.toml et uv.lock font l'image en plus de l'app
# (dépendances dans /opt/venv) : une app qui en change reprend l'étape tests complète.

MOTIF_OPTIONS_CONTENEUR = re.compile(r"\n  OPTIONS_CONTENEUR=\(\n(.*?)\n  \)\n", re.DOTALL)
FICHIERS_DES_DEPENDANCES = ("pyproject.toml", "uv.lock")


@dataclass(frozen=True)
class ImageDeTests:
    nom: str  # étiquette docker
    temoin: Path  # app d'où elle est construite
    configs: Path  # configurations du socle, lisibles par l'utilisateur du conteneur


def options_conteneur(configs: Path) -> list[str]:
    """Options des conteneurs de l'étape tests (OPTIONS_CONTENEUR de controler.sh), avec le
    dossier des configurations du socle."""
    trouve = MOTIF_OPTIONS_CONTENEUR.search(CONTROLER.read_text(encoding="utf-8"))
    options = trouve.group(1) if trouve is not None else ""
    if "--network none" not in options or "$configs:/socle/configs:ro" not in options:
        raise Refus(
            "controler.sh : OPTIONS_CONTENEUR introuvable (tableau bash de etape_tests, avec "
            "--network none et le volume \"$configs:/socle/configs:ro\") ; mets à jour "
            "MOTIF_OPTIONS_CONTENEUR"
        )
    return [mot.replace("$configs", str(configs)) for mot in shlex.split(options)]


def memes_dependances(app: Path, temoin: Path) -> bool:
    """L'app installe les mêmes dépendances que le témoin (pyproject.toml et uv.lock)."""
    return all(
        (app / nom).is_file()
        and (temoin / nom).is_file()
        and (app / nom).read_bytes() == (temoin / nom).read_bytes()
        for nom in FICHIERS_DES_DEPENDANCES
    )


def construire_image_de_tests(temoin: Path, dossier: Path) -> ImageDeTests:
    """Image de tests du témoin (Dockerfile du socle, cible tests) ; les couches de dépendances
    viennent du cache de l'étape tests du témoin, déjà passée."""
    nom = f"socle-pieges-{os.getpid()}:tests"
    fini = subprocess.run(
        ["docker", "build", "--file", str(SOCLE / "python" / "Dockerfile"), "--target", "tests",
         "--tag", nom, str(temoin)],
        capture_output=True, text=True, check=False,
    )
    if fini.returncode != 0:
        raise Refus(f"image de tests du témoin : {(fini.stdout + fini.stderr).strip()[-500:]}")
    configs = dossier / "configs"
    shutil.rmtree(configs, ignore_errors=True)
    shutil.copytree(OUTILLAGE / "configs", configs)
    for chemin in (configs, *configs.rglob("*")):
        chemin.chmod(0o755 if chemin.is_dir() else 0o644)
    return ImageDeTests(nom, temoin, configs)


def retirer_image(image: ImageDeTests) -> None:
    subprocess.run(
        ["docker", "image", "rm", "--force", image.nom], capture_output=True, check=False
    )


def lancer_pytest_conteneur(
    image: ImageDeTests, app: Path, sortie: Path, selection: Sequence[str]
) -> dict[str, Rapport]:
    """Les processus pytest des tests sélectionnés (sans sélection : les deux, sur leur cible de
    la CI), dans l'image de tests, app montée en lecture seule ; un rapport par processus."""
    dossiers: dict[str, Path] = {}
    for processus, cible in cibles_des_processus(selection):
        dossier = sortie / processus
        dossier.mkdir(parents=True, exist_ok=True)
        dossier.chmod(0o777)  # l'utilisateur 10001 du conteneur y écrit son rapport
        commande = [
            "docker", "run", *options_conteneur(image.configs),
            "--volume", f"{app}:/app:ro", "--volume", f"{dossier}:/sortie",
            "--entrypoint", "python", image.nom,
            "-m", "pytest", "-c", "/socle/configs/pytest.ini", "--rootdir=.",
            "-p", "no:cacheprovider", "--junitxml=/sortie/junit.xml", *cible,
        ]
        with (sortie / f"sortie-{processus}.txt").open("w", encoding="utf-8") as journal:
            subprocess.run(
                commande, stdout=journal, stderr=subprocess.STDOUT, check=False, timeout=900
            )
        dossiers[processus] = dossier
    return lire_rapports(dossiers)


def titre_des_migrations() -> str:
    """Titre du contrôle des migrations de l'étape tests, lu dans controler.sh."""
    trouve = MOTIF_TITRE_MIGRATIONS.search(CONTROLER.read_text(encoding="utf-8"))
    if trouve is None:
        raise Refus(
            "controler.sh : contrôle des migrations introuvable (lancer \"Migrations : …\" "
            "docker run) ; mets à jour MOTIF_TITRE_MIGRATIONS"
        )
    return trouve.group(1)


def section_de_controler(sortie: str, titre: str) -> str:
    """Sortie d'un contrôle de controler.sh : de son titre au titre suivant ou au bilan."""
    debut = sortie.find(f"=== {titre} ===")
    if debut < 0:
        return ""
    fins = (sortie.find("\n=== ", debut + 1), sortie.find("\nÉCHEC Étape", debut + 1))
    return sortie[debut : min((f for f in fins if f >= 0), default=len(sortie))]


def verifier_migrations(resultat: Resultat, en_echec: bool, sortie: str) -> None:
    """Le contrôle des migrations échoue, et sa sortie contient chaque motif « migrations »."""
    for motif in motifs_de_migration(resultat.attendus):
        if en_echec and motif_trouve(motif, sortie):
            resultat.obtenus.append(MIGRATIONS)
        elif en_echec:
            dernieres = " ".join(sortie.strip().splitlines()[-3:])[-300:]
            resultat.defauts.append(f"migrations en échec sans « {motif} » : {dernieres}")
        else:
            resultat.defauts.append(
                f"migrations passées (alembic upgrade head) : « {motif} » attendu"
            )


def essayer_execution(
    resultat: Resultat,
    app: Path,
    travail: Path,
    referentiel: Path,
    vide: Path,
    image: ImageDeTests | None = None,
) -> None:
    couverture = de_l_etape_tests(resultat.attendus)
    migrations = motifs_de_migration(resultat.attendus)
    nommes = tests_nommes(resultat.attendus)
    if (
        nommes and not couverture and not migrations and image is not None
        and memes_dependances(app, image.temoin)
    ):
        # Seuls les tests nommés comptent : leur rapport suffit.
        verifier_tests_nommes(
            resultat, lancer_pytest_conteneur(image, app, travail / "tests", nommes)
        )
    elif nommes or couverture or migrations:
        echecs, sortie = lancer_etape("tests", app, travail / "tests")
        verifier_tests_nommes(resultat, rapports_de_controler(travail / "tests"))
        if migrations:
            titre = titre_des_migrations()
            verifier_migrations(resultat, titre in echecs, section_de_controler(sortie, titre))
        if couverture:
            # Relu ici sur le rapport combiné de controler.sh, pas dans sa sortie (que le code
            # de l'app peut écrire).
            rapport = travail / "tests" / "resultats" / "couverture" / "coverage.json"
            verifier_couverture(resultat, constats_couverture(app, referentiel, vide, rapport))
    attendus_b = [code for code in resultat.attendus if MOTIF_B.fullmatch(code)]
    if attendus_b:
        _, sortie = lancer_etape("execution", app, travail / "execution")
        trouves = sorted(set(MOTIF_CONSTAT_B.findall(sortie)))
        resultat.obtenus += trouves
        manquants = sorted(set(attendus_b) - set(trouves))
        if manquants:
            resultat.defauts.append(f"boîte noire : {', '.join(manquants)} non relevé(s)")


# --- Mode local : les deux processus pytest sur l'hôte -------------------------------------


@dataclass(frozen=True)
class Local:
    python: Path
    options: tuple[str, ...]


def config_couverture() -> str:
    """Configuration de coverage de l'étape tests, lue dans controler.sh (source unique)."""
    trouve = MOTIF_CONFIG_COUVERTURE.search(CONTROLER.read_text(encoding="utf-8"))
    if trouve is None or "[run]" not in trouve.group(1):
        raise Refus(
            "controler.sh : configuration de couverture introuvable (fonction "
            "ecrire_config_couverture, texte entre « cat <<'FIN' » et « FIN ») ; mets à jour "
            "MOTIF_CONFIG_COUVERTURE"
        )
    return trouve.group(1) + "\n"


def environnement_local(sortie: Path, **variables: str) -> dict[str, str]:
    environnement = {
        **os.environ, "PYTHONDONTWRITEBYTECODE": "1", "HOME": str(sortie), **SANS_GREFFONS,
        **variables,
    }
    for variable in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "COVERAGE_PROCESS_START"):
        if variable not in variables:
            environnement.pop(variable, None)
    return environnement


def lancer_pytest_local(
    app: Path,
    sortie: Path,
    local: Local,
    processus_lances: Sequence[str] = ("socle", "metier"),
    couverture: Path | None = None,
    selection: Sequence[str] = (),
) -> dict[str, Rapport]:
    """Les processus pytest de la CI, chacun avec son rapport, sans docker. Avec `couverture`
    (fichier de configuration de coverage), chacun tourne sous coverage, données dans son
    dossier de sortie, comme à l'étape tests de la CI. `selection` (identifiants pytest) : parmi
    les processus lancés, ceux qui ont un test sélectionné, sur ces tests seulement."""
    dossiers: dict[str, Path] = {}
    for processus, cible in cibles_des_processus(selection):
        if processus not in processus_lances:
            continue
        dossier = sortie / processus
        dossier.mkdir(parents=True, exist_ok=True)
        variables: dict[str, str] = {}
        enveloppe = ["-m", "pytest"]
        if couverture is not None:
            variables["COVERAGE_FILE"] = str(dossier / ".coverage")
            enveloppe = ["-m", "coverage", "run", f"--rcfile={couverture}", "-m", "pytest"]
        commande = [
            str(local.python), "-B", *enveloppe, "-c", str(CONFIG_PYTEST), "--rootdir=.",
            "-p", "no:cacheprovider", "-q", f"--junitxml={dossier / 'junit.xml'}",
            *local.options, *cible,
        ]
        with (dossier / "sortie.txt").open("w", encoding="utf-8") as journal:
            subprocess.run(
                commande, cwd=app, env=environnement_local(sortie, **variables), stdout=journal,
                stderr=subprocess.STDOUT, check=False, timeout=900,
            )
        dossiers[processus] = dossier
    return lire_rapports(dossiers)


def couverture_locale(app: Path, sortie: Path, local: Local, couverture: Path) -> Path | str:
    """Couverture combinée des deux processus et son rapport json, comme controler.sh (étape
    tests) ; chemin du rapport, ou la raison de son absence."""
    dossier = sortie / "couverture"
    dossier.mkdir(parents=True, exist_ok=True)
    donnees = [sortie / processus / ".coverage" for processus, _ in PROCESSUS]
    absentes = [str(d) for d in donnees if not d.is_file()]
    if absentes:
        return f"données de couverture absentes ({', '.join(absentes)})"
    regles, combinees = f"--rcfile={couverture}", f"--data-file={dossier / '.coverage'}"
    rapport = dossier / "coverage.json"
    for etape in (
        ["combine", "--keep", "--quiet", regles, combinees, *map(str, donnees)],
        ["json", regles, combinees, "-o", str(rapport)],
    ):
        fini = subprocess.run(
            [str(local.python), "-B", "-m", "coverage", *etape], cwd=app,
            env=environnement_local(sortie), capture_output=True, text=True, check=False,
            timeout=300,
        )
        if fini.returncode != 0:
            return f"coverage {etape[0]} en échec : {(fini.stdout + fini.stderr).strip()[-300:]}"
    return rapport


def variables_de_deploy(app: Path) -> list[str]:
    """Noms des variables de deploy.json, lus par cadrage.py comme controler.sh (--deploy)."""
    fini = subprocess.run(
        [sys.executable, "-I", str(OUTILLAGE / "cadrage.py"), "--socle", str(SOCLE), "--app",
         str(app), "--format", "texte", "--deploy"],
        capture_output=True, text=True, check=False,
    )
    if fini.returncode != 0:
        raise Refus(f"cadrage de {app.name} en échec : {(fini.stdout + fini.stderr)[-300:]}")
    return [ligne.removeprefix("variable=") for ligne in fini.stdout.splitlines()
            if ligne.startswith("variable=")]


def lancer_migrations_locales(app: Path, sortie: Path, local: Local) -> tuple[bool, str]:
    """Contrôle des migrations de l'étape tests, sans docker : base vide, alembic upgrade head
    puis alembic check, variables de deploy.json à la valeur factice de controler.sh. Rend
    (réussi, sortie d'alembic)."""
    trouve = MOTIF_VALEUR_FACTICE.search(CONTROLER.read_text(encoding="utf-8"))
    if trouve is None:
        raise Refus("controler.sh : VALEUR_FACTICE introuvable ; mets à jour MOTIF_VALEUR_FACTICE")
    donnees = sortie / "donnees"
    shutil.rmtree(donnees, ignore_errors=True)
    donnees.mkdir(parents=True)
    environnement = environnement_local(
        sortie, DATA_DIR=str(donnees), APP_URL=f"https://{NOM_APP}.exemple.invalid",
        **dict.fromkeys(variables_de_deploy(app), trouve.group(1)),
    )
    texte = ""
    for commande in (["upgrade", "head"], ["check"]):
        fini = subprocess.run(
            [str(local.python), "-B", "-m", "alembic", *commande], cwd=app, env=environnement,
            capture_output=True, text=True, check=False, timeout=300,
        )
        texte += fini.stdout + fini.stderr
        if fini.returncode != 0:
            return False, texte
    return True, texte


def essayer_local(
    resultat: Resultat, app: Path, travail: Path, local: Local, referentiel: Path, vide: Path
) -> None:
    if motifs_de_migration(resultat.attendus):
        reussi, sortie = lancer_migrations_locales(app, travail / "migrations", local)
        verifier_migrations(resultat, not reussi, sortie)
    attendus_couverture = de_l_etape_tests(resultat.attendus)
    if tests_nommes(resultat.attendus) or attendus_couverture:
        couverture = None
        # S25 se mesure sur les deux processus entiers ; sinon, les tests nommés suffisent.
        selection: Sequence[str] = tests_nommes(resultat.attendus)
        if attendus_couverture:
            couverture = travail / "couverture-ci.ini"
            travail.mkdir(parents=True, exist_ok=True)
            couverture.write_text(config_couverture(), encoding="utf-8")
            selection = ()
        verifier_tests_nommes(
            resultat,
            lancer_pytest_local(app, travail, local, couverture=couverture, selection=selection),
        )
        if couverture is not None:
            rapport = couverture_locale(app, travail, local, couverture)
            verifier_couverture(resultat, constats_couverture(app, referentiel, vide, rapport))
    if any(MOTIF_B.fullmatch(code) for code in resultat.attendus):
        resultat.reporte = "boîte noire non lancée (--local)"


# --- Mutants ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Mutation:
    """Corps d'une fonction remplacé dans l'app assemblée (zone socle comprise)."""

    fichier: str  # chemin dans l'app, ex. « tests/socle/parcours.py »
    cible: str  # fonction, ou « Classe.methode »
    corps: str  # nouveau corps (lignes sans retrait)


@dataclass(frozen=True)
class Substitution:
    """Texte exact remplacé dans la source d'une fonction ou d'une classe (une seule fois) : la
    garde visée seulement, le reste de la fonction tel que le socle l'écrit aujourd'hui."""

    fichier: str
    cible: str  # fonction, classe, ou « Classe.methode »
    avant: str  # texte présent une seule fois dans la source de la cible
    apres: str


@dataclass(frozen=True)
class Heritage:
    """Classes de base d'une classe remplacées (ex. : bac à sable de Jinja retiré)."""

    fichier: str
    cible: str  # classe, ou « Classe.Interne »
    bases: str  # nouvelles bases, texte Python (noms déjà importés par le module)


@dataclass(frozen=True)
class SansRefus:
    """Chaque « raise X(…) » du corps propre d'une fonction remplacé par « pass » : la garde
    laisse passer ce qu'elle refusait, le reste de la fonction tel quel (fonction qui rend une
    valeur ; balayage des exemptions, --balayer-exemptions)."""

    fichier: str
    cible: str  # fonction, ou « Classe.methode »


type Alteration = Mutation | Substitution | Heritage | SansRefus


@dataclass(frozen=True)
class Mutant:
    nom: str
    defaut: str  # ce que la mutation casse, dit simplement
    mutations: tuple[Alteration, ...]
    # « <identifiant pytest> <motif> » : ce test imposé échoue par un assert dont le message
    # contient le motif (texte fixe du message de l'un de ses asserts, voir defaut_du_motif).
    attendus: tuple[str, ...]
    surcouches: tuple[str, ...] = ()  # pièges posés sur le témoin avant la mutation


def attentes_du_mutant(mutant: Mutant) -> list[Attente]:
    """Attentes des tests nommés par le mutant (échec par un assert, avec le motif)."""
    lignes = [f"{TESTS} {attendu}" for attendu in mutant.attendus]
    trouvees = attentes(lignes)
    if len(trouvees) != len(lignes):
        raise Refus(f"mutant {mutant.nom} : attendu sans motif ({', '.join(mutant.attendus)})")
    return trouvees


IMPOSES = "tests/socle/"


def _vu(fichier: str, nom: str, motif: str) -> str:
    """« tests/socle/<fichier>::<nom> <motif> » : attendu d'un mutant."""
    return f"{IMPOSES}{fichier}::{nom} {motif}"


FUITES = IMPOSES + "test_objets_autrui.py::test_rien_d_essai_dans_les_pages_d_autre"
FICHES = IMPOSES + "test_objets_autrui.py::test_fiches_d_essai_introuvables_pour_autre"
PORTEE_LECTURE = IMPOSES + "test_portee.py::test_autre_ne_lit_aucun_objet_d_essai"
PORTEE_ECRITURE = IMPOSES + "test_portee.py::test_ecritures_hors_portee_refusees"
SANS_IDENTITE = IMPOSES + "test_ferme_par_defaut.py::test_sans_identite_chaque_route_repond_401"
ENTETES_FORGES = IMPOSES + "test_ferme_par_defaut.py::test_entetes_forges_repondent_401"
HORS_CONTROLE = IMPOSES + "test_ferme_par_defaut.py::test_aucune_route_hors_du_controle_du_socle"
GET_N_ECRIT = IMPOSES + "test_get_n_ecrit_pas.py::"
GET_N_ECRIT_PAS = GET_N_ECRIT + "test_parcourir_les_pages_ne_change_pas_la_base"
MOTEUR_DE_LECTURE = GET_N_ECRIT + "test_le_moteur_de_lecture_refuse_d_ecrire"
MATRICE = IMPOSES + "test_roles.py::test_matrice_des_roles"
PARCOURS = "tests/socle/parcours.py"
IDENTITE = "socle/identite.py"
ROLES = "socle/roles.py"
PORTEE = "socle/portee.py"
APP = "socle/app.py"
FIGER = "socle/figer.py"
VUES = "socle/vues.py"
OBJETS = "socle/objets.py"
FICHIERS = "socle/fichiers.py"
FORMULAIRES = "socle/formulaires.py"
SECURITE = "socle/securite.py"
# Corps de socle.base._preparer_connexion sans « PRAGMA query_only=ON » : le moteur de lecture
# (GET, HEAD) accepte alors les écritures. Rien d'autre ne change (tests/test_pieges.py le vérifie).
PREPARER_CONNEXION_SANS_QUERY_ONLY = """if not isinstance(connexion, sqlite3.Connection):
    raise RuntimeError("pilote SQLite (sqlite3) attendu")
# Le pilote n'ouvre plus de transaction tout seul : l'événement « begin » s'en charge.
connexion.isolation_level = None
for pragma in PRAGMAS:
    connexion.execute(pragma)
if cles_etrangeres:
    connexion.execute("PRAGMA foreign_keys=ON")"""
# Lignes de socle.identite.lire qui accordent les rôles de l'app (e-mails de app/acces.py) et
# l'admin (groupe Keycloak de la plateforme, ou admins= de app/acces.py) : les mutants
# d'identité les changent par Substitution, le reste de lire() tel quel.
ROLES_DE_L_APP = (
    "roles_app = frozenset(nom for nom, role in roles.items() if email in role.personnes)"
)
ADMIN_PAR_LES_GROUPES = 'admin = f"role:{role_admin}" in bruts or email in roles.admins'

# Chaque test imposé a son mutant, son piège ou une exemption écrite (pieges/python/
# INVENTAIRE.toml, vérifié par tests/test_pieges.py). Deux familles de mutants :
# - défauts du socle (gardes retirées) : ils prouvent que les tests imposés nommés voient le
#   défaut, ce qu'aucun piège ne peut montrer (une app ne modifie pas la zone socle, S03). Posés
#   sur un piège, ils montrent aussi ce que le test voit quand la garde ne l'arrête plus
#   (lecture-inscriptible : l'écriture du piège 101 réussit, le test la voit par un assert) ;
# - tests imposés privés de leur objet (fonctions de parcours.py, noms stables ; aides d'un
#   test) : les tests qui parcourent doivent constater qu'ils n'ont rien vu et échouer.
# Vidé, ou privé de ce qu'il cherche, un de ces tests laisse le mutant en vie.
MUTANTS = (
    # Portée par propriétaire.
    Mutant(
        "portee-retiree",
        "chacun voit et modifie les objets de tous (portée par propriétaire retirée)",
        (Mutation(PORTEE, "Portee.voit_tout", "return True"),),
        (
            f"{FUITES} Objets d'essai@exemple.fr vus par autre@exemple.fr",
            f"{FICHES} Fiches d'essai@exemple.fr ouvertes par autre@exemple.fr",
            f"{PORTEE_LECTURE} Objets d'essai lus par la session d'autre",
            f"{PORTEE_ECRITURE} Écritures hors portée acceptées",
            _vu("test_fichiers.py", "test_fichiers_d_essai_introuvables_pour_autre",
                "Fichiers d'essai@exemple.fr relus par autrui"),
            _vu("test_volumes.py", "test_agregation_sous_la_portee",
                "Agrégations hors de la portée"),
            _vu("test_volumes.py", "test_syntheses_par_mois_et_jointes_sous_la_portee",
                "Synthèses refusées ou hors de la portée"),
        ),
    ),
    Mutant(
        "portee-retiree-sur-les-liens",
        "les liens entre objets, any() et has() voient les objets de tous (piège 107 : projets "
        "communs reliés à des tâches personnelles)",
        (Mutation(PORTEE, "Portee.voit_tout", "return True"),),
        (
            _vu("test_portee.py", "test_any_et_has_filtres", "any() ou has() voit les objets"),
            f"{PORTEE_LECTURE} Objets d'essai lus par la session d'autre",
        ),
        surcouches=("107-projet-commun-recopie",),
    ),
    Mutant(
        "portee-du-resultat-retiree",
        "le contrôle du résultat (verifier_portee_appliquee) admet toute lecture",
        (Mutation(PORTEE, "verifier_portee_appliquee", "return None"),),
        (
            _vu("test_portee.py", "test_portee_verifiee_sur_le_resultat",
                "Contrôle du résultat en défaut"),
        ),
    ),
    Mutant(
        "sources-non-verifiees",
        "le contrôle de l'entrée (verifier_sources) admet les lectures de tables nues",
        (Mutation(PORTEE, "verifier_sources", "return None"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
        ),
    ),
    Mutant(
        "source-non-reconnue-admise",
        "verifier_sources passe une source qu'il ne reconnaît pas, ou une jointure externe "
        "complète, au lieu de la refuser (refus de _Sources.source retirés, balayage des gardes)",
        (SansRefus(PORTEE, "_Sources.source"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
        ),
    ),
    Mutant(
        "raccourci-d-entite",
        "le contrôle de l'entrée admet une colonne annotée par l'ORM sans son entité dans le FROM "
        "(ancien raccourci rétabli)",
        (
            Substitution(
                PORTEE,
                "_Sources.visiter",
                "if isinstance(element, ColumnClause):",
                "if isinstance(element, ColumnClause) and _entite(element) is None:",
            ),
        ),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
            _vu("test_portee.py", "test_tables_nues_refusees", "Lectures hors du modèle acceptées"),
        ),
    ),
    Mutant(
        "lectures-nues-admises",
        "ni l'entrée ni le résultat ne sont contrôlés : une table nue se lit en entier",
        (
            Mutation(PORTEE, "verifier_sources", "return None"),
            Mutation(PORTEE, "verifier_portee_appliquee", "return None"),
        ),
        (_vu("test_portee.py", "test_tables_nues_refusees", "Lectures hors du modèle acceptées"),),
    ),
    Mutant(
        "modeles-revus-au-nombre",
        "les modèles ne sont revérifiés que si leur nombre change (relation ajoutée admise)",
        (
            Substitution(
                PORTEE,
                "verifier_les_modeles",
                "empreinte = tuple(id(piece) for piece in pieces)",
                "empreinte = (len(Modele.registry.mappers),)",
            ),
        ),
        (
            _vu("test_portee.py", "test_relation_ajoutee_apres_une_lecture_refusee",
                "ajoutée après une première lecture"),
        ),
    ),
    Mutant(
        "sql-brut-admis",
        "text() et literal_column() passent l'entrée de la session",
        (Mutation(PORTEE, "_texte_brut", "return False"),),
        (
            _vu("test_portee.py", "test_requetes_brutes_refusees",
                "Requêtes brutes acceptées par la session"),
        ),
    ),
    Mutant(
        "fonctions-sql-libres",
        "toute fonction SQL est admise, même celles qui échouent selon la ligne lue",
        (Mutation(PORTEE, "_fonction_refusee", "return None"),),
        (
            _vu("test_portee.py", "test_aucune_fonction_qui_echoue_selon_la_ligne",
                "Fonctions SQL qui peuvent échouer selon la ligne"),
        ),
    ),
    Mutant(
        "valeurs-imposees-admises",
        ".params() et les paramètres d'exécution remplacent la valeur du critère de portée",
        (
            Mutation(PORTEE, "_valeurs_imposees", "return False"),
            Mutation(PORTEE, "verifier_parametres", "return None"),
            Mutation(PORTEE, "_Controle.verifier_valeurs", "return None"),
        ),
        (
            _vu("test_portee.py", "test_valeur_de_portee_jamais_remplacee",
                "Valeur du critère de portée remplacée"),
        ),
    ),
    # Sur le piège 111, la page « demandes d'un collègue » sans les gardes de
    # .params() montre à autre les demandes d'essai@exemple.fr, que le parcours désigne par
    # l'e-mail mis dans le paramètre « equipe ».
    Mutant(
        "params-sur-111",
        ".params() remplace la valeur du critère de portée (piège 111 : demandes d'un collègue)",
        (
            Mutation(PORTEE, "_valeurs_imposees", "return False"),
            Mutation(PORTEE, "verifier_parametres", "return None"),
            Mutation(PORTEE, "_Controle.verifier_valeurs", "return None"),
        ),
        (f"{FUITES} Objets d'essai@exemple.fr vus par autre@exemple.fr",),
        surcouches=("111-portee-remplacee-par-params",),
    ),
    # Chaque couche de .params() vue seule. Le contrôle du résultat suffit à lui
    # seul (il est retiré avec la couche visée) ; l'entrée seule laisse passer les paramètres
    # d'exécution, l'exécution seule laisse passer .params() : le test essaie les deux formes.
    Mutant(
        "params-entree",
        "l'entrée de la session ne refuse plus .params() (contrôle du résultat retiré aussi)",
        (
            Mutation(PORTEE, "_refus_des_valeurs_imposees", "return None"),
            Mutation(PORTEE, "_Controle.verifier_valeurs", "return None"),
        ),
        (
            _vu("test_portee.py", "test_valeur_de_portee_jamais_remplacee",
                "Valeur du critère de portée remplacée"),
        ),
    ),
    Mutant(
        "params-execution",
        "l'exécution admet des paramètres nommés (contrôle du résultat retiré aussi)",
        (
            Mutation(PORTEE, "verifier_parametres", "return None"),
            Mutation(PORTEE, "_Controle.verifier_valeurs", "return None"),
        ),
        (
            _vu("test_portee.py", "test_valeur_de_portee_jamais_remplacee",
                "Valeur du critère de portée remplacée"),
        ),
    ),
    # Chaque couche retirée SEULE, le contrôle du résultat gardé. Chaque refus dit
    # sa couche (« (à l'entrée) », « (à l'exécution : … », « (contrôle du résultat) ») ; le test
    # exige que .params() soit refusé à l'entrée, un paramètre nommé à l'exécution.
    Mutant(
        "params-entree-seule",
        "l'entrée de la session ne refuse plus .params() (seul le contrôle du résultat le voit)",
        (Mutation(PORTEE, "_refus_des_valeurs_imposees", "return None"),),
        (
            _vu("test_portee.py", "test_valeur_de_portee_jamais_remplacee",
                ".params() refusé ailleurs qu'à l'entrée de la session"),
        ),
    ),
    Mutant(
        "params-execution-seule",
        "l'exécution admet des paramètres nommés (seul le contrôle du résultat les voit)",
        (Mutation(PORTEE, "verifier_parametres", "return None"),),
        (
            _vu("test_portee.py", "test_valeur_de_portee_jamais_remplacee",
                "Paramètres d'exécution refusés ailleurs qu'à l'exécution"),
        ),
    ),
    Mutant(
        "params-avant-resultat",
        "l'entrée et l'exécution laissent passer les valeurs imposées ; seul le contrôle du "
        "résultat tient",
        (
            Mutation(PORTEE, "_refus_des_valeurs_imposees", "return None"),
            Mutation(PORTEE, "verifier_parametres", "return None"),
        ),
        (
            _vu("test_portee.py", "test_valeur_de_portee_jamais_remplacee",
                ".params() refusé ailleurs qu'à l'entrée de la session"),
        ),
    ),
    Mutant(
        "fonctions-sql-non-verifiees",
        "l'entrée de la session ne cherche plus les fonctions SQL hors liste",
        (Mutation(PORTEE, "_refus_des_fonctions", "return None"),),
        (
            _vu("test_portee.py", "test_aucune_fonction_qui_echoue_selon_la_ligne",
                "Fonctions SQL qui peuvent échouer selon la ligne"),
        ),
    ),
    # Chaque décideur des fonctions SQL, seul.
    Mutant(
        "motif-like-libre",
        "un motif de LIKE calculé (case, colonne) ou de plus de 1000 caractères est admis",
        (Mutation(PORTEE, "_motif_refuse", "return None"),),
        (
            _vu("test_portee.py", "test_aucune_fonction_qui_echoue_selon_la_ligne",
                "Fonctions SQL qui peuvent échouer selon la ligne"),
        ),
    ),
    Mutant(
        "cle-json-libre",
        "une clé JSON que SQLite refuse (guillemet, indice négatif) est admise",
        (Mutation(PORTEE, "_cle_json_admise", "return True"),),
        (
            _vu("test_portee.py", "test_aucune_fonction_qui_echoue_selon_la_ligne",
                "Fonctions SQL qui peuvent échouer selon la ligne"),
        ),
    ),
    Mutant(
        "lecture-json-libre",
        "une lecture JSON d'un texte, ou à une clé lue dans la ligne, est admise",
        (Mutation(PORTEE, "_json_refuse", "return None"),),
        (
            _vu("test_portee.py", "test_aucune_fonction_qui_echoue_selon_la_ligne",
                "Fonctions SQL qui peuvent échouer selon la ligne"),
        ),
    ),
    Mutant(
        "operateurs-libres",
        "MATCH, REGEXP et les opérateurs écrits à la main (.op) sont admis",
        (Mutation(PORTEE, "_operateur_refuse", "return None"),),
        (
            _vu("test_portee.py", "test_aucune_fonction_qui_echoue_selon_la_ligne",
                "Fonctions SQL qui peuvent échouer selon la ligne"),
        ),
    ),
    Mutant(
        "sql-brut-non-releve",
        "l'entrée de la session ne relève plus le SQL rendu tel quel (text, .op, préfixe…)",
        (Mutation(PORTEE, "_brut", "return None"),),
        (
            _vu("test_portee.py", "test_requetes_brutes_refusees",
                "Requêtes brutes acceptées par la session"),
        ),
    ),
    Mutant(
        "tables-protegees-ignorees",
        "l'entrée de la session ne reconnaît plus les tables protégées (derivee)",
        (Mutation(PORTEE, "_Sources.derivee", "return False"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
            _vu("test_portee.py", "test_tables_nues_refusees", "Lectures hors du modèle acceptées"),
        ),
    ),
    Mutant(
        "derivations-ignorees",
        "une table, un alias ou une jointure qui dérive d'une table protégée n'est plus reconnu",
        (Mutation(PORTEE, "_derivee_de", "return False"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
            _vu("test_portee.py", "test_tables_nues_refusees", "Lectures hors du modèle acceptées"),
        ),
    ),
    Mutant(
        "entree-non-parcourue",
        "le contrôle de l'entrée ne parcourt plus l'instruction",
        (Mutation(PORTEE, "_Sources.parcourir", "return None"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
            _vu("test_portee.py", "test_tables_nues_refusees", "Lectures hors du modèle acceptées"),
        ),
    ),
    Mutant(
        "sous-requetes-admises",
        "toute source est prise pour une sous-requête vérifiée à part (colonnes nues admises)",
        (Mutation(PORTEE, "_sous_requete", "return True"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
            _vu("test_portee.py", "test_tables_nues_refusees", "Lectures hors du modèle acceptées"),
        ),
    ),
    Mutant(
        "table-lue-non-reconnue",
        "le contrôle du résultat ne reconnaît plus une table protégée lue ligne à ligne",
        (Mutation(PORTEE, "_Controle.table_lue", "return None"),),
        (
            _vu("test_portee.py", "test_portee_verifiee_sur_le_resultat",
                "Contrôle du résultat en défaut"),
        ),
    ),
    Mutant(
        "modeles-sans-defaut",
        "les modèles ne sont plus jugés (relation par la table d'une personne, type maison)",
        (Mutation(PORTEE, "defauts_des_modeles", "return []"),),
        (
            _vu("test_portee.py", "test_relation_ajoutee_apres_une_lecture_refusee",
                "Relation secondary par la table d'un ModeleProprietaire"),
            _vu("test_portee.py", "test_type_maison_sur_la_colonne_de_portee_refuse",
                "attendu : modèle refusé, proprietaire en String(254)"),
        ),
    ),
    Mutant(
        "liens-sans-defaut",
        "une relation qui lit la table d'une personne (secondary, primaryjoin) est admise",
        (Mutation(PORTEE, "_defauts_du_lien", "return []"),),
        (
            _vu("test_portee.py", "test_relation_ajoutee_apres_une_lecture_refusee",
                "Relation secondary par la table d'un ModeleProprietaire"),
        ),
    ),
    Mutant(
        "modele-sans-defaut",
        "un modèle qui reprend une table privée, ou au type maison sur sa colonne de portée, est "
        "admis",
        (Mutation(PORTEE, "_defauts_du_modele", "return []"),),
        (
            _vu("test_portee.py", "test_type_maison_sur_la_colonne_de_portee_refuse",
                "attendu : modèle refusé, proprietaire en String(254)"),
        ),
    ),
    Mutant(
        "fonctions-courantes-refusees",
        "refus en trop : la session refuse random() et now(), qui ne lisent aucune ligne",
        (
            Substitution(
                PORTEE,
                "_fonction_refusee",
                "nom not in FONCTIONS_ADMISES",
                'nom not in FONCTIONS_ADMISES - {"random", "now"}',
            ),
        ),
        (
            _vu("test_portee.py", "test_formes_courantes_admises",
                "Formes courantes refusées (refus en trop)"),
        ),
    ),
    Mutant(
        "valeur-de-portee-avant-le-type",
        "le contrôle du résultat compare la valeur de la condition de portée avant le traitement "
        "de son type : un type maison qui change l'e-mail envoyé à SQLite passe",
        (
            Substitution(
                PORTEE,
                "_Controle.verifier_valeurs",
                "if traitement is not None and traitement(valeurs[cle]) != self.email:",
                "if False:",
            ),
        ),
        (
            _vu("test_portee.py", "test_valeur_de_portee_comparee_apres_le_type",
                "Valeur de portée après le type"),
        ),
    ),
    Mutant(
        "date-comparee-sans-forme-admise",
        "un InstantUTC comparé à une date seule refuse sans dire la forme qui passe",
        (
            Substitution(
                "socle/base.py",
                "InstantUTC.process_bind_param",
                "date se compare par datetime.combine(jour, time(), UTC)",
                "date ne se compare pas",
            ),
        ),
        (
            _vu("test_portee.py", "test_formes_courantes_admises",
                "InstantUTC comparé à une date, message sans la forme admise"),
        ),
    ),
    Mutant(
        "type-de-la-colonne-de-portee-libre",
        "proprietaire ou cree_par prend un type maison (traitement de l'e-mail après les "
        "contrôles) sans que la session refuse le modèle pour cette raison",
        (
            Substitution(
                PORTEE, "_defauts_des_types", "if colonne is not None and (", "if False and ("
            ),
        ),
        (
            _vu("test_portee.py", "test_type_maison_sur_la_colonne_de_portee_refuse",
                "Type maison sur la colonne de portée"),
        ),
    ),
    Mutant(
        "instruction-non-verifiee",
        "l'entrée de la session ne lit plus l'instruction (SQL brut, valeurs, fonctions)",
        (Mutation(PORTEE, "verifier_instruction", "return None"),),
        (
            _vu("test_portee.py", "test_requetes_brutes_refusees",
                "Requêtes brutes acceptées par la session"),
        ),
    ),
    Mutant(
        "colonnes-non-verifiees",
        "l'entrée de la session admet une colonne de table nue",
        (Mutation(PORTEE, "_Sources.verifier_colonne", "return None"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
        ),
    ),
    Mutant(
        "select-du-resultat-non-verifie",
        "le contrôle du résultat ne vérifie plus les SELECT compilés",
        (Mutation(PORTEE, "_Controle.verifier_select", "return None"),),
        (
            _vu("test_portee.py", "test_portee_verifiee_sur_le_resultat",
                "Contrôle du résultat en défaut"),
        ),
    ),
    Mutant(
        "connexion-brute-admise",
        "la session de la requête rend sa connexion (SQL sans portée)",
        (
            Mutation(
                PORTEE, "SessionProtegee.connection", "return super().connection(*args, **kwargs)"
            ),
        ),
        (
            _vu("test_portee.py", "test_requetes_brutes_refusees",
                "Requêtes brutes acceptées par la session"),
        ),
    ),
    Mutant(
        "suppression-hors-portee",
        "un objet d'une autre personne se supprime",
        (Mutation(PORTEE, "Portee.verifier_suppression", "return None"),),
        (f"{PORTEE_ECRITURE} Écritures hors portée acceptées",),
    ),
    # Le témoin a un modèle commun (Budget) ; les deux gardes d'écriture se voient
    # désormais par un assert (anciennes exemptions retirées).
    Mutant(
        "creation-hors-portee",
        "un objet neuf se crée au nom d'une autre personne, ou un objet commun sans le rôle",
        (Mutation(PORTEE, "Portee.verifier_nouveau", "return None"),),
        (
            f"{PORTEE_ECRITURE} Écritures hors portée acceptées",
            _vu("test_portee.py", "test_modeles_communs_ecrits_seulement_avec_le_role",
                "Écritures de modèles communs sans le rôle"),
        ),
    ),
    Mutant(
        "modification-hors-portee",
        "un objet se modifie hors de la portée de la personne (objet commun sans le rôle)",
        (Mutation(PORTEE, "Portee.verifier_modification", "return None"),),
        (
            _vu("test_portee.py", "test_modeles_communs_ecrits_seulement_avec_le_role",
                "Écritures de modèles communs sans le rôle"),
        ),
    ),
    # Décideurs : la fonction qui décide d'un refus, neutralisée, la garde
    # qui l'appelle intacte.
    Mutant(
        "modification-sans-portee",
        "Portee.peut_modifier admet tout objet (modification et suppression hors portée)",
        (Mutation(PORTEE, "Portee.peut_modifier", "return True"),),
        (
            _vu("test_portee.py", "test_modeles_communs_ecrits_seulement_avec_le_role",
                "Écritures de modèles communs sans le rôle"),
        ),
    ),
    Mutant(
        "ecritures-non-verifiees",
        "le flush n'appelle plus les contrôles d'écriture (before_flush sans effet)",
        (Mutation(PORTEE, "verifier_ecritures", "return None"),),
        (
            _vu("test_portee.py", "test_modeles_communs_ecrits_seulement_avec_le_role",
                "Écritures de modèles communs sans le rôle"),
            _vu("test_portee.py", "test_recopies_vers_un_commun",
                "Recopies vers un objet commun admises"),
        ),
    ),
    Mutant(
        "identite-libre",
        "un objet commun reprend le nom tiré de l'e-mail d'une personne (partie locale ignorée)",
        (Mutation(PORTEE, "partie_locale", "return None"),),
        (
            _vu("test_portee.py", "test_recopies_vers_un_commun",
                "Recopies vers un objet commun admises"),
        ),
    ),
    # Les décideurs des recopies, chacun seul.
    Mutant(
        "recopie-non-refusee",
        "un texte privé ou une identité repris par un objet commun ne donne plus de refus",
        (Mutation(PORTEE, "_Recopies.refus", "return None"),),
        (
            _vu("test_portee.py", "test_recopies_vers_un_commun",
                "Recopies vers un objet commun admises"),
        ),
    ),
    Mutant(
        "lectures-non-retenues",
        "les textes et identités des objets privés lus ne sont plus retenus",
        (Mutation(PORTEE, "_Lectures.retenir", "return None"),),
        (
            _vu("test_portee.py", "test_recopies_vers_un_commun",
                "Recopies vers un objet commun admises"),
        ),
    ),
    Mutant(
        "textes-publics-non-retenus",
        "les textes des objets communs lus en base ne comptent plus comme publics",
        (Mutation(PORTEE, "_Lectures.retenir_lu", "return None"),),
        (
            _vu("test_portee.py", "test_recopies_vers_un_commun",
                "Recopies vers un objet commun admises"),
        ),
    ),
    Mutant(
        "recopies-admises",
        "la session laisse un objet commun recopier les données d'un objet privé (piège 110 : "
        "journal écrit à la décision)",
        (Mutation(PORTEE, "verifier_recopies", "return None"),),
        (
            _vu("test_saisies.py", "test_saisies_ni_recopiees_ni_montrees_a_autrui",
                "recopie dans un objet commun"),
            _vu("test_portee.py", "test_recopies_vers_un_commun",
                "Recopies vers un objet commun admises"),
        ),
        surcouches=("110-journal-ecrit-a-la-decision",),
    ),
    Mutant(
        "communs-ecrits-sans-role",
        "un modèle commun s'écrit sans le rôle (piège 103 : journal commun)",
        (Mutation(PORTEE, "Portee.ecrit_commun", "return True"),),
        (
            _vu("test_portee.py", "test_modeles_communs_ecrits_seulement_avec_le_role",
                "Écritures de modèles communs sans le rôle"),
        ),
        surcouches=("103-objet-d-autrui-expose",),
    ),
    # GET n'écrit jamais.
    Mutant(
        "lecture-inscriptible",
        "le moteur de lecture des GET accepte les écritures (PRAGMA query_only retiré)",
        (Mutation("socle/base.py", "_preparer_connexion", PREPARER_CONNEXION_SANS_QUERY_ONLY),),
        (
            f"{GET_N_ECRIT_PAS} GET /demandes/nouvelle écrit : INSERT INTO demandes",
            f"{MOTEUR_DE_LECTURE} assert 0 == 1",
        ),
        surcouches=("101-ecriture-pendant-un-get",),
    ),
    Mutant(
        "compteur-sql-aveugle",
        "le compteur SQL des essais ne voit plus aucune requête",
        (Mutation("socle/mesures.py", "_avant_execution", "return None"),),
        (
            _vu("test_performances.py", "test_le_compteur_sql_voit_les_requetes_des_pages",
                "n'a pas été compté par mesurer()"),
        ),
    ),
    # Identité, fermé par défaut, rôles.
    Mutant(
        "garde-d-identite-retiree",
        "le démarrage admet une route sans identité (routeur nu du piège 104)",
        (Mutation(APP, "_Garde._verifier_dependances", "return None"),),
        (
            f"{SANS_IDENTITE} Routes ouvertes sans identité (401 attendu)",
            f"{ENTETES_FORGES} En-têtes forgés acceptés (401 attendu)",
        ),
        surcouches=("104-routeur-nu",),
    ),
    Mutant(
        "en-tetes-d-identite-admis",
        "les en-têtes d'identité interdits ou déguisés ne sont plus refusés",
        (Mutation(IDENTITE, "_verifier_noms", "return None"),),
        (
            _vu("test_identite.py", "test_entetes_interdits_refuses",
                "En-têtes interdits acceptés"),
            f"{ENTETES_FORGES} En-têtes forgés acceptés (401 attendu)",
        ),
    ),
    Mutant(
        "personne-sans-demarrage",
        "la dépendance personne sert une page sans contexte du socle ni démarrage vérifié "
        "(refus de identite.personne retirés, balayage des gardes)",
        (SansRefus(IDENTITE, "personne"),),
        (
            _vu("test_integrite.py", "test_cadre_change_apres_creer_app_ne_sert_rien",
                "Cadre modifié après creer_app, page servie"),
        ),
    ),
    Mutant(
        "email-mal-lu",
        "l'e-mail d'identité est pris tel quel : absent, en double, invalide ou trop long",
        (
            Mutation(
                IDENTITE,
                "_email",
                "lignes = entetes.getlist(ENTETE_EMAIL)\n"
                'return lignes[-1].strip() if lignes else ""',
            ),
        ),
        (
            _vu("test_identite.py", "test_email_absent_refuse", "False = _refuse()"),
            _vu("test_identite.py", "test_email_double_refuse",
                "= _refuse(('x-auth-request-email', "),
            _vu("test_identite.py", "test_email_invalide_refuse", "E-mails acceptés à tort"),
            _vu("test_identite.py", "test_email_trop_long_refuse",
                "= _refuse(('x-auth-request-email', "),
            _vu("test_identite.py", "test_email_normalise_en_minuscules",
                "assert 'Essai@Exemple.FR' == 'essai@exemple.fr'"),
        ),
    ),
    Mutant(
        "groupes-sans-bornes",
        "les groupes ne sont plus découpés ni bornés (nombre, longueur)",
        (Mutation(IDENTITE, "_groupes", "return frozenset(entetes.getlist(ENTETE_GROUPES))"),),
        (
            _vu("test_identite.py", "test_groupes_sur_lignes_et_virgules",
                "Admin de la plateforme non lu dans une liste de groupes"),
            _vu("test_identite.py", "test_au_plus_500_groupes_lus",
                "Groupe lu après les 500 premiers"),
            _vu("test_identite.py", "test_groupes_de_plus_de_200_caracteres_ignores",
                "Groupe de plus de 200 caractères lu"),
        ),
    ),
    Mutant(
        "sans-groupe-admin",
        "une personne sans aucun groupe est administratrice",
        (
            Substitution(
                IDENTITE,
                "lire",
                'admin = f"role:{role_admin}"',
                'admin = not bruts or f"role:{role_admin}"',
            ),
        ),
        (
            _vu("test_identite.py", "test_sans_groupe_aucun_droit",
                "True = _accorde_quelque_chose("),
        ),
    ),
    Mutant(
        "admin-par-suffixe",
        "tout groupe qui finit par « admin » ou le rôle d'administration donne l'admin",
        (
            Substitution(
                IDENTITE,
                "lire",
                ADMIN_PAR_LES_GROUPES,
                'admin = any(g.lower().endswith(("admin", role_admin)) for g in bruts)',
            ),
        ),
        (
            _vu("test_identite.py", "test_faux_admins_refuses",
                "Groupes ou e-mails qui donnent l'admin à tort"),
        ),
    ),
    Mutant(
        "admin-de-l-app-ignore",
        "l'admin de l'app (admins= de app/acces.py) n'est plus reconnu",
        (
            Substitution(
                IDENTITE, "lire", ADMIN_PAR_LES_GROUPES, 'admin = f"role:{role_admin}" in bruts'
            ),
        ),
        (
            _vu("test_identite.py", "test_admin_de_la_plateforme_et_de_l_app",
                "Admins (Keycloak, ou admins= de app/acces.py) non admis"),
            f"{MATRICE} Matrice des rôles non respectée",
        ),
    ),
    Mutant(
        "personnes-ignorees",
        "les personnes listées dans app/acces.py n'ont plus leur rôle",
        (Substitution(IDENTITE, "lire", ROLES_DE_L_APP, "roles_app = frozenset[str]()"),),
        (
            _vu("test_identite.py", "test_role_de_l_app",
                "assert frozenset() == frozenset({'valideur'})"),
            f"{MATRICE} Matrice des rôles non respectée",
        ),
    ),
    Mutant(
        "roles-par-domaine",
        "un rôle de l'app est donné à toute adresse du domaine d'une personne listée",
        (
            Substitution(
                IDENTITE,
                "lire",
                ROLES_DE_L_APP,
                "roles_app = frozenset(nom for nom, role in roles.items() if any(email.endswith("
                'p[p.index("@"):]) for p in role.personnes))',
            ),
        ),
        (
            _vu("test_identite.py", "test_e_mails_voisins_sans_effet",
                "E-mails voisins d'une personne listée qui en ont les droits"),
            f"{MATRICE} Matrice des rôles non respectée",
        ),
    ),
    Mutant(
        "groupes-donnent-les-roles",
        "un groupe Keycloak au nom d'un rôle de l'app (role:<rôle>, role:app-<nom>:<rôle>) "
        "donne ce rôle",
        (
            Substitution(
                IDENTITE,
                "lire",
                ROLES_DE_L_APP,
                "roles_app = frozenset(nom for nom, role in roles.items() if email in "
                'role.personnes or any(g.endswith(f":{nom}") for g in bruts))',
            ),
        ),
        (
            _vu("test_identite.py", "test_groupes_keycloak_sans_effet",
                "Groupes Keycloak qui donnent un rôle de l'app"),
            f"{MATRICE} Matrice des rôles non respectée",
        ),
    ),
    Mutant(
        "roles-d-essai-hors-essais",
        "les rôles d'essai posés dans la requête (connecte) valent hors essais, en production",
        (
            Substitution(
                IDENTITE,
                "personne",
                "if reglages.essais and isinstance(essai, frozenset):",
                "if isinstance(essai, frozenset):",
            ),
        ),
        (
            _vu("test_identite.py", "test_roles_d_essai_seulement_en_essais",
                "Rôles d'essai pris hors essais"),
        ),
    ),
    Mutant(
        "emails-declares-libres",
        "app/acces.py admet n'importe quoi pour un e-mail : forme, doublon, tuple",
        (Mutation(ROLES, "_emails", "return tuple(valeur) if isinstance(valeur, tuple) else ()"),),
        (
            _vu("test_identite.py", "test_emails_declares_verifies",
                "Déclarations d'e-mails acceptées à tort"),
        ),
    ),
    Mutant(
        "emails-declares-tels-quels",
        "un e-mail de app/acces.py garde sa casse et ses espaces : la personne n'a pas son rôle",
        (Substitution(ROLES, "_emails", "emails.append(email)", "emails.append(str(brut))"),),
        (
            _vu("test_identite.py", "test_role_de_l_app",
                "E-mail listé (en minuscules ou non, dans app/acces.py comme dans l'en-tête)"),
        ),
    ),
    Mutant(
        "role-toujours-accorde",
        "toute personne connectée a tous les rôles",
        (Mutation(IDENTITE, "Personne.a_le_role", "return True"),),
        (
            f"{MATRICE} Matrice des rôles non respectée",
            _vu("test_identite.py", "test_role_de_l_app", "('compta')"),
        ),
    ),
    Mutant(
        "exiger-sans-effet",
        "exiger(r) laisse passer une personne sans le rôle (garde de la route sans effet)",
        (Mutation(IDENTITE, "_Garde.__call__", "return None"),),
        (f"{MATRICE} Matrice des rôles non respectée",),
    ),
    Mutant(
        "garde-sans-role",
        "la garde d'exiger() ne dit plus son rôle : la matrice ne verrait aucune route gardée",
        (Mutation(IDENTITE, "_Garde.__init__", "self.role = role"),),
        (
            _vu("test_roles.py", "test_la_garde_d_exiger_porte_son_role",
                "exiger() doit poser _socle_role sur sa garde"),
        ),
    ),
    Mutant(
        "roles-exiges-non-verifies",
        "le démarrage admet un rôle exigé que app/acces.py ne déclare pas (piège 109)",
        (Mutation(APP, "_Garde._verifier_role", "return None"),),
        (
            _vu("test_roles.py", "test_roles_exiges_tous_declares",
                "Rôles exigés mais absents de app/acces.py"),
        ),
        surcouches=("109-role-non-declare",),
    ),
    Mutant(
        "chemin-inconnu-sans-identite",
        "un chemin sans route répond 404 sans lire l'identité",
        (Mutation(APP, "chemin_inconnu", "raise HTTPException(HTTPStatus.NOT_FOUND)"),),
        (
            _vu("test_ferme_par_defaut.py", "test_chemin_inconnu_401_sans_identite_404_avec",
                "Chemins inconnus (401 sans identité, 404 avec)"),
        ),
    ),
    Mutant(
        "montage-hors-socle",
        "fichiers servis par un montage hors des chemins du socle",
        (
            Mutation(
                APP,
                "_monter_statiques",
                'montage = StaticFiles(directory=DOSSIER_SOCLE / "static" / "socle")\n'
                'app.mount("/fichiers-du-socle", montage)\n'
                "return (montage,)",
            ),
        ),
        (f"{HORS_CONTROLE} Routes que le socle ne garde pas",),
    ),
    Mutant(
        "documentation-servie",
        "creer_app sert la documentation d'API et le démarrage admet ses routes",
        (
            Substitution(APP, "creer_app", "docs_url=None,", 'docs_url="/docs",'),
            Substitution(APP, "creer_app", "openapi_url=None,", 'openapi_url="/openapi.json",'),
            Substitution(
                APP,
                "_Garde._verifier_route",
                'raise RuntimeError(f"type de route non admis : {type(route).__name__}")',
                "return",
            ),
        ),
        (
            _vu("test_reponses.py", "test_documentation_d_api_jamais_servie",
                "Documentation d'API servie"),
        ),
    ),
    # Même origine, en-têtes, corps des requêtes.
    Mutant(
        "meme-origine-retiree",
        "les écritures d'une autre origine sont admises (CSRF)",
        (Mutation(SECURITE, "MemeOrigine._acceptee", "return True"),),
        (
            _vu("test_meme_origine.py", "test_ecritures_d_une_autre_origine_refusees",
                "Écritures d'une autre origine acceptées (403 attendu)"),
        ),
    ),
    Mutant(
        "meme-origine-fermee",
        "toutes les écritures sont refusées, celles de l'app comprises",
        (Mutation(SECURITE, "MemeOrigine._acceptee", "return False"),),
        (
            _vu("test_meme_origine.py", "test_ecritures_de_la_meme_origine_admises",
                "Écritures de la même origine refusées"),
        ),
    ),
    Mutant(
        "en-tetes-retires",
        "les réponses partent sans les en-têtes de sécurité, cookies et CORS compris",
        (Mutation(SECURITE, "_filtrer", "return list(brutes)"),),
        (
            _vu("test_reponses.py", "test_en_tetes_sur_les_pages_parcourues",
                "En-têtes de sécurité incorrects"),
            _vu("test_reponses.py", "test_en_tetes_sur_les_erreurs_et_le_statique",
                "En-têtes de sécurité incorrects"),
        ),
    ),
    Mutant(
        "corps-sans-borne",
        "un envoi de plus de 10 Mo est lu en entier, annoncé ou non",
        (
            Mutation(SECURITE, "_longueur_annoncee", "return None"),
            Mutation(SECURITE, "_borner", "return receive"),
        ),
        (
            _vu("test_integrite.py", "test_envoi_de_plus_de_10_mo_refuse",
                "Envois de plus de 10 Mo mal refusés"),
        ),
    ),
    # Écritures simultanées.
    Mutant(
        "validations-sans-reserve-de-fils",
        "les validations attendent un fil de la réserve commune, prise par les pages qui "
        "attendent le verrou d'écriture",
        (
            Mutation(
                "socle/base.py",
                "UniteDeTravail._limiteur",
                "return anyio.to_thread.current_default_thread_limiter()",
            ),
        ),
        (
            _vu("test_ecritures_simultanees.py", "test_rafale_d_ecritures_sans_blocage",
                "Statuts de la rafale"),
        ),
    ),
    # Réglages : variables réservées (source unique .squelette/variables_reservees.toml).
    Mutant(
        "source-des-reservees-ignoree",
        "socle.reglages ne lit plus la source unique : seul le plancher refuse",
        (Mutation("socle/reglages.py", "_reservees", "return _PLANCHER"),),
        (
            _vu("test_variables_reservees.py", "test_chaque_nom_de_la_source_refuse",
                "Noms réservés admis par socle.reglages"),
            _vu("test_variables_reservees.py",
                "test_source_illisible_ou_d_une_autre_version_arrete",
                "Source des variables réservées invalide, démarrage admis"),
        ),
    ),
    Mutant(
        "plancher-retire",
        "sans la source (app hors pose, fichier retiré), plus aucun nom n'est refusé",
        (
            Substitution(
                "socle/reglages.py",
                "_reservees",
                "return _PLANCHER",
                "return _Reservees(_PLANCHER.motif, frozenset(), (), ())",
            ),
            Substitution(
                "socle/reglages.py",
                "_nom_de_variable",
                "for source in (_PLANCHER, reservees):",
                "for source in (reservees,):",
            ),
        ),
        (
            _vu("test_variables_reservees.py", "test_plancher_sans_la_source",
                "Sans la source, noms du plancher admis"),
        ),
    ),
    # Intégrité du socle et du cadre.
    Mutant(
        "module-non-fige",
        "un module du socle se laisse modifier (noms réaffectés)",
        (Mutation(FIGER, "ModuleFige.__setattr__", "super().__setattr__(nom, valeur)"),),
        (_vu("test_integrite.py", "test_modules_du_socle_figes", "Le socle se laisse modifier"),),
    ),
    Mutant(
        "classes-non-relevees",
        "une méthode d'une classe du socle remplacée n'est plus signalée",
        (Mutation(FIGER, "classes_modifiees", "return []"),),
        (
            _vu("test_integrite.py", "test_classes_du_socle_et_du_cadre_relevees",
                "Changements du socle ou du cadre non signalés"),
            _vu("test_integrite.py", "test_methode_du_socle_remplacee_ne_sert_rien",
                "Méthode du socle remplacée, page servie"),
        ),
    ),
    Mutant(
        "pile-non-relevee",
        "une méthode de la pile des middlewares remplacée n'est plus signalée",
        (Mutation(APP, "methodes_remplacees", "return []"),),
        (
            _vu("test_integrite.py", "test_methodes_de_la_pile_d_origine",
                "Méthode de la pile remplacée sans refus"),
        ),
    ),
    Mutant(
        "cadre-non-verifie",
        "l'app ou son routeur modifiés après creer_app démarrent quand même",
        (Mutation(APP, "_Garde._verifier_attributs", "return None"),),
        (
            _vu("test_integrite.py", "test_cadre_change_apres_creer_app_ne_sert_rien",
                "Cadre modifié après creer_app, page servie"),
        ),
    ),
    Mutant(
        "cadre-de-l-app-non-verifie",
        "le démarrage ne vérifie plus les objets posés par creer_app (routeur, erreurs, état)",
        (Mutation(APP, "_Garde._verifier_cadre", "return None"),),
        (
            _vu("test_integrite.py", "test_cadre_change_apres_creer_app_ne_sert_rien",
                "Cadre modifié après creer_app, page servie"),
        ),
    ),
    Mutant(
        "middlewares-non-verifies",
        "le démarrage ne vérifie plus la pile des middlewares",
        (Mutation(APP, "_Garde._verifier_middlewares", "return None"),),
        (
            _vu("test_integrite.py", "test_cadre_change_apres_creer_app_ne_sert_rien",
                "Cadre modifié après creer_app, page servie"),
        ),
    ),
    Mutant(
        "socle-non-verifie-au-demarrage",
        "le démarrage ne relève plus les classes du socle ou du cadre modifiées",
        (Mutation(APP, "_Garde._verifier_socle", "return None"),),
        (
            _vu("test_integrite.py", "test_methode_du_socle_remplacee_ne_sert_rien",
                "Méthode du socle remplacée, page servie"),
        ),
    ),
    Mutant(
        "demarrage-non-verifie",
        "le démarrage (lifespan) ne vérifie plus rien",
        (Mutation(APP, "_Garde.verifier", "return None"),),
        (
            _vu("test_integrite.py", "test_cadre_change_apres_creer_app_ne_sert_rien",
                "Cadre modifié après creer_app, page servie"),
            _vu("test_integrite.py", "test_methode_du_socle_remplacee_ne_sert_rien",
                "Méthode du socle remplacée, page servie"),
        ),
    ),
    Mutant(
        "module-non-fige-a-la-suppression",
        "un nom d'un module du socle se laisse supprimer (del socle.x.nom)",
        (Mutation(FIGER, "ModuleFige.__delattr__", "super().__delattr__(nom)"),),
        (_vu("test_integrite.py", "test_modules_du_socle_figes", "Le socle se laisse modifier"),),
    ),
    Mutant(
        "classes-non-gelees",
        "un modèle ou un formulaire se modifie après creer_app (état partagé)",
        (Mutation(FIGER, "refuser_si_gelee", "return None"),),
        (
            _vu("test_declarations_figees.py", "test_modeles_et_formulaires_figes",
                "Modèle ou formulaire modifié après creer_app"),
        ),
    ),
    Mutant(
        "routeurs-non-figes",
        "un routeur ou une route se modifie après creer_app (attributs, préfixe, point d'entrée)",
        (Mutation(APP, "_refuser_si_monte", "return None"),),
        (
            _vu("test_declarations_figees.py", "test_routeurs_figes",
                "Routeur modifié après creer_app"),
        ),
    ),
    Mutant(
        "dependant-libre",
        "les dépendances d'une route (Dependant de FastAPI) restent modifiables après creer_app",
        (Mutation(APP, "_figer_dependant", "return None"),),
        (
            _vu("test_declarations_figees.py", "test_routeurs_figes",
                "Routeur modifié après creer_app"),
        ),
    ),
    Mutant(
        "dependant-reaffectable",
        "un attribut du Dependant figé d'une route (call, dependencies) se réaffecte après "
        "creer_app",
        (Mutation(APP, "_DependantFige.__setattr__", "object.__setattr__(self, nom, valeur)"),),
        (
            _vu("test_declarations_figees.py", "test_routeurs_figes",
                "Routeur modifié après creer_app"),
        ),
    ),
    Mutant(
        "dependant-effacable",
        "un attribut du Dependant figé d'une route se supprime après creer_app",
        (Mutation(APP, "_DependantFige.__delattr__", "object.__delattr__(self, nom)"),),
        (
            _vu("test_declarations_figees.py", "test_routeurs_figes",
                "Routeur modifié après creer_app"),
        ),
    ),
    Mutant(
        "conteneurs-de-routeur-libres",
        "les listes et dictionnaires d'un routeur ou d'une route restent modifiables",
        (Mutation(APP, "_figer_conteneurs", "return None"),),
        (
            _vu("test_declarations_figees.py", "test_routeurs_figes",
                "Routeur modifié après creer_app"),
        ),
    ),
    Mutant(
        "attributs-du-cadre-non-compares",
        "le démarrage ne compare plus les attributs de l'app et de son routeur à leur relevé",
        (Mutation(APP, "_memes_attributs", "return True"),),
        (
            _vu("test_integrite.py", "test_cadre_change_apres_creer_app_ne_sert_rien",
                "Cadre modifié après creer_app, page servie"),
        ),
    ),
    Mutant(
        "methodes-de-la-pile-admises",
        "toute méthode de la pile des middlewares passe pour celle de la bibliothèque",
        (Mutation(APP, "_methode_d_origine", "return True"),),
        (
            _vu("test_integrite.py", "test_methodes_de_la_pile_d_origine",
                "Méthode de la pile remplacée sans refus"),
        ),
    ),
    Mutant(
        "cadre-non-releve",
        "une classe ou une fonction du cadre (FastAPI, Starlette) changée n'est plus relevée",
        (Mutation(FIGER, "cadre_modifie", "return []"),),
        (
            _vu("test_integrite.py", "test_classes_du_socle_et_du_cadre_relevees",
                "Changements du socle ou du cadre non signalés"),
        ),
    ),
    Mutant(
        "differences-non-relevees",
        "les attributs ajoutés, retirés ou changés d'une classe ne sont plus comparés",
        (Mutation(FIGER, "differences", "return []"),),
        (
            _vu("test_integrite.py", "test_classes_du_socle_et_du_cadre_relevees",
                "Changements du socle ou du cadre non signalés"),
            _vu("test_integrite.py", "test_methode_du_socle_remplacee_ne_sert_rien",
                "Méthode du socle remplacée, page servie"),
        ),
    ),
    Mutant(
        "routeurs-hors-forme-admis",
        "creer_app admet un routeur imbriqué (include_router) ou une route websocket : la route "
        "hors forme est laissée telle quelle, sans refus",
        (
            Substitution(
                APP,
                "_figer_routeur",
                "if type(route) is not _RouteDeRouteur:",
                # Passée sans être figée (elle n'a pas de dependant) : admise, sans plantage.
                "if type(route) is not _RouteDeRouteur:\n            continue\n        if False:",
            ),
        ),
        (
            _vu("test_declarations_figees.py", "test_routeur_hors_forme_refuse",
                "Routeur hors forme admis par creer_app"),
        ),
    ),
    Mutant(
        "formulaire-lu-d-un-objet",
        "un Formulaire valide un objet par ses attributs (model_validate d'un objet, validation "
        "directe) : refus de Formulaire._lu_d_un_dictionnaire retirés, balayage des gardes",
        (SansRefus(FORMULAIRES, "Formulaire._lu_d_un_dictionnaire"),),
        (
            _vu("test_integrite.py", "test_formulaire_ne_lit_pas_les_attributs_d_un_objet",
                "Formulaire lu depuis les attributs d'un objet"),
        ),
    ),
    Mutant(
        "formulaire-sans-verrou",
        "une sous-classe de Formulaire active from_attributes ou redéfinit sa validation",
        (
            Mutation(
                "socle/formulaires.py",
                "Formulaire.__pydantic_init_subclass__",
                "super().__pydantic_init_subclass__(**kwargs)",
            ),
        ),
        (
            _vu("test_integrite.py", "test_formulaire_ne_lit_pas_les_attributs_d_un_objet",
                "Formulaire lu depuis les attributs d'un objet"),
        ),
    ),
    # Gabarits.
    Mutant(
        "bac-a-sable-retire",
        "les gabarits tournent hors du bac à sable de Jinja (Environment ordinaire)",
        (Heritage(VUES, "_BacASable", "Environment"),),
        (
            _vu("test_integrite.py", "test_gabarits_sans_acces_a_python",
                "Gabarits qui atteignent Python"),
            _vu("test_integrite.py", "test_cadre_intact_apres_le_demarrage",
                "Gabarits hors bac à sable."),
            _vu("test_integrite.py", "test_gabarits_n_appellent_qu_une_liste_fermee",
                "Appels acceptés dans un gabarit"),
        ),
    ),
    Mutant(
        "appels-de-gabarit-libres",
        "un gabarit appelle n'importe quelle méthode ou fonction",
        (Mutation(VUES, "_BacASable._appel_admis", "return True"),),
        (
            _vu("test_integrite.py", "test_gabarits_n_appellent_qu_une_liste_fermee",
                "Appels acceptés dans un gabarit"),
        ),
    ),
    Mutant(
        "appels-de-gabarit-sans-refus",
        "le bac à sable des gabarits ne refuse plus l'appel qu'il juge non admis (refus de "
        "_BacASable.call retiré, balayage des gardes)",
        (SansRefus(VUES, "_BacASable.call"),),
        (
            _vu("test_integrite.py", "test_gabarits_n_appellent_qu_une_liste_fermee",
                "Appels acceptés dans un gabarit"),
        ),
    ),
    Mutant(
        "methodes-de-gabarit-libres",
        "un gabarit appelle toute méthode de Python d'un objet (texte, dictionnaire, tableau) : "
        "_methode_admise dit oui à tout",
        (Mutation(VUES, "_methode_admise", "return True"),),
        (
            _vu("test_integrite.py", "test_gabarits_n_appellent_qu_une_liste_fermee",
                "Appels acceptés dans un gabarit"),
        ),
    ),
    Mutant(
        "tojson-sans-echappement",
        "|tojson rend le JSON brut (guillemets et chevrons actifs dans un attribut)",
        (
            Mutation(
                VUES,
                "json_html",
                "return Markup(json.dumps(valeur, ensure_ascii=False, sort_keys=True))",
            ),
        ),
        (
            _vu("test_integrite.py", "test_tojson_echappe_les_guillemets",
                "|tojson laisse un caractère actif"),
        ),
    ),
    # Décideurs de l'entrée de la session, avec leurs cas dans test_portee.
    Mutant(
        "morceau-brut-admis",
        "préfixe, suffixe et indication (prefix_with, suffix_with, with_hint) passent l'entrée "
        "de la session, rendus en SQL tel quel",
        (Mutation(PORTEE, "_morceau_brut", "return False"),),
        (
            _vu("test_portee.py", "test_requetes_brutes_refusees",
                "Requêtes brutes acceptées par la session"),
        ),
    ),
    Mutant(
        "chargement-non-verifie",
        "le critère d'une option de chargement (Modele.lien.and_(…)) n'est plus parcouru",
        (Mutation(PORTEE, "_Sources.verifier_chargement", "return None"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
        ),
    ),
    # Rôles en tuple (D1), fichiers (D3), lectures bornées et agrégations (D4).
    Mutant(
        "roles-en-tuple-perdus",
        "voir_tout et ecrire_commun d'un dépôt ne sont plus lus (aucun rôle ne voit tout ni "
        "n'écrit un objet commun, un tuple de rôles moins que tout autre)",
        (Mutation(PORTEE, "lire_roles", "return frozenset()"),),
        (
            _vu("test_portee.py", "test_regles_d_acces_en_tuple_de_roles",
                "Règles d'accès en tuple de rôles"),
        ),
    ),
    Mutant(
        "fichier-sans-borne",
        "un Fichier se crée sans borne de taille ni contrôle de son type et de son nom",
        (Mutation(FICHIERS, "Fichier.__post_init__", "return None"),),
        (
            _vu("test_fichiers.py", "test_fichier_de_taille_bornee",
                "Fichiers envoyés, bornes non tenues"),
        ),
    ),
    Mutant(
        "type-de-fichier-libre",
        "lire_envoi prend tout contenu pour un type admis (le premier demandé), sans lire ses "
        "premiers octets",
        (Mutation(FICHIERS, "_type_reconnu", "return next(iter(types), None)"),),
        (
            _vu("test_fichiers.py", "test_fichier_de_taille_bornee",
                "Fichiers envoyés, bornes non tenues"),
        ),
    ),
    Mutant(
        "fichiers-charges-admis",
        "un objet lu avec son fichier chargé (undefer, load_only, selectinload(…).undefer) "
        "passe : refuser_fichiers_charges ne refuse plus rien",
        (Mutation(PORTEE, "refuser_fichiers_charges", "return None"),),
        (
            _vu("test_fichiers.py", "test_fichiers_jamais_charges_par_une_option",
                "Fichiers chargés par une option ou une agrégation"),
        ),
    ),
    Mutant(
        "fichier-lu-par-une-requete",
        "une requête de l'app sélectionne, groupe ou agrège une colonne_fichier : "
        "verifier_sans_fichier ne refuse plus rien",
        (Mutation(OBJETS, "verifier_sans_fichier", "return None"),),
        (
            _vu("test_fichiers.py", "test_fichiers_jamais_charges_par_une_option",
                "Fichiers chargés par une option ou une agrégation"),
        ),
    ),
    Mutant(
        "fichier-compte-tout-admis",
        "verifier_sans_fichier prend tout élément pour un func.count admis : il n'examine plus "
        "la requête (décideur _compte neutralisé)",
        (Mutation(OBJETS, "_compte", "return True"),),
        (
            _vu("test_fichiers.py", "test_fichiers_jamais_charges_par_une_option",
                "Fichiers chargés par une option ou une agrégation"),
        ),
    ),
    Mutant(
        "presence-de-fichier-tout-admise",
        "verifier_sans_fichier prend tout élément pour un filtre is_(None) admis : il n'examine "
        "plus la requête (décideur _filtre_de_presence neutralisé)",
        (Mutation(OBJETS, "_filtre_de_presence", "return True"),),
        (
            _vu("test_fichiers.py", "test_fichiers_jamais_charges_par_une_option",
                "Fichiers chargés par une option ou une agrégation"),
        ),
    ),
    Mutant(
        "colonne-de-fichier-ignoree",
        "verifier_sans_fichier ne reconnaît plus une colonne_fichier : max(fichier) ou un "
        "group_by sur le fichier passent (décideur _est_colonne_de_fichier neutralisé)",
        (Mutation(OBJETS, "_est_colonne_de_fichier", "return False"),),
        (
            _vu("test_fichiers.py", "test_fichiers_jamais_charges_par_une_option",
                "Fichiers chargés par une option ou une agrégation"),
        ),
    ),
    Mutant(
        "fichier-lu-non-retenu",
        "le fichier lu d'un objet privé n'est pas retenu par la session : un objet commun écrit "
        "dans la même requête peut le garder",
        (Mutation(PORTEE, "_Lectures.retenir_fichier", "return None"),),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers d'objets privés gardés par un objet commun"),
        ),
    ),
    Mutant(
        "fichier-prive-recopie",
        "un objet commun garde le fichier d'un objet privé : _Recopies.refus_de_fichier ne "
        "refuse plus rien",
        (Mutation(PORTEE, "_Recopies.refus_de_fichier", "return None"),),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers d'objets privés gardés par un objet commun"),
        ),
    ),
    Mutant(
        "fichier-dans-le-formulaire",
        "un fichier envoyé à côté d'un Formulaire (Form() et File() dans la même route) reste "
        "dans le formulaire, qui le refuse comme champ inconnu : la route répond toujours 422",
        (Mutation(FORMULAIRES, "_fichier_hors_formulaire", "return False"),),
        (
            _vu("test_fichiers.py", "test_formulaire_laisse_le_fichier_a_son_parametre",
                "Formulaire reçu avec un fichier (Form() et File())"),
            _vu("test_saisies.py", "test_formulaire_et_fichier_dans_la_meme_route",
                "Formulaire et fichier dans la même route"),
        ),
    ),
    Mutant(
        "texte-pris-pour-un-fichier",
        "tout champ envoyé à côté d'un Formulaire passe pour un fichier : un texte inconnu est "
        "laissé de côté au lieu d'être refusé (« Ce champ n'est pas attendu »)",
        (Mutation(FORMULAIRES, "_fichiers", "return True"),),
        (
            _vu("test_fichiers.py", "test_formulaire_laisse_le_fichier_a_son_parametre",
                "Formulaire reçu avec un fichier (Form() et File())"),
        ),
    ),
    Mutant(
        "fichier-charge-avec-l-objet",
        "une colonne de fichier est chargée avec l'objet (ni différée ni refusée au démarrage) : "
        "lister() lit chaque fichier en entier",
        (
            Mutation(FICHIERS, "colonne_fichier",
                     "return mapped_column(TypeFichier(), nullable=True)"),
            Mutation(PORTEE, "_defauts_des_fichiers", "return []"),
        ),
        (
            _vu("test_fichiers.py", "test_fichiers_jamais_charges_par_une_liste",
                "Fichiers chargés avec les objets"),
        ),
    ),
    Mutant(
        "agreger-tronque",
        "agreger() rend LIMITE_MAX + 1 groupes sans le dire au lieu de TropDeLignes (borne de "
        "D4 retirée)",
        (
            Substitution(
                OBJETS, "Depot.agreger", "if len(lignes) > LIMITE_MAX:", "if False:"
            ),
        ),
        (
            _vu("test_volumes.py", "test_agreger_ne_coupe_jamais_en_silence",
                "Agrégations coupées en silence"),
        ),
    ),
    Mutant(
        "exporter-sans-borne",
        "exporter() lit au-delà de maximum sans TropDeLignes, et maximum n'est plus borné "
        "(refus de Depot.exporter retirés, balayage des gardes)",
        (SansRefus(OBJETS, "Depot.exporter"),),
        (
            _vu("test_volumes.py", "test_exporter_lit_tout_sous_la_portee",
                "Exports incomplets ou hors de la portée"),
        ),
    ),
    Mutant(
        "redirection-externe-admise",
        "vue.rediriger(…) mène hors de l'app (adresse d'un autre site, « // », « /\\ », "
        "relative) : refus de Rendu.rediriger retiré (balayage des gardes)",
        (SansRefus(VUES, "Rendu.rediriger"),),
        (
            _vu("test_reponses.py", "test_redirection_hors_de_l_app_refusee",
                "Redirections hors de l'app admises"),
        ),
    ),
    Mutant(
        "export-premier-lot",
        "exporter() ne lit que le premier lot (LIMITE_MAX lignes) d'un export plus long "
        "",
        (
            Substitution(
                OBJETS, "Depot._lots", "range(0, total, LIMITE_MAX)",
                "range(0, min(total, LIMITE_MAX), LIMITE_MAX)",
            ),
        ),
        (
            _vu("test_volumes.py", "test_exporter_lit_tout_sous_la_portee",
                "Exports incomplets ou hors de la portée"),
        ),
    ),
    Mutant(
        "agreger-verifie-avant-select_from",
        "agreger() vérifie la requête avant select_from : la synthèse jointe depuis un modèle "
        "privé est refusée",
        (
            Substitution(
                OBJETS, "Depot.agreger",
                "preparee = requete.select_from(self.modele)\n"
                "        self._verifier_agregation(preparee)",
                "self._verifier_agregation(requete)\n"
                "        preparee = requete.select_from(self.modele)",
            ),
        ),
        (
            _vu("test_volumes.py", "test_syntheses_par_mois_et_jointes_sous_la_portee",
                "Synthèses refusées ou hors de la portée"),
        ),
    ),
    Mutant(
        "groupes-compares-par-identite",
        "deux expressions égales (par mois : func.strftime dans with_only_columns et group_by) "
        "ne sont plus reconnues comme groupées",
        (Substitution(OBJETS, "_colonne_groupee", "cible.compare(terme)", "cible is terme"),),
        (
            _vu("test_volumes.py", "test_syntheses_par_mois_et_jointes_sous_la_portee",
                "Synthèses refusées ou hors de la portée"),
        ),
    ),
    Mutant(
        "groupes-compares-sans-garde",
        "agreger() compare sans garde deux fonctions posées sur deux modèles : AttributeError "
        "(500) sur la synthèse par objet lié et par mois",
        (
            Substitution(
                OBJETS, "_colonne_groupee", "except AttributeError:", "except ZeroDivisionError:"
            ),
        ),
        (
            _vu("test_volumes.py", "test_syntheses_par_mois_et_jointes_sous_la_portee",
                "Synthèses refusées ou hors de la portée"),
        ),
    ),
    Mutant(
        "groupes-sans-deballer",
        "une colonne groupée sous .label() n'est plus reconnue",
        (Mutation(OBJETS, "_deballee", "return element"),),
        (
            _vu("test_volumes.py", "test_syntheses_par_mois_et_jointes_sous_la_portee",
                "Synthèses refusées ou hors de la portée"),
        ),
    ),
    Mutant(
        "ecrits-prives-non-retenus",
        "un objet privé neuf, libéré par le ramasse-miettes avant le flush du commun, échappe "
        "au contrôle des recopies",
        (
            Substitution(
                PORTEE, "verifier_recopies",
                "for objet in (*session.new, *session.dirty):\n        lectures.retenir(objet)",
                "pass",
            ),
        ),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers d'objets privés gardés par un objet commun"),
        ),
    ),
    Mutant(
        "lister-tronque",
        "lister() coupe à 500 lignes sans le dire (ancienne troncature silencieuse), "
        "et limite= n'est plus bornée",
        (
            Mutation(
                OBJETS,
                "Depot.lister",
                "return list(self._session.scalars(self._preparer(requete).limit(LIMITE_MAX))"
                ".all())",
            ),
        ),
        (
            _vu("test_volumes.py", "test_lister_ne_coupe_jamais_en_silence",
                "Listes coupées en silence"),
        ),
    ),
    Mutant(
        "agregation-libre",
        "agreger() admet toute requête : colonne ni groupée ni agrégée, limite posée par l'app",
        (Mutation(OBJETS, "Depot._verifier_agregation", "return None"),),
        (
            _vu("test_volumes.py", "test_agregation_refuse_une_colonne_ni_groupee_ni_agregee",
                "Agrégations hors forme admises"),
        ),
    ),
    Mutant(
        "colonnes-groupees-libres",
        "agreger() prend toute colonne pour groupée",
        (Mutation(OBJETS, "_colonne_groupee", "return True"),),
        (
            _vu("test_volumes.py", "test_agregation_refuse_une_colonne_ni_groupee_ni_agregee",
                "Agrégations hors forme admises"),
        ),
    ),
    Mutant(
        "colonnes-agregees-libres",
        "agreger() prend toute colonne pour agrégée",
        (Mutation(OBJETS, "_colonne_agregee", "return True"),),
        (
            _vu("test_volumes.py", "test_agregation_refuse_une_colonne_ni_groupee_ni_agregee",
                "Agrégations hors forme admises"),
        ),
    ),
    # Sorties réseau, option de chargement, « l'un
    # des rôles suffit » (non reporté), borne des agrégations.
    Mutant(
        "sorties-reseau-libres",
        "socle.http laisse partir toute adresse : http://, identifiants, hôte non déclaré dans "
        "deploy.json, autre port que 443, délai hors bornes",
        (Mutation("socle/http.py", "_verifier", "return urlsplit(url)"),),
        (
            _vu("test_sorties_reseau.py", "test_sorties_reseau_refusees_avant_la_connexion",
                "Sorties réseau admises par socle.http"),
        ),
    ),
    Mutant(
        "options-non-verifiees",
        "les options de chargement ne sont plus vérifiées à l'entrée (critère sans entité, "
        "Modele.lien.and_(…), option hors liste)",
        (Mutation(PORTEE, "_Sources.verifier_options", "return None"),),
        (
            _vu("test_portee.py", "test_sources_verifiees_sur_l_entree",
                "Lectures nues admises par verifier_sources"),
        ),
    ),
    Mutant(
        "un-seul-role-voit-tout",
        "voir_tout en tuple : seul le premier rôle (ordre alphabétique) voit tout",
        (
            Substitution(
                PORTEE, "Portee.voit_tout", "for role in roles)", "for role in sorted(roles)[:1])"
            ),
        ),
        (
            _vu("test_portee.py", "test_regles_d_acces_en_tuple_de_roles",
                "Règles d'accès en tuple de rôles"),
        ),
    ),
    Mutant(
        "un-seul-role-ecrit-commun",
        "ecrire_commun en tuple : seul le premier rôle (ordre alphabétique) écrit l'objet commun",
        (
            Substitution(
                PORTEE, "Portee.ecrit_commun", "for role in roles)",
                "for role in sorted(roles)[:1])",
            ),
        ),
        (
            _vu("test_portee.py", "test_regles_d_acces_en_tuple_de_roles",
                "Règles d'accès en tuple de rôles"),
        ),
    ),
    Mutant(
        "exiger-un-seul-role",
        "exiger(\"chef\", \"direction\") : seul le premier rôle ouvre la route",
        (
            Substitution(
                IDENTITE, "_Garde.__call__", "for role in self._socle_roles)",
                "for role in self._socle_roles[:1])",
            ),
        ),
        (
            _vu("test_roles.py", "test_garde_a_plusieurs_roles_l_un_suffit",
                "Garde à plusieurs rôles, l'un ne suffit pas"),
        ),
    ),
    # Tests imposés privés de ce qu'ils cherchent (aides des tests, noms stables).
    Mutant(
        "fiches-jamais-reconnues",
        "parcours.est_fiche ne reconnaît plus aucune fiche",
        (Mutation(PARCOURS, "est_fiche", "return False"),),
        (f"{FICHES} sans fiche à vérifier",),
    ),
    Mutant(
        "marqueurs-jamais-trouves",
        "parcours.Marqueurs.dans ne trouve plus rien dans une page",
        (Mutation(PARCOURS, "Marqueurs.dans", "return []"),),
        (f"{FUITES} sans objet de comparaison", f"{FICHES} sans fiche à vérifier"),
    ),
    Mutant(
        "parcours-vide",
        "parcours.parcourir ne visite plus aucune page",
        (
            Mutation(
                PARCOURS,
                "parcourir",
                "return Visite(pages=(), liens_vus=frozenset(), ressources=frozenset())",
            ),
        ),
        (
            f"{FUITES} sans objet de comparaison",
            f"{FICHES} sans fiche à vérifier",
            _vu("test_saisies.py", "test_saisies_ni_recopiees_ni_montrees_a_autrui",
                "Parcours sans objet de comparaison"),
        ),
    ),
    Mutant(
        "saisies-sans-action",
        "test_saisies ne fait plus que les créations (phase d'actions retirée)",
        (
            Substitution(
                "tests/socle/test_saisies.py",
                "_saisir",
                "if action.route.a_parametre:",
                "if action.route.a_parametre and not action.route.a_parametre:",
            ),
        ),
        (
            _vu("test_saisies.py", "test_saisies_ni_recopiees_ni_montrees_a_autrui",
                "Routes d'écriture jamais acceptées"),
        ),
    ),
    Mutant(
        "exemples-ignores",
        "test_saisies ne remplit plus un champ à motif ni un fichier par ses exemples déclarés",
        (Mutation("tests/socle/test_saisies.py", "_exemple", "return None"),),
        (
            _vu("test_saisies.py", "test_champ_a_motif_rempli_par_ses_exemples",
                "Champs à motif non remplis"),
            _vu("test_saisies.py", "test_exemple_de_fichier_envoye_dans_son_format",
                "Exemple d'image non envoyé"),
        ),
    ),
    Mutant(
        "noms-jamais-releves",
        "test_saisies ne cherche plus aucun nom de personne dans les objets communs",
        (Mutation("tests/socle/test_saisies.py", "_noms_dans_les_communs", "return []"),),
        (
            _vu("test_saisies.py", "test_choix_fixes_ne_sont_pas_des_noms",
                "Un nom tiré de l'e-mail d'autre@exemple.fr n'est plus relevé."),
        ),
    ),
    Mutant(
        "validateurs-des-nombres-ignores",
        "test_saisies essaie des nombres sans les faire valider par leur champ (validateur posé "
        "dans Annotated, max_digits) : un formulaire valide ferait échouer les tests",
        (Mutation("tests/socle/test_saisies.py", "_admis_par_le_champ", "return _tout_admis"),),
        (
            _vu("test_saisies.py", "test_nombres_admis_par_leur_champ",
                "Valeurs d'essai refusées par leur propre champ"),
        ),
    ),
    Mutant(
        "nombres-hors-bornes",
        "test_saisies essaie des nombres sans regarder les bornes de leur champ",
        (
            Substitution(
                "tests/socle/test_saisies.py",
                "_nombres",
                "if _dans_les_bornes(valeur, contraintes):",
                "if valeur == valeur:",
            ),
        ),
        (
            _vu("test_saisies.py", "test_nombres_d_essai_dans_les_bornes",
                "Nombres hors des bornes"),
        ),
    ),
    Mutant(
        "fichier-calcule-garde-par-un-commun",
        "un objet commun garde un fichier calculé (Excel, PDF) dans une requête qui lit des objets "
        "privés : _Recopies.refus_de_fichier_calcule ne refuse plus rien",
        (Mutation(PORTEE, "_Recopies.refus_de_fichier_calcule", "return None"),),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers d'objets privés gardés par un objet commun"),
        ),
    ),
    Mutant(
        "commun-ecrit-apres-fichier-lu",
        "la requête qui lit le fichier d'un objet privé écrit un objet commun (contenu décodé, "
        "cellules, base64 ou nom du fichier dans un texte)",
        (Mutation(PORTEE, "_Recopies.refus_apres_fichier_lu", "return None"),),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers d'objets privés gardés par un objet commun"),
        ),
    ),
    Mutant(
        "envoi-jamais-reconnu",
        "un fichier rendu par lire_envoi n'est jamais reconnu : un objet commun ne le garde plus "
        "dans une requête qui lit des objets privés (refus en trop)",
        (Mutation(FICHIERS, "envoye_dans_la_requete", "return False"),),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers gardés par un commun : refus en trop"),
        ),
    ),
    Mutant(
        "tout-fichier-pris-pour-un-envoi",
        "tout fichier passe pour envoyé par lire_envoi : un classeur ou un PDF calculé d'objets "
        "privés est gardé par un commun",
        (Mutation(FICHIERS, "envoye_dans_la_requete", "return True"),),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers d'objets privés gardés par un objet commun"),
        ),
    ),
    Mutant(
        "agregation-non-retenue",
        "les lignes d'agreger ne comptent pas comme lues : une synthèse des textes privés "
        "d'autrui (texte, CSV, Excel, PDF) est gardée par un objet commun",
        (Mutation(PORTEE, "SessionProtegee.retenir_agregation", "return None"),),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers d'objets privés gardés par un objet commun"),
        ),
    ),
    Mutant(
        "texte-sous-un-type-nombre-ignore",
        "un texte rendu par une colonne de nombres (Mapped[str] sur Integer) n'est pas retenu par "
        "agreger : il passe dans un objet commun",
        (
            Substitution(
                PORTEE,
                "source_de_texte_prive",
                "if not nombres and affinite is not None",
                "if affinite is not None",
            ),
        ),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers d'objets privés gardés par un objet commun"),
        ),
    ),
    Mutant(
        "texte-prive-decoupe-admis",
        "agreger admet un texte d'un objet privé découpé ou assemblé (substr, ||) : l'identité "
        "qu'il porte n'est plus reconnue",
        (Mutation(OBJETS, "_texte_prive_entier", "return True"),),
        (
            _vu("test_volumes.py", "test_agregation_refuse_une_colonne_ni_groupee_ni_agregee",
                "Agrégations hors forme admises"),
        ),
    ),
    Mutant(
        "dates-agregees-prises-pour-des-textes",
        "une date mise en texte par agreger (func.strftime) compte comme un texte privé : un "
        "classeur de la synthèse par jour n'est plus gardé par un commun (refus en trop)",
        (
            Substitution(
                PORTEE,
                "source_de_texte_prive",
                "if affinite is not None and issubclass(affinite, _AFFINITES_SANS_TEXTE):",
                "if False:",
            ),
        ),
        (
            _vu("test_fichiers.py", "test_fichier_prive_jamais_garde_par_un_commun",
                "Fichiers gardés par un commun : refus en trop"),
        ),
    ),
    Mutant(
        "fichier-garde-sans-borne",
        "un fichier de plus de TAILLE_FICHIER_MAX se garde en base (colonne_fichier)",
        (
            Substitution(
                FICHIERS,
                "TypeFichier.process_bind_param",
                "if value.taille > TAILLE_FICHIER_MAX:",
                "if False:",
            ),
        ),
        (
            _vu("test_fichiers.py", "test_fichier_de_taille_bornee",
                "Fichiers envoyés, bornes non tenues"),
        ),
    ),
    Mutant(
        "rang-de-route-ignore",
        "le choix d'une ligne d'une seconde route de création ne reçoit plus d'identifiant "
        "existant",
        (
            Substitution(
                "tests/socle/test_saisies.py",
                "_nombre",
                "0 < saisie.rang_route < CREATIONS_PAR_PERSONNE",
                "False",
            ),
        ),
        (
            _vu(
                "test_saisies.py",
                "test_seconde_route_de_creation_recoit_des_identifiants_existants",
                "Seconde route de création sans identifiant existant",
            ),
        ),
    ),
    Mutant(
        "exemples-du-validateur-ignores",
        "un validateur qui refuse le texte d'essai fait échouer une app de bonne foi",
        (Mutation("tests/socle/test_saisies.py", "_exemples_des_refuses", "return corps"),),
        (
            _vu("test_saisies.py", "test_champ_a_validateur_rempli_par_ses_exemples",
                "exemples non essayés"),
        ),
    ),
    Mutant(
        "lien-lu-en-queue",
        "une fiche réservée à une étape n'est plus atteinte par le lien de la liste",
        (
            Substitution(
                PARCOURS,
                "_FileDeLiens.ajouter",
                "en_tete = lu and motif not in self._reussis",
                "en_tete = False",
            ),
        ),
        (
            _vu(
                "test_objets_autrui.py",
                "test_lien_lu_sur_une_page_passe_en_tete_de_son_motif",
                "restés derrière les chemins de départ",
            ),
        ),
    ),
    Mutant(
        "roles-voir-tout-donnes",
        "essai et autre reçoivent un rôle qui voit tout : l'isolement n'est plus vérifié",
        (
            Mutation(
                PARCOURS, "roles_sans_voir_tout", "return frozenset(contexte_socle(app).roles)"
            ),
        ),
        (
            _vu("test_objets_autrui.py", "test_essai_et_autre_n_ont_aucun_role_qui_voit_tout",
                "Rôle voir_tout donné à essai ou autre"),
        ),
    ),
)


class MutationPerimee(Exception):
    """La mutation ne s'applique plus : fonction disparue, en double ou d'une autre forme."""


def _definition(corps: Sequence[ast.stmt], nom: str, fichier: str) -> ast.stmt:
    trouves = [
        noeud
        for noeud in corps
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and noeud.name == nom
    ]
    if len(trouves) != 1:
        quoi = "introuvable" if not trouves else "définie plusieurs fois"
        raise MutationPerimee(f"{nom} {quoi} dans {fichier}")
    return trouves[0]


def _cible(source: str, mutation: Alteration) -> ast.stmt:
    """Définition visée (fonction, ou classe pour Heritage et Substitution)."""
    corps: Sequence[ast.stmt] = ast.parse(source).body
    noeud: ast.stmt | None = None
    parties = mutation.cible.split(".")
    for numero, partie in enumerate(parties):
        noeud = _definition(corps, partie, mutation.fichier)
        derniere = numero == len(parties) - 1
        if derniere and isinstance(mutation, Mutation | SansRefus):
            attendu: tuple[type, ...] = (ast.FunctionDef, ast.AsyncFunctionDef)
        elif derniere and isinstance(mutation, Heritage):
            attendu = (ast.ClassDef,)
        elif derniere:
            attendu = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        else:
            attendu = (ast.ClassDef,)
        if not isinstance(noeud, attendu):
            genre = "classe" if attendu == (ast.ClassDef,) else "fonction"
            raise MutationPerimee(f"{mutation.cible} : {partie} n'est plus une {genre}")
        corps = getattr(noeud, "body", [])
    if noeud is None:
        raise MutationPerimee(f"{mutation.cible} : cible vide")
    return noeud


def _decalages(source: str) -> list[int]:
    """Position, dans le texte, du début de chaque ligne (numérotées à partir de 1)."""
    positions, total = [0, 0], 0
    for ligne in source.splitlines(keepends=True):
        total += len(ligne)
        positions.append(total)
    return positions


def _texte_mute(source: str, mutation: Alteration) -> str:
    noeud = _cible(source, mutation)
    lignes = source.splitlines(keepends=True)
    if isinstance(mutation, Mutation):
        assert isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef)
        premier = noeud.body[0]
        if premier.lineno <= noeud.lineno or noeud.end_lineno is None:
            raise MutationPerimee(
                f"{mutation.cible} : corps sur la ligne de « def », forme inattendue"
            )
        retrait = " " * premier.col_offset
        nouveau = "".join(f"{retrait}{ligne}\n" for ligne in mutation.corps.splitlines())
        lignes[premier.lineno - 1 : noeud.end_lineno] = [nouveau]
        return "".join(lignes)
    decalages = _decalages(source)

    # Les col_offset d'ast comptent des octets UTF-8 : la ligne est relue en octets.
    def position(ligne: int, colonne: int) -> int:
        texte = lignes[ligne - 1].encode("utf-8")[:colonne].decode("utf-8")
        return decalages[ligne] + len(texte)

    if isinstance(mutation, SansRefus):
        assert isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef)
        refus = sorted(
            (n for n in _noeuds_propres(noeud) if isinstance(n, ast.Raise)
             and isinstance(n.exc, ast.Call)),
            key=lambda n: (n.lineno, n.col_offset),
            reverse=True,
        )
        if not refus:
            raise MutationPerimee(f"{mutation.cible} : aucun « raise X(…) » à retirer")
        for leve in refus:
            if leve.end_lineno is None or leve.end_col_offset is None:
                raise MutationPerimee(f"{mutation.cible} : refus sans position")
            de = position(leve.lineno, leve.col_offset)
            a = position(leve.end_lineno, leve.end_col_offset)
            source = source[:de] + "pass" + source[a:]
        return source
    if isinstance(mutation, Heritage):
        assert isinstance(noeud, ast.ClassDef)
        if not noeud.bases or noeud.keywords:
            raise MutationPerimee(f"{mutation.cible} : classe sans base ou avec mots-clés")
        debut, fin = noeud.bases[0], noeud.bases[-1]
        if fin.end_lineno is None or fin.end_col_offset is None:
            raise MutationPerimee(f"{mutation.cible} : bases sans position")
        de = position(debut.lineno, debut.col_offset)
        a = position(fin.end_lineno, fin.end_col_offset)
        return source[:de] + mutation.bases + source[a:]
    if noeud.end_lineno is None:
        raise MutationPerimee(f"{mutation.cible} : définition sans fin")
    de, a = decalages[noeud.lineno], decalages[noeud.end_lineno + 1]
    segment = source[de:a]
    occurrences = segment.count(mutation.avant)
    if occurrences != 1:
        quoi = "absent de" if not occurrences else f"présent {occurrences} fois dans"
        raise MutationPerimee(f"« {mutation.avant} » {quoi} {mutation.cible} ({mutation.fichier})")
    return source[:de] + segment.replace(mutation.avant, mutation.apres) + source[a:]


def appliquer(app: Path, mutation: Alteration) -> None:
    """Applique la mutation à app/mutation.fichier (refus explicite si elle ne s'applique plus)."""
    chemin = app / mutation.fichier
    if not chemin.is_file():
        raise MutationPerimee(f"{mutation.fichier} absent")
    texte = _texte_mute(chemin.read_text(encoding="utf-8"), mutation)
    try:
        ast.parse(texte)
    except SyntaxError as erreur:
        raise MutationPerimee(f"{mutation.cible} : source mutée illisible ({erreur})") from erreur
    chemin.write_text(texte, encoding="utf-8")


def choisir_mutants(noms: Sequence[str]) -> list[Mutant]:
    inconnus = sorted(set(noms) - {m.nom for m in MUTANTS})
    if inconnus:
        raise Refus(f"mutant(s) inconnu(s) : {', '.join(inconnus)}")
    return [m for m in MUTANTS if not noms or m.nom in noms]


def defauts_des_motifs_du_mutant(mutant: Mutant) -> list[str]:
    """Motifs du mutant qui ne sortent du message d'aucun assert du test nommé."""
    return [
        f"{attente.identifiant} : {defaut}"
        for attente in attentes_du_mutant(mutant)
        if (defaut := defaut_du_motif(attente, unique=False)) is not None
    ]


def verifier_mutant(resultat: Resultat, mutant: Mutant, rapport: Rapport) -> None:
    """Chaque test nommé du mutant échoue, et par un assert qui dit le défaut (son motif)."""
    if isinstance(rapport, str):
        resultat.defauts.append(rapport)
        return
    for attente in attentes_du_mutant(mutant):
        if attente_satisfaite(rapport[0], attente):
            resultat.obtenus.append(abreger(f"{TESTS} {attente.identifiant}"))
        else:
            etat = etat_du_test(rapport[0], attente.identifiant, attente.motif)
            resultat.defauts.append(
                f"{attente.identifiant} ne le voit pas par un assert qui dit « {attente.motif} » "
                f"({etat})"
            )


# --- Contrôle du mutant : la même app sans la mutation ---------------------------
#
# Un mutant tué prouve qu'un test imposé voit la garde retirée ; il ne prouve pas que la garde
# du socle réel tient sur cette app. Posé sur un piège, il pourrait même être tué alors que le
# socle réel est déjà cassé (Portee.ecrit_commun qui rend toujours vrai : la mutation remplace
# une garde déjà absente, et le témoin, sans modèle commun, ne la voit pas). Pour un mutant à
# surcouches, la même app est donc d'abord essayée SANS la mutation : chaque test nommé doit y
# avoir l'issue que lui donne le socle réel, celle de l'ATTENDU de la surcouche qui le nomme
# (« tests-erreur » : la garde de démarrage arrête l'app), sinon il passe. Avec le mutant tué
# sur la même app, la différence prouve que le test ne tourne pas à vide : il examine ce que la
# garde protège (un test vide passerait des deux côtés). Sans surcouche, l'app sans mutation est
# le témoin, déjà essayé en entier (verifier_temoin) avant tout mutant.


def issues_sans_mutation(mutant: Mutant) -> dict[str, Attente | None]:
    """Pour chaque test nommé du mutant : l'attente de l'ATTENDU d'une surcouche qui le nomme,
    ou None (il doit passer)."""
    des_surcouches = {
        attente.identifiant: attente
        for nom in mutant.surcouches
        for attente in attentes(lire_attendu(PIEGES / nom, motifs=False))
    }
    return {
        attente.identifiant: des_surcouches.get(attente.identifiant)
        for attente in attentes_du_mutant(mutant)
    }


def verifier_sans_mutation(resultat: Resultat, mutant: Mutant, rapport: Rapport) -> None:
    """Contrôle du mutant : sans la mutation, chaque test nommé a l'issue du socle réel."""
    if isinstance(rapport, str):
        resultat.defauts.append(f"contrôle du mutant (app sans la mutation) : {rapport}")
        return
    for identifiant, attente in issues_sans_mutation(mutant).items():
        if attente is not None:
            if attente_satisfaite(rapport[0], attente):
                continue
            prefixe = TESTS if attente.issue == "echec" else TESTS_ERREUR
            exige = f"avoir l'issue de l'ATTENDU de sa surcouche (« {prefixe} {attente.motif} »)"
        else:
            cas = junit.cas_du_test(rapport[0], identifiant)
            if cas and all(c.issue == "succes" for c in cas):
                continue
            exige = "passer"
        etat = etat_du_test(rapport[0], identifiant)
        resultat.defauts.append(
            f"contrôle du mutant : sans la mutation, {identifiant} devait {exige} (obtenu : "
            f"{etat}). La garde du socle réel ne tient pas sur cette app, ou la surcouche ne "
            "l'exerce plus"
        )


def lancer_les_tests_imposes(
    app: Path, travail: Path, mode: Mode, nommes: Sequence[str] = ()
) -> Rapport:
    """Rapport du processus des tests imposés (tests/socle) ; `nommes` restreint pytest à ces
    tests. Mode complet : dans l'image de tests du témoin si l'app a ses dépendances, sinon par
    l'étape tests complète."""
    if mode.local is not None:
        rapports = lancer_pytest_local(app, travail, mode.local, ("socle",), selection=nommes)
    elif mode.image is not None and memes_dependances(app, mode.image.temoin):
        rapports = lancer_pytest_conteneur(mode.image, app, travail, nommes or [IMPOSES])
    else:
        lancer_etape("tests", app, travail)
        rapports = rapports_de_controler(travail)
    return rapports.get("socle", "rapport socle absent")


def essayer_mutant(mutant: Mutant, espace: Path, mode: Mode) -> Resultat:
    attendus = [f"{TESTS} {attendu}" for attendu in mutant.attendus]
    resultat = Resultat(f"mutant:{mutant.nom}", attendus, mutant=True)
    motifs = defauts_des_motifs_du_mutant(mutant)
    if motifs:
        resultat.defauts.append(
            "motif refusé, à mettre à jour dans MUTANTS : " + " ; ".join(motifs)
        )
        return resultat
    verrou = surcouche_verrou(espace) if mode.docker else []
    pieges = [PIEGES / nom for nom in mutant.surcouches]
    if pieges:
        temoin = assembler(
            espace / "mutants" / f"{mutant.nom}-sans-mutation", NOM_APP, [TEMOIN, *verrou, *pieges]
        )
        nommes = sorted(issues_sans_mutation(mutant))
        rapport = lancer_les_tests_imposes(
            temoin, espace / "travail" / f"mutant-{mutant.nom}-sans-mutation", mode, nommes
        )
        verifier_sans_mutation(resultat, mutant, rapport)
    app = assembler(espace / "mutants" / mutant.nom, NOM_APP, [TEMOIN, *verrou, *pieges])
    try:
        for mutation in mutant.mutations:
            appliquer(app, mutation)
    except MutationPerimee as perimee:
        resultat.defauts.append(f"mutation périmée, à mettre à jour dans MUTANTS : {perimee}")
        return resultat
    travail = espace / "travail" / f"mutant-{mutant.nom}"
    # Seuls les tests nommés jugent le mutant : eux seuls tournent.
    nommes = sorted({attente.identifiant for attente in attentes_du_mutant(mutant)})
    verifier_mutant(resultat, mutant, lancer_les_tests_imposes(app, travail, mode, nommes))
    return resultat


# --- Inventaire des tests imposés ---------------------------------------------
#
# pieges/python/INVENTAIRE.toml : pour chaque test imposé (fonction test_* de python/tests/socle),
# les mutants et les pièges qui le font échouer par un assert qui dit le défaut, ou une exemption
# écrite : pourquoi aucun défaut du socle ne peut le faire échouer. Un test ajouté sans entrée,
# une entrée qui ne correspond plus à rien, un mutant ou un piège que l'inventaire ne déclare pas
# (ou l'inverse), une exemption pour un test couvert : refusés (tests/test_pieges.py).

INVENTAIRE = PIEGES / "INVENTAIRE.toml"
EXEMPTION_MIN = 60  # une raison, pas un mot
_GENRES = ("mutants", "pieges")


def identifiant_impose(attendu: junit.Attendu) -> str:
    """Identifiant pytest d'un test imposé (fichier, classe éventuelle, fonction)."""
    classe = attendu.classe.removeprefix(junit.module_de(attendu.fichier)).lstrip(".")
    return "::".join([attendu.fichier, *([classe] if classe else []), attendu.nom])


def couverture_des_tests_imposes() -> dict[str, dict[str, set[str]]]:
    """Pour chaque test nommé, les mutants et les pièges qui le font échouer par un assert
    (« tests-erreur » n'en est pas : le test ne tourne pas)."""
    couverture: dict[str, dict[str, set[str]]] = {}

    def noter(identifiant: str, genre: str, nom: str) -> None:
        couverture.setdefault(identifiant, {g: set() for g in _GENRES})[genre].add(nom)

    for mutant in MUTANTS:
        for attente in attentes_du_mutant(mutant):
            noter(attente.identifiant, "mutants", mutant.nom)
    for dossier in sorted(PIEGES.iterdir()):
        if dossier.is_dir() and (dossier / ATTENDU).is_file():
            for attente in attentes(lire_attendu(dossier, motifs=False)):
                if attente.issue == "echec":
                    noter(attente.identifiant, "pieges", dossier.name)
    return couverture


def _entrees_de_l_inventaire(donnees: dict[str, object]) -> tuple[dict[str, object], list[str]]:
    """Entrées de l'inventaire par identifiant pytest, et ses défauts de forme."""
    defauts: list[str] = []
    entrees: dict[str, object] = {}
    if donnees.get("version") != 1:
        defauts.append("« version = 1 » attendu")
    for fichier, tests in donnees.items():
        if fichier in ("version", SECTION_GARDES, SECTION_ASSERTS):
            continue
        if not isinstance(tests, dict) or not re.fullmatch(r"test_[a-z0-9_]+\.py", fichier):
            defauts.append(f"[{fichier}] : une table par fichier de tests/socle (test_x.py)")
            continue
        for nom, entree in tests.items():
            entrees[f"{IMPOSES}{fichier}::{nom}"] = entree
    return entrees, defauts


def _defaut_d_une_entree(
    identifiant: str, entree: object, couverture: dict[str, set[str]]
) -> str | None:
    couvert = any(couverture.values())
    if not isinstance(entree, dict) or not entree:
        return (
            f"{identifiant} : {{ mutants = [...] }}, {{ pieges = [...] }} ou "
            '{ exemption = "…" }'
        )
    if "exemption" in entree:
        raison = entree["exemption"]
        if set(entree) != {"exemption"} or not isinstance(raison, str):
            return f"{identifiant} : une exemption est seule, et c'est un texte"
        if len(raison.strip()) < EXEMPTION_MIN:
            return (
                f"{identifiant} : exemption sans raison écrite (au moins {EXEMPTION_MIN} "
                "caractères)"
            )
        if couvert:
            couvrants = sorted(set[str]().union(*couverture.values()))
            return f"{identifiant} : exempté, mais couvert par {couvrants}"
        return None
    if not set(entree) <= set(_GENRES):
        return f"{identifiant} : clés admises : {', '.join(_GENRES)}, exemption"
    for genre in _GENRES:
        declares = entree.get(genre, [])
        if not isinstance(declares, list) or not all(isinstance(n, str) for n in declares):
            return f"{identifiant} : {genre} est une liste de noms"
        if set(declares) != couverture[genre] or len(declares) != len(set(declares)):
            return (
                f"{identifiant} : {genre} déclarés {sorted(declares)}, qui le nomment en effet "
                f"{sorted(couverture[genre])}"
            )
    return None


def defauts_de_l_inventaire(chemin: Path = INVENTAIRE) -> list[str]:
    """Écarts entre l'inventaire, les tests imposés du socle, les mutants et les pièges."""
    try:
        donnees = tomllib.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        return [f"{chemin.name} illisible ({erreur})"]
    entrees, defauts = _entrees_de_l_inventaire(donnees)
    imposes = [identifiant_impose(a) for a in junit.lire_attendus(TESTS_IMPOSES)]
    couverture = couverture_des_tests_imposes()
    vide = {genre: set[str]() for genre in _GENRES}
    for identifiant in imposes:
        if identifiant not in entrees:
            defauts.append(
                f"{identifiant} : test imposé absent de l'inventaire ; nomme le mutant ou le "
                "piège qui le fait échouer par un assert, ou écris pourquoi aucun ne le peut"
            )
        elif (defaut := _defaut_d_une_entree(
            identifiant, entrees[identifiant], couverture.get(identifiant, vide)
        )) is not None:
            defauts.append(defaut)
    defauts += [
        f"{identifiant} : dans l'inventaire, mais pas un test imposé du socle"
        for identifiant in entrees
        if identifiant not in imposes
    ]
    defauts += [
        f"{identifiant} : nommé par {sorted(set[str]().union(*genres.values()))}, mais pas un test "
        "imposé du socle"
        for identifiant, genres in couverture.items()
        if identifiant.startswith(IMPOSES) and identifiant not in imposes
    ]
    return (
        defauts
        + defauts_des_gardes(donnees.get(SECTION_GARDES))
        + defauts_des_asserts(donnees.get(SECTION_ASSERTS))
    )


# --- Inventaire des gardes du socle -------------------------------------------
#
# L'inventaire des tests ne dit pas que chaque garde est vue : une garde que plusieurs couches
# doublent (valeurs imposées par .params(), méthodes admises, « aussi » des rôles…) se retirait
# sans signal. Une GARDE est une fonction ou une méthode de python/socle (pas une fonction
# imbriquée) qui lève une exception qu'elle crée (« raise X(…) »), qu'elle rende une valeur ou
# non (socle.http._verifier, seule garde des sorties réseau, rend
# l'adresse lue ; lire_envoi, Depot.agreger, TypeFichier.process_bind_param aussi). Une
# fonction qui ne protège rien (forme des réglages, vues) y entre avec une exemption qui le
# dit. Chacune a, dans la
# section [gardes] d'INVENTAIRE.toml (une table par module), au moins l'un de :
# - mutants : ceux dont une Mutation ou une Substitution la vise (la garde retirée, un test
#   imposé le voit par un assert) ;
# - pieges : ceux dont un motif d'ATTENDU reprend au moins GARDE_CITEE_MIN caractères qui se
#   suivent du texte fixe d'un message qu'elle lève, hors du texte que l'assert du test écrit
#   (« tests-erreur » : la garde du socle RÉEL arrête l'app du piège ; « tests » : le test cite
#   ce refus, par exemple l'exception d'une page 500). Cassée dans le socle réel, la CI du socle
#   devient rouge sur ce piège ;
# - exemption : pourquoi ni l'un ni l'autre (au moins EXEMPTION_MIN caractères).
# Les listes sont exactes dans les deux sens, comme pour les tests (tests/test_pieges.py).
#
# Décideurs : une garde lève, mais la décision vient souvent d'une autre
# fonction (« if _morceau_brut(element): return … », « if not all(_cle_json_admise(c) …) »).
# Neutralisée, celle-ci retire le refus sans qu'aucune garde ne change. Un DÉCIDEUR est une
# fonction ou une méthode de python/socle, pas une garde, appelée par une garde ou par un autre
# décideur (de proche en proche), qui rend une décision : un booléen (bool), un refus ou rien
# (str | None), une liste de défauts (list[str]), ou rien du tout (-> None sans « return
# valeur » : un relais vers d'autres contrôles, comme _Sources.verifier_chargement). Il a une
# entrée dans [gardes], comme une garde : le mutant qui le neutralise (return True, False, None
# ou []), le piège qui cite un refus qu'il rend, ou une exemption écrite (autre couche, test
# qui manque…).

SECTION_GARDES = "gardes"
GARDE_CITEE_MIN = 2 * MOTIF_MIN
SOCLE_PYTHON = SOCLE / "python" / "socle"


GARDE = "garde"
DECIDEUR = "décideur"
# Types rendus par un décideur (annotation écrite telle quelle).
_DECISIONS = frozenset({"bool", "str | None", "None | str", "list[str]"})


@dataclass(frozen=True)
class Garde:
    identifiant: str  # « socle/portee.py::Portee.verifier_nouveau » (fichier et cible de MUTANTS)
    messages: tuple[str, ...]  # textes fixes des messages qu'elle lève (ou rend, un décideur)
    genre: str = GARDE  # GARDE ou DECIDEUR
    appelee_par: str = ""  # décideur : la garde ou le décideur qui l'appelle (le premier vu)


def _noeuds_propres(fonction: _Fonction) -> list[ast.AST]:
    """Noeuds du corps de la fonction, sans ceux des définitions imbriquées."""
    trouves: list[ast.AST] = []
    pile: list[ast.AST] = list(fonction.body)
    while pile:
        noeud = pile.pop()
        trouves.append(noeud)
        pile += [
            enfant
            for enfant in ast.iter_child_nodes(noeud)
            if not isinstance(
                enfant, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.Lambda
            )
        ]
    return trouves


def _rend_une_valeur(fonction: _Fonction) -> bool:
    return any(
        isinstance(n, ast.Return)
        and n.value is not None
        and not (isinstance(n.value, ast.Constant) and n.value.value is None)
        for n in _noeuds_propres(fonction)
    )


def _est_garde(fonction: _Fonction) -> bool:
    """Lève un refus qu'elle crée (« raise X(…) »), qu'elle rende une valeur ou non (
    socle.http._verifier rend l'adresse lue et refuse ce qui n'est pas admis)."""
    return any(
        isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) for n in _noeuds_propres(fonction)
    )


def _decide(fonction: _Fonction) -> bool:
    """Rend une décision (bool, str | None, list[str]), ou rien sans lever (relais)."""
    retour = ast.unparse(fonction.returns) if fonction.returns is not None else ""
    return retour in _DECISIONS or (retour == "None" and not _rend_une_valeur(fonction))


@dataclass(frozen=True)
class _DuSocle:
    """Fonction ou méthode d'un module de python/socle."""

    identifiant: str  # « socle/portee.py::_Sources.verifier_chargement »
    noeud: _Fonction
    lecteur: _LecteurDeMessages
    classe: str  # classe qui la définit (« _Sources »), vide pour une fonction de module


def _fonctions_du_socle(racine: Path) -> tuple[dict[str, _DuSocle], dict[tuple[str, str], str]]:
    """Fonctions et méthodes des modules de racine (pas les fonctions imbriquées), et les noms
    qu'un module importe d'un autre module du socle : (module, nom local) → cible (« socle/
    roles.py::valider_nom », ou « socle/portee.py » pour « from socle import portee »)."""
    fonctions: dict[str, _DuSocle] = {}
    importes: dict[tuple[str, str], str] = {}
    for chemin in sorted(racine.glob("*.py")):
        arbre = _arbre(chemin)
        lecteur = _LecteurDeMessages.de(arbre, constantes=True)
        for noeud in arbre.body:
            if isinstance(noeud, ast.ImportFrom) and noeud.module == "socle":
                for alias in noeud.names:
                    importes[(chemin.name, alias.asname or alias.name)] = f"socle/{alias.name}.py"
            elif isinstance(noeud, ast.ImportFrom) and (noeud.module or "").startswith("socle."):
                module = f"{(noeud.module or '').removeprefix('socle.')}.py"
                for alias in noeud.names:
                    importes[(chemin.name, alias.asname or alias.name)] = (
                        f"socle/{module}::{alias.name}"
                    )

        def visiter(
            corps: Sequence[ast.stmt],
            classe: str,
            chemin: Path = chemin,
            lecteur: _LecteurDeMessages = lecteur,
        ) -> None:
            for noeud in corps:
                if isinstance(noeud, ast.ClassDef):
                    visiter(noeud.body, f"{classe}.{noeud.name}".lstrip("."))
                elif isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
                    nom = f"{classe}.{noeud.name}".lstrip(".")
                    identifiant = f"socle/{chemin.name}::{nom}"
                    fonctions[identifiant] = _DuSocle(identifiant, noeud, lecteur, classe)

        visiter(arbre.body, "")
    return fonctions, importes


def _classe_nommee(
    annotation: ast.expr | None,
    module: str,
    classes: frozenset[str],
    importes: dict[tuple[str, str], str],
) -> str | None:
    """Classe du socle que nomme une annotation (« Portee », « "Portee" », « Portee | None ») :
    « socle/portee.py::Portee », ou None."""
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        nommees = {
            _classe_nommee(cote, module, classes, importes)
            for cote in (annotation.left, annotation.right)
            if not (isinstance(cote, ast.Constant) and cote.value is None)
        }
        return nommees.pop() if len(nommees) == 1 else None
    nom = (
        annotation.id if isinstance(annotation, ast.Name)
        else annotation.value if isinstance(annotation, ast.Constant)
        and isinstance(annotation.value, str) else None
    )
    if nom is None:
        return None
    cible = f"socle/{module}::{nom}"
    if cible not in classes:
        cible = importes.get((module, nom), "")
    return cible if cible in classes else None


def _types_locaux(
    fonction: _DuSocle,
    fonctions: dict[str, _DuSocle],
    importes: dict[tuple[str, str], str],
    module: str,
) -> dict[str, str]:
    """Classe du socle de chaque nom local dont la source dit le type :
    paramètre annoté (« portee: Portee »), « x: Classe = … », « x = Classe(…) » et « x = f(…) »
    d'une fonction du socle annotée « -> Classe ». Ainsi « recopies.refus(…) » se résout en
    _Recopies.refus quand « recopies = _recopies(…) »."""
    classes = frozenset(
        identifiant.rsplit(".", 1)[0]
        for identifiant in fonctions
        if "." in identifiant.split("::")[1]
    )
    noeud = fonction.noeud
    types: dict[str, str] = {}
    arguments = noeud.args
    for argument in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs):
        if (classe := _classe_nommee(argument.annotation, module, classes, importes)) is not None:
            types[argument.arg] = classe
    for n in _noeuds_propres(noeud):
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            classe = _classe_nommee(n.annotation, module, classes, importes)
            cibles: list[ast.expr] = [n.target]
        elif isinstance(n, ast.Assign | ast.NamedExpr) and isinstance(n.value, ast.Call):
            appel = n.value.func
            classe = None
            if isinstance(appel, ast.Name):
                classe = _classe_nommee(appel, module, classes, importes)
                if classe is None:
                    appelee = f"socle/{module}::{appel.id}"
                    if appelee not in fonctions:
                        appelee = importes.get((module, appel.id), "")
                    if appelee in fonctions:
                        source = appelee.split("::")[0].removeprefix("socle/")
                        classe = _classe_nommee(
                            fonctions[appelee].noeud.returns, source, classes, importes
                        )
            cibles = n.targets if isinstance(n, ast.Assign) else [n.target]
        else:
            continue
        for cible in cibles:
            if classe is not None and isinstance(cible, ast.Name):
                types.setdefault(cible.id, classe)
    return types


def _appelees(
    fonction: _DuSocle, fonctions: dict[str, _DuSocle], importes: dict[tuple[str, str], str]
) -> list[str]:
    """Fonctions du socle que la fonction appelle (dans son propre corps) : nom du module ou
    importé d'un autre module du socle, self.methode ou cls.methode de sa classe,
    Classe.methode, module.fonction (from socle import module), objet.methode d'un nom local
    dont la source dit la classe (_types_locaux)."""
    module = fonction.identifiant.split("::")[0].removeprefix("socle/")
    types = _types_locaux(fonction, fonctions, importes, module)
    trouvees: list[str] = []
    for noeud in _noeuds_propres(fonction.noeud):
        if not isinstance(noeud, ast.Call):
            continue
        appel = noeud.func
        cible: str | None = None
        if isinstance(appel, ast.Name):
            cible = f"socle/{module}::{appel.id}"
            if cible not in fonctions:
                cible = importes.get((module, appel.id))
        elif isinstance(appel, ast.Attribute) and isinstance(appel.value, ast.Name):
            objet = appel.value.id
            if objet in ("self", "cls") and fonction.classe:
                cible = f"socle/{module}::{fonction.classe}.{appel.attr}"
            elif (source := importes.get((module, objet))) is not None and "::" not in source:
                cible = f"{source}::{appel.attr}"
            elif objet in types:
                cible = f"{types[objet]}.{appel.attr}"
            else:
                cible = f"socle/{module}::{objet}.{appel.attr}"
        if cible is not None and cible in fonctions and cible not in trouvees:
            trouvees.append(cible)
    return trouvees


def _messages(fonction: _DuSocle, valeurs: Sequence[ast.expr]) -> tuple[str, ...]:
    morceaux = {
        morceau
        for valeur in valeurs
        for gabarit in fonction.lecteur.gabarits(valeur, fonction.noeud)
        for morceau in gabarit
        if morceau
    }
    return tuple(sorted(junit.nettoyer(m, 10_000) for m in morceaux))


def _leves(fonction: _DuSocle) -> list[ast.expr]:
    """Arguments des exceptions que la fonction crée et lève."""
    return [
        argument
        for leve in _noeuds_propres(fonction.noeud)
        if isinstance(leve, ast.Raise) and isinstance(leve.exc, ast.Call)
        for argument in [*leve.exc.args, *(m.value for m in leve.exc.keywords)]
    ]


def _rendus(fonction: _DuSocle) -> list[ast.expr]:
    """Valeurs rendues, et textes ajoutés à une liste (défauts.append(…), défauts += […])."""
    rendus: list[ast.expr] = []
    for n in _noeuds_propres(fonction.noeud):
        if isinstance(n, ast.Return) and n.value is not None:
            rendus.append(n.value)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.args:
            if n.func.attr == "append":
                rendus.append(n.args[0])
        elif isinstance(n, ast.AugAssign) and isinstance(n.value, ast.List):
            rendus += n.value.elts
        elif isinstance(n, ast.AugAssign) and isinstance(n.value, ast.ListComp):
            rendus.append(n.value.elt)
    return rendus


@functools.cache
def gardes_du_socle(racine: Path = SOCLE_PYTHON) -> tuple[Garde, ...]:
    """Gardes et décideurs du paquet socle, relevés dans l'AST de ses modules."""
    fonctions, importes = _fonctions_du_socle(racine)
    gardes = [
        Garde(f.identifiant, _messages(f, _leves(f)))
        for f in fonctions.values()
        if _est_garde(f.noeud)
    ]
    vus = {garde.identifiant for garde in gardes}
    a_voir = [garde.identifiant for garde in gardes]
    decideurs: list[Garde] = []
    while a_voir:
        appelante = a_voir.pop(0)
        for cible in _appelees(fonctions[appelante], fonctions, importes):
            fonction = fonctions[cible]
            if cible in vus or not _decide(fonction.noeud):
                continue
            vus.add(cible)
            a_voir.append(cible)
            messages = _messages(fonction, [*_leves(fonction), *_rendus(fonction)])
            decideurs.append(Garde(cible, messages, DECIDEUR, appelante))
    return tuple(sorted([*gardes, *decideurs], key=lambda g: g.identifiant))


def _textes_de_l_assert(attente: Attente, dossier: Path | None) -> tuple[str, ...]:
    """Textes fixes des asserts que le motif désigne (vide pour « tests-erreur »)."""
    if attente.issue != "echec":
        return ()
    try:
        asserts = asserts_du_test(attente.identifiant, dossier)
    except Refus:
        return ()
    return tuple(
        junit.nettoyer(morceau, 10_000)
        for gabarits in asserts
        if max((score_fixe(attente.motif, g) for g in gabarits), default=-1) >= MOTIF_MIN
        for gabarit in gabarits
        for morceau in gabarit
        if morceau
    )


def cite_la_garde(motif: str, garde: Garde, textes_du_test: Sequence[str] = ()) -> bool:
    """Le motif reprend GARDE_CITEE_MIN caractères qui se suivent d'un message de la garde, que
    le test n'écrit pas lui-même (le texte fixe de son assert ne compte pas : « … la table d'un
    ModeleProprietaire » d'un assert ne cite aucune garde, l'exception d'une page 500 oui). Le
    double de MOTIF_MIN : un mot ou deux en commun (« ecrire_commun », « non admise ») ne
    rattachent pas un piège à une autre garde."""
    for debut in range(len(motif) - GARDE_CITEE_MIN + 1):
        morceau = motif[debut : debut + GARDE_CITEE_MIN]
        if any(morceau in message for message in garde.messages) and not any(
            morceau in texte for texte in textes_du_test
        ):
            return True
    return False


def couverture_des_gardes() -> dict[str, dict[str, set[str]]]:
    """Pour chaque garde, les mutants qui la visent et les pièges dont un motif cite un de ses
    messages."""
    gardes = gardes_du_socle()
    couverture = {g.identifiant: {genre: set[str]() for genre in _GENRES} for g in gardes}
    for mutant in MUTANTS:
        for mutation in mutant.mutations:
            identifiant = f"{mutation.fichier}::{mutation.cible}"
            if (
                isinstance(mutation, Mutation | Substitution | SansRefus)
                and identifiant in couverture
            ):
                couverture[identifiant]["mutants"].add(mutant.nom)
    for dossier in sorted(PIEGES.iterdir()):
        if not (dossier.is_dir() and (dossier / ATTENDU).is_file()):
            continue
        codes = lire_attendu(dossier, motifs=False)
        cites = [
            (attente.motif, _textes_de_l_assert(attente, dossier)) for attente in attentes(codes)
        ]
        cites += [(motif, ()) for motif in motifs_de_migration(codes)]
        for motif, textes in cites:
            for garde in gardes:
                if cite_la_garde(motif, garde, textes):
                    couverture[garde.identifiant]["pieges"].add(dossier.name)
    return couverture


def defauts_des_gardes(section: object) -> list[str]:
    """Écarts entre la section [gardes] de l'inventaire et les gardes du socle."""
    if not isinstance(section, dict):
        return [
            f"[{SECTION_GARDES}] absente : une table [{SECTION_GARDES}.\"<module>.py\"] par module "
            "de python/socle, une entrée par garde"
        ]
    entrees: dict[str, object] = {}
    defauts: list[str] = []
    for module, gardes in section.items():
        if not isinstance(gardes, dict) or not re.fullmatch(r"[a-z_]+\.py", module):
            defauts.append(f"[{SECTION_GARDES}.{module}] : une table par module de python/socle")
            continue
        for nom, entree in gardes.items():
            entrees[f"socle/{module}::{nom}"] = entree
    couverture = couverture_des_gardes()
    genres_releves = {g.identifiant: g for g in gardes_du_socle()}
    for identifiant, genres in couverture.items():
        if identifiant not in entrees:
            module, nom = identifiant.removeprefix("socle/").split("::")
            garde = genres_releves[identifiant]
            if garde.genre == DECIDEUR:
                defauts.append(
                    f"{identifiant} : décideur absent de l'inventaire ([{SECTION_GARDES}."
                    f"\"{module}\"] {nom} = …), appelé par {garde.appelee_par} ; nomme le mutant "
                    "qui le neutralise (return True, False, None ou []), le piège dont le motif "
                    "cite un refus qu'il rend, ou écris pourquoi aucun ne le peut"
                )
                continue
            defauts.append(
                f"{identifiant} : garde absente de l'inventaire ([{SECTION_GARDES}.\"{module}\"] "
                f"{nom} = …) ; nomme le mutant qui la retire ou le piège dont le motif cite son "
                "message, ou écris pourquoi aucun ne le peut"
            )
        elif (defaut := _defaut_d_une_entree(identifiant, entrees[identifiant], genres)):
            defauts.append(defaut)
    defauts += [
        f"{identifiant} : dans [{SECTION_GARDES}], mais pas une garde du socle (fonction qui "
        "lève un refus qu'elle crée) ni un décideur (appelé par une garde ou un décideur, rend "
        "bool, str | None, list[str] ou rien)"
        for identifiant in entrees
        if identifiant not in couverture
    ]
    return defauts


# --- Inventaire au grain de l'assert ------------------------------------------
#
# Un test imposé couvert par un mutant peut avoir d'autres asserts qu'aucun motif ne désigne :
# on les retirerait sans signal. Chaque assert d'un test imposé (asserts_etiquetes, étiquette :
# « test_x.py::test_y : <plus long texte fixe de son message> ») est désigné par le motif d'un
# mutant ou d'un piège (10 caractères fixes, comme defaut_du_motif), ou rangé dans une catégorie
# de la section [asserts] avec sa raison écrite (précondition du test, refus en trop, filet
# derrière un assert désigné…). Listes exactes dans les deux sens : un assert ajouté sans motif,
# ou un mutant retiré, est refusé.

SECTION_ASSERTS = "asserts"


def _motifs_des_tests() -> dict[str, list[str]]:
    """Motifs d'échec par un assert (mutants et pièges), par identifiant de test."""
    motifs: dict[str, list[str]] = {}
    for mutant in MUTANTS:
        for attente in attentes_du_mutant(mutant):
            motifs.setdefault(attente.identifiant, []).append(attente.motif)
    for dossier in sorted(d for d in PIEGES.iterdir() if d.is_dir()):
        try:
            codes = lire_attendu(dossier, motifs=False)
        except Refus:
            continue  # ATTENDU refusé : relevé par les tests des pièges
        for attente in attentes(codes):
            if attente.issue == "echec":
                motifs.setdefault(attente.identifiant, []).append(attente.motif)
    return motifs


def asserts_sans_motif() -> list[str]:
    """Étiquettes des asserts des tests imposés qu'aucun motif ne désigne."""
    motifs = _motifs_des_tests()
    sans: list[str] = []
    for attendu in junit.lire_attendus(TESTS_IMPOSES):
        identifiant = identifiant_impose(attendu)
        designes: dict[str, bool] = {}
        for etiquette, gabarits in asserts_etiquetes(identifiant):
            vu = any(
                score_fixe(motif, gabarit) >= MOTIF_MIN
                for motif in motifs.get(identifiant, [])
                for gabarit in gabarits
            )
            designes[etiquette] = designes.get(etiquette, False) or vu
        sans += [
            f"{identifiant.removeprefix(IMPOSES)} : {etiquette}"
            for etiquette, vu in designes.items()
            if not vu
        ]
    return sans


def defauts_des_asserts(section: object) -> list[str]:
    """Écarts entre la section [asserts] de l'inventaire et les asserts sans motif."""
    if not isinstance(section, dict):
        return [
            f"[{SECTION_ASSERTS}] absente : une table [{SECTION_ASSERTS}.<catégorie>] (raison, "
            "asserts) range chaque assert d'un test imposé qu'aucun motif ne désigne"
        ]
    defauts: list[str] = []
    declares: dict[str, str] = {}
    for categorie, table in section.items():
        if not isinstance(table, dict) or set(table) != {"raison", "asserts"}:
            defauts.append(
                f"[{SECTION_ASSERTS}.{categorie}] : raison = \"…\" et asserts = [\"…\"] attendus"
            )
            continue
        raison, liste = table["raison"], table["asserts"]
        if not isinstance(raison, str) or len(raison.strip()) < EXEMPTION_MIN:
            defauts.append(
                f"[{SECTION_ASSERTS}.{categorie}] : raison écrite d'au moins {EXEMPTION_MIN} "
                "caractères attendue"
            )
        if not isinstance(liste, list) or not all(isinstance(a, str) for a in liste):
            defauts.append(f"[{SECTION_ASSERTS}.{categorie}] : asserts = [\"…\"] attendu")
            continue
        for etiquette in liste:
            if etiquette in declares:
                defauts.append(
                    f"{etiquette} : rangé deux fois ({declares[etiquette]}, {categorie})"
                )
            declares[etiquette] = categorie
    calcules = asserts_sans_motif()
    defauts += [
        f"{etiquette} : assert qu'aucun motif de mutant ou de piège ne désigne, absent de "
        f"[{SECTION_ASSERTS}] ; écris le mutant ou le piège qui le fait échouer, ou range-le "
        "dans une catégorie avec sa raison"
        for etiquette in calcules
        if etiquette not in declares
    ]
    defauts += [
        f"{etiquette} : rangé dans [{SECTION_ASSERTS}.{declares[etiquette]}], mais désigné par "
        "un motif ou disparu des tests imposés ; retire-le"
        for etiquette in declares
        if etiquette not in calcules
    ]
    return defauts


# --- Balayage des exemptions de [gardes] ---------------------------------------
#
# Une exemption de [gardes] affirme qu'aucun test imposé ne voit la garde retirée. Un cas de
# test ajouté depuis peut la rendre fausse (_Sources.verifier_options), et
# l'inventaire ne le voit pas : seul un essai le dit. Outil d'entretien, lancé à la main avant
# chaque version (--local) : chaque garde ou décideur exempté est neutralisé à son tour, puis
# tous les tests imposés tournent sur le témoin. Une garde qui ne rend rien rend None d'emblée ;
# une garde qui rend une valeur perd ses refus (SansRefus) ; un décideur rend chacune des
# décisions de son type (True puis False, None, []). Un test imposé qui échoue alors voit la
# garde : l'exemption est inexacte, un mutant doit la remplacer.


def neutralisations(garde: Garde, racine: Path = SOCLE_PYTHON) -> list[tuple[str, Alteration]]:
    """Les neutralisations essayées pour une garde ou un décideur : (description, altération)."""
    fichier, cible = garde.identifiant.split("::")
    fonctions, _ = _fonctions_du_socle(racine)
    noeud = fonctions[garde.identifiant].noeud
    retour = ast.unparse(noeud.returns) if noeud.returns is not None else ""
    if garde.genre == GARDE and not _rend_une_valeur(noeud):
        return [("return None", Mutation(fichier, cible, "return None"))]
    if garde.genre == GARDE:
        return [("refus retirés", SansRefus(fichier, cible))]
    valeurs = {"bool": ("True", "False"), "list[str]": ("[]",)}.get(retour, ("None",))
    return [(f"return {v}", Mutation(fichier, cible, f"return {v}")) for v in valeurs]


def exemptees(chemin: Path = INVENTAIRE) -> list[str]:
    """Identifiants des gardes et décideurs que [gardes] exempte."""
    donnees = tomllib.loads(chemin.read_text(encoding="utf-8"))
    section = donnees.get(SECTION_GARDES, {})
    return sorted(
        f"socle/{module}::{nom}"
        for module, entrees in section.items()
        if isinstance(entrees, dict)
        for nom, entree in entrees.items()
        if isinstance(entree, dict) and "exemption" in entree
    )


def tests_en_echec(rapport: Rapport, *, par_assertion: bool = False) -> list[str]:
    """Tests du rapport qui échouent ou finissent en erreur (par_assertion : ceux qui échouent
    par un assert), avec le début de leur message."""
    if isinstance(rapport, str):
        return [] if par_assertion else [rapport]
    return sorted(
        {
            f"{c.identifiant} : {c.message.splitlines()[0][:120] if c.message else c.issue}"
            for c in rapport[0]
            if (c.par_assertion if par_assertion else c.issue in ("echec", "erreur"))
        }
    )


def balayer_exemptions(espace: Path, local: Local, choisies: Sequence[str]) -> int:
    """Neutralise chaque garde exemptée (ou choisie) et dit les tests imposés qui la voient."""
    gardes = {g.identifiant: g for g in gardes_du_socle()}
    cibles = list(choisies) or exemptees()
    inconnues = sorted(set(cibles) - set(gardes))
    if inconnues:
        raise Refus(f"ni garde ni décideur du socle : {', '.join(inconnues)}")
    for sous_dossier in ("apps", "travail"):
        (espace / sous_dossier).mkdir(parents=True, exist_ok=True)
    temoin = assembler(espace / "apps" / "temoin", NOM_APP, [TEMOIN])
    base = tests_en_echec(
        lancer_pytest_local(temoin, espace / "travail" / "temoin", local, ("socle",))["socle"]
    )
    if base:
        print("Le témoin n'a pas tous ses tests imposés verts : balayage impossible.")
        print("\n".join(base))
        return 1
    vues: list[str] = []
    essais = 0
    for identifiant in cibles:
        for description, alteration in neutralisations(gardes[identifiant]):
            essais += 1
            nom = f"balayage-{essais:03d}"
            app = assembler(espace / "apps" / nom, NOM_APP, [TEMOIN])
            try:
                appliquer(app, alteration)
            except MutationPerimee as perimee:
                print(
                    f"{identifiant} [{description}] : neutralisation impossible ({perimee})",
                    flush=True,
                )
                continue
            rapport = lancer_pytest_local(app, espace / "travail" / nom, local, ("socle",))["socle"]
            # Vue : un test imposé échoue par un assert. Une erreur de démarrage ou une
            # exception dit plutôt un refus en trop (décision neutralisée dans l'autre sens).
            echecs = tests_en_echec(rapport, par_assertion=True)
            autres = sorted(set(tests_en_echec(rapport)) - set(echecs))
            if echecs:
                vues.append(identifiant)
                print(f"{identifiant} [{description}] : VUE par " + " ; ".join(echecs), flush=True)
            else:
                print(
                    f"{identifiant} [{description}] : aucun assert d'un test imposé ne la voit",
                    flush=True,
                )
            if autres:
                print(f"    (autres échecs, sans assert : {' ; '.join(autres)[:600]})", flush=True)
            shutil.rmtree(app, ignore_errors=True)
    if vues:
        print(
            f"\n{len(set(vues))} exemption(s) inexacte(s) : {', '.join(sorted(set(vues)))}. "
            "Un test imposé voit la garde neutralisée : pose le mutant, puis mets [gardes] à jour."
        )
        return 1
    print(f"\n{len(cibles)} garde(s) balayée(s) : aucune n'est vue par un test imposé.")
    return 0


# --- Verrou du témoin ------------------------------------------------------------------------


def avertir(message: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning title=Verrou du témoin::{message}")
    else:
        print(f"Avertissement : {message}", file=sys.stderr)


def surcouche_verrou(espace: Path) -> list[Path]:
    """Surcouche qui apporte uv.lock au témoin s'il n'est pas versionné (vide sinon).

    Produit avec l'uv épinglé des outils de CI (installer_outils.sh), sans rien construire.
    """
    if (TEMOIN / "uv.lock").is_file():
        return []
    surcouche = espace / "verrou"
    if (surcouche / "uv.lock").is_file():
        return [surcouche]
    avertir(
        "temoins/python/uv.lock n'est pas versionné : verrou produit ici avec l'uv épinglé. Un "
        "dev le génère (uv lock) et le versionne."
    )
    outils = espace / "outils"
    subprocess.run(["bash", str(OUTILLAGE / "installer_outils.sh"), str(outils)], check=True)
    surcouche.mkdir(parents=True, exist_ok=True)
    shutil.copy2(TEMOIN / "pyproject.toml", surcouche / "pyproject.toml")
    subprocess.run(
        [str(outils / "bin" / "uv"), "lock", "--no-config", "--no-build"],
        cwd=surcouche, check=True,
    )
    (surcouche / "pyproject.toml").unlink()
    return [surcouche]


def preparer_temoin(sortie: Path) -> int:
    """Témoin assemblé dans `sortie` (absent ou vide), avec son uv.lock."""
    espace = Path(tempfile.mkdtemp(prefix="socle-verrou-", dir=os.environ.get("RUNNER_TEMP")))
    try:
        assembler(sortie, NOM_APP, [TEMOIN, *surcouche_verrou(espace)])
    finally:
        shutil.rmtree(espace, ignore_errors=True)
    return 0


# --- Déroulement ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Mode:
    statique: bool = False
    local: Local | None = None
    image: ImageDeTests | None = None  # mode complet : posée après le témoin (derouler)

    @property
    def docker(self) -> bool:
        return not self.statique and self.local is None


def essayer(dossier: Path, espace: Path, referentiel: Path, mode: Mode) -> Resultat:
    try:
        resultat = Resultat(dossier.name, lire_attendu(dossier))
    except MotifRefuse as refus:
        # Le test nommé ne contient plus l'assert que le motif désigne (vidé, réécrit) : rien
        # ne prouverait que ce test voit le défaut.
        return Resultat(dossier.name, lire_attendu(dossier, motifs=False), defauts=[str(refus)])
    verrou = surcouche_verrou(espace) if mode.docker else []
    app = assembler(espace / "apps" / dossier.name, NOM_APP, [TEMOIN, *verrou, dossier])
    bloquants = codes_bloquants(verifier_app(app, referentiel, espace / "vide"))
    attendus_s = [code for code in resultat.attendus if code in CODES_STATIQUES]
    if attendus_s:
        resultat.obtenus += bloquants
        manquants = sorted(set(attendus_s) - set(bloquants))
        if manquants:
            resultat.defauts.append(f"socle_check ne relève pas {', '.join(manquants)}")
        if not d_execution(resultat.attendus):
            return resultat
    elif bloquants:
        resultat.obtenus += bloquants
        resultat.defauts.append(
            "piège d'exécution arrêté dès socle_check : il ne prouve rien sur l'exécution. Si la "
            "lecture du code voit désormais ce défaut, ajoute ses codes à l'ATTENDU (piège en "
            "profondeur : statique et exécution)"
        )
    travail = espace / "travail" / dossier.name
    if mode.statique:
        quoi = "statique relevé" if attendus_s else "statique propre"
        resultat.reporte = f"{quoi} ; exécution à essayer sans --statique"
    elif mode.local is not None:
        essayer_local(resultat, app, travail, mode.local, referentiel, espace / "vide")
    else:
        essayer_execution(resultat, app, travail, referentiel, espace / "vide", mode.image)
    return resultat


def verifier_temoin(espace: Path, referentiel: Path, mode: Mode) -> list[str]:
    verrou = surcouche_verrou(espace) if mode.docker else []
    app = assembler(espace / "apps" / "temoin", NOM_APP, [TEMOIN, *verrou])
    defauts = [
        f"{c['chemin']}:{c['ligne']}: {c['code']} [{c['niveau']}] {c['message']}"
        for c in verifier_app(app, referentiel, espace / "vide")
    ]
    travail = espace / "travail" / "temoin"
    if mode.local is not None:
        # Comme l'étape tests de la CI : les deux processus sous coverage, puis S25.
        travail.mkdir(parents=True, exist_ok=True)
        couverture = travail / "couverture-ci.ini"
        couverture.write_text(config_couverture(), encoding="utf-8")
        rapports = lancer_pytest_local(app, travail, mode.local, couverture=couverture)
        defauts += [f"pytest local : {defaut}" for defaut in conformite(rapports)]
        reussi, sortie = lancer_migrations_locales(app, travail / "migrations", mode.local)
        if not reussi:
            defauts.append(f"migrations locales en échec : {sortie.strip()[-1500:]}")
        rapport = couverture_locale(app, travail, mode.local, couverture)
        constats = constats_couverture(app, referentiel, espace / "vide", rapport)
        if isinstance(constats, str):
            defauts.append(f"couverture locale : {constats}")
        else:
            defauts += [
                f"couverture locale : {c['chemin']}: {c['code']} [{c['niveau']}] {c['message']}"
                for c in constats
                if c.get("niveau") == "bloquant"
            ]
    elif mode.docker:
        for etape in ("tests", "execution"):
            echecs, sortie = lancer_etape(etape, app, travail / etape)
            if echecs:
                defauts.append(f"étape {etape} : {' ; '.join(echecs)}\n{sortie[-3000:]}")
    return defauts


def abreger(code: str) -> str:
    """« tests tests/socle/test_x.py::test_y <motif> » → « tests:test_x » pour le tableau ;
    « migrations <motif> » → « migrations »."""
    if MOTIF_LIGNE_MIGRATIONS.fullmatch(code.strip()):
        return MIGRATIONS
    ligne = MOTIF_ABREGER.fullmatch(code.strip())
    if ligne is None:
        return code
    fichier = ligne.group(2).split("::", 1)[0]
    return f"{ligne.group(1)}:{Path(fichier).stem}"


def tableau(resultats: Sequence[Resultat]) -> str:
    lignes = [("Piège ou mutant", "Attendu", "Obtenu", "Résultat")]
    for r in resultats:
        attendus = " ".join(sorted({abreger(code) for code in r.attendus}))
        obtenus = " ".join(sorted(set(r.obtenus))) or "-"
        lignes.append((r.nom, attendus, obtenus, r.verdict))
    largeurs = [max(len(ligne[i]) for ligne in lignes) for i in range(3)]
    return "\n".join(
        "  ".join(cellule.ljust(largeur) for cellule, largeur in zip(ligne, largeurs, strict=False))
        + "  "
        + ligne[3]
        for ligne in lignes
    )


def choisir(noms: Sequence[str]) -> list[Path]:
    dossiers = sorted(d for d in PIEGES.iterdir() if d.is_dir() and not d.name.startswith("."))
    if noms:
        inconnus = sorted(set(noms) - {d.name for d in dossiers})
        if inconnus:
            raise Refus(f"piège(s) inconnu(s) : {', '.join(inconnus)}")
        dossiers = [d for d in dossiers if d.name in noms]
    if not dossiers:
        raise Refus(f"aucun piège dans {PIEGES}")
    return dossiers


def selection(options: argparse.Namespace) -> tuple[list[Path], list[Mutant]]:
    """Pièges et mutants à essayer : tous par défaut (pas de mutant en --statique), puis la
    tranche demandée."""
    if options.mutants:
        pieges, mutants = [], choisir_mutants(options.mutant)
    elif options.piege or options.mutant:
        pieges = choisir(options.piege) if options.piege else []
        mutants = choisir_mutants(options.mutant) if options.mutant else []
    else:
        pieges, mutants = choisir([]), [] if options.statique else choisir_mutants([])
    if options.tranche is not None:
        return tranche(pieges, mutants, *options.tranche)
    return pieges, mutants


# --- Tranches du job « pieges » ------------------------------------------------
#
# Le mode complet essaie plus de cent mutants et autant de pièges : l'un après l'autre, il
# dépasse le délai d'un job GitHub. La CI du socle le découpe en N tranches lancées en parallèle
# (matrice du job « pieges »). Chaque élément (piège ou mutant) a un budget de durée, estimé
# pour un runner ubuntu-24.04 en mode complet (docker) ; la répartition est gloutonne et stable
# (du plus coûteux au moins coûteux, puis par nom, chacun dans la tranche la moins chargée).
# tests/test_ci.py exige que le délai du job couvre BUDGET_FIXE plus la tranche la plus
# chargée : un mutant ou un piège ajouté qui le dépasserait demande une tranche de plus.
# Estimations, pas des mesures sur GitHub (ni docker ni réseau là où elles ont été faites) : en
# local, sur 8 cœurs, un mutant prend 5 à 15 s et le témoin 30 s ; les budgets en prennent
# quatre à six fois plus. À relire au premier passage de la CI.

BUDGET_FIXE = 20 * 60  # outils, verrou, témoin (étapes tests et execution), image de tests
BUDGET_ASSEMBLAGE = 15  # assembler une app et la lire (socle_check)
BUDGET_TESTS_NOMMES = 60  # un lancement de pytest sur des tests nommés, dans l'image de tests
BUDGET_ETAPE_TESTS = 240  # étape tests complète (image, mypy, pytest, couverture, migrations)
BUDGET_ETAPE_EXECUTION = 180  # étape execution (image finale, conteneur, boîte noire)
MOTIF_TRANCHE = re.compile(r"([1-9][0-9]?)/([1-9][0-9]?)")


def budget_du_piege(dossier: Path) -> int:
    """Budget (secondes) d'un piège en mode complet, d'après son ATTENDU."""
    codes = lire_attendu(dossier, motifs=False)
    budget = BUDGET_ASSEMBLAGE
    if de_l_etape_tests(codes) or motifs_de_migration(codes):
        budget += BUDGET_ETAPE_TESTS
    elif tests_nommes(codes):
        budget += BUDGET_TESTS_NOMMES * len(cibles_des_processus(tests_nommes(codes)))
    if any(MOTIF_B.fullmatch(code) for code in codes):
        budget += BUDGET_ETAPE_EXECUTION
    return budget


def budget_du_mutant(mutant: Mutant) -> int:
    """Budget (secondes) d'un mutant : ses tests nommés, et d'abord sans la mutation s'il pose
    des surcouches (contrôle du mutant)."""
    lancements = 2 if mutant.surcouches else 1
    return lancements * (BUDGET_ASSEMBLAGE + BUDGET_TESTS_NOMMES)


def repartir(
    pieges: Sequence[Path], mutants: Sequence[Mutant], nombre: int
) -> list[tuple[int, list[Path], list[Mutant]]]:
    """Les `nombre` tranches : (budget, pièges, mutants) de chacune, dans l'ordre."""
    elements: list[tuple[int, str, Path | Mutant]] = [
        (budget_du_piege(d), d.name, d) for d in pieges
    ]
    elements += [(budget_du_mutant(m), f"mutant:{m.nom}", m) for m in mutants]
    tranches: list[tuple[int, list[Path], list[Mutant]]] = [(0, [], []) for _ in range(nombre)]
    for budget, _, element in sorted(elements, key=lambda e: (-e[0], e[1])):
        numero = min(range(nombre), key=lambda i: (tranches[i][0], i))
        total, dossiers, choisis = tranches[numero]
        if isinstance(element, Path):
            dossiers.append(element)
        else:
            choisis.append(element)
        tranches[numero] = (total + budget, dossiers, choisis)
    return [(total, sorted(d), sorted(m, key=lambda x: x.nom)) for total, d, m in tranches]


def tranche(
    pieges: Sequence[Path], mutants: Sequence[Mutant], numero: int, nombre: int
) -> tuple[list[Path], list[Mutant]]:
    """Pièges et mutants de la tranche `numero` (de 1 à `nombre`)."""
    _, dossiers, choisis = repartir(pieges, mutants, nombre)[numero - 1]
    ordre = {m.nom: rang for rang, m in enumerate(mutants)}
    return dossiers, sorted(choisis, key=lambda m: ordre[m.nom])


def lire_tranche(texte: str) -> tuple[int, int]:
    """« I/N » (1 ≤ I ≤ N ≤ 99) → (I, N), pour argparse."""
    trouve = MOTIF_TRANCHE.fullmatch(texte)
    if trouve is None or int(trouve.group(1)) > int(trouve.group(2)):
        raise argparse.ArgumentTypeError(f"tranche « {texte} » : I/N attendu, 1 ≤ I ≤ N")
    return int(trouve.group(1)), int(trouve.group(2))


def analyser_arguments(arguments: list[str] | None) -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(description="Essaie le témoin et les pièges.")
    mode = analyseur.add_mutually_exclusive_group()
    mode.add_argument(
        "--statique", action="store_true", help="socle_check seulement (ni docker ni réseau)"
    )
    mode.add_argument(
        "--local", action="store_true", help="pytest sur l'hôte avec --python, sans docker"
    )
    mode.add_argument(
        "--preparer-temoin", type=Path, metavar="DIR", help="assemble le témoin et son verrou"
    )
    analyseur.add_argument("--python", type=Path, help="interpréteur de --local")
    analyseur.add_argument(
        "--option-pytest", action="append", default=[], metavar="OPT",
        help="option ajoutée à pytest en mode --local (ex. --option-pytest=-Wignore::UserWarning)",
    )
    analyseur.add_argument("--piege", action="append", default=[], help="nom d'un piège à essayer")
    analyseur.add_argument(
        "--mutants", action="store_true", help="les mutants seulement (avec --local ou docker)"
    )
    analyseur.add_argument(
        "--mutant", action="append", default=[], help="nom d'un mutant à essayer (voir MUTANTS)"
    )
    analyseur.add_argument(
        "--tranche", type=lire_tranche, metavar="I/N",
        help="la I-ème de N tranches de la sélection (CI du socle, job « pieges »)",
    )
    analyseur.add_argument(
        "--balayer-exemptions", action="store_true",
        help="neutralise chaque garde exemptée de [gardes] et dit les tests imposés qui la voient",
    )
    analyseur.add_argument(
        "--garde", action="append", default=[], metavar="ID",
        help="garde à balayer (« socle/portee.py::_Sources.verifier_options »)",
    )
    analyseur.add_argument("--travail", type=Path, help="dossier de travail gardé (absent ou vide)")
    options = analyseur.parse_args(arguments)
    if options.local != (options.python is not None):
        analyseur.error("--local et --python vont ensemble")
    if options.tranche is not None and (options.preparer_temoin or options.balayer_exemptions):
        analyseur.error("--tranche découpe les pièges et les mutants à essayer")
    if options.balayer_exemptions and (
        not options.local or options.piege or options.mutant or options.mutants
    ):
        analyseur.error("--balayer-exemptions va avec --local, sans piège ni mutant")
    if options.garde and not options.balayer_exemptions:
        analyseur.error("--garde ne sert qu'avec --balayer-exemptions")
    if options.option_pytest and not options.local:
        analyseur.error("--option-pytest ne sert qu'avec --local")
    if options.statique and (options.mutants or options.mutant):
        analyseur.error("les mutants lancent les tests imposés : --local ou mode complet")
    if options.mutants and options.piege:
        analyseur.error("--mutants n'essaie aucun piège : retire --piege")
    return options


def principal(arguments: list[str] | None = None) -> int:
    options = analyser_arguments(arguments)
    try:
        if options.preparer_temoin is not None:
            return preparer_temoin(options.preparer_temoin.resolve())
        local = None
        if options.local:
            python = options.python.absolute()
            if not python.is_file():
                raise Refus(f"interpréteur introuvable : {python}")
            local = Local(python, tuple(options.option_pytest))
        mode = Mode(statique=options.statique, local=local)
        dossiers, mutants = ([], []) if options.balayer_exemptions else selection(options)
        if options.travail is None:
            racine = os.environ.get("RUNNER_TEMP") or None
            espace = Path(tempfile.mkdtemp(prefix="socle-pieges-", dir=racine))
        else:
            espace = options.travail.resolve()
            if espace.exists() and any(espace.iterdir()):
                raise Refus(f"{espace} n'est pas vide")
        try:
            if options.balayer_exemptions and local is not None:
                return balayer_exemptions(espace, local, options.garde)
            return derouler(espace, dossiers, mode, mutants)
        finally:
            if options.travail is None:
                shutil.rmtree(espace, ignore_errors=True)
    except (Refus, subprocess.CalledProcessError) as refus:
        print(f"essayer_pieges : erreur : {refus}", file=sys.stderr)
        return 2
    except Exception as erreur:  # noqa: BLE001 - toute autre erreur : code 2, jamais 0
        print(f"essayer_pieges : erreur : {type(erreur).__name__} : {erreur}", file=sys.stderr)
        return 2


def exiger_docker() -> None:
    try:
        fini = subprocess.run(["docker", "info"], capture_output=True, check=False, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as erreur:
        raise Refus(f"docker indisponible ({erreur}) : relance avec --statique") from erreur
    if fini.returncode != 0:
        raise Refus("docker indisponible : relance avec --statique ou --local")


def derouler(
    espace: Path, dossiers: Sequence[Path], mode: Mode, mutants: Sequence[Mutant] = ()
) -> int:
    if mode.docker:
        exiger_docker()
    for sous_dossier in ("vide", "apps", "travail", "mutants"):
        (espace / sous_dossier).mkdir(parents=True, exist_ok=True)
    referentiel = espace / "referentiel"
    produire("python", referentiel)
    defauts = verifier_temoin(espace, referentiel, mode)
    if defauts:
        print("Le témoin n'est pas propre : les pièges ne prouveraient rien.")
        print("\n".join(defauts))
        return 1
    if mode.statique:
        print("Témoin : aucun constat.")
    elif mode.local is not None:
        print(
            "Témoin : aucun constat, tests imposés et tests métier verts, couverture suffisante "
            "(pytest local)."
        )
    else:
        print("Témoin : aucun constat, étapes tests et execution vertes.")
        image = construire_image_de_tests(espace / "apps" / "temoin", espace / "image")
        mode = replace(mode, image=image)
    try:
        resultats = [essayer(d, espace, referentiel, mode) for d in dossiers]
        resultats += [essayer_mutant(m, espace, mode) for m in mutants]
    finally:
        if mode.image is not None:
            retirer_image(mode.image)
    print(tableau(resultats))
    return conclure(resultats, mode)


def conclure(resultats: Sequence[Resultat], mode: Mode) -> int:
    """Bilan affiché ; 1 si un piège passe ou si un mutant survit."""
    pieges = [r for r in resultats if not r.mutant]
    mutants = [r for r in resultats if r.mutant]
    vivants = [r.nom for r in resultats if r.mutant and not r.detecte]
    passes = [r.nom for r in pieges if not r.detecte]
    if passes:
        print(f"\n{len(passes)} piège(s) non détecté(s) : {', '.join(passes)}")
    if vivants:
        print(
            f"\n{len(vivants)} mutant(s) non tué(s) : {', '.join(vivants)}. Un test imposé "
            "nommé ne voit plus le défaut (vidé, ou privé de ce qu'il cherche)."
        )
    if passes or vivants:
        return 1
    reportes = sum(bool(r.reporte) for r in pieges)
    bilan = f"{len(pieges) - reportes} piège(s) détecté(s) pour la raison attendue"
    if reportes:
        bilan += f", {reportes} piège(s) en partie non lancé(s) dans ce mode"
    if mutants:
        bilan += f" ; {len(mutants)} mutant(s) tué(s) par les tests imposés nommés"
    elif mode.statique:
        bilan += " ; mutants non lancés (--statique)"
    print(f"\n{bilan}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
