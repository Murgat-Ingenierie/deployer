"""Règles de rangement : S01 (liste fermée), S02 (noms), S05 (configurations locales), S21."""

import json
import re
import tomllib
from collections.abc import Iterator
from pathlib import PurePosixPath

from .analyse import Analyse
from .constats import AVERTISSEMENT, Constat
from .messages import FICHIER_SENSIBLE, constat, constat_propre
from .messages import PAGE_EN_COURS as PAGE_EN_COURS_MESSAGE
from .structure import METIER, REFUSE, SOCLE, Structure, est_sensible

# Fichiers lus d'office par un outil de contrôle (ou par uv) : ils remplaceraient la configuration
# du socle. Comparés en minuscules.
CONFIGURATIONS = frozenset(
    {
        "ruff.toml", ".ruff.toml", "mypy.ini", ".mypy.ini", "setup.cfg", "tox.ini", "pytest.ini",
        ".pytest.ini", "pytest.toml", ".pytest.toml", ".coveragerc", ".importlinter",
        ".complexipy.toml", "complexipy.toml", ".jscpd.json", ".djlintrc", "djlint.toml",
        ".djlint.toml", ".gitleaks.toml", "gitleaks.toml", ".gitleaksignore", "sitecustomize.py",
        "usercustomize.py", "uv.toml", ".flake8", ".pylintrc", "pylintrc", "pyrightconfig.json",
        ".editorconfig", "conftest.py",
    }
)
# De même pour les outils de Next.js, qui admettent plusieurs extensions.
_CONFIGURATION_JS = re.compile(
    r"\.(?:eslintrc|prettierrc|babelrc).*|(?:eslint|postcss|next)\.config\..+|tsconfig.*\.json"
)
_PAGE = re.compile(r"app/pages/([a-z][a-z0-9_]*)\.py")
# Dossier de travail de make page (python/scripts/nouvelle_page.py, EN_COURS et JOURNAL) : laissé
# par un arrêt brutal, il donne UN constat S01 qui dit de relancer la même commande. Le journal
# est lu borné (TAILLE_JOURNAL) et ses valeurs suivent les motifs de nouvelle_page.py.
PAGE_EN_COURS = ".page-en-cours"
_JOURNAL = f"{PAGE_EN_COURS}/journal.json"
_TAILLE_JOURNAL = 4096
_MOTIF_NOM = re.compile(r"[a-z](?:[a-z0-9]|_(?!_)){0,22}[a-z0-9]|[a-z]")
_MOTIF_CLASSE = re.compile(r"[A-Z][A-Za-z0-9]{0,23}")
_TEST_PAGE = re.compile(r"tests/pages/test_([a-z][a-z0-9_]*)\.py")


def regle_s01(analyse: Analyse) -> Iterator[Constat]:
    structure = analyse.referentiel.structure
    en_cours = 0
    for chemin in analyse.cibles:
        dans_le_dossier = chemin == PAGE_EN_COURS or chemin.startswith(f"{PAGE_EN_COURS}/")
        if dans_le_dossier and not analyse.est_lien(chemin):
            en_cours += 1
        elif analyse.est_lien(chemin):
            yield constat("S01", chemin, 0, f"Lien symbolique interdit : « {chemin} ».")
        elif analyse.est_dossier(chemin):
            detail = f"Dossier inattendu (sous-module git ?) : « {chemin} »."
            yield constat("S01", chemin, 0, detail)
        elif not analyse.existe(chemin):
            if chemin in structure.requis and analyse.mode_fichiers:
                yield _requis_manquant(chemin)
            continue
        elif analyse.zone(chemin) == REFUSE:
            yield constat("S01", chemin, 0, f"« {chemin} » : {_raison_refus(chemin, structure)}.")
        elif (
            analyse.mode_fichiers
            and analyse.zone(chemin) == METIER
            and est_sensible(chemin, structure)
        ):
            # Le fichier est à sa place : pas le remède général de S01 (« range le fichier »).
            yield constat_propre(
                "S01",
                chemin,
                0,
                f"Fichier sensible modifié : « {chemin} » ; dis-le dans le message de commit. "
                "Ne le modifie que si la demande l'exige.",
                FICHIER_SENSIBLE,
                AVERTISSEMENT,
            )
    if en_cours:
        yield _page_en_cours(analyse, en_cours)
    if not analyse.mode_fichiers:
        for chemin in structure.requis:
            if not analyse.existe(chemin):
                yield _requis_manquant(chemin)


