"""Rôles de l'app."""

from socle.roles import Role, roles

ROLES = roles(valideur=Role("Valide les demandes", aussi=frozenset({"role:compta"})))
