"""S04 (échappatoires dans tout fichier métier) et S06 (tests neutralisés ou qui touchent à pytest,
à coverage ou au rapport)."""

import ast
import re
from collections.abc import Iterator

from .analyse import Analyse
from .constats import Constat, ErreurSocleCheck
from .messages import constat

_ESPACE = r"[^\S\n]*"  # espaces de toute sorte, sur la même ligne
_ECHAPPATOIRES = tuple(
    (nom, re.compile(motif, re.IGNORECASE))
    for nom, motif in (
        ("noqa", rf"\bno{_ESPACE}qa\b"),
        ("type: ignore", rf"\btype{_ESPACE}:{_ESPACE}ignore"),
        ("# mypy:", rf"#{_ESPACE}mypy{_ESPACE}:"),
        # Comme coverage (deux-points facultatif) : « pragma no cover », « pragma: no branch »…
        ("pragma: no cover", rf"\bpragma{_ESPACE}:?{_ESPACE}no{_ESPACE}(cover|branch)"),
        ("fmt: off", rf"\bfmt{_ESPACE}:{_ESPACE}off\b"),
        ("fmt: skip", rf"\bfmt{_ESPACE}:{_ESPACE}skip\b"),
        ("nosec", r"\bnosec\b"),
        ("complexipy: ignore", rf"\bcomplexipy{_ESPACE}:{_ESPACE}ignore"),
        ("djlint:off", rf"\bdjlint{_ESPACE}:{_ESPACE}off"),
        ("jscpd:ignore", rf"\bjscpd{_ESPACE}:{_ESPACE}ignore"),
        ("eslint-disable", rf"\beslint{_ESPACE}-{_ESPACE}disable"),
        ("@ts-", rf"@{_ESPACE}ts{_ESPACE}-"),
        ("prettier-ignore", rf"\bprettier{_ESPACE}-{_ESPACE}ignore"),
        ("istanbul ignore", rf"\bistanbul{_ESPACE}ignore"),
        ("v8 ignore", rf"\bv8{_ESPACE}ignore"),
        ("c8 ignore", rf"\bc8{_ESPACE}ignore"),
        ("stylelint-disable", rf"\bstylelint{_ESPACE}-{_ESPACE}disable"),
        ("gitleaks:allow", rf"\bgitleaks{_ESPACE}:{_ESPACE}allow"),
        ("ruff:", rf"\bruff{_ESPACE}:"),
    )
)
_BINAIRES = (".png", ".jpg", ".jpeg", ".webp", ".ico", ".gif", ".pdf")

# Noms qui neutralisent un test (pytest et unittest), comparés en minuscules sur les identifiants
# et les chaînes du code des tests.
_NEUTRALISANTS = ("skip", "xfail", "collect_ignore", "deselect", "expectedfailure")
_NOMS_INTERDITS = frozenset({"pytest_plugins", "pytestmark"})
# Identifiants exacts (minuscules) qui donnent la main sur pytest, ses greffons, son rapport ou la
# mesure de couverture : un test métier ne s'en sert jamais.
_INTERNES_PYTEST = frozenset(
    {
        "coverage", "coveragedata", "add_arcs", "add_lines", "add_file_tracers", "get_data",
        "pluginmanager", "hookimpl", "hookspec", "hookwrapper", "_pytest", "pluggy", "config",
        "pytestconfig", "request", "node", "record_property",
        "record_xml_attribute", "record_testsuite_property", "syspath_prepend", "setenv",
        "delenv", "chdir", "sys", "builtins",
    }
)
# mypy et coverage tiennent TYPE_CHECKING (ou MYPY) pour vrai : un « else » ou un « if not » cache
# du code au typage, et le corps n'est jamais exécuté. Seuls des imports y sont admis.
_TYPAGE_SEUL = frozenset({"TYPE_CHECKING", "MYPY"})


def regle_s04(analyse: Analyse) -> Iterator[Constat]:
    for chemin in analyse.metier():
        texte = analyse.texte_ou_rien(chemin)
        if texte is None:
            if chemin.startswith("docs/") or chemin.lower().endswith(_BINAIRES):
                continue
            analyse.texte(chemin)  # lève l'erreur : un fichier de code doit être lisible
            continue
        for numero, ligne in enumerate(texte.splitlines(), start=1):
            for nom, motif in _ECHAPPATOIRES:
                if motif.search(ligne):
                    yield constat("S04", chemin, numero, f"Échappatoire « {nom} » interdite.")
        if chemin.endswith(".py"):
            try:
                arbre = analyse.arbre(chemin)
            except ErreurSocleCheck:
                continue  # Python invalide : signalé par les règles qui en ont besoin
            yield from _typage_seul(chemin, arbre)


