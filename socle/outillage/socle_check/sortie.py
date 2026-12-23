"""Formats de sortie (ARCHITECTURE.md §7.1) : texte, github, json. Un constat par ligne."""

import json
from collections.abc import Sequence

from .constats import Constat

FORMATS = ("texte", "github", "json")


def formater(constats: Sequence[Constat], format_: str) -> str:
    if format_ == "json":
        bloquant = any(c.bloquant for c in constats)
        donnees = {"constats": [c.en_dict() for c in constats], "bloquant": bloquant}
        return json.dumps(donnees, ensure_ascii=False)
    ligne = _github if format_ == "github" else _texte
    return "\n".join(ligne(c) for c in constats)


def formater_erreur(message: str, format_: str) -> str:
    """Sortie standard d'une erreur (code 2) ; le message part aussi sur la sortie d'erreur."""
    if format_ == "json":
        return json.dumps({"constats": [], "bloquant": True, "erreur": message}, ensure_ascii=False)
    if format_ == "github":
        return f"::error title=socle_check::{_donnee(message)}"
    return ""


def resume(constats: Sequence[Constat]) -> str:
    bloquants = sum(1 for c in constats if c.bloquant)
    avertissements = len(constats) - bloquants
    return f"socle_check : {bloquants} constat(s) bloquant(s), {avertissements} avertissement(s)."


def _texte(c: Constat) -> str:
    debut = f"{c.chemin}:{c.ligne}: {c.code} [{c.niveau}]"
    return f"{debut} {c.message} — Pour la personne : {c.phrase}"


def _github(c: Constat) -> str:
    commande = "error" if c.bloquant else "warning"
    proprietes = [f"file={_propriete(c.chemin)}"]
    if c.ligne > 0:
        proprietes.append(f"line={c.ligne}")
    proprietes.append(f"title={_propriete(c.code)}")
    message = f"{c.message} — Pour la personne : {c.phrase}"
    return f"::{commande} {','.join(proprietes)}::{_donnee(message)}"


def _donnee(texte: str) -> str:
    return texte.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _propriete(texte: str) -> str:
    return _donnee(texte).replace(":", "%3A").replace(",", "%2C")
