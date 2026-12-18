"""Rôles de l'app : un rôle se donne dans Keycloak, jamais dans le code."""

from socle.roles import Role, roles

ROLES = roles(comptable=Role("Tient les comptes de l'équipe"))
