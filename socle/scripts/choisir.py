#!/usr/bin/env python3
"""Choisit la technique d'une app d'après son besoin, et pose son code de départ (§9).

Usage, dans le dossier de l'app (amorce/CLAUDE.md donne la ligne entière) :
    python3 scripts/choisir.py --app DIR --nom NOM [--sans-outils]

- Choix, d'après docs/cadrage.toml : Python dès un « oui » ou un doute ; Next.js si les cinq
  réponses sont « non » et si le socle sait le poser (poser_socle.STACKS), sinon Python, et la
  phrase le dit. La plateforme refait ce calcul avant chaque fusion (outillage/cadrage.py, C03).
- Avant de poser : les cinq réponses sont là, et les outils de la technique choisie aussi. Une fois
  le code posé, sa garde interdit à Claude d'en installer. --sans-outils : pose quand même.
- Dit la technique et sa raison en une phrase, pour la personne.

Codes de sortie : 0 posé, ou déjà là ; 1 quelque chose à régler d'abord, rien n'est posé ; 2 usage.
Bibliothèque standard seulement.
"""

import sys

if sys.version_info < (3, 11):  # avant tomllib : une phrase plutôt qu'une trace
    sys.exit("Rien n'est posé : il faut Python 3.11 ou plus sur cet ordinateur.")

import argparse
import shutil
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from poser_socle import STACKS, Refus, lire_stack_posee, poser  # noqa: E402

CADRAGE = "docs/cadrage.toml"
NOMS = {"python": "Python", "nextjs": "Next.js"}
OUTILS = {"python": ("make", "uv"), "nextjs": ("node", "npm")}  # en plus de python3, déjà là
REPONSES = ("oui", "non", "doute")
# Les cinq questions de docs/cadrage.toml, et ce qu'un « oui » demande à l'app.
BESOINS = {
    "calcul": "des calculs poussés",
    "fichiers": "des fichiers à lire ou des documents à produire",
    "automatique": "des actions sans clic",
    "liens": "un lien avec un autre logiciel, une machine ou l'annuaire",
    "volume": "de la place pour beaucoup de fiches ou de saisies en même temps",
}


@dataclass(frozen=True, slots=True)
class Choix:
    stack: str
    raison: str


def lire_cadrage(texte: str) -> dict[str, str]:
    """Réponse à chacune des cinq questions, « a-poser » si la question manque ; TOMLDecodeError si
    le fichier est illisible."""
    questions = tomllib.loads(texte).get("questions")
    questions = questions if isinstance(questions, dict) else {}
    blocs = {cle: questions.get(cle) for cle in BESOINS}
    return {
        cle: str(bloc.get("reponse")).strip().lower() if isinstance(bloc, dict) else "a-poser"
        for cle, bloc in blocs.items()
    }


def choisir(reponses: Mapping[str, str], disponibles: Sequence[str] = STACKS) -> Choix:
    """Tout ce qui n'est ni « oui » ni « non » compte comme un doute."""
    besoins = [
        ("" if reponse == "oui" else "peut-être ") + BESOINS[cle]
        for cle, reponse in reponses.items()
        if reponse != "non"
    ]
    if besoins:
        debut, fin = ", ".join(besoins[:-1]), besoins[-1]
        return Choix("python", f"il lui faut {debut + ' et ' if debut else ''}{fin}")
    if "nextjs" in disponibles:
        return Choix("nextjs", "elle est simple, et c'est ce qu'il y a de plus léger pour elle")
    attente = "Next.js suffirait, mais n'est pas encore disponible ; Python convient aussi"
    return Choix("python", attente)


def autre_technique(posee: str, choix: Choix) -> str:
    """Quoi faire d'une app dont le code de départ n'est pas celui que donnent ses réponses."""
    return (
        f"le code de départ posé est en {NOMS[posee]}, les réponses de {CADRAGE} donnent "
        f"{NOMS[choix.stack]} ({choix.raison}). Une réponse est fausse : corrige-la avec la "
        "personne. Elles sont justes : l'app se refait avec l'autre code de départ. Envoie ta "
        "branche ; la personne clique « Redonner accès » dans le tableau de bord, colle la ligne "
        "dans une session ouverte sur un dossier neuf, et y dit « l'app change de technique »."
    )


def demarrer(app: Path, nom: str, sans_outils: bool = False) -> str:
    """Choisit et pose ; rend ce que Claude doit lire. Refus : rien n'est posé."""
    try:
        reponses = lire_cadrage((app / CADRAGE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as erreur:
        raise Refus(f"{CADRAGE} absent ou illisible ({erreur})") from erreur
    if a_poser := [cle for cle, reponse in reponses.items() if reponse not in REPONSES]:
        raise Refus(
            f"{CADRAGE} attend « oui », « non » ou « doute » pour : {', '.join(a_poser)}. Demande "
            "à la personne ce que tu ne sais pas"
        )
    choix = choisir(reponses)
    posee = lire_stack_posee(app)
    if posee not in (None, choix.stack):
        raise Refus(autre_technique(posee, choix))
    absents = [outil for outil in OUTILS[choix.stack] if not shutil.which(outil)]
    if absents and not sans_outils:
        raise Refus(
            f"il manque sur cet ordinateur : {', '.join(absents)}. Installe-les maintenant, avec "
            "l'accord de la personne, puis relance ; impossible ici : ajoute --sans-outils"
        )
    poser(app, choix.stack, nom)
    return (
        f"À dire à la personne : « Ton app sera faite en {NOMS[choix.stack]} : {choix.raison}. »\n"
        "Code de départ posé ; CLAUDE.md est maintenant celui de l'app. Enregistre, envoie ta "
        "branche, puis fais ouvrir une nouvelle session dans ce dossier."
    )


def principal(arguments: list[str] | None = None) -> int:
    lecteur = argparse.ArgumentParser(description="Choisit la technique d'une app et la pose.")
    lecteur.add_argument("--app", type=Path, required=True, help="dossier du dépôt de l'app")
    lecteur.add_argument("--nom", required=True, help="nom de l'app (= nom du dépôt)")
    lecteur.add_argument(
        "--sans-outils", action="store_true", help="pose même s'il manque un outil, impossible ici"
    )
    options = lecteur.parse_args(arguments)
    try:
        print(demarrer(options.app, options.nom, options.sans_outils))
    except Refus as refus:
        print(f"Rien n'est posé : {refus}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
