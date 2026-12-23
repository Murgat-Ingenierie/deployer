"""Interface en ligne de commande (ARCHITECTURE.md §7.1).

Codes de sortie : 0 aucun constat bloquant ; 1 au moins un bloquant ; 2 erreur d'usage ou interne
(référentiel absent, fichier illisible, Python invalide, exception) : jamais 0 dans ce cas.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from .analyse import relativiser
from .constats import Constat, ErreurSocleCheck
from .controle import couverture, lire_regles, preparer, verifier
from .referentiel import charger_referentiel
from .sortie import FORMATS, formater, formater_erreur, resume
from .structure import REFUSE, charger_structure, classer

SUCCES, BLOQUANT, ERREUR = 0, 1, 2


class _Analyseur(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ErreurSocleCheck(f"usage : {message}")


def principal(arguments: Sequence[str] | None = None) -> int:
    format_ = _format_demande(sys.argv[1:] if arguments is None else arguments)
    try:
        options = _analyseur().parse_args(arguments)
        format_ = getattr(options, "format", format_)
        return int(options.commande(options))
    except ErreurSocleCheck as erreur:
        return _echec(str(erreur), format_)
    except Exception as erreur:  # erreur interne : jamais 0
        return _echec(f"erreur interne : {type(erreur).__name__} : {erreur}", format_)


def _echec(message: str, format_: str) -> int:
    print(f"socle_check : {message}", file=sys.stderr)
    sortie = formater_erreur(message, format_)
    if sortie:
        print(sortie)
    return ERREUR


def _format_demande(arguments: Sequence[str]) -> str:
    """Format visé, lu avant l'analyse complète pour signaler aussi une erreur d'usage."""
    for rang, argument in enumerate(arguments):
        if argument == "--format" and rang + 1 < len(arguments):
            return arguments[rang + 1] if arguments[rang + 1] in FORMATS else "texte"
        if argument.startswith("--format="):
            valeur = argument.split("=", 1)[1]
            return valeur if valeur in FORMATS else "texte"
    return "texte"


def _analyseur() -> argparse.ArgumentParser:
    analyseur = _Analyseur(prog="socle_check", description="Contrôleur du socle des apps.")
    commandes = analyseur.add_subparsers(
        dest="nom_commande", required=True, parser_class=_Analyseur
    )

    verif = commandes.add_parser("verifier", help="vérifie l'app (ou les fichiers donnés)")
    _communs(verif)
    verif.add_argument(
        "--fichiers", nargs="+", metavar="F",
        help="fichiers à vérifier (absolus, ou relatifs à l'app) au lieu de toute l'app",
    )
    verif.add_argument("--regles", metavar="S10,S11", help="codes à vérifier (défaut : tous)")
    verif.add_argument("--depot", metavar="NOM", help="nom du dépôt (= « nom » de deploy.json)")
    verif.set_defaults(commande=_verifier)

    couv = commandes.add_parser("couverture", help="vérifie la couverture des tests (S25)")
    _communs(couv)
    couv.add_argument("--rapport", type=Path, required=True, help="rapport « coverage json »")
    couv.set_defaults(commande=_couverture)

    zone = commandes.add_parser("zone", help="affiche la zone d'un chemin : socle, metier, refuse")
    zone.add_argument("--referentiel", type=Path, required=True)
    zone.add_argument("--chemin", required=True, help="chemin relatif à la racine de l'app")
    zone.add_argument("--app", type=Path, help="racine de l'app, pour un chemin absolu")
    zone.set_defaults(commande=_zone)

    manifeste = commandes.add_parser("manifeste", help="alias de « verifier --regles S03 »")
    _communs(manifeste)
    manifeste.set_defaults(commande=_manifeste)
    return analyseur


def _communs(analyseur: argparse.ArgumentParser) -> None:
    analyseur.add_argument("--referentiel", type=Path, required=True, help="dossier du référentiel")
    analyseur.add_argument("--app", type=Path, required=True, help="racine de l'app")
    analyseur.add_argument("--format", choices=FORMATS, default="texte")


def _verifier(options: argparse.Namespace) -> int:
    referentiel = charger_referentiel(options.referentiel)
    regles = lire_regles(options.regles, referentiel.stack)
    analyse = preparer(options.app, referentiel, options.fichiers, options.depot)
    return _publier(verifier(analyse, regles), options.format)


def _manifeste(options: argparse.Namespace) -> int:
    referentiel = charger_referentiel(options.referentiel)
    analyse = preparer(options.app, referentiel)
    return _publier(verifier(analyse, frozenset({"S03"})), options.format)


def _couverture(options: argparse.Namespace) -> int:
    referentiel = charger_referentiel(options.referentiel)
    if referentiel.stack != "python":
        raise ErreurSocleCheck(f"couverture : sans objet pour la stack « {referentiel.stack} »")
    analyse = preparer(options.app, referentiel)
    return _publier(couverture(analyse, options.rapport), options.format)


def _zone(options: argparse.Namespace) -> int:
    structure = charger_structure(options.referentiel)
    chemin = options.chemin
    if options.app is not None:
        try:
            chemin = relativiser(options.app, chemin)
        except ErreurSocleCheck:
            print(REFUSE)
            return SUCCES
    print(classer(chemin, structure))
    return SUCCES


def _publier(constats: list[Constat], format_: str) -> int:
    texte = formater(constats, format_)
    if texte:
        print(texte)
    print(resume(constats), file=sys.stderr)
    return BLOQUANT if any(c.bloquant for c in constats) else SUCCES