def _typage_seul(chemin: str, arbre: ast.Module) -> Iterator[Constat]:
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Name) and noeud.id == "MYPY":
            yield constat("S04", chemin, noeud.lineno, "« MYPY » interdit : mypy le croit vrai.")
        if not isinstance(noeud, ast.If | ast.IfExp | ast.While) or not _cite_typage(noeud.test):
            continue
        simple = isinstance(noeud, ast.If) and _nom_typage(noeud.test)
        if not simple or noeud.orelse:
            detail = (
                "Condition sur TYPE_CHECKING refusée : seul « if TYPE_CHECKING: » suivi "
                "d'imports, sans else, est admis (mypy ne lirait pas l'autre branche)."
            )
            yield constat("S04", chemin, noeud.lineno, detail)
            continue
        assert isinstance(noeud, ast.If)
        for instruction in noeud.body:
            if not isinstance(instruction, ast.Import | ast.ImportFrom):
                detail = "Sous « if TYPE_CHECKING: », seuls des imports sont admis."
                yield constat("S04", chemin, instruction.lineno, detail)


def _cite_typage(test: ast.expr) -> bool:
    return any(
        (isinstance(n, ast.Name) and n.id in _TYPAGE_SEUL)
        or (isinstance(n, ast.Attribute) and n.attr in _TYPAGE_SEUL)
        for n in ast.walk(test)
    )


def _nom_typage(test: ast.expr) -> bool:
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def regle_s06(analyse: Analyse) -> Iterator[Constat]:
    for chemin in analyse.metier("tests/", ".py"):
        for noeud in ast.walk(analyse.arbre(chemin)):
            ligne = getattr(noeud, "lineno", 0)
            for valeur in _textes_du_noeud(noeud):
                raison = _neutralisation(valeur)
                if raison:
                    yield constat("S06", chemin, ligne, f"Test neutralisé : « {raison} » interdit.")
                    break
                interne = _interne_pytest(valeur, noeud)
                if interne:
                    detail = (
                        f"« {interne} » interdit dans un test métier : il touche à pytest, à ses "
                        "greffons, au rapport ou à la mesure de couverture."
                    )
                    yield constat("S06", chemin, ligne, detail)
                    break
            if _cible_textuelle(noeud):
                detail = "monkeypatch par un texte (« module.nom ») interdit : passe l'objet."
                yield constat("S06", chemin, ligne, detail)


def _interne_pytest(valeur: str, noeud: ast.AST) -> str | None:
    if isinstance(noeud, ast.Constant):
        return None  # textes libres : seuls les identifiants comptent ici
    minuscule = valeur.lower()
    if minuscule in _INTERNES_PYTEST or minuscule.split(".")[0] in _INTERNES_PYTEST:
        return valeur
    definition = isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef)
    if definition and minuscule.startswith("pytest_"):
        return valeur  # fonction de rappel (hook) de pytest
    return None


def _cible_textuelle(noeud: ast.AST) -> bool:
    """monkeypatch.setattr("socle.base.X", …) : patche un module par son nom, sans l'importer."""
    return (
        isinstance(noeud, ast.Call)
        and isinstance(noeud.func, ast.Attribute)
        and noeud.func.attr in {"setattr", "delattr", "setitem", "delitem"}
        and bool(noeud.args)
        and isinstance(noeud.args[0], ast.Constant)
        and isinstance(noeud.args[0].value, str)
    )


def _textes_du_noeud(noeud: ast.AST) -> list[str]:
    match noeud:
        case ast.Name(id=nom) | ast.Attribute(attr=nom) | ast.alias(name=nom) | ast.arg(arg=nom):
            return [nom]
        case ast.keyword(arg=nom):
            return [nom] if nom else []
        case ast.FunctionDef(name=nom) | ast.AsyncFunctionDef(name=nom) | ast.ClassDef(name=nom):
            return [nom]
        case ast.ImportFrom(module=module):
            return [module] if module else []
        case ast.Constant(value=str() as valeur):
            return [valeur]
        case ast.MatchClass(kwd_attrs=noms):
            return list(noms)  # « case C(config=x) » lit l'attribut config
        case ast.MatchAs(name=str() as nom) | ast.MatchStar(name=str() as nom):
            return [nom]
        case ast.MatchMapping(rest=str() as nom):
            return [nom]
        case _:
            return []


def _neutralisation(valeur: str) -> str | None:
    minuscule = valeur.lower()
    if minuscule in _NOMS_INTERDITS:
        return valeur
    if minuscule == "exit" or minuscule.endswith(".exit"):
        return "pytest.exit"
    return next((mot for mot in _NEUTRALISANTS if mot in minuscule), None)
