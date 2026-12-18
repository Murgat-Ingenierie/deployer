"""S25 : couverture des tests, lue dans le rapport JSON de coverage.py 7.x (« coverage json »).

Clés lues : files → <chemin> → summary → covered_lines, num_statements, covered_branches,
num_branches. Chemins absolus (/app/app/services/x.py dans le conteneur) ou relatifs : chacun est
rapporté au plus long suffixe qui désigne un fichier de l'app.

Constats par fichier, quel que soit le taux global (un gros témoin ne dilue pas un fichier sans
test) :
- un fichier métier avec du code, absent du rapport ou sans aucune ligne exécutée (jamais
  importé pendant les tests : avec « source = app », coverage le liste à 0 ligne couverte) ;
- un fichier de app/services, app/depots ou app/pages importé (ses « def » ont tourné) dont aucune
  fonction n'a été exécutée : seules ses lignes de chargement sont couvertes. Une fonction dont le
  corps n'est que « ... », « pass » ou une docstring (méthode d'un Protocol) ne compte pas.
La liste des lignes exécutées (« executed_lines ») est lue si le rapport la donne.
"""

import ast
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from .analyse import Analyse
from .constats import Constat, ErreurSocleCheck
from .messages import constat

# Dossiers où chaque fichier doit voir au moins une de ses fonctions exécutée par les tests.
_FONCTIONS_EXIGEES = ("app/services/", "app/depots/", "app/pages/")


@dataclass(frozen=True, slots=True)
class Resume:
    lignes_couvertes: int
    lignes: int
    branches_couvertes: int | None
    branches: int | None
    executees: frozenset[int] | None = None  # « executed_lines », si le rapport la donne


