"""Choix de la stack de l'app à partir de docs/cadrage.toml (ARCHITECTURE.md §9).

Règle : Python dès un « oui », un « doute » ou une question non posée. Next.js seulement si les
5 réponses sont « non » ET si Next.js est disponible sur la plateforme (pas encore en v0.1).

Usage : python3 .amorce/choisir.py [--json | --proposer]
  --json      résultat en JSON (stack, raisons, réponses)
  --proposer  écrit docs/proposition.toml (stack, raisons, date) et dit la suite
Codes : 0 résultat donné ; 2 cadrage absent ou illisible, ou usage incorrect.
Bibliothèque standard seulement.
"""

import argparse
import datetime
import json
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CADRAGE = RACINE / "docs" / "cadrage.toml"
PROPOSITION = RACINE / "docs" / "proposition.toml"
DISPONIBLES = ("python",)
QUESTIONS = (
    ("calcul", "Calcul au-delà de totaux, moyennes, pourcentages ?"),
    ("fichiers", "Fichiers à importer ou documents à produire ?"),
    ("automatique", "Une action sans clic (rappel, envoi planifié) ?"),
    ("liens", "Lien avec un autre logiciel, une machine, l'annuaire ?"),
    ("volume", "Plus de ~100 000 fiches par an ou 30 saisies simultanées ?"),
)
REPONSES = ("oui", "non", "doute", "a-poser")
NOMS = {"python": "Python", "nextjs": "Next.js"}
SUITE = (
    "Suite : demande à un dev de poser le socle {nom} sur ce dépôt ; tes notes de docs/ sont "
    "gardées. Plus tard, un bouton « Valider » du tableau de la plateforme le fera."
)


@dataclass(frozen=True)
class Reponse:
    cle: str
    libelle: str
    valeur: str
    mots: str
    valide: bool


@dataclass(frozen=True)
class Choix:
    stack: str
    raisons: tuple[str, ...]
    reponses: tuple[Reponse, ...]


def lire_reponse(questions: dict[str, object], numero: int, cle: str, libelle: str) -> Reponse:
    bloc = questions.get(cle)
    bloc = bloc if isinstance(bloc, dict) else {}
    valeur = bloc.get("reponse", "a-poser")
    mots = bloc.get("mots", "")
    texte = valeur.strip().lower() if isinstance(valeur, str) else ""
    return Reponse(
        cle=cle,
        libelle=f"{numero}. {libelle}",
        valeur=texte if texte in REPONSES else str(valeur),
        mots=" ".join(mots.split()) if isinstance(mots, str) else "",
        valide=texte in REPONSES,
    )


def lire_cadrage(chemin: Path = CADRAGE) -> tuple[Reponse, ...]:
    """Réponses aux 5 questions ; OSError ou tomllib.TOMLDecodeError si illisible."""
    donnees = tomllib.loads(chemin.read_text(encoding="utf-8"))
    questions = donnees.get("questions")
    questions = questions if isinstance(questions, dict) else {}
    return tuple(
        lire_reponse(questions, numero, cle, libelle)
        for numero, (cle, libelle) in enumerate(QUESTIONS, start=1)
    )


def raison(reponse: Reponse) -> str | None:
    """Raison de choisir Python pour cette réponse, ou None si elle n'y pousse pas (« non »)."""
    mots = f" (« {reponse.mots} »)" if reponse.mots else ""
    if not reponse.valide:
        return (f"{reponse.libelle} Réponse « {reponse.valeur} » non reconnue, comptée comme un "
                f"doute{mots}.")
    if reponse.valeur == "oui":
        return f"{reponse.libelle} Oui{mots}."
    if reponse.valeur == "doute":
        return f"{reponse.libelle} Doute{mots} : dans le doute, Python couvre le besoin."
    if reponse.valeur == "a-poser":
        return f"{reponse.libelle} Pas encore posée : dans le doute, Python."
    return None


def choisir(reponses: tuple[Reponse, ...], disponibles: tuple[str, ...] = DISPONIBLES) -> Choix:
    raisons = tuple(texte for texte in map(raison, reponses) if texte is not None)
    if raisons:
        return Choix("python", raisons, reponses)
    if "nextjs" in disponibles:
        return Choix("nextjs", ("Les 5 réponses sont « non » : une app simple, Next.js suffit.",),
                     reponses)
    return Choix(
        "python",
        ("Les 5 réponses sont « non » : Next.js suffirait, mais il n'est pas encore disponible "
         "sur la plateforme ; Python convient aussi.",),
        reponses,
    )


def en_texte(choix: Choix) -> str:
    lignes = [f"Stack proposée : {NOMS[choix.stack]}", "Raisons :"]
    lignes += [f"- {texte}" for texte in choix.raisons]
    return "\n".join(lignes)


def en_json(choix: Choix) -> str:
    return json.dumps(
        {
            "stack": choix.stack,
            "raisons": list(choix.raisons),
            "reponses": {r.cle: {"reponse": r.valeur, "mots": r.mots} for r in choix.reponses},
        },
        ensure_ascii=False,
        indent=2,
    )


def chaine_toml(texte: str) -> str:
    """Chaîne TOML de base : les échappements de JSON sont valides en TOML, sauf DEL brut."""
    return json.dumps(texte, ensure_ascii=False).replace("\x7f", "\\u007f")


def ecrire_proposition(choix: Choix, jour: datetime.date, chemin: Path = PROPOSITION) -> None:
    raisons = ",\n".join(f"  {chaine_toml(texte)}" for texte in choix.raisons)
    chemin.write_text(
        "# Proposition écrite par « make proposer » (.amorce/choisir.py) : ne pas modifier.\n"
        f"stack = {chaine_toml(choix.stack)}\n"
        f"date = {jour.isoformat()}\n"
        f"raisons = [\n{raisons},\n]\n",
        encoding="utf-8",
    )


def principal(arguments: list[str]) -> int:
    lecteur = argparse.ArgumentParser(description="Choix de la stack depuis docs/cadrage.toml.")
    mode = lecteur.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="résultat en JSON")
    mode.add_argument("--proposer", action="store_true", help="écrit docs/proposition.toml")
    options = lecteur.parse_args(arguments)
    try:
        reponses = lire_cadrage()
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        print(f"docs/cadrage.toml absent ou illisible ({erreur}). Remplis-le d'abord : une "
              "section [questions.<nom>] par question, avec reponse et mots.", file=sys.stderr)
        return 2
    choix = choisir(reponses)
    if options.json:
        print(en_json(choix))
        return 0
    print(en_texte(choix))
    if options.proposer:
        ecrire_proposition(choix, datetime.date.today())
        print(f"\nProposition écrite dans docs/proposition.toml.\n"
              f"{SUITE.format(nom=NOMS[choix.stack])}")
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
