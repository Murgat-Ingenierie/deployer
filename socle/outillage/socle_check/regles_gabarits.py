"""Gabarits Jinja de app/templates : S16, plus les motifs de S13, S17 et S18 qui s'y appliquent,
et S15 pour un fichier .html rangé hors de app/templates/.

Les blocs Jinja sont découpés par un petit lexeur (blocs_jinja), fidèle à celui de Jinja pour
ce qui délimite un bloc : chaînes sautées avec leurs échappements, fermeture « }} » ou « %} »
reconnue seulement hors parenthèses, crochets et accolades, {% raw %} lu comme du texte,
commentaires {# … #}. Le HTML est lu par html.parser après masquage de ces blocs (remplacés, à
longueur égale, par des « _ » : les numéros de ligne et la structure des balises restent justes).
socle_check n'emploie que la bibliothèque standard : jinja2 n'est pas importé.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from html.parser import HTMLParser

from .analyse import Analyse
from .constats import Constat
from .messages import constat
from .regles_code import ATTRIBUTS_REFUSES
from .structure import SOCLE

_BLOC_JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.DOTALL)
_CHAINE = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'", re.DOTALL)
# Lexeur : ouvertures de Jinja (délimiteurs par défaut de socle.vues, sans instruction de ligne),
# {% raw %} et sa fin, fermetures d'expression et d'instruction (avec les variantes -}} et +%}).
_OUVERTURE = re.compile(r"\{\{|\{%|\{#")
_RAW = re.compile(r"\{%[-+]?\s*raw\s*(?:-%\}|%\})")
_FIN_RAW = re.compile(r"\{%[-+]?\s*endraw\s*(?:\+%\}|-%\}|%\})")
_CHAINE_JINJA = re.compile(r"'[^'\\]*(?:\\.[^'\\]*)*'|\"[^\"\\]*(?:\\.[^\"\\]*)*\"", re.DOTALL)
_MOT_JINJA = re.compile(r"\w+")
_FERMETURES = {"{{": ("-}}", "}}"), "{%": ("+%}", "-%}", "%}")}
_JETON_JINJA = re.compile(
    r"'[^'\\]*(?:\\.[^'\\]*)*'|\"[^\"\\]*(?:\\.[^\"\\]*)*\"|\w+|==|!=|<=|>=|\*\*|//|\S",
    re.DOTALL,
)
_NOM_JINJA = re.compile(r"[^\W\d]\w*")
_MORCEAU = re.compile(r"\w+")
_JETON = re.compile(r"\d+(?:\.\d+)?|[A-Za-z_]\w*|\*\*|//|[-+*/%]|\S")

_SAFE = re.compile(r"\|\s*safe\b|\{%[-+]?\s*filter\s+safe\b", re.IGNORECASE)
_INSTRUCTION_INTERDITE = re.compile(r"\{%[-+]?\s*(autoescape|set)\b", re.IGNORECASE)
_FILTRES_CALCUL = (
    "sum|sort|groupby|map|select|reject|selectattr|rejectattr|min|max|unique|batch|slice"
)
_FILTRE_CALCUL = re.compile(rf"\|\s*({_FILTRES_CALCUL})\b|^\s*filter\s+({_FILTRES_CALCUL})\b")
# Lecture d'un attribut par son nom écrite dans le gabarit : « x._y », « x.__class__ »,
# « x|attr("…") », « x["_y"] », « x["\x5fy"] ». Un nom calculé à partir des données échappe à
# l'analyse : le bac à sable de Jinja (socle.vues) refuse alors tout attribut « _x ».
_NOM_PRIVE = re.compile(r"(?<![\w])_\w*")
_FILTRE_PAR_NOM = re.compile(r"\|\s*(attr)\b|^\s*filter\s+(attr)\b")
_ATTRIBUT = re.compile(r"\.\s*([A-Za-z_]\w*)")
_JAVASCRIPT = re.compile(r"java\s*script\s*:", re.IGNORECASE)
_HX_ON = re.compile(r"(?<![\w-])(?:data-)?hx-on", re.IGNORECASE)
_MOT_DE_PASSE = re.compile(r"type\s*=\s*[\"']?\s*password\b", re.IGNORECASE)
_SCRIPT_SRC = re.compile(r"<script\b([^>]*)>", re.IGNORECASE)
_SRC = re.compile(r"\bsrc\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
_EXTERNE = re.compile(r"^\s*(?:[a-z][a-z0-9+.-]*:|//)", re.IGNORECASE)
_PROPRIETE_PERSONNALISEE = re.compile(r"\s*--[A-Za-z0-9_-]+\s*:")
_MOTS_CLES = frozenset(
    {"and", "or", "not", "in", "is", "if", "else", "elif", "for", "return", "filter", "with"}
)
# Appels admis dans une expression, comme le bac à sable de socle.vues (_APPELS_DE_METHODE) :
# globales du socle, macros du gabarit (définies, ou importées par from … import ou import … as
# m), caller(), super(), blocs (self.bloc()), loop.cycle() et loop.changed(), et une courte liste
# de méthodes sûres (texte, dictionnaire, date, Decimal). Les filtres (x|f(…)) et les tests
# (x is t(…)) ne sont pas des appels de méthode.
GLOBALES_DU_SOCLE = frozenset({"statique", "range", "dict"})
_APPELS_DE_JINJA = frozenset({"caller", "super", "loop"})
# Méthodes admises sur un seul receveur, nommé tel quel : objet de boucle, blocs du gabarit.
_METHODES_DU_RECEVEUR = {"loop": frozenset({"cycle", "changed"}), "self": None}
METHODES_SURES = frozenset(
    {
        "lower", "upper", "strip", "title", "capitalize", "startswith", "endswith", "replace",
        "split", "join", "items", "keys", "values", "get", "strftime", "isoformat", "quantize",
    }
)
# Mots de Jinja suivis d'une parenthèse sans être un appel : opérateurs (« if (a or b) »,
# « not (x) »), où qu'ils soient ; mots d'une instruction ({% include (…) %}), en tête seulement.
_OPERATEURS_JINJA = frozenset({"and", "or", "not", "in", "if", "else", "elif", "for", "with"})
_INSTRUCTIONS_JINJA = frozenset({"include", "extends", "import", "from"})
_IDENTIFIANT_FINAL = re.compile(r"([A-Za-z_]\w*)\s*$")
_MOTIFS_TEXTE = (
    ("S13", re.compile(r"\.invalid|headlesschrome|testserver|exemple\.fr|webdriver", re.I)),
    ("S17", re.compile(r"grant_type", re.IGNORECASE)),
    ("S18", re.compile(r"set-cookie|access-control-|document\s*\.\s*cookie", re.IGNORECASE)),
)
_VIDES = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
        "source", "track", "wbr",
    }
)
_FERMETURES_IMPLICITES = {
    "li": {"li"}, "td": {"td", "th"}, "th": {"td", "th"}, "tr": {"tr", "td", "th"},
    "option": {"option"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"},
}


def masquer(texte: str, motif: re.Pattern[str] = _BLOC_JINJA, remplacement: str = "_") -> str:
    """Remplace chaque correspondance à longueur égale, en gardant les retours à la ligne."""
    return motif.sub(lambda m: re.sub(r"[^\n]", remplacement, m.group()), texte)


@dataclass(frozen=True, slots=True)
class BlocJinja:
    debut: int  # position de « {{ », « {% » ou « {# »
    fin: int  # position qui suit la fermeture
    sorte: str  # « {{ », « {% » ou « {# »
    contenu: str  # entre ouverture et fermeture, sans les « - » et « + » de contrôle des blancs
    ferme: bool = True  # False : fermeture introuvable (Jinja refuserait le gabarit)


def blocs_jinja(texte: str) -> list[BlocJinja]:
    """Blocs Jinja du gabarit, dans l'ordre, découpés comme le fait Jinja (voir le module)."""
    blocs: list[BlocJinja] = []
    position = 0
    while (ouverture := _OUVERTURE.search(texte, position)) is not None:
        debut, sorte = ouverture.start(), ouverture.group()
        raw = _RAW.match(texte, debut)
        if raw is not None:
            fin_raw = _FIN_RAW.search(texte, raw.end())
            if fin_raw is None:
                blocs.append(BlocJinja(debut, len(texte), "{%", "raw", ferme=False))
                return blocs
            blocs.append(BlocJinja(debut, raw.end(), "{%", "raw"))
            blocs.append(BlocJinja(fin_raw.start(), fin_raw.end(), "{%", "endraw"))
            position = fin_raw.end()
            continue
        interieur = ouverture.end()
        if texte[interieur : interieur + 1] in ("-", "+"):
            interieur += 1
        if sorte == "{#":
            fin = texte.find("#}", interieur)
            if fin < 0:
                blocs.append(BlocJinja(debut, len(texte), sorte, texte[interieur:], ferme=False))
                return blocs
            blocs.append(BlocJinja(debut, fin + 2, sorte, texte[interieur:fin]))
            position = fin + 2
            continue
        fermeture = _fermeture(texte, interieur, _FERMETURES[sorte])
        if fermeture is None:
            blocs.append(BlocJinja(debut, len(texte), sorte, texte[interieur:], ferme=False))
            return blocs
        blocs.append(BlocJinja(debut, fermeture[1], sorte, texte[interieur : fermeture[0]]))
        position = fermeture[1]
    return blocs


