"""Rôles de l'app et personnes qui les ont, par e-mail : un changement passe par une PR."""

from socle.roles import Role, roles

ROLES = roles(
    admins=("direction@temoin.test",),
    valideur=Role(
        "Valide ou refuse les demandes de toutes les personnes",
        personnes=("chef@temoin.test",),
    ),
    compta=Role(
        "Voit et exporte les demandes de toutes les personnes, sans les valider",
        personnes=("compta@temoin.test", "chef@temoin.test"),
    ),
)
