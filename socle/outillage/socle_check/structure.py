"""Zones d'une app (structure.toml, ARCHITECTURE.md §7.2) : socle, métier ou refusé.

Sémantique des motifs : « ** » = n'importe quelle profondeur (au moins un segment en fin de motif),
« * » = un segment ou une partie de segment, « {x} » = expression de [motifs]. La zone socle
l'emporte sur la zone métier. Hors zone socle, un joker ne couvre jamais un nom qui commence par un
point : un fichier caché n'est admis en zone métier que s'il est écrit en toutes lettres
(« migrations/versions/.gitkeep »). Hors zone socle, un segment de [noms].reserves (comparé en
minuscules : CLAUDE.md, .claude…) est toujours refusé, quelle que soit la zone métier qui le couvre.
"""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePath

from .constats import ErreurSocleCheck

SOCLE = "socle"
METIER = "metier"
REFUSE = "refuse"
EXCLU_DU_MANIFESTE = ".squelette/manifeste.json"

_JOKER = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
_SEGMENT_TOUT = "[^/]+"
_SEGMENT_SANS_POINT = "(?!\\.)[^/]+"


@dataclass(frozen=True, slots=True)
class Motif:
    """Motif compilé segment par segment : un joker ne peut jamais franchir un « / »."""

    texte: str
    segments: tuple[re.Pattern[str] | None, ...]  # None : « ** »
    libre: re.Pattern[str]  # ce que « ** » accepte pour chaque segment

    def couvre(self, chemin: str) -> bool:
        return _accorder(self, 0, chemin.split("/"), 0)


def _accorder(motif: Motif, rang: int, segments: list[str], position: int) -> bool:
    if rang == len(motif.segments):
        return position == len(segments)
    courant = motif.segments[rang]
    if courant is not None:
        return (
            position < len(segments)
            and courant.fullmatch(segments[position]) is not None
            and _accorder(motif, rang + 1, segments, position + 1)
        )
    if rang == len(motif.segments) - 1:
        reste = segments[position:]
        return bool(reste) and all(motif.libre.fullmatch(s) for s in reste)
    for fin in range(position, len(segments) + 1):
        if fin > position and not motif.libre.fullmatch(segments[fin - 1]):
            return False
        if _accorder(motif, rang + 1, segments, fin):
            return True
    return False


@dataclass(frozen=True, slots=True)
class Structure:
    socle: tuple[Motif, ...]
    metier: tuple[Motif, ...]
    sensibles: tuple[Motif, ...]
    refuses: frozenset[str]
    suffixes_refuses: tuple[str, ...]
    regex_refusees: tuple[re.Pattern[str], ...]
    # Noms lus d'office par Claude Code (consignes, réglages) : refusés hors zone socle.
    reserves: frozenset[str] = frozenset()
    # Fichiers métier que les contrôles exigent (couches de lint-imports) : leur absence est un S01.
    requis: tuple[str, ...] = ()


def charger_structure(source: Path | str) -> Structure:
    """Lit structure.toml ; `source` est le fichier lui-même ou le dossier qui le contient."""
    chemin = Path(source)
    if chemin.is_dir():
        chemin = chemin / "structure.toml"
    try:
        donnees = tomllib.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        raise ErreurSocleCheck(f"structure illisible ({chemin}) : {erreur}") from erreur
    return lire_structure(donnees, origine=str(chemin))


def lire_structure(donnees: Mapping[str, object], *, origine: str = "structure.toml") -> Structure:
    if donnees.get("version") != 1:
        raise ErreurSocleCheck(f"{origine} : version 1 attendue")
    motifs = _table(donnees, "motifs", origine)
    zones = _table(donnees, "zones", origine)
    noms = _table(donnees, "noms", origine)
    jokers: dict[str, str] = {}
    for nom, valeur in motifs.items():
        if not isinstance(valeur, str) or not valeur:
            raise ErreurSocleCheck(f"{origine} : [motifs].{nom} doit être une expression")
        try:
            re.compile(valeur)
        except re.error as erreur:
            raise ErreurSocleCheck(f"{origine} : [motifs].{nom} invalide : {erreur}") from erreur
        jokers[nom] = valeur
    regex_refusees: list[re.Pattern[str]] = []
    for texte in _liste(noms, "regex_refusees", origine):
        try:
            regex_refusees.append(re.compile(texte))
        except re.error as erreur:
            raise ErreurSocleCheck(f"{origine} : regex refusée invalide : {texte}") from erreur
    return Structure(
        socle=_motifs(_liste(zones, "socle", origine), jokers, points=True, origine=origine),
        metier=_motifs(_liste(zones, "metier", origine), jokers, points=False, origine=origine),
        sensibles=_motifs(
            _liste(zones, "sensibles", origine), jokers, points=True, origine=origine
        ),
        refuses=frozenset(nom.lower() for nom in _liste(noms, "refuses", origine)),
        suffixes_refuses=tuple(s.lower() for s in _liste(noms, "suffixes_refuses", origine)),
        regex_refusees=tuple(regex_refusees),
        reserves=frozenset(nom.lower() for nom in _liste(noms, "reserves", origine)),
        requis=_requis(_liste(zones, "requis", origine), origine),
    )