def _page_en_cours(analyse: Analyse, nombre: int) -> Constat:
    """Un seul constat pour le dossier de travail de make page, avec la commande à relancer."""
    commande = _commande_du_journal(analyse)
    if commande is not None:
        suite = (
            f"relance « {commande} » (la même commande) : elle termine le travail, ou dit ce qui "
            "l'en empêche."
        )
    elif analyse.existe(_JOURNAL):
        suite = "relance la commande make page qui a été arrêtée : elle termine le travail."
    else:
        suite = (
            f"sans journal ({_JOURNAL}), rien n'a encore touché l'app : supprime le dossier "
            f"{PAGE_EN_COURS}/, puis relance la commande make page si la page manque."
        )
    detail = (
        f"Écriture de make page interrompue ({PAGE_EN_COURS}/, {nombre} fichier(s) de travail) : "
        f"{suite}"
    )
    return constat_propre("S01", f"{PAGE_EN_COURS}/", 0, detail, PAGE_EN_COURS_MESSAGE)


def _commande_du_journal(analyse: Analyse) -> str | None:
    if not analyse.existe(_JOURNAL):
        return None
    try:
        with (analyse.app / _JOURNAL).open("rb") as fichier:
            donnees = json.loads(fichier.read(_TAILLE_JOURNAL))
    except (OSError, ValueError):
        return None
    if not isinstance(donnees, dict):
        return None
    return _commande_de(donnees)


def _commande_de(donnees: dict[object, object]) -> str | None:
    """Comme nouvelle_page.page_interrompue puis Choix.commande (test d'égalité dans
    test_socle_check) : nom, puis exactement un de classe (page complète), modele (page sur une
    table qui existe) ou sans_table (true) ; chaque nom suit son motif."""
    nom, classe = donnees.get("nom"), donnees.get("classe")
    modele, sans_table = donnees.get("modele"), donnees.get("sans_table", False)
    if not (isinstance(nom, str) and _MOTIF_NOM.fullmatch(nom)) or not isinstance(sans_table, bool):
        return None
    if isinstance(classe, str) and modele is None and not sans_table:
        if not _MOTIF_CLASSE.fullmatch(classe):
            return None
        devinee = classe == nom_de_classe(nom)
        return f"make page nom={nom}" + ("" if devinee else f" classe={classe}")
    if isinstance(modele, str) and classe is None and not sans_table:
        return f"make page nom={nom} modele={modele}" if _MOTIF_CLASSE.fullmatch(modele) else None
    if sans_table is True and classe is None and modele is None:
        return f"make page nom={nom} sans_table=1"
    return None


def nom_de_classe(nom: str) -> str:
    """Comme nouvelle_page.nom_de_classe (test d'égalité dans test_socle_check) : notes_de_frais
    -> NoteDeFrais ; sert à écrire la commande make page telle qu'elle a été lancée."""
    mots = nom.split("_")
    premier = mots[0]
    if premier.endswith("s") and not premier.endswith("ss") and len(premier) > len("ss"):
        mots[0] = premier[:-1]
    return "".join(mot.capitalize() for mot in mots)


def _raison_refus(chemin: str, structure: Structure) -> str:
    segments = chemin.split("/")
    reserve = next((s for s in segments if s.lower() in structure.reserves), None)
    if reserve is not None:
        return f"« {reserve} » est réservé à la zone socle (consignes et réglages de Claude Code)"
    if any(segment.startswith(".") for segment in segments):
        return "fichier caché hors zone socle"
    return "chemin hors de la liste fermée"


