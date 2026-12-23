---
paths:
  - "app/static/**"
---

# Styles et scripts

- Un fichier par ressource : `app/static/css/<r>.css`, `app/static/js/<r>.js` ; images dans
  `app/static/img/` (png, jpg, svg, webp, ico).
- Couleurs et espacements : reprends les variables du socle (`var(--socle-...)`, voir
  `socle/static/socle/socle.css`) ; classes préfixées par la ressource (`.demandes-...`).
- CSS : pas de `!important`, pas de sélecteur `#id`, imbrication de sélecteurs de 2 au plus,
  200 lignes par fichier.
- JavaScript : rarement utile, htmx couvre presque tout (`hx-get`, `hx-post`, `hx-target`,
  `hx-swap`). Interdit : `eval`, `new Function`, `innerHTML`, `outerHTML`, `insertAdjacentHTML`,
  `document.write`, `fetch` vers une autre adresse, `localStorage`, `sessionStorage`,
  `setInterval` de moins d'une minute.
- Aucune donnée dans un script (S29) : il lit ses valeurs dans la page, où le gabarit les écrit
  (texte, attribut `data-…`).
- Aucune bibliothèque externe ni CDN : la politique de sécurité du navigateur les bloque.
