"""Rôles de l'app : un rôle se donne dans Keycloak, jamais dans le code."""

from socle.roles import Role, roles

ROLES = roles(
    valideur=Role(
        "Valide ou refuse les demandes de toutes les personnes",
        aussi=frozenset({"role:offline_access"}),
    )
)
