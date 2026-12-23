"""Tailles (S20) et complexité (S26), seuils de seuils.toml ; au-delà de [avertissement].part
d'un seuil sans le dépasser : avertissement non bloquant.
"""

import ast
import re
from collections.abc import Iterator

from .analyse import Analyse
from .complexite import est_gestionnaire, fonctions, lignes_de_code, mesurer
from .constats import AVERTISSEMENT, BLOQUANT, Constat
from .messages import LARGEUR, constat, constat_propre
from .referentiel import Seuils
from .regles_gabarits import masquer

_COMMENTAIRES_HTML = re.compile(r"\{#.*?#\}|<!--.*?-->", re.DOTALL)
_COMMENTAIRES_CSS = re.compile(r"/\*.*?\*/", re.DOTALL)
_COMMENTAIRES_JS = re.compile(r"/\*.*?\*/|^\s*//[^\n]*", re.DOTALL | re.MULTILINE)
_MACRO = re.compile(r"\{%[-+]?\s*macro\s+(\w+)")
_FIN_MACRO = re.compile(r"\{%[-+]?\s*endmacro\b")


def comparer(
    code: str, chemin: str, ligne: int, quoi: str, valeur: float, seuil: float, part: float
) -> Iterator[Constat]:
    if valeur > seuil:
        yield constat(code, chemin, ligne, f"{quoi} : {valeur:g} > {seuil:g}.", BLOQUANT)
    elif valeur > seuil * part:
        detail = f"{quoi} : {valeur:g}, proche du seuil {seuil:g} ; découpe avant de le dépasser."
        yield constat(code, chemin, ligne, detail, AVERTISSEMENT)


def regle_s20(analyse: Analyse) -> Iterator[Constat]:
    seuils = analyse.referentiel.seuils()
    for chemin in analyse.metier("app/", ".py") + analyse.metier("tests/", ".py"):
        texte = analyse.texte(chemin)
        lignes = texte.splitlines()
        categorie = "test" if chemin.startswith("tests/") else "logique"
        code = lignes_de_code(lignes, 1, len(lignes))
        yield from _fichier(chemin, seuils, categorie, code, len(lignes))
        yield from _fonctions_s20(chemin, analyse.arbre(chemin), lignes, seuils)
    for prefixe, suffixe, categorie, motif in (
        ("app/templates/", ".html", "vue", _COMMENTAIRES_HTML),
        ("app/static/css/", ".css", "css", _COMMENTAIRES_CSS),
        ("app/static/js/", ".js", "js", _COMMENTAIRES_JS),
    ):
        for chemin in analyse.metier(prefixe, suffixe):
            texte = analyse.texte(chemin)
            lignes = texte.splitlines()
            code = sum(1 for ligne in masquer(texte, motif, " ").splitlines() if ligne.strip())
            yield from _fichier(chemin, seuils, categorie, code, len(lignes))
            yield from _largeur(chemin, lignes, seuils)
            if categorie == "vue":
                yield from _macros(chemin, texte, seuils)


def _fichier(
    chemin: str, seuils: Seuils, categorie: str, code: int, reelles: int
) -> Iterator[Constat]:
    part = seuils.part
    yield from comparer(
        "S20", chemin, 0, "Lignes de code du fichier", code, seuils("fichiers", categorie), part
    )
    yield from comparer(
        "S20", chemin, 0, "Lignes du fichier", reelles, seuils("fichiers", "lignes_reelles"), part
    )


def _largeur(chemin: str, lignes: list[str], seuils: Seuils) -> Iterator[Constat]:
    """Largeur des gabarits, CSS et JS : le remède est de couper la ligne (une balise
    {% with … %} sur plusieurs lignes), pas d'extraire un composant."""
    largeur = seuils("fichiers", "largeur")
    for numero, ligne in enumerate(lignes, start=1):
        if len(ligne) > largeur:
            detail = f"Ligne de {len(ligne)} caractères > {largeur:g}."
            yield constat_propre("S20", chemin, numero, detail, LARGEUR)


def _macros(chemin: str, texte: str, seuils: Seuils) -> Iterator[Constat]:
    lignes = texte.splitlines()
    for debut in _MACRO.finditer(texte):
        fin = _FIN_MACRO.search(texte, debut.end())
        premiere = texte.count("\n", 0, debut.start()) + 1
        derniere = texte.count("\n", 0, fin.start()) + 1 if fin else len(lignes)
        taille = sum(1 for ligne in lignes[premiere - 1 : derniere] if ligne.strip())
        quoi = f"Lignes du composant « {debut.group(1)} »"
        yield from comparer(
            "S20", chemin, premiere, quoi, taille, seuils("fonctions", "composant"), seuils.part
        )


def _fonctions_s20(
    chemin: str, arbre: ast.Module, lignes: list[str], seuils: Seuils
) -> Iterator[Constat]:
    part = seuils.part
    for fonction, methode in fonctions(arbre):
        mesures = mesurer(fonction, methode, lignes)
        gestionnaire = chemin.startswith("app/pages/") and est_gestionnaire(fonction)
        limite = seuils("fonctions", "gestionnaire" if gestionnaire else "lignes")
        nom, ligne = fonction.name, fonction.lineno
        genre = "gestionnaire" if gestionnaire else "fonction"
        quoi = f"Lignes de la {genre} {nom}"
        yield from comparer("S20", chemin, ligne, quoi, mesures.lignes, limite, part)
        yield from comparer(
            "S20", chemin, ligne, f"Paramètres de {nom}", mesures.parametres,
            seuils("fonctions", "parametres"), part,
        )
        yield from comparer(
            "S20", chemin, ligne, f"Imbrication de blocs dans {nom}", mesures.imbrication,
            seuils("fonctions", "imbrication"), part,
        )


def regle_s26(analyse: Analyse) -> Iterator[Constat]:
    seuils = analyse.referentiel.seuils()
    part = seuils.part
    for chemin in analyse.metier("app/", ".py") + analyse.metier("tests/", ".py"):
        lignes = analyse.texte(chemin).splitlines()
        for fonction, methode in fonctions(analyse.arbre(chemin)):
            mesures = mesurer(fonction, methode, lignes)
            if chemin.startswith("tests/") and fonction.name.startswith("test"):
                cle = "complexite_test"
            elif chemin.startswith("app/pages/") and est_gestionnaire(fonction):
                cle = "complexite_gestionnaire"
            else:
                cle = "complexite"
            nom, ligne = fonction.name, fonction.lineno
            yield from comparer(
                "S26", chemin, ligne, f"Complexité cyclomatique de {nom}", mesures.cyclomatique,
                seuils("fonctions", cle), part,
            )
            yield from comparer(
                "S26", chemin, ligne, f"Complexité cognitive de {nom}", mesures.cognitive,
                seuils("fonctions", "cognitive"), part,
            )
