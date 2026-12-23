"""Résumé des contrôles en échec, prêt à mettre dans le rapport de la plateforme (ARCHITECTURE §8.4).

controler.sh l'appelle quand SOCLE_RESUME désigne un fichier : pour chaque contrôle en échec, il
y ajoute une section Markdown avec la fin de la sortie du contrôle. Le deployer met ce fichier
dans le rapport de la branche controles/<sujet> ; le Claude de l'app le lit
(git show origin/controles/<sujet>:rapport.md), corrige et repousse.

Usage :
    python3 resume.py --resume FICHIER --etape ETAPE --controle NOM [--journal FICHIER]
                      [--message TEXTE]

La sortie d'un contrôle peut citer l'app (code, noms de tests, journaux) : elle est traitée comme
une donnée. Caractères de contrôle et séquences ANSI retirés, lignes et longueur bornées, texte
placé dans un bloc de code dont la clôture est plus longue que toute suite d'accents graves du
texte (le texte ne peut ni fermer le bloc, ni faire un lien, ni mentionner quelqu'un). Le nom du
contrôle et le message viennent de controler.sh, jamais de l'app.
Bibliothèque standard seulement. Codes : 0 section ajoutée ; 2 erreur d'usage.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

LIGNES_MAX = 60
LARGEUR_MAX = 800
CARACTERES_MAX = 8000
LECTURE_MAX = 4 * 1024 * 1024  # seule la fin d'une très longue sortie est lue
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-_]")
CONTROLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")
ACCENTS = re.compile(r"`+")


def nettoyer(texte: str) -> str:
    """Texte affichable : sans séquence ANSI ni caractère de contrôle ou d'inversion."""
    texte = ANSI.sub("", texte.replace("\r\n", "\n").replace("\r", "\n"))
    return CONTROLE.sub("", texte.replace("\t", "    "))


def une_ligne(texte: str) -> str:
    return " ".join(nettoyer(texte).split())[:LARGEUR_MAX]


def extrait(texte: str) -> str:
    """Les dernières lignes non vides, chacune bornée, l'ensemble borné (la fin gardée)."""
    lignes = [ligne.rstrip() for ligne in nettoyer(texte).split("\n") if ligne.strip()]
    lignes = [
        ligne if len(ligne) <= LARGEUR_MAX else ligne[: LARGEUR_MAX - 1] + "…"
        for ligne in lignes[-LIGNES_MAX:]
    ]
    resultat = "\n".join(lignes)
    if len(resultat) > CARACTERES_MAX:
        resultat = "…" + resultat[-(CARACTERES_MAX - 1) :]
    return resultat


def bloc(texte: str) -> str:
    """Bloc de code que le texte ne peut pas fermer."""
    plus_longue = max((len(suite) for suite in ACCENTS.findall(texte)), default=0)
    cloture = "`" * max(3, plus_longue + 1)
    return f"{cloture}text\n{texte}\n{cloture}\n"


def lire_fin(chemin: Path) -> str:
    with chemin.open("rb") as fichier:
        fichier.seek(0, 2)
        taille = fichier.tell()
        fichier.seek(max(0, taille - LECTURE_MAX))
        return fichier.read().decode("utf-8", errors="replace")


def section(etape: str, controle: str, journal: str | None, message: str | None) -> str:
    etape, controle = une_ligne(etape), une_ligne(controle)
    if controle == f"Étape {etape}":  # bilan de l'étape (controler.sh)
        controle = "bilan"
    parties = [f"### Étape {etape} : {controle}\n"]
    if message:
        parties.append(f"\n{une_ligne(message)}\n")
    if journal and journal.strip():
        parties.append("\nFin de la sortie du contrôle :\n\n" + bloc(extrait(journal)))
    return "".join(parties) + "\n"


def principal(arguments: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(description="Ajoute un contrôle en échec au résumé.")
    analyseur.add_argument("--resume", type=Path, required=True)
    analyseur.add_argument("--etape", required=True)
    analyseur.add_argument("--controle", required=True)
    analyseur.add_argument("--journal", type=Path)
    analyseur.add_argument("--message")
    options = analyseur.parse_args(arguments)
    journal = None
    if options.journal is not None and options.journal.is_file():
        journal = lire_fin(options.journal)
    texte = section(options.etape, options.controle, journal, options.message)
    with options.resume.open("a", encoding="utf-8") as resume:
        resume.write(texte)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
