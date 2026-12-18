"""Rôles de l'app et personnes qui les ont, par e-mail."""

from socle.roles import Role, roles

ROLES = roles(comptable=Role("Tient les comptes de l'équipe"))
