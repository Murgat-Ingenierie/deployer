"""Orchestration : jeu de règles selon la stack du référentiel, exécution, tri des constats."""

from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from .analyse import Analyse, lister_fichiers, relativiser
from .constats import Constat, ErreurSocleCheck
from .couverture import regle_s25
from .manifeste import regle_s03
from .messages import CODES
from .referentiel import Referentiel
from .regles_echappatoires import regle_s04, regle_s06
from .regles_gabarits import regle_s15_fichiers, regles_gabarits
from .regles_migrations import regle_portee_des_migrations
from .regles_projet import regle_s22, regle_s24
from .regles_python import regle_s19, regles_app
from .regles_structure import regle_s01, regle_s02, regle_s05, regle_s21
from .regles_styles import regles_styles
from .regles_tailles import regle_s20, regle_s26

Regle = Callable[[Analyse], Iterable[Constat]]

# Chaque famille : codes qu'elle peut produire, fonction. Une famille ne tourne que si l'un de
# ses codes est demandé ; ses constats sont ensuite filtrés sur les codes demandés.
FAMILLES: tuple[tuple[frozenset[str], Regle], ...] = (
    (frozenset({"S01"}), regle_s01),
    (frozenset({"S02"}), regle_s02),
    (frozenset({"S03"}), regle_s03),
    (frozenset({"S04"}), regle_s04),
    (frozenset({"S05"}), regle_s05),
    (frozenset({"S06"}), regle_s06),
    (frozenset({"S10", "S11", "S12", "S13", "S14", "S15", "S17", "S18", "S23", "S27"}), regles_app),
    (frozenset({"S11"}), regle_portee_des_migrations),
    (frozenset({"S15"}), regle_s15_fichiers),
    (frozenset({"S13", "S16", "S17", "S18"}), regles_gabarits),
    (frozenset({"S13", "S18", "S28"}), regles_styles),
    (frozenset({"S19"}), regle_s19),
    (frozenset({"S20"}), regle_s20),
    (frozenset({"S21"}), regle_s21),
    (frozenset({"S22"}), regle_s22),
    (frozenset({"S24"}), regle_s24),
    (frozenset({"S26"}), regle_s26),
)

REGLES_PAR_STACK: dict[str, frozenset[str]] = {
    # S25 se lance par la commande « couverture » (il lui faut le rapport).
    "python": CODES - {"S25"},
    "amorce": frozenset({"S01", "S03", "S05"}),
}


def lire_regles(texte: str | None, stack: str) -> frozenset[str]:
    permises = REGLES_PAR_STACK[stack]
    if texte is None:
        return permises
    demandees = frozenset(code.strip().upper() for code in texte.split(",") if code.strip())
    inconnues = sorted(demandees - CODES)
    if inconnues or not demandees:
        raise ErreurSocleCheck(f"--regles : codes inconnus ou absents {inconnues}")
    hors_stack = sorted(demandees - permises)
    if hors_stack:
        raise ErreurSocleCheck(f"--regles : {hors_stack} ne s'applique pas à la stack « {stack} »")
    return demandees


def preparer(
    app: Path,
    referentiel: Referentiel,
    fichiers: Sequence[str] | None = None,
    depot: str | None = None,
) -> Analyse:
    if not app.is_dir():
        raise ErreurSocleCheck(f"dossier de l'app introuvable : {app}")
    if fichiers is None:
        cibles = tuple(lister_fichiers(app))
    else:
        cibles = tuple(sorted({relativiser(app, f) for f in fichiers}))
    return Analyse(app, referentiel, cibles, mode_fichiers=fichiers is not None, depot=depot)


def verifier(analyse: Analyse, regles: frozenset[str]) -> list[Constat]:
    constats: set[Constat] = set()
    deja: set[Regle] = set()
    for codes, regle in FAMILLES:
        if regle in deja or not codes & regles:
            continue
        deja.add(regle)
        constats.update(c for c in regle(analyse) if c.code in regles)
    return sorted(constats)


def couverture(analyse: Analyse, rapport: Path) -> list[Constat]:
    return sorted(set(regle_s25(analyse, rapport)))