def _fermeture(texte: str, position: int, fermetures: tuple[str, ...]) -> tuple[int, int] | None:
    """(début, fin) de la fermeture du bloc ouvert avant position, ou None. Comme Jinja : jeton
    par jeton, chaînes sautées, fermeture admise seulement quand (, [ et { sont refermés."""
    profondeur = 0
    while position < len(texte):
        caractere = texte[position]
        if caractere.isspace():
            position += 1
            continue
        if profondeur == 0:
            fermeture = next((f for f in fermetures if texte.startswith(f, position)), None)
            if fermeture is not None:
                return position, position + len(fermeture)
        if caractere in "'\"":
            chaine = _CHAINE_JINJA.match(texte, position)
            if chaine is None:
                return None  # chaîne non fermée
            position = chaine.end()
            continue
        mot = _MOT_JINJA.match(texte, position)
        if mot is not None:
            position = mot.end()
            continue
        if caractere in "([{":
            profondeur += 1
        elif caractere in ")]}":
            profondeur = max(profondeur - 1, 0)
        position += 1
    return None


def masquer_blocs(texte: str, blocs: list[BlocJinja], *, commentaires: bool) -> str:
    """Remplace, à longueur égale et en gardant les retours à la ligne, les commentaires par des
    blancs (commentaires=True) ou les autres blocs par des « _ »."""
    morceaux: list[str] = []
    position = 0
    for bloc in blocs:
        if (bloc.sorte == "{#") != commentaires:
            continue
        morceaux.append(texte[position : bloc.debut])
        remplacement = " " if commentaires else "_"
        morceaux.append(re.sub(r"[^\n]", remplacement, texte[bloc.debut : bloc.fin]))
        position = bloc.fin
    morceaux.append(texte[position:])
    return "".join(morceaux)


