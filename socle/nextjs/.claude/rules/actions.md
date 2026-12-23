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

La personne copie ses lignes dans Excel et les colle dans un `<Champ balise="textarea">`, sur un écran réservé à qui a
le droit, `src/app/<r>/import/page.tsx`, qui dit les colonnes et leur ordre. La lecture est à toi, dans le service :

- Excel sépare les cellules par une tabulation ; une cellule de plusieurs lignes est entre guillemets, doublés dedans.
- Chaque ligne passe par le même formulaire et le même service qu'une fiche saisie à la main. Une ligne fausse, et
  l'action rend un `refus` qui dit son numéro et pourquoi : rien n'est ajouté.
- « 1 234,50 € » (espaces insécables compris) et « 31/01/2026 » se lisent ; ce qui a deux sens (« 1.200 ») se refuse,
  sans deviner.
- Teste un collage aux valeurs inventées : montant à la française, cellule vide, guillemet, ligne fausse, nombre de
  lignes lues.
