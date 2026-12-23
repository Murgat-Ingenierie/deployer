# Témoin Next.js : demandes de dépense

App témoin du socle, jamais mise en ligne : une app complète et conforme, qui doit passer tous les
contrôles. La CI du socle l'assemble (code de départ, puis ce dossier par-dessus), et les pièges
(`pieges/nextjs/`) y mettent leurs défauts.

- Chacun saisit ses demandes et leurs lignes (`tablePrivee`, liées : effacer une demande efface ses lignes),
  et les rattache à un budget commun (`tableCommune`).
- `valideur` voit tout et décide ; `compta` voit tout et a une synthèse ; `acheteur` tient les budgets et ne
  voit que ses demandes. Les personnes sont dans `src/metier/acces.ts`.
- Il exerce ce que le code de départ n'a pas : lien entre tables, page et action réservées à un rôle,
  formulaire d'une table commune, modification, suppression, liste filtrée, tableau d'Excel collé.