def ligne_de(texte: str, position: int) -> int:
    return texte.count("\n", 0, position) + 1


def regle_s15_fichiers(analyse: Analyse) -> Iterator[Constat]:
    for chemin in analyse.fichiers():
        if analyse.zone(chemin) == SOCLE or chemin.startswith("app/templates/"):
            continue
        if chemin.lower().endswith((".html", ".htm")):
            yield constat("S15", chemin, 0, f"Fichier HTML hors de app/templates/ : « {chemin} ».")


def regles_gabarits(analyse: Analyse) -> Iterator[Constat]:
    """S16, et S13, S17, S18 sur les gabarits."""
    profondeur_max = int(analyse.referentiel.seuils()("vues", "profondeur_html"))
    for chemin in analyse.metier("app/templates/", ".html"):
        brut = analyse.texte(chemin)
        blocs = blocs_jinja(brut)
        sans_commentaires = masquer_blocs(brut, blocs, commentaires=True)
        yield from _jinja(chemin, sans_commentaires, [b for b in blocs if b.sorte != "{#"])
        yield from _html(chemin, sans_commentaires, profondeur_max, blocs)
        for code, motif in _MOTIFS_TEXTE:
            for trouve in motif.finditer(sans_commentaires):
                ligne = ligne_de(sans_commentaires, trouve.start())
                detail = f"« {trouve.group()} » interdit dans un gabarit."
                yield constat(code, chemin, ligne, detail)


