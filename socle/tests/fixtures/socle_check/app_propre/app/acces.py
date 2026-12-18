"""Rôles de l'app et personnes qui les ont, par e-mail."""

from socle.roles import Role, roles

ROLES = roles(
    admins=("marie@entreprise.test",),
    valideur=Role("Valide les demandes", personnes=("paul@entreprise.test",)),
)
