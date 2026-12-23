"""Mesures des fonctions Python sur l'AST : complexité cyclomatique et cognitive, imbrication,
paramètres, lignes. Une fonction imbriquée compte dans la fonction qui la contient.

Cognitive (méthode SonarSource) : +1 et +niveau d'imbrication pour if, ternaire, boucle, except,
match ; +1 sans imbrication pour elif, else (y compris else de boucle et de try), chaque suite
d'opérateurs booléens de même nature et chaque appel récursif direct. Le niveau augmente dans les
corps de if/elif/else, boucles, except, case, ternaires, lambdas et fonctions imbriquées ; pas dans
try, finally ni with.
"""

import ast
from collections.abc import Iterator
from dataclasses import dataclass

Fonction = ast.FunctionDef | ast.AsyncFunctionDef
METHODES_ROUTE = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options", "api_route"}
)


@dataclass(frozen=True, slots=True)
class Mesures:
    cyclomatique: int
    cognitive: int
    imbrication: int
    parametres: int
    lignes: int


def fonctions(arbre: ast.Module) -> Iterator[tuple[Fonction, bool]]:
    """Fonctions de module et méthodes (avec, pour chacune, « est une méthode »)."""

    def parcourir(corps: list[ast.stmt], dans_classe: bool) -> Iterator[tuple[Fonction, bool]]:
        for noeud in corps:
            if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef):
                yield noeud, dans_classe
            elif isinstance(noeud, ast.ClassDef):
                yield from parcourir(noeud.body, True)
            elif isinstance(noeud, ast.If | ast.Try | ast.With):
                for bloc in _blocs(noeud):
                    yield from parcourir(bloc, dans_classe)

    yield from parcourir(arbre.body, False)


def est_gestionnaire(fonction: Fonction) -> bool:
    """Décorée par un routeur : @routeur.get(…), @routeur.post(…), etc."""
    return any(
        isinstance(d, ast.Call)
        and isinstance(d.func, ast.Attribute)
        and d.func.attr in METHODES_ROUTE
        for d in fonction.decorator_list
    )


def mesurer(fonction: Fonction, methode: bool, lignes_source: list[str]) -> Mesures:
    return Mesures(
        cyclomatique=cyclomatique(fonction),
        cognitive=cognitive(fonction, methode),
        imbrication=imbrication(fonction),
        parametres=parametres(fonction, methode),
        lignes=lignes_de_code(lignes_source, fonction.lineno, fonction.end_lineno or 0),
    )


def lignes_de_code(lignes: list[str], debut: int, fin: int) -> int:
    """Lignes non vides et hors commentaires entre `debut` et `fin` (numérotées à partir de 1)."""
    return sum(
        1
        for ligne in lignes[debut - 1 : fin]
        if ligne.strip() and not ligne.lstrip().startswith("#")
    )


def cyclomatique(fonction: Fonction) -> int:
    total = 1
    for noeud in ast.walk(fonction):
        if isinstance(noeud, ast.If | ast.For | ast.AsyncFor | ast.While | ast.IfExp):
            total += 1
        elif isinstance(noeud, ast.ExceptHandler | ast.match_case):
            total += 1
        elif isinstance(noeud, ast.BoolOp):
            total += len(noeud.values) - 1
        elif isinstance(noeud, ast.comprehension):
            total += 1 + len(noeud.ifs)
    return total


def parametres(fonction: Fonction, methode: bool) -> int:
    arguments = fonction.args
    positionnels = [*arguments.posonlyargs, *arguments.args]
    total = len(positionnels) + len(arguments.kwonlyargs)
    total += (arguments.vararg is not None) + (arguments.kwarg is not None)
    decorateurs = fonction.decorator_list
    statique = any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in decorateurs)
    if methode and not statique and positionnels and positionnels[0].arg in ("self", "cls"):
        total -= 1
    return total


def imbrication(fonction: Fonction) -> int:
    """Profondeur maximale des blocs if, boucles, try, with, match ; elif ne compte pas."""

    def profondeur(corps: list[ast.stmt], niveau: int) -> int:
        maximum = niveau
        for noeud in corps:
            if isinstance(noeud, ast.If):
                maximum = max(maximum, _profondeur_si(noeud, niveau))
            elif isinstance(noeud, _BLOCS_IMBRIQUANTS):
                maximum = max([maximum, *(profondeur(b, niveau + 1) for b in _blocs(noeud))])
            elif isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                maximum = max(maximum, profondeur(noeud.body, niveau))
        return maximum

    def _profondeur_si(noeud: ast.If, niveau: int) -> int:
        maximum = profondeur(noeud.body, niveau + 1)
        suite = noeud.orelse
        while len(suite) == 1 and _est_elif(noeud, suite[0]):
            elif_ = suite[0]
            assert isinstance(elif_, ast.If)
            maximum = max(maximum, profondeur(elif_.body, niveau + 1))
            noeud, suite = elif_, elif_.orelse
        if suite:
            maximum = max(maximum, profondeur(suite, niveau + 1))
        return maximum

    return profondeur(fonction.body, 0)


_BLOCS_IMBRIQUANTS = (
    ast.For, ast.AsyncFor, ast.While, ast.Try, ast.TryStar, ast.With, ast.AsyncWith, ast.Match,
)