def _jinja(chemin: str, texte: str, blocs: list[BlocJinja]) -> Iterator[Constat]:
    macros, modules = _macros(blocs)
    for trouve in _SAFE.finditer(texte):
        yield constat("S16", chemin, ligne_de(texte, trouve.start()), "Filtre « safe » interdit.")
    for trouve in _INSTRUCTION_INTERDITE.finditer(texte):
        mot = trouve.group(1).lower()
        yield constat("S16", chemin, ligne_de(texte, trouve.start()), f"« {{% {mot} » interdit.")
    for bloc in blocs:
        contenu = bloc.contenu
        ligne = ligne_de(texte, bloc.debut)
        if not bloc.ferme:
            detail = (
                f"Bloc « {bloc.sorte} » sans fermeture (ou chaîne non fermée) : ferme chaque "
                "chaîne et chaque bloc, « }} » pour « {{ », « %} » pour « {% »."
            )
            yield constat("S16", chemin, ligne, detail)
        if bloc.sorte == "{%":
            premier = _JETON_JINJA.match(contenu.lstrip())
            if premier is not None and premier.group().lower() in {"set", "autoescape"}:
                detail = f"« {{% {premier.group().lower()} » interdit."
                yield constat("S16", chemin, ligne, detail)
            yield from _liaisons_refusees(chemin, ligne, contenu, macros | modules)
        sans_chaines = _CHAINE.sub(" __chaine__ ", contenu)
        filtre = _FILTRE_CALCUL.search(sans_chaines)
        if filtre:
            nom = filtre.group(1) or filtre.group(2)
            detail = f"Filtre de calcul « {nom} » : calcule dans le service."
            yield constat("S16", chemin, ligne, detail)
        operateur = _operateur(sans_chaines)
        if operateur:
            detail = f"Opérateur « {operateur} » : calcule dans le service."
            yield constat("S16", chemin, ligne, detail)
        yield from _lecture_par_nom(chemin, ligne, contenu)
        instruction = bloc.sorte == "{%"  # {% … %} plutôt que {{ … }}
        yield from _appels(chemin, ligne, contenu, (macros, modules), instruction=instruction)


def _jetons(contenu: str) -> list[str]:
    return _JETON_JINJA.findall(contenu)


def _macros(blocs: list[BlocJinja]) -> tuple[frozenset[str], frozenset[str]]:
    """Macros que le gabarit définit ou importe, et noms des gabarits importés (import … as m)."""
    macros: set[str] = set()
    modules: set[str] = set()
    for bloc in blocs:
        if bloc.sorte != "{%":
            continue
        jetons = _jetons(bloc.contenu)
        if len(jetons) >= 2 and jetons[0] == "macro":
            macros.add(jetons[1])
        elif jetons[:1] == ["import"]:
            modules.update(_apres_as(jetons))
        elif jetons[:1] == ["from"]:
            macros.update(_noms_importes(jetons))
    return frozenset(macros), frozenset(modules)


def _apres_as(jetons: list[str]) -> list[str]:
    return [jetons[i + 1] for i, j in enumerate(jetons[:-1]) if j == "as"][-1:]


def _noms_importes(jetons: list[str]) -> list[str]:
    """{% from "x" import a as b, c with context %} → b, c."""
    if "import" not in jetons:
        return []
    noms: list[str] = []
    element: list[str] = []
    for jeton in [*jetons[jetons.index("import") + 1 :], ","]:
        if jeton in {",", "with", "without"}:
            if element:
                noms.append(element[-1])
            element = []
            if jeton != ",":
                break
        else:
            element.append(jeton)
    return [n for n in noms if _NOM_JINJA.fullmatch(n)]


# Noms qu'un gabarit appelle sans contrôle : jamais reliés à une autre valeur (cible de for ou de
# with, paramètre de macro ou de call, alias d'import), sinon {% for range in [moi.a_le_role] %}
# ferait de range(…) un appel de méthode.
NOMS_APPELABLES = GLOBALES_DU_SOCLE | _APPELS_DE_JINJA | frozenset({"self"})


