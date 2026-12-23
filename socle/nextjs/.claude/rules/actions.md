---
paths:
  - "src/metier/actions/**"
  - "src/metier/services/**"
  - "src/metier/formulaires/**"
---

# Règles, formulaires et actions

- Un formulaire est un `z.object` de textes à lire : `z.string().trim().min(3, '…').max(120, '…')`,
  `z.coerce.number('…')`, `z.iso.date('…')`, `z.enum([…])`, `z.uuid()` pour un `id`. Chaque champ est borné et
  dit sa faute en français. Une case à cocher n'envoie rien quand elle est vide : `z.literal('on').optional()`.
- Une action n'a qu'une forme, dans un fichier qui commence par `'use server'` :
  `export const creer = action({ role: 'valideur', formulaire: formDemande }, (donnees, { moi, base }) => …)`.
  Elle appelle un service et rend `{ vers: '/demandes' }`, `{ refus: 'Déjà close.' }` ou `{}`. `role` y est
  redit même si la page l'a déjà.
- Un service porte la règle et le calcul ; il reçoit `base` et rend une valeur, ou la raison d'un refus en
  français. `moi.roles.has('valideur')` et `moi.email` disent qui agit.
- Tout est synchrone : ni `async`, ni `await`. Une action est une transaction : tout est écrit, ou rien. Un
  `refus` annule aussi ce qui était déjà écrit.
- Un refus attendu se rend (`{ refus }`) ; `throw` seulement pour ce qui ne doit jamais arriver.

## Reprendre un tableau (Excel, CSV)

La personne copie ses lignes dans Excel et les colle dans un champ ; toutes sont ajoutées, ou aucune, et chaque
ligne fausse est dite avec son numéro. `#socle/collage` lit les cellules, le reste a la forme habituelle :

```ts
// formulaires/budgets.ts : les colonnes d'Excel sont les champs de ligneBudget, dans l'ordre
const ligneBudget = formBudget.extend({ plafond: z.preprocess(nombre, formBudget.shape.plafond) })
export const formImport = z.object({ lignes: collage(ligneBudget) })
// services/budgets.ts : la même règle que pour un seul budget ; rend les lignes refusées, ou rien
export function importerBudgets(base: Base, { lignes }: z.output<typeof formImport>): string | undefined {
  return chaqueLigne(lignes, (budget) => creerBudget(base, budget))
}
```

- L'action a son `role`, appelle `importerBudgets` et rend `{ refus }` ou `{ vers }`. L'écran,
  `src/app/budgets/import/page.tsx`, dit les colonnes et leur ordre, puis `<Champ nom="lignes" libelle="Lignes
  copiées d’Excel" balise="textarea" required />`.
- `nombre` lit « 1 234,50 € », `date` lit « 31/01/2026 » : `z.preprocess(date, z.iso.date('Une date
  jj/mm/aaaa'))`. Une cellule vide arrive comme `''` : un nombre ou une date l'admet par `.optional()` dans le
  `z.preprocess` (`z.preprocess(date, z.iso.date('…').optional())`), un texte ou un choix par `.or(z.literal(''))`.
- Une colonne qui nomme une autre fiche (« Atelier ») se cherche par un dépôt, dans le service. Dans une
  `tablePrivee`, les fiches ajoutées sont à la personne qui colle.
- 2 000 lignes à la fois ; au-delà, l'écran demande de coller en plusieurs fois.