def _blocs(noeud: ast.stmt) -> list[list[ast.stmt]]:
    match noeud:
        case ast.If() | ast.For() | ast.AsyncFor() | ast.While():
            return [noeud.body, noeud.orelse]
        case ast.Try() | ast.TryStar():
            return [noeud.body, *(h.body for h in noeud.handlers), noeud.orelse, noeud.finalbody]
        case ast.With() | ast.AsyncWith():
            return [noeud.body]
        case ast.Match():
            return [cas.body for cas in noeud.cases]
        case _:
            return []


def _est_elif(parent: ast.If, enfant: ast.stmt) -> bool:
    """« elif » : le if du else commence à la même colonne que son parent."""
    return isinstance(enfant, ast.If) and enfant.col_offset == parent.col_offset


def cognitive(fonction: Fonction, methode: bool = False) -> int:
    calcul = _Cognitive(fonction.name, methode)
    calcul.corps(fonction.body, 0)
    return calcul.total


class _Cognitive:
    def __init__(self, nom: str, methode: bool) -> None:
        self.nom = nom
        self.methode = methode
        self.total = 0
        self.deja_comptes: set[int] = set()

    def corps(self, instructions: list[ast.stmt], niveau: int) -> None:
        for instruction in instructions:
            self.instruction(instruction, niveau)

    def instruction(self, noeud: ast.stmt, niveau: int) -> None:
        match noeud:
            case ast.If():
                self.total += 1 + niveau
                self.expression(noeud.test, niveau)
                self.corps(noeud.body, niveau + 1)
                self.suite_si(noeud, noeud.orelse, niveau)
            case ast.For() | ast.AsyncFor() | ast.While():
                self.total += 1 + niveau
                for enfant in _expressions(noeud):
                    self.expression(enfant, niveau)
                self.corps(noeud.body, niveau + 1)
                self.sinon(noeud.orelse, niveau)
            case ast.Try() | ast.TryStar():
                self.corps(noeud.body, niveau)
                for gestionnaire in noeud.handlers:
                    self.total += 1 + niveau
                    self.expression(gestionnaire.type, niveau)
                    self.corps(gestionnaire.body, niveau + 1)
                self.sinon(noeud.orelse, niveau)
                self.corps(noeud.finalbody, niveau)
            case ast.Match():
                self.total += 1 + niveau
                self.expression(noeud.subject, niveau)
                for cas in noeud.cases:
                    self.expression(cas.guard, niveau + 1)
                    self.corps(cas.body, niveau + 1)
            case ast.FunctionDef() | ast.AsyncFunctionDef():
                arguments = noeud.args
                for enfant in [*noeud.decorator_list, *arguments.defaults, *arguments.kw_defaults]:
                    self.expression(enfant, niveau)
                self.corps(noeud.body, niveau + 1)
            case ast.ClassDef():
                self.corps(noeud.body, 0)
            case _:
                for enfant in ast.iter_child_nodes(noeud):
                    if isinstance(enfant, ast.stmt):
                        self.instruction(enfant, niveau)
                    else:
                        self.expression(enfant, niveau)

    def suite_si(self, parent: ast.If, suite: list[ast.stmt], niveau: int) -> None:
        if len(suite) == 1 and _est_elif(parent, suite[0]):
            elif_ = suite[0]
            assert isinstance(elif_, ast.If)
            self.total += 1
            self.expression(elif_.test, niveau)
            self.corps(elif_.body, niveau + 1)
            self.suite_si(elif_, elif_.orelse, niveau)
        else:
            self.sinon(suite, niveau)

    def sinon(self, suite: list[ast.stmt], niveau: int) -> None:
        if suite:
            self.total += 1
            self.corps(suite, niveau + 1)

    def expression(self, noeud: ast.AST | None, niveau: int) -> None:
        if noeud is None:
            return
        if isinstance(noeud, ast.IfExp):
            self.total += 1 + niveau
            for enfant in (noeud.test, noeud.body, noeud.orelse):
                self.expression(enfant, niveau + 1)
            return
        if isinstance(noeud, ast.Lambda):
            self.expression(noeud.body, niveau + 1)
            return
        if isinstance(noeud, ast.BoolOp) and id(noeud) not in self.deja_comptes:
            operateurs = self.aplatir(noeud)
            self.total += sum(
                1 for rang, op in enumerate(operateurs) if rang == 0 or op != operateurs[rang - 1]
            )
        if isinstance(noeud, ast.Call) and self.est_recursif(noeud.func):
            self.total += 1
        for enfant in ast.iter_child_nodes(noeud):
            self.expression(enfant, niveau)

    def aplatir(self, noeud: ast.BoolOp) -> list[type[ast.boolop]]:
        """Opérateurs d'une suite « a and b or c », dans l'ordre, sous-suites directes comprises."""
        self.deja_comptes.add(id(noeud))
        operateurs: list[type[ast.boolop]] = []
        for rang, valeur in enumerate(noeud.values):
            if rang:
                operateurs.append(type(noeud.op))
            if isinstance(valeur, ast.BoolOp):
                operateurs.extend(self.aplatir(valeur))
        return operateurs

    def est_recursif(self, appele: ast.expr) -> bool:
        if isinstance(appele, ast.Name):
            return appele.id == self.nom and not self.methode
        return (
            self.methode
            and isinstance(appele, ast.Attribute)
            and appele.attr == self.nom
            and isinstance(appele.value, ast.Name)
            and appele.value.id in ("self", "cls")
        )


def _expressions(noeud: ast.stmt) -> Iterator[ast.expr]:
    for enfant in ast.iter_child_nodes(noeud):
        if isinstance(enfant, ast.expr):
            yield enfant
