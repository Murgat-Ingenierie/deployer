---
paths:
  - "tests/**"
---

# Tests

- `node:test` et `node:assert/strict`, rien d'autre. Les tests de `tests/socle/` valent pour toute app et ne se
  modifient pas.
- Un service se teste sur la vraie base : `const paul = moi('paul', 'valideur')` (de `../socle/personnes.ts`),
  `ecriture(paul, (base) => creerDemande(base, …))`, puis `lecture(paul)` (de `#socle/base`). Une personne par
  test qui compte des fiches : la base est la même pour tous.
- Une page se teste comme dans un navigateur : `await connecte('marie', 'valideur').ouvrir('/demandes')`,
  `await connecte('marie').envoyer('/demandes/nouvelle', { titre: '…' })` remplit le premier formulaire de la
  page et rend `{ statut, texte, url }` (303 quand l'action mène ailleurs).
- À tester : chaque règle, chaque refus, le rôle qui manque (403), la fiche d'une autre personne (404).
  Chaque fichier de `services/` et `depots/` est couvert à 80 % des lignes et 70 % des branches.
- `tests/donnees.ts` crée une fiche fictive par table et par appel : `marque` dans chaque texte d'une table
  privée, jamais dans une table commune. Une table oubliée est signalée.
