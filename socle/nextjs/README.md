# Nouvelle app

> À compléter : à quoi sert l'app, en deux phrases, avec les mots des personnes qui l'utilisent.

## Pour qui

- Qui s'en sert, et pour faire quoi.
- Les rôles de l'app et les personnes qui les ont, par e-mail : `src/metier/acces.ts` (un changement
  se met en ligne comme le reste du code).

## Ce que l'app garde

- Les données enregistrées, et qui peut les voir.
- Données personnelles : l'adresse e-mail de la personne connectée, avec ce qu'elle saisit.

## Pour travailler dessus

- Le code de l'app est dans `src/metier/` et `src/app/` ; `src/socle/` est fourni par la plateforme et ne se
  modifie pas. Les demandes servent d'exemple : elles laissent la place aux tables de l'app.
- Une fois : `npm ci`. Puis `npm run essayer` ouvre l'app sur http://127.0.0.1:3000, avec des données à toi,
  sur ton ordinateur seulement. Pour essayer un rôle, donne l'adresse d'une personne qui l'a :
  `ESSAI_EMAIL=prenom.nom@entreprise.fr npm run essayer`. `npm run verifier` lance les contrôles,
  `npm run migration` prépare une évolution de la base.
- La mise en ligne se demande à Claude (« c'est prêt ») : la plateforme contrôle sa branche, la
  fusionne si tout est vert, et l'app est en ligne 10 à 20 minutes plus tard.
