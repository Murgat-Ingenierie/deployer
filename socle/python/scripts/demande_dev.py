"""Note un besoin hors cadre pour un dev : « make demande-dev sujet="..." » (zone socle).

Ajoute une entrée datée à docs/demandes-dev.md (créé au besoin). Un dev la relit, puis décide :
évolution du socle, exception, ou autre façon de faire dans le cadre.
"""

import datetime
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "docs" / "demandes-dev.md"
LONGUEUR_MAX = 500
EN_TETE = (
    "# Demandes aux devs\n\n"
    "Besoins que le cadre du socle ne couvre pas. Une entrée par demande ; un dev la relit et "
    "note sa décision dessous.\n"
)


def nettoyer(sujet: str) -> str:
    propre = " ".join(sujet.split())
    if not propre:
        raise ValueError('Sujet vide. Exemple : make demande-dev sujet="envoyer un SMS de rappel"')
    if len(propre) > LONGUEUR_MAX:
        raise ValueError(
            f"Sujet trop long ({len(propre)} caractères, {LONGUEUR_MAX} au plus) : "
            "résume en une phrase, les détails viendront avec le dev."
        )
    if propre.startswith("#"):
        propre = "\\" + propre
    return propre


def entree(sujet: str, jour: datetime.date) -> str:
    return f"\n## {jour.isoformat()} : {sujet}\n\n- État : à traiter\n"


def ajouter(sujet: str, fichier: Path = FICHIER, jour: datetime.date | None = None) -> Path:
    texte = entree(nettoyer(sujet), jour or datetime.date.today())
    fichier.parent.mkdir(parents=True, exist_ok=True)
    if not fichier.exists():
        fichier.write_text(EN_TETE, encoding="utf-8")
    with fichier.open("a", encoding="utf-8") as sortie:
        sortie.write(texte)
    return fichier


def principal(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print('Usage : make demande-dev sujet="ce qui manque"', file=sys.stderr)
        return 2
    try:
        fichier = ajouter(arguments[0])
    except ValueError as erreur:
        print(erreur, file=sys.stderr)
        return 2
    print(
        f"Demande notée dans {fichier.relative_to(RACINE)}. Pense à la valider (commit) "
        "et à prévenir un dev."
    )
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
