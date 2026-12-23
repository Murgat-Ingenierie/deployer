"""Données écrites dans le code (S29), seuils [donnees] de seuils.toml : dans app/, une valeur
composée (liste, tuple, ensemble, dictionnaire, objet) qui porte trop de constantes, un texte trop
long ou plein de nombres, un gabarit qui porte trop de cellules ou de montants écrits.

Une valeur composée se compte entière, clés et imbrications comprises ; un nom de code (« montant »)
ne compte pas. app/acces.py n'est pas lu : S19 en fixe la forme, et un rôle peut avoir beaucoup de
personnes.
"""

import ast
import re
from collections.abc import Iterator
from dataclasses import replace
from html import unescape

from .analyse import Analyse
from .constats import Constat
from .messages import constat
from .regles_gabarits import BlocJinja, blocs_jinja, ligne_de, masquer_blocs

_COMPOSEES = (ast.List, ast.Tuple, ast.Set, ast.Dict)
_NOM_DE_CODE = re.compile(r"[a-z][a-z0-9_]*")  # champ, type, statut
_NOMBRE_SEPARE = re.compile(r"\d\s*[;,|}\]\t\n]")  # dans un texte : un CSV ou un JSON collé

# Jetons de JavaScript et des expressions Jinja ; groupe vide : un commentaire.
_JETON = re.compile(
    r"/\*.*?\*/|//[^\n]*|(\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`"
    r"|\d[\w.]*|[\w$]+|=>|\S)",
    re.DOTALL,
)
# Ce qui précède l'accolade d'un objet ; après autre chose, elle ouvre un bloc de code.
_AVANT_UN_OBJET = frozenset({"=", "(", "[", ",", ":", "?", "return", "default", "in"})

# {{ 1200 | montant }} : écrit en dur, malgré les accolades.
_ECRIT_EN_DUR = re.compile(
    r"""\{\{-?\s*(?:(-?\d[\d._]*)|"([^"\n]*)"|'([^'\n]*)')\s*(?:\|[^{}\n]*)?\}\}"""
)
# Texte d'une cellule, ou montant, pourcentage ou nombre seul (« Achats : 1 200 ») ailleurs.
_CELLULE = re.compile(
    r"<(?:td|dd|option)\b[^>]*>(.*?)(?=</?(?:td|th|dd|dt|option|tr|dl|select|table)\b)"
    r"|>([^<>]*\d\s*(?:[kM]?€(?:\s*(?:HT|TTC))?|%)\s*|(?:[^<>]*:)?\s*\d[\d\s.,]*)(?=<)",
    re.DOTALL | re.IGNORECASE,
)
_BALISE = re.compile(r"<[^>]*>")
_BLOC_MASQUE = "____"  # le plus court bloc Jinja, tel que masquer_blocs le rend


def regle_s29(analyse: Analyse) -> Iterator[Constat]:
    seuils = analyse.referentiel.seuils()
    valeurs, cellules = seuils("donnees", "valeurs"), seuils("donnees", "cellules")
    for chemin in analyse.metier("app/", ".py"):
        if chemin != "app/acces.py":
            arbre = analyse.arbre(chemin)
            yield from _valeurs(chemin, _composees(arbre), valeurs)
            yield from _textes(chemin, arbre, seuils("donnees", "texte"), valeurs)
    for chemin in analyse.metier("app/static/js/", ".js"):
        yield from _valeurs(chemin, _litteraux(analyse.texte(chemin)), valeurs)
    for chemin in analyse.metier("app/templates/", ".html"):
        brut = analyse.texte(chemin)
        blocs = blocs_jinja(brut)
        for bloc in blocs:
            if bloc.sorte != "{#":
                ligne = ligne_de(brut, bloc.debut)
                ecrites = ((ligne, nombre) for _, nombre in _litteraux(bloc.contenu))
                yield from _valeurs(chemin, ecrites, valeurs)
        lignes = _cellules_ecrites(brut)
        if len(lignes) > cellules:
            detail = (
                f"{len(lignes)} cellules (<td>, <dd>, <option>) ou montants écrits en dur > "
                f"{cellules:g} (un intitulé va dans <th> ou <dt>, un texte d'aide dans <p> ; mois "
                "et statuts viennent du service, par une boucle)."
            )
            yield constat("S29", chemin, lignes[0], detail)


def _valeurs(chemin: str, trouvees: Iterator[tuple[int, int]], seuil: float) -> Iterator[Constat]:
    for ligne, nombre in trouvees:
        if nombre > seuil:
            detail = f"{nombre} valeurs écrites dans une même liste ou un même tableau > {seuil:g}."
            yield constat("S29", chemin, ligne, detail)


def _composees(noeud: ast.AST) -> Iterator[tuple[int, int]]:
    """(ligne, constantes) des valeurs composées les plus extérieures d'un code Python."""
    for enfant in ast.iter_child_nodes(noeud):
        if isinstance(enfant, _COMPOSEES):
            yield enfant.lineno, _constantes(enfant)
        else:
            yield from _composees(enfant)


