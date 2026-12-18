"""Rôles déclarés par l'app (app/acces.py), vérifiés dès l'import."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from socle.figer import figer

NOM_RESERVE = "admin"
_NOM = re.compile(r"[a-z][a-z0-9-]{1,30}")
_AUSSI = re.compile(r"role:[^\s,@]{1,195}")
_AUSSI_REFUSES = ("role:offline_access", "role:uma_authorization")
_PREFIXES_REFUSES = ("role:default-roles-", "role:account:")


@dataclass(frozen=True, slots=True)
class Role:
    description: str
    aussi: frozenset[str] = frozenset()


def valider_nom(nom: str) -> None:
    if not _NOM.fullmatch(nom):
        raise ValueError(f"nom de rôle invalide : {nom!r} (attendu : [a-z][a-z0-9-]{{1,30}})")
    if nom == NOM_RESERVE:
        raise ValueError("le rôle « admin » est réservé à la plateforme")


def _valider_aussi(nom: str, aussi: object) -> None:
    if not isinstance(aussi, frozenset):
        raise TypeError(f"rôle {nom} : « aussi » doit être un frozenset")
    for valeur in aussi:
        if not isinstance(valeur, str) or not _AUSSI.fullmatch(valeur):
            raise ValueError(f"rôle {nom} : « aussi » attend des « role:… », pas {valeur!r}")
        if valeur in _AUSSI_REFUSES or valeur.startswith(_PREFIXES_REFUSES):
            raise ValueError(f"rôle {nom} : {valeur} ne peut pas donner un rôle de l'app")


def _valider_role(nom: str, role: object) -> None:
    valider_nom(nom)
    if not isinstance(role, Role):
        raise TypeError(f"rôle {nom} : Role(...) attendu")
    description: object = role.description
    if not isinstance(description, str) or not description.strip():
        raise ValueError(f"rôle {nom} : la description est obligatoire")
    _valider_aussi(nom, role.aussi)


def valider_roles(declares: Mapping[str, object]) -> None:
    for nom, role in declares.items():
        _valider_role(nom, role)


def roles(**declares: Role) -> Mapping[str, Role]:
    """Déclare les rôles de l'app : ROLES = roles(valideur=Role("Valide les demandes"))."""
    valider_roles(declares)
    return MappingProxyType(dict(declares))


figer(__name__)