def _requis(textes: list[str], origine: str) -> tuple[str, ...]:
    for texte in textes:
        if normaliser_chemin(texte) is None or any(c in texte for c in "*{}"):
            raise ErreurSocleCheck(f"{origine} : fichier requis invalide « {texte} »")
    return tuple(textes)


def normaliser_chemin(chemin: str | PurePath) -> str | None:
    """Chemin relatif à la racine de l'app, en « / » ; None s'il est absolu, vide ou ambigu."""
    texte = chemin.as_posix() if isinstance(chemin, PurePath) else str(chemin)
    while texte.startswith("./"):
        texte = texte[2:]
    if not texte or texte.startswith("/") or "\\" in texte or "\x00" in texte:
        return None
    segments = texte.split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        return None
    return texte


def classer(chemin: str | PurePath, structure: Structure) -> str:
    """Zone d'un chemin relatif à la racine de l'app : "socle", "metier" ou "refuse"."""
    texte = normaliser_chemin(chemin)
    if texte is None:
        return REFUSE
    if any(motif.couvre(texte) for motif in structure.socle):
        return SOCLE
    if any(segment.lower() in structure.reserves for segment in texte.split("/")):
        return REFUSE
    if any(motif.couvre(texte) for motif in structure.metier):
        return METIER
    return REFUSE


def est_sensible(chemin: str | PurePath, structure: Structure) -> bool:
    texte = normaliser_chemin(chemin)
    return texte is not None and any(motif.couvre(texte) for motif in structure.sensibles)


def _table(donnees: Mapping[str, object], cle: str, origine: str) -> Mapping[str, object]:
    valeur = donnees.get(cle, {})
    if not isinstance(valeur, dict):
        raise ErreurSocleCheck(f"{origine} : [{cle}] doit être une table")
    return valeur


def _liste(table: Mapping[str, object], cle: str, origine: str) -> list[str]:
    valeur = table.get(cle, [])
    if not isinstance(valeur, list) or not all(isinstance(v, str) and v for v in valeur):
        raise ErreurSocleCheck(f"{origine} : {cle} doit être une liste de chaînes non vides")
    return [str(v) for v in valeur]


def _motifs(
    textes: list[str], jokers: Mapping[str, str], *, points: bool, origine: str
) -> tuple[Motif, ...]:
    libre = re.compile(_SEGMENT_TOUT if points else _SEGMENT_SANS_POINT)
    motifs: list[Motif] = []
    for texte in textes:
        if normaliser_chemin(texte) is None:
            raise ErreurSocleCheck(f"{origine} : motif invalide « {texte} »")
        segments = tuple(
            None if segment == "**" else re.compile(_segment(segment, jokers, points, origine))
            for segment in texte.split("/")
        )
        motifs.append(Motif(texte, segments, libre))
    return tuple(motifs)


def _segment(segment: str, jokers: Mapping[str, str], points: bool, origine: str) -> str:
    if "**" in segment:
        raise ErreurSocleCheck(f"{origine} : « ** » doit occuper un segment entier ({segment})")
    morceaux: list[str] = [] if points or segment.startswith(".") else ["(?!\\.)"]
    position = 0
    while position < len(segment):
        joker = _JOKER.match(segment, position)
        if joker:
            nom = joker.group(1)
            if nom not in jokers:
                raise ErreurSocleCheck(f"{origine} : joker inconnu {{{nom}}}")
            morceaux.append(f"(?:{jokers[nom]})")
            position = joker.end()
        elif segment[position] == "*":
            morceaux.append("[^/]+" if segment == "*" else "[^/]*")
            position += 1
        elif segment[position] in "{}":
            raise ErreurSocleCheck(f"{origine} : accolade isolée dans « {segment} »")
        else:
            morceaux.append(re.escape(segment[position]))
            position += 1
    return "".join(morceaux)
