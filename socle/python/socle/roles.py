"""Rôles déclarés par l'app (app/acces.py), avec les personnes qui les ont, vérifiés dès l'import.

Keycloak ne dit que qui est connecté (son e-mail) : les rôles de l'app et ses administrateurs se
listent par e-mail dans app/acces.py, et changent comme le reste du code, par une mise en ligne.
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from socle.figer import figer

NOM_RESERVE = "admin"
_NOM = re.compile(r"[a-z][a-z0-9-]{1,30}")
# Même forme que l'e-mail lu dans X-Auth-Request-Email (socle.identite), en minuscules.
EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")
EMAIL_MAX = 254
FORME_EMAILS = 'en tuple : ("paul@exemple.fr",) pour une personne, virgule comprise'


@dataclass(frozen=True, slots=True)
class Role:
    description: str
    personnes: tuple[str, ...] = ()  # e-mails des personnes qui ont ce rôle


@dataclass(frozen=True, slots=True, eq=False)
class Roles(Mapping[str, Role]):
    """Rôles de l'app (nom → Role) et administrateurs de l'app ; e-mails en minuscules."""

    declares: Mapping[str, Role]
    admins: tuple[str, ...] = ()

    def __getitem__(self, nom: str) -> Role:
        return self.declares[nom]

    def __iter__(self) -> Iterator[str]:
        return iter(self.declares)

    def __len__(self) -> int:
        return len(self.declares)


def valider_nom(nom: str) -> None:
    if not _NOM.fullmatch(nom):
        raise ValueError(f"nom de rôle invalide : {nom!r} (attendu : [a-z][a-z0-9-]{{1,30}})")
    if nom == NOM_RESERVE:
        raise ValueError("le rôle « admin » est réservé à la plateforme")


def _emails(origine: str, valeur: object) -> tuple[str, ...]:
    """E-mails d'un rôle ou des admins : chacun valide et une seule fois, mis en minuscules."""
    if not isinstance(valeur, tuple):
        raise TypeError(f"{origine} : e-mails attendus {FORME_EMAILS}")
    emails: list[str] = []
    for brut in valeur:
        email = brut.strip().lower() if isinstance(brut, str) else ""
        if len(email) > EMAIL_MAX or not EMAIL.fullmatch(email):
            raise ValueError(f"{origine} : e-mail invalide {brut!r} (une adresse entière)")
        if email in emails:
            raise ValueError(f"{origine} : {email} écrit deux fois")
        emails.append(email)
    return tuple(emails)


def _valider_role(nom: str, role: object) -> Role:
    valider_nom(nom)
    if not isinstance(role, Role):
        raise TypeError(f"rôle {nom} : Role(...) attendu")
    description: object = role.description
    if not isinstance(description, str) or not description.strip():
        raise ValueError(f"rôle {nom} : la description est obligatoire")
    return Role(description, _emails(f"rôle {nom}", role.personnes))


def valider_roles(declares: Mapping[str, object], admins: object) -> Roles:
    """Rôles et admins vérifiés, e-mails en minuscules, dans un objet qui ne change plus."""
    valides = {nom: _valider_role(nom, role) for nom, role in declares.items()}
    return Roles(MappingProxyType(valides), _emails("admins", admins))


def roles(*, admins: tuple[str, ...] = (), **declares: Role) -> Roles:
    """Déclare les rôles de l'app et qui les a :
    ROLES = roles(admins=("marie@exemple.fr",), valideur=Role("Valide les demandes",
    personnes=("paul@exemple.fr",)))."""
    return valider_roles(declares, admins)


figer(__name__)