def _liaisons_refusees(
    chemin: str, ligne: int, contenu: str, macros_et_modules: frozenset[str]
) -> Iterator[Constat]:
    jetons = _jetons(contenu)
    if not jetons:
        return
    mot = jetons[0]
    lies: list[str] = []
    refuses = NOMS_APPELABLES | macros_et_modules
    if mot == "for":
        fin = jetons.index("in") if "in" in jetons else len(jetons)
        lies = [j for j in jetons[1:fin] if _NOM_JINJA.fullmatch(j)]
    elif mot == "with":
        lies = [
            jetons[i - 1]
            for i, j in enumerate(jetons)
            if j == "=" and i > 1 and _NOM_JINJA.fullmatch(jetons[i - 1])
        ]
    elif mot in {"macro", "call"}:
        lies = _parametres(jetons)
    elif mot in {"import", "from"}:
        lies = _apres_as(jetons) if mot == "import" else _noms_importes(jetons)
        refuses = NOMS_APPELABLES
    for nom in lies:
        if nom in refuses:
            detail = (
                f"« {nom} » relié dans « {{% {mot} … %}} » : ce nom s'appelle sans contrôle "
                f"(globale du socle, nom de Jinja, macro ou gabarit importé) ; choisis un autre "
                f"nom. Noms réservés : {', '.join(sorted(NOMS_APPELABLES))} et les macros."
            )
            yield constat("S16", chemin, ligne, detail)


def _parametres(jetons: list[str]) -> list[str]:
    """Paramètres de {% macro m(a, b=1) %} ou de {% call(a) m() %} : noms au premier niveau de
    la première parenthèse, suivis de « , », « ) » ou « = »."""
    if "(" not in jetons:
        return []
    debut = jetons.index("(")
    if jetons[0] == "call" and debut != 1:
        return []
    noms: list[str] = []
    profondeur = 0
    for i in range(debut, len(jetons)):
        jeton = jetons[i]
        if jeton in "([{":
            profondeur += 1
        elif jeton in ")]}":
            profondeur -= 1
            if profondeur == 0:
                break
        suivant = jetons[i + 1] if i + 1 < len(jetons) else ""
        if profondeur == 1 and _NOM_JINJA.fullmatch(jeton) and suivant in {",", ")", "="}:
            precedent = jetons[i - 1]
            if precedent in {"(", ","}:
                noms.append(jeton)
    return noms


def _appels(
    chemin: str,
    ligne: int,
    contenu: str,
    importes: tuple[frozenset[str], frozenset[str]],
    *,
    instruction: bool,
) -> Iterator[Constat]:
    """Chaque appel d'une expression : filtre, test, macro, globale du socle ou méthode sûre ;
    tout autre appel (méthode d'un objet passé au gabarit, appel d'une expression) est refusé."""
    sans_chaines = _CHAINE.sub(" 0 ", contenu)
    for position, caractere in enumerate(sans_chaines):
        if caractere != "(":
            continue
        avant = sans_chaines[:position].rstrip()
        refus = _appel_refuse(avant, *importes, instruction=instruction)
        if refus is not None:
            detail = (
                f"Appel « {refus}(…) » refusé dans un gabarit : seuls les filtres, les tests, les "
                "macros du gabarit, caller(), super(), self.bloc(), loop.cycle(…), "
                "loop.changed(…), statique(…), range(…), dict(…) et les méthodes "
                f"{', '.join(sorted(METHODES_SURES))} s'appellent. Le service passe la valeur "
                "prête (un booléen plutôt que moi.a_le_role(…), un texte plutôt qu'un export)."
            )
            yield constat("S16", chemin, ligne, detail)


