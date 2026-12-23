---
paths:
  - "src/app/**"
  - "src/metier/composants/**"
  - "src/metier/app.ts"
---

# Écrans

- Une page n'a qu'une forme : `export default page({ role: 'valideur' }, ({ moi, base, params, recherche,
  numero }) => …)` ; `page({}, …)` si toute personne connectée l'ouvre, `page({ role: 'admin' }, …)` pour les
  admins. Elle n'exporte rien d'autre et n'est jamais `async` : la base répond tout de suite, en lecture
  seule.
- Elle lit par un dépôt, met en forme par un service, et montre des composants. Elle n'importe ni une table,
  ni un formulaire.
- Les lignes d'un tableau et les choix d'un `<select>` viennent d'un dépôt, par `.map()` (mois et statuts :
  d'une courte liste du code) ; un total, d'un calcul dans la base. Un intitulé va dans `<th>` ou `<dt>`. Rien à
  montrer : une phrase le dit (« Aucune demande pour l'instant »).
- Une fiche : `src/app/demandes/[id]/page.tsx`, avec `trouver(obtenir(base, params.id ?? ''))` (404 si elle
  n'existe pas pour cette personne).
- Une liste : `lister(base, numero)`, puis `<Pagination vers="/demandes" numero={numero} parPage={PAR_PAGE}
  total={compter(base)} />`. Des filtres dans l'adresse (`recherche.get('statut')`) : donne aussi
  `recherche={recherche}`.
- Un lien : `<Lien vers="/demandes/nouvelle">`. Chaque page s'atteint par un lien depuis une page sans
  paramètre (`[id]`) ou par le menu de `src/metier/app.ts`, avec les fiches de `tests/donnees.ts` : les
  contrôles le vérifient.
- Un formulaire : `<Formulaire action={creer}>` et un `<Champ nom="titre" libelle="Titre" />` par champ ;
  `nom` est la clé du formulaire. `balise="select"` avec ses `<option>`, ou `balise="textarea"` (aussi pour
  coller un tableau d'Excel : `actions.md`) ; `defaultValue` pour modifier une fiche ; `<input type="hidden"
  name="id" value={demande.id} />` pour dire laquelle.
- Un composant est une fonction nommée, dans un fichier à son nom (`ListeNotes.tsx`). Des styles dans son
  `.module.css` ; ni `style=`, ni `<script>`, ni HTML écrit à la main.
- Ce qui réagit au clic, et cela seulement : un petit composant à part, `'use client'` en tête, sans `fetch`,
  `window` ni `localStorage`. Tout ce que la page lui passe arrive dans le navigateur : passe-lui les champs
  qu'il montre, pas la fiche entière.
- Une valeur en haut d'un fichier est partagée entre toutes les personnes : `const`, et `as const` pour une
  liste ou un objet.
