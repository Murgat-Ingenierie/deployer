---
name: ajouter-une-page
description: Ajoute un écran à l'app, avec sa table, son formulaire et ses tests si besoin. À utiliser dès que la personne veut un nouvel écran, une nouvelle liste ou une nouvelle fiche.
argument-hint: "<ressource, ex. : notes-de-frais>"
---

# Ajouter une page

Ressource demandée : $ARGUMENTS (minuscules, tirets, au pluriel). Si elle manque, propose un nom.

Le modèle est l'exemple des demandes : `src/app/page.tsx` (liste), `src/app/demandes/nouvelle/page.tsx`
(création), `src/app/demandes/[id]/page.tsx` (fiche). Lis la même couche avant d'écrire la tienne, et écris
dans cet ordre : chaque fichier est contrôlé dès qu'il est écrit, et n'importe que ceux d'avant.

1. `docs/besoin.md` : quelles données, leurs liens, qui les voit et les modifie, puis ce que montre l'écran.
   S'il ne le dit pas, demande.
2. `src/metier/schema/<r>.ts` : la table, `tablePrivee` ou `tableCommune`, vide au départ. Puis
   `npm run migration -- --name=<sujet>`.
3. Un rôle nouveau, ou une table à ouvrir : `src/metier/acces.ts`.
4. `src/metier/formulaires/<r>.ts`, `src/metier/depots/<r>.ts`, `src/metier/services/<r>.ts`,
   `src/metier/actions/<r>.ts`.
5. `src/metier/composants/`, puis les pages dans `src/app/<r>/`, et le menu dans `src/metier/app.ts`.
6. `tests/donnees.ts` (une fiche par table), `tests/services/<r>.test.ts`, `tests/pages/<r>.test.ts`.
7. `npm run verifier` jusqu'au vert, la relecture de CLAUDE.md (« Avant de dire « c'est fini » »), puis propose
   à la personne de regarder (`npm run essayer`).

Un écran sur des données qui existent déjà : seulement les étapes 1, 5, 6 et 7, avec le dépôt en place.

Un tableau existant à reprendre (Excel, CSV) : sa table et ses écrans d'abord, puis `src/app/<r>/import/page.tsx`,
où la personne colle ses lignes (`.claude/rules/actions.md`, « Reprendre un tableau »). Teste une ligne fausse :
aucune n'est ajoutée.

Les premières tables de l'app remplacent l'exemple : écris-les d'abord, avec leur migration, puis retire tout ce
qui parle des demandes (pages, menu, tests, `tests/donnees.ts`, puis chaque couche jusqu'à la table) et lance
une seconde migration.