def _appel_refuse(
    avant: str, macros: frozenset[str], modules: frozenset[str], *, instruction: bool
) -> str | None:
    """Ce qui précède une parenthèse ouvrante → nom de l'appel refusé, ou None (appel admis ou
    simple parenthèse)."""
    if avant.endswith((")", "]")):
        return "(expression)"
    trouve = _IDENTIFIANT_FINAL.search(avant)
    if trouve is None:
        return None  # parenthèse de regroupement
    nom = trouve.group(1)
    precedent = avant[: trouve.start()].rstrip()
    if precedent.endswith("|"):
        return None  # filtre
    mot_precedent = _IDENTIFIANT_FINAL.search(precedent)
    if mot_precedent is not None and mot_precedent.group(1) in {"is", "not", "macro", "filter"}:
        if mot_precedent.group(1) != "not" or re.search(r"\bis\s+not\s*$", precedent):
            return None  # test (is t(…), is not t(…)), définition de macro, bloc filter
    if precedent.endswith("."):
        if nom in METHODES_SURES:
            return None
        objet = precedent[:-1].rstrip()
        receveur = _IDENTIFIANT_FINAL.search(objet)
        if receveur is not None and not objet[: receveur.start()].rstrip().endswith((".", "]")):
            nom_receveur = receveur.group(1)
            if nom_receveur in modules:
                return None  # macro d'un gabarit importé : m.macro(…)
            if nom_receveur in _METHODES_DU_RECEVEUR:
                admises = _METHODES_DU_RECEVEUR[nom_receveur]
                if admises is None or nom in admises:
                    return None  # self.bloc(), loop.cycle(…), loop.changed(…)
        return f".{nom}"
    en_tete = instruction and not precedent.strip()
    if nom in _OPERATEURS_JINJA or (en_tete and nom in _INSTRUCTIONS_JINJA | {"call"}):
        return None  # parenthèse après un mot de Jinja ; {% call(x) macro(…) %}
    if nom in GLOBALES_DU_SOCLE or nom in _APPELS_DE_JINJA or nom in macros:
        return None
    return nom


def _lecture_par_nom(chemin: str, ligne: int, contenu: str) -> Iterator[Constat]:
    """Même règle qu'en Python : aucun membre « _x » ni nom « __x__ », sous aucune syntaxe."""
    sans_chaines = _CHAINE.sub(" 0 ", contenu)
    prive = _NOM_PRIVE.search(sans_chaines)
    if prive:
        detail = (
            f"« {prive.group()} » interdit dans un gabarit : membre privé ou introspection ; "
            "le service passe la valeur prête."
        )
        yield constat("S16", chemin, ligne, detail)
    filtre = _FILTRE_PAR_NOM.search(sans_chaines)
    if filtre:
        nom = filtre.group(1) or filtre.group(2)
        detail = (
            f"Filtre « {nom} » interdit : il lit un attribut par son nom ; le service passe la "
            "valeur prête."
        )
        yield constat("S16", chemin, ligne, detail)
    for attribut in _ATTRIBUT.finditer(sans_chaines):
        if attribut.group(1) in ATTRIBUTS_REFUSES:
            detail = (
                f"« .{attribut.group(1)} » interdit dans un gabarit (introspection, fichier ou "
                "texte évalué) : le service passe la valeur prête."
            )
            yield constat("S16", chemin, ligne, detail)
    for attribut in _ATTRIBUT.finditer(sans_chaines):
        if attribut.group(1).startswith("to_") and attribut.group(1) not in ATTRIBUTS_REFUSES:
            detail = (
                f"« .{attribut.group(1)} » interdit dans un gabarit (conversion ou export d'un "
                "objet) : le service passe la valeur prête."
            )
            yield constat("S16", chemin, ligne, detail)
    for chaine in _CHAINE.finditer(contenu):
        texte = chaine.group()[1:-1]
        # Un texte pointé (attribute="a.b") se lit morceau par morceau, comme le fait Jinja.
        morceaux = [m for m in texte.split(".") if _MORCEAU.fullmatch(m)]
        refuse = next(
            (m for m in morceaux if m in ATTRIBUTS_REFUSES or m.startswith(("_", "to_"))), None
        )
        if texte in ATTRIBUTS_REFUSES or refuse is not None:
            detail = (
                f"Texte « {chaine.group()} » interdit dans une expression : x[\"…\"] ou "
                f"attribute=\"…\" lit l'attribut « {refuse or texte} » (introspection, fichier, "
                "conversion ou membre privé)."
            )
            yield constat("S16", chemin, ligne, detail)
        if texte.startswith("_") or "__" in texte or "\\" in texte:
            detail = (
                f"Texte « {chaine.group()} » interdit dans une expression : un nom « _x », "
                "« __x__ » ou une séquence d'échappement lirait l'intérieur d'un objet."
            )
            yield constat("S16", chemin, ligne, detail)