def _requis_manquant(chemin: str) -> Constat:
    detail = (
        f"« {chemin} » manque : les contrôles du socle l'exigent (couches de lint-imports). "
        "Recrée-le (un module vide avec sa docstring suffit)."
    )
    return constat("S01", chemin, 0, detail)


def regle_s02(analyse: Analyse) -> Iterator[Constat]:
    structure = analyse.referentiel.structure
    for chemin in analyse.metier():
        segments = chemin.split("/")
        regex_aussi = segments[0] != "docs" and not chemin.startswith("migrations/")
        for rang, segment in enumerate(segments):
            nom = PurePosixPath(segment).stem if rang == len(segments) - 1 else segment
            noms = {nom.lower()}
            if nom.startswith("test_"):
                noms.add(nom[len("test_") :].lower())
            if nom.endswith((".test", ".module")):  # utils.test.ts, utils.module.css
                noms.add(nom.rsplit(".", 1)[0].lower())
            for candidat in sorted(noms):
                raison = _raison_nom(candidat, structure.refuses, structure.suffixes_refuses)
                if raison is None and regex_aussi:
                    motif = next((r for r in structure.regex_refusees if r.search(candidat)), None)
                    raison = f"motif refusé « {motif.pattern} »" if motif else None
                if raison:
                    yield constat("S02", chemin, 0, f"Nom « {segment} » refusé ({raison}).")
                    break


def _raison_nom(nom: str, refuses: frozenset[str], suffixes: tuple[str, ...]) -> str | None:
    if nom in refuses:
        return "nom trop vague"
    suffixe = next((s for s in suffixes if nom.endswith(s)), None)
    return f"suffixe de copie « {suffixe} »" if suffixe else None


def regle_s05(analyse: Analyse) -> Iterator[Constat]:
    for chemin in analyse.fichiers():
        if analyse.zone(chemin) == SOCLE:
            continue
        nom = chemin.rsplit("/", 1)[-1].lower()
        if nom in CONFIGURATIONS or nom.endswith(".pth") or _CONFIGURATION_JS.fullmatch(nom):
            yield constat("S05", chemin, 0, f"Configuration locale interdite : « {chemin} ».")
        elif nom == "pyproject.toml":
            yield from _sections_pyproject(analyse, chemin)


def _sections_pyproject(analyse: Analyse, chemin: str) -> Iterator[Constat]:
    try:
        donnees = tomllib.loads(analyse.texte(chemin))
    except tomllib.TOMLDecodeError as erreur:
        yield constat("S05", chemin, 0, f"{chemin} n'est pas un TOML valide ({erreur}).")
        return
    for section in ("tool", "build-system"):
        if section in donnees:
            ligne = _ligne_section(analyse.texte(chemin), section)
            yield constat("S05", chemin, ligne, f"Section [{section}…] interdite dans {chemin}.")


def _ligne_section(texte: str, section: str) -> int:
    motif = re.compile(rf"^\s*\[\s*\"?{re.escape(section)}\b", re.MULTILINE)
    trouve = motif.search(texte)
    return texte.count("\n", 0, trouve.start()) + 1 if trouve else 0


def regle_s21(analyse: Analyse) -> Iterator[Constat]:
    pages: set[str] = set()
    for chemin in analyse.cibles:
        page = _PAGE.fullmatch(chemin)
        test = _TEST_PAGE.fullmatch(chemin)
        if page and analyse.existe(chemin):
            pages.add(page.group(1))
        elif test and analyse.mode_fichiers and not analyse.existe(chemin):
            # Test supprimé : la page correspondante, si elle existe, n'a plus de test.
            pages.add(test.group(1))
    for nom in sorted(pages):
        page = f"app/pages/{nom}.py"
        if analyse.existe(page) and not analyse.existe(f"tests/pages/test_{nom}.py"):
            yield constat("S21", page, 0, f"Page « {page} » sans tests/pages/test_{nom}.py.")
