"""CSS et JavaScript métier (app/static/css, app/static/js) : S28, et les motifs de S13 et S18
qui s'appliquent au JavaScript.

Imbrication d'un sélecteur = profondeur de la règle CSS imbriquée qui le contient + nombre de
sélecteurs composés de son sélecteur le plus long (« .a .b » = 2) ; un composé qui commence par
« & » désigne l'élément parent et ne compte pas. Les règles @media, @supports… ne comptent pas.
"""

import re
from collections.abc import Iterator

from .analyse import Analyse
from .constats import Constat
from .messages import constat
from .regles_gabarits import ligne_de, masquer

IMBRICATION_MAX = 2
DELAI_MIN_MS = 60000

_COMMENTAIRE_CSS = re.compile(r"/\*.*?\*/", re.DOTALL)
_CHAINE = re.compile(r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'")
_IMPORTANT = re.compile(r"!\s*important\b", re.IGNORECASE)
_ID = re.compile(r"#[A-Za-z_\\-]")
_COMBINATEUR = re.compile(r"\s*[>+~]\s*|\s+")
_ENTRE_CROCHETS = re.compile(r"\[[^\]]*\]")

_JS_INTERDITS = tuple(
    (nom, re.compile(motif))
    for nom, motif in (
        ("eval", r"\beval\s*\("),
        ("new Function", r"\bnew\s+Function\b|\bFunction\s*\("),
        ("innerHTML", r"\binnerHTML\b"),
        ("outerHTML", r"\bouterHTML\b"),
        ("insertAdjacentHTML", r"\binsertAdjacentHTML\b"),
        ("document.write", r"\bdocument\s*\.\s*write"),
        ("fetch vers une URL absolue", r"\bfetch\s*\(\s*[`'\"]\s*(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//)"),
        ("localStorage", r"\blocalStorage\b"),
        ("sessionStorage", r"\bsessionStorage\b"),
        ("setTimeout avec du code en texte", r"\bset(?:Timeout|Interval)\s*\(\s*[`'\"]"),
    )
)
_JS_AUTRES = (
    ("S13", re.compile(
        r"navigator\s*\.\s*(?:webdriver|userAgent)|headlesschrome|\.invalid|testserver"
        r"|exemple\.fr|user-?agent",
        re.IGNORECASE,
    )),
    ("S18", re.compile(r"document\s*\.\s*cookie|set-cookie|access-control-", re.IGNORECASE)),
)
_SET_INTERVAL = re.compile(r"\bsetInterval\s*\(")


def regles_styles(analyse: Analyse) -> Iterator[Constat]:
    for chemin in analyse.metier("app/static/css/", ".css"):
        yield from _css(chemin, analyse.texte(chemin))
    for chemin in analyse.metier("app/static/js/", ".js"):
        yield from _js(chemin, analyse.texte(chemin))


def _css(chemin: str, brut: str) -> Iterator[Constat]:
    texte = masquer(brut, _COMMENTAIRE_CSS, " ")
    for trouve in _IMPORTANT.finditer(texte):
        yield constat("S28", chemin, ligne_de(texte, trouve.start()), "« !important » interdit.")
    texte = masquer(texte, _CHAINE, "_")
    pile: list[int] = []  # imbrication portée par chaque bloc ouvert
    debut = 0
    for position, caractere in enumerate(texte):
        if caractere in ";}":
            if caractere == "}" and pile:
                pile.pop()
            debut = position + 1
        elif caractere == "{":
            brut_prelude = texte[debut:position]
            prelude = brut_prelude.strip()
            parent = pile[-1] if pile else 0
            ligne = ligne_de(texte, debut + len(brut_prelude) - len(brut_prelude.lstrip()))
            if not prelude or prelude.startswith("@"):
                pile.append(parent)
            else:
                niveau = parent + _composes(prelude)
                pile.append(niveau)
                if _ID.search(_ENTRE_CROCHETS.sub("", prelude)):
                    detail = f"Sélecteur d'identifiant « {prelude} » interdit."
                    yield constat("S28", chemin, ligne, detail)
                if niveau > IMBRICATION_MAX:
                    limite = f"{niveau} > {IMBRICATION_MAX}"
                    detail = f"Imbrication de sélecteurs {limite} : « {prelude} »."
                    yield constat("S28", chemin, ligne, detail)
            debut = position + 1


def _composes(prelude: str) -> int:
    """Nombre de sélecteurs composés du sélecteur le plus long de la liste (hors « & »)."""
    simplifie = _ENTRE_CROCHETS.sub("[]", _sans_parentheses(prelude))
    maximum = 0
    for selecteur in simplifie.split(","):
        composes = [c for c in _COMBINATEUR.split(selecteur.strip()) if c]
        maximum = max(maximum, sum(1 for c in composes if not c.startswith("&")))
    return maximum


def _sans_parentheses(texte: str) -> str:
    resultat: list[str] = []
    profondeur = 0
    for caractere in texte:
        if caractere == "(":
            profondeur += 1
        elif caractere == ")":
            profondeur = max(profondeur - 1, 0)
        elif profondeur == 0:
            resultat.append(caractere)
    return "".join(resultat)


def _js(chemin: str, texte: str) -> Iterator[Constat]:
    for nom, motif in _JS_INTERDITS:
        for trouve in motif.finditer(texte):
            ligne = ligne_de(texte, trouve.start())
            yield constat("S28", chemin, ligne, f"JavaScript : « {nom} » interdit.")
    for trouve in _SET_INTERVAL.finditer(texte):
        arguments = _arguments(texte, trouve.end())
        delai = arguments[1].strip().replace("_", "") if len(arguments) >= 2 else ""
        if not (delai.isdigit() and int(delai) >= DELAI_MIN_MS):
            ligne = ligne_de(texte, trouve.start())
            detail = f"setInterval : délai littéral d'au moins {DELAI_MIN_MS} ms exigé."
            yield constat("S28", chemin, ligne, detail)
    for code, motif in _JS_AUTRES:
        for trouve in motif.finditer(texte):
            ligne = ligne_de(texte, trouve.start())
            yield constat(code, chemin, ligne, f"JavaScript : « {trouve.group()} » interdit.")


def _arguments(texte: str, debut: int) -> list[str]:
    """Arguments de premier niveau d'un appel dont la parenthèse ouvrante précède `debut`."""
    arguments: list[str] = []
    courant: list[str] = []
    profondeur = 0
    guillemet: str | None = None
    position = debut
    while position < len(texte):
        caractere = texte[position]
        if guillemet:
            if caractere == "\\":
                courant.append(texte[position : position + 2])
                position += 2
                continue
            if caractere == guillemet:
                guillemet = None
        elif caractere in "'\"`":
            guillemet = caractere
        elif caractere in "([{":
            profondeur += 1
        elif caractere in ")]}":
            if profondeur == 0:
                break
            profondeur -= 1
        elif caractere == "," and profondeur == 0:
            arguments.append("".join(courant))
            courant = []
            position += 1
            continue
        courant.append(caractere)
        position += 1
    arguments.append("".join(courant))
    return arguments