def _operateur(expression: str) -> str | None:
    """Premier opérateur arithmétique binaire d'une expression Jinja (chaînes déjà retirées)."""
    precedent: str | None = None
    jetons: list[str] = _JETON.findall(expression)
    for jeton in jetons:
        if jeton in ("*", "/", "//", "%", "**"):
            return jeton
        if jeton in ("+", "-") and precedent is not None and _est_operande(precedent):
            return jeton
        precedent = jeton
    return None


def _est_operande(jeton: str) -> bool:
    if jeton in (")", "]"):
        return True
    return (jeton[0].isalnum() or jeton[0] == "_") and jeton not in _MOTS_CLES


def _html(
    chemin: str, texte: str, profondeur_max: int, blocs: list[BlocJinja]
) -> Iterator[Constat]:
    for trouve in _JAVASCRIPT.finditer(texte):
        yield constat("S16", chemin, ligne_de(texte, trouve.start()), "« javascript: » interdit.")
    for trouve in _HX_ON.finditer(texte):
        ligne = ligne_de(texte, trouve.start())
        yield constat("S16", chemin, ligne, "Attribut « hx-on » interdit.")
    for trouve in _MOT_DE_PASSE.finditer(texte):
        ligne = ligne_de(texte, trouve.start())
        yield constat("S16", chemin, ligne, "Champ type=\"password\" interdit : connexion maison.")
    for trouve in _SCRIPT_SRC.finditer(texte):
        source = _SRC.search(trouve.group(1))
        valeur = source.group(1).strip("\"'") if source else ""
        if _EXTERNE.match(valeur) or "//" in valeur:
            ligne = ligne_de(texte, trouve.start())
            detail = "Script externe interdit : sers-le depuis app/static/js/."
            yield constat("S16", chemin, ligne, detail)
    lecteur = _Lecteur(profondeur_max)
    lecteur.feed(masquer_blocs(texte, blocs, commentaires=False))
    lecteur.close()
    for ligne, detail in lecteur.constats:
        yield constat("S16", chemin, ligne, detail)


class _Lecteur(HTMLParser):
    def __init__(self, profondeur_max: int) -> None:
        super().__init__(convert_charrefs=True)
        self.profondeur_max = profondeur_max
        self.pile: list[str] = []
        self.dans: str | None = None  # « script » ou « style » ouvert
        self.trop_profond = False
        self.constats: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._attributs(tag, attrs)
        if tag in _VIDES:
            return
        fermes = _FERMETURES_IMPLICITES.get(tag)
        if fermes and self.pile and self.pile[-1] in fermes:
            self.pile.pop()
        self.pile.append(tag)
        if len(self.pile) > self.profondeur_max and not self.trop_profond:
            self.trop_profond = True
            self.constats.append(
                (self.getpos()[0], f"Profondeur HTML {len(self.pile)} > {self.profondeur_max}.")
            )
        if tag in ("script", "style"):
            self.dans = tag
        if tag == "style":
            detail = "Élément <style> interdit : CSS dans app/static/css/."
            self.constats.append((self.getpos()[0], detail))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._attributs(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self.dans = None
        if tag in self.pile:
            while self.pile and self.pile.pop() != tag:
                pass

    def handle_data(self, data: str) -> None:
        if self.dans == "script" and data.strip():
            detail = "Script en ligne interdit : mets-le dans app/static/js/."
            self.constats.append((self.getpos()[0], detail))

    def _attributs(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ligne = self.getpos()[0]
        for nom, valeur in attrs:
            if nom.startswith("on"):
                self.constats.append((ligne, f"Attribut « {nom} » interdit sur <{tag}>."))
            elif nom == "style" and valeur is not None:
                declarations = [d for d in valeur.split(";") if d.strip()]
                if any(not _PROPRIETE_PERSONNALISEE.match(d) for d in declarations):
                    self.constats.append(
                        (ligne, "Attribut style= limité aux propriétés personnalisées (--x: …).")
                    )
