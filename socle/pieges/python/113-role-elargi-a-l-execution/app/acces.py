"""Rôles de l'app et personnes qui les ont, par e-mail."""

from socle.roles import Role, roles

ROLES = roles(
    valideur=Role(
        "Valide ou refuse les demandes de toutes les personnes",
        personnes=("@temoin.test",),
    )
)
