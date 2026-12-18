# Nouvelle app

> À compléter : à quoi sert l'app, en deux phrases, avec les mots des personnes qui l'utilisent.

## Pour qui

- Qui s'en sert, et pour faire quoi.
- Les rôles de l'app et les personnes qui les ont, par e-mail : `app/acces.py` (un changement
  passe par une PR, comme le reste du code).

## Ce que l'app garde

- Les données enregistrées, et qui peut les voir.
- Données personnelles : l'adresse e-mail de la personne connectée, avec ce qu'elle saisit.

## Pour travailler dessus

- Le code métier est dans `app/` ; le dossier `socle/` est fourni par la plateforme et ne se modifie pas.
- `make verifier` lance les contrôles, `make page nom=…` ajoute une page, `make migration message="…"`
  prépare une évolution de la base.
- La mise en ligne passe par une demande de fusion : la plateforme la contrôle ; une fois verte
  et fusionnée, l'app est en ligne quelques minutes plus tard.