def lire_rapport(rapport: Path) -> dict[str, Resume]:
    try:
        donnees = json.loads(rapport.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erreur:
        raise ErreurSocleCheck(f"rapport de couverture illisible ({rapport}) : {erreur}") from erreur
    fichiers = donnees.get("files") if isinstance(donnees, dict) else None
    if not isinstance(fichiers, dict):
        raise ErreurSocleCheck(f"{rapport} : clé « files » absente (« coverage json » attendu)")
    resumes: dict[str, Resume] = {}
    for chemin, entree in fichiers.items():
        resume = entree.get("summary") if isinstance(entree, dict) else None
        if not isinstance(resume, dict):
            raise ErreurSocleCheck(f"{rapport} : « summary » absent pour {chemin}")
        resumes[str(chemin)] = Resume(
            lignes_couvertes=_entier(resume, "covered_lines", rapport),
            lignes=_entier(resume, "num_statements", rapport),
            branches_couvertes=_entier(resume, "covered_branches", rapport, facultatif=True),
            branches=_entier(resume, "num_branches", rapport, facultatif=True),
            executees=_lignes(entree.get("executed_lines"), rapport),
        )
    return resumes


def _lignes(valeur: object, rapport: Path) -> frozenset[int] | None:
    if valeur is None:
        return None
    if not isinstance(valeur, list) or not all(
        isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in valeur
    ):
        raise ErreurSocleCheck(f"{rapport} : « executed_lines » invalide")
    return frozenset(valeur)


def _entier(
    resume: dict[str, object], cle: str, rapport: Path, facultatif: bool = False
) -> int | None:
    valeur = resume.get(cle)
    if valeur is None and facultatif:
        return None
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur < 0:
        raise ErreurSocleCheck(f"{rapport} : « {cle} » invalide")
    return valeur


def rapporter(resumes: dict[str, Resume], connus: set[str]) -> dict[str, Resume]:
    """Chemins du rapport → chemins relatifs de l'app (les autres fichiers sont ignorés)."""
    rapportes: dict[str, Resume] = {}
    for chemin, resume in resumes.items():
        modele = PureWindowsPath if "\\" in chemin else PurePosixPath
        parties = [p for p in modele(chemin).parts if p not in ("/", "\\")]
        for debut in range(len(parties)):
            candidat = "/".join(parties[debut:])
            if candidat in connus:
                rapportes[candidat] = resume
                break
    return rapportes


def regle_s25(analyse: Analyse, rapport: Path) -> Iterator[Constat]:
    seuils = analyse.referentiel.seuils()
    metier = analyse.metier("app/", ".py")
    resumes = rapporter(lire_rapport(rapport), set(metier))
    services = [c for c in metier if c.startswith("app/services/")]
    avec_code = [c for c in metier if _a_du_code(analyse.arbre(c))]
    if avec_code and not any(resumes[c].lignes_couvertes for c in avec_code if c in resumes):
        # Rien d'exécuté du tout (tests arrêtés, ou rapport d'une autre app) : un seul constat
        # plutôt qu'un par fichier.
        detail = (
            f"Aucune ligne de l'app n'est exécutée par les tests ({len(avec_code)} fichier(s) "
            "avec du code) : les tests n'ont pas tourné jusqu'au bout (voir l'étape tests), ou "
            "aucun n'importe l'app. Chaque fichier a ses tests, quel que soit le taux global."
        )
        yield constat("S25", "app", 0, detail)
    else:
        for chemin in avec_code:
            yield from _fichier_sans_test(chemin, analyse.arbre(chemin), resumes.get(chemin))
    lignes = _taux(resumes, services, branches=False)
    seuil = seuils("couverture", "services_lignes")
    yield from _verifier("app/services", "lignes des services", lignes, seuil)
    mesures = [resumes[c] for c in services if c in resumes]
    if any(resume.lignes for resume in mesures):
        if any(resume.branches is None for resume in mesures):
            detail = "Rapport sans mesure des branches : lance coverage avec --branch."
            yield constat("S25", "app/services", 0, detail)
        else:
            branches = _taux(resumes, services, branches=True)
            seuil = seuils("couverture", "services_branches")
            yield from _verifier("app/services", "branches des services", branches, seuil)
    tout = _taux(resumes, metier, branches=False)
    seuil = seuils("couverture", "metier_lignes")
    yield from _verifier("app", "lignes du code métier", tout, seuil)


def _fichier_sans_test(
    chemin: str, arbre: ast.Module, resume: Resume | None
) -> Iterator[Constat]:
    """Constat par fichier, indépendant du taux global."""
    if resume is None or (resume.lignes_couvertes == 0 and resume.lignes > 0):
        quoi = "absent du rapport" if resume is None else "aucune ligne exécutée"
        detail = (
            f"« {chemin} » jamais exécuté par les tests ({quoi}) : aucun test ne l'importe. "
            "Chaque fichier a ses tests, quel que soit le taux global ; un fichier qui ne sert "
            "plus se supprime."
        )
        yield constat("S25", chemin, 0, detail)
        return
    if not chemin.startswith(_FONCTIONS_EXIGEES) or resume.executees is None:
        return
    corps = _lignes_des_fonctions(arbre)
    if corps and not corps & resume.executees:
        detail = (
            f"« {chemin} » : aucune de ses fonctions n'est exécutée par les tests (seul son "
            "chargement l'est). Chaque fichier a ses tests, quel que soit le taux global ; une "
            "fonction qui ne sert plus se supprime."
        )
        yield constat("S25", chemin, 0, detail)


def _lignes_des_fonctions(arbre: ast.Module) -> frozenset[int]:
    """Lignes des instructions du corps des fonctions et méthodes, à toute profondeur (docstring,
    « ... » et « pass » exclus) : l'une d'elles exécutée, la fonction a tourné."""
    lignes: set[int] = set()
    for noeud in ast.walk(arbre):
        if not isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for instruction in (s for i in noeud.body for s in ast.walk(i)):
            if not isinstance(instruction, ast.stmt) or isinstance(instruction, ast.Pass):
                continue
            if isinstance(instruction, ast.Expr) and isinstance(instruction.value, ast.Constant):
                continue
            lignes.add(instruction.lineno)
    return frozenset(lignes)


def _taux(resumes: dict[str, Resume], chemins: list[str], branches: bool) -> float:
    couverts = total = 0
    for chemin in chemins:
        resume = resumes.get(chemin)
        if resume is None:
            continue
        if branches:
            couverts += resume.branches_couvertes or 0
            total += resume.branches or 0
        else:
            couverts += resume.lignes_couvertes
            total += resume.lignes
    return 100.0 if total == 0 else 100.0 * couverts / total


def _verifier(chemin: str, quoi: str, taux: float, seuil: float) -> Iterator[Constat]:
    if taux < seuil:
        yield constat("S25", chemin, 0, f"Couverture des {quoi} : {taux:.1f} % < {seuil:g} %.")


def _a_du_code(arbre: ast.Module) -> bool:
    corps = arbre.body
    if corps and isinstance(corps[0], ast.Expr) and isinstance(corps[0].value, ast.Constant):
        corps = corps[1:]
    return bool(corps)