def _constantes(noeud: ast.AST) -> int:
    """Nombres et textes écrits dans une valeur ; ni les noms de code, ni un texte vide, ni une
    mesure (30 * mm), ni l'indice d'une lecture (styles["Normal"])."""
    match noeud:
        case ast.Constant(value=str(texte)):
            if not texte or _NOM_DE_CODE.fullmatch(texte):
                return 0
            return max(1, len(_NOMBRE_SEPARE.findall(texte)))
        case ast.Constant(value=valeur):
            return int(isinstance(valeur, int | float) and not isinstance(valeur, bool))
        case ast.Subscript(value=lue):
            return _constantes(lue)
        case ast.BinOp(op=ast.Mult()):
            return min(_constantes(noeud.left), _constantes(noeud.right))
    if isinstance(noeud, ast.JoinedStr) or _style_de_tableau(noeud):
        return 0
    return sum(map(_constantes, ast.iter_child_nodes(noeud)))


def _style_de_tableau(noeud: ast.AST) -> bool:
    """Commande d'un TableStyle de reportlab : ("GRID", (0, 0), (-1, -1), 0.5, GRIS)."""
    match noeud:
        case ast.Tuple(
            elts=[ast.Constant(value=str(nom)), ast.Tuple(elts=[_, _]), ast.Tuple(elts=[_, _]), *_]
        ):
            return nom.isupper()
    return False


def _textes(chemin: str, arbre: ast.Module, seuil: float, valeurs: float) -> Iterator[Constat]:
    noeuds = list(ast.walk(arbre))
    docstrings = {id(noeud.value) for noeud in noeuds if isinstance(noeud, ast.Expr)}
    for noeud in noeuds:
        if not isinstance(noeud, ast.Constant) or id(noeud) in docstrings:
            continue
        texte = noeud.value
        if isinstance(texte, str | bytes) and len(texte) > seuil:
            detail = f"Texte de {len(texte)} caractères écrit dans le code > {seuil:g}."
            yield constat("S29", chemin, noeud.lineno, detail)
        elif isinstance(texte, str) and (nombres := len(_NOMBRE_SEPARE.findall(texte))) > valeurs:
            detail = f"{nombres} nombres dans un même texte (CSV, JSON) > {valeurs:g}."
            yield constat("S29", chemin, noeud.lineno, detail)


def _litteraux(texte: str) -> Iterator[tuple[int, int]]:
    """(ligne, constantes) des valeurs composées les plus extérieures d'un JavaScript ou d'une
    expression Jinja, arguments d'un appel compris ; un bloc de code écrit dedans compte à part."""
    pile: list[list[int] | None] = []  # [position, constantes] ; None : bloc de code
    precedent = ""
    for trouve in _JETON.finditer(texte):
        jeton = trouve[1]
        if jeton is None:
            continue
        courante = pile[-1] if pile else None
        if jeton == "{" and precedent not in _AVANT_UN_OBJET:
            pile.append(None)
        elif jeton in ("(", "[", "{"):
            pile.append(courante or [trouve.start(), 0])
        elif jeton in (")", "]", "}") and pile:
            fermee = pile.pop()
            if fermee and (not pile or pile[-1] is not fermee):
                yield ligne_de(texte, fermee[0]), fermee[1]
        elif courante and _est_constante(jeton):
            courante[1] += 1
        precedent = jeton


def _est_constante(jeton: str) -> bool:
    if jeton[0] in {'"', "'", "`"}:
        return not _NOM_DE_CODE.fullmatch(jeton[1:-1])
    return jeton[0].isdigit()


def _cellules_ecrites(brut: str) -> list[int]:
    """Lignes des cellules au texte constant : ni vide, ni calculé, ni répété par une boucle."""
    texte = _ECRIT_EN_DUR.sub(r"\1\2\3", brut).replace("&nbsp;", " ").replace("&euro;", "€")
    blocs = blocs_jinja(texte)
    texte = masquer_blocs(texte, blocs, commentaires=True)
    texte = masquer_blocs(texte, _boucles_reunies(blocs), commentaires=False)
    return [
        ligne_de(texte, cellule.start())
        for cellule in _CELLULE.finditer(texte)
        if _BLOC_MASQUE not in (texte_ecrit := cellule[1] or cellule[2] or "")
        and unescape(_BALISE.sub("", texte_ecrit)).strip()
    ]


def _boucles_reunies(blocs: list[BlocJinja]) -> list[BlocJinja]:
    """Les blocs d'un gabarit, chaque {% for %} réuni à ce qu'il répète."""
    reunis: list[BlocJinja] = []
    ouvertes: list[int] = []  # début de chaque boucle ouverte
    for bloc in blocs:
        mot = bloc.contenu.split(maxsplit=1)[:1] if bloc.sorte == "{%" else []
        if mot == ["for"]:
            ouvertes.append(bloc.debut)
        debut = ouvertes.pop() if mot == ["endfor"] and ouvertes else bloc.debut
        if not ouvertes:
            reunis.append(replace(bloc, debut=debut))
    return reunis
