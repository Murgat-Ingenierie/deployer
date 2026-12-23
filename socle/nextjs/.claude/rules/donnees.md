---
paths:
  - "src/metier/schema/**"
  - "src/metier/depots/**"
  - "src/metier/acces.ts"
  - "migrations/**"
---

# Données

- Une table par chose que l'app garde, un lien plutôt qu'une valeur recopiée, une ligne par mois plutôt que
  douze colonnes (même si l'Excel est fait ainsi). Ce qui se calcule ne se garde pas.
- `tablePrivee` : chaque fiche appartient à qui la crée, personne d'autre ne la voit. `tableCommune` : toute
  personne de l'app la lit. `id`, `creeLe`, `modifieLe` et `proprietaire` (`creePar` pour une commune) sont
  tenus par le socle : ne les redéclare pas et ne filtre pas sur la personne, la base le fait.
- `src/metier/acces.ts` ouvre, par table, avec son nom dans la base : `voirTout: { demandes: ['valideur'] }`
  (voir et modifier les fiches de tous), `ecrireCommun: { services: ['compta'] }` (sinon, les admins seuls).
  Un rôle : `valideur: { description: 'Valide les demandes', personnes: [] }`, avec l'adresse de chaque
  personne, demandée à qui te parle.
- Un lien vers une autre fiche : `demande: text().notNull().references(() => demandes.id, { onDelete:
  'cascade' })`, et son index en troisième argument : `tablePrivee('lignes', { … }, (t) =>
  [index('lignes_demande').on(t.demande)])`.
- Une règle qui porte sur les fiches de tous (« ce matériel est déjà prêté ») se tient dans la base, car un
  service ne lit que celles de la personne : `uniqueIndex('prets_en_cours').on(t.materiel)
  .where(sql`${t.rendu} = 0`)`. Le service entoure l'ajout d'un `try`, et répond en clair dans le `catch`.
- Un montant se garde en centimes (`integer`), une date sans heure en texte (`2026-01-15`), un choix en
  `text({ enum: ['ouverte', 'close'] })`.
- Un dépôt reçoit `base` en premier et rend tout de suite : `.all()`, `.get()`, `.run()`. Jamais plus de 500
  lignes lues : `.limit(PAR_PAGE).offset((numero - 1) * PAR_PAGE)`, ou un calcul dans la base (`count()`,
  `sum()`). Deux tables : une jointure, pas une requête par ligne. Ni `onConflict…` ni `REPLACE` : lis la
  fiche (`.get()`), puis ajoute-la ou modifie-la.
- Une migration change la structure. Elle n'ajoute de lignes que pour une liste de référence sans rien de
  l'entreprise (départements, taux de TVA) ; le reste se saisit dans l'app.
- Après un changement de schéma : `npm run migration -- --name=<sujet>`, et le fichier produit part avec le
  code. Une migration déjà en ligne ne se touche plus. Pas encore envoyée, elle se refait : `rm` du `.sql` et
  de son `meta/<numéro>_snapshot.json`, `git restore migrations/meta/_journal.json`, puis la commande.
- Remplacer une table ou une colonne se fait en deux migrations : ajoute la nouvelle et lance la commande,
  puis retire l'ancienne et relance-la (en une fois, elle demanderait au clavier si c'est un nouveau nom).
  Pour garder les valeurs, ajoute à la fin de la première migration `--> statement-breakpoint` puis
  `UPDATE notes SET objet = motif;` (cette ligne sépare toujours deux instructions).
  Une colonne ajoutée à une table qui a des fiches a une valeur par défaut (`.default(…)`) ou reste
  facultative.
