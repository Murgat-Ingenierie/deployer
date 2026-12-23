---
paths:
  - "app/templates/**"
---

# Vues (gabarits Jinja)

- Un gabarit ne porte que les textes de l'écran : lignes d'un tableau, montants d'une carte ou d'un
  graphique, choix d'une liste déroulante viennent du service, par une boucle (S29). Un intitulé va
  dans `<th>` ou `<dt>`, un texte d'aide dans `<p>`. Rien à montrer : une phrase le dit.
- Une page étend `socle/base.html` et remplit les blocs `titre`, `styles`, `contenu`, `scripts`.
- Emplacements : `pages/<r>/<v>.html` (page entière), `fragments/<r>/<v>.html` (morceau renvoyé à
  htmx par `vue.fragment`), `composants/<r>.html` (macros réutilisées).
- Composants du socle : `socle/composants/champ.html` (champ de formulaire accessible : libellé,
  aide, erreur) et `socle/composants/pagination.html` (avec `page=` et `adresse=` ; facultatif
  `parametres=`, les filtres de la liste gardés d'une page à l'autre, une valeur None ou vide
  omise ; bloc ci-dessous). Paramètres de
  `champ.html`, posés par `{% with %}` : `nom`, `libelle` ; facultatifs `valeur`, `obligatoire`,
  `aide`, `erreur` et `type_champ` : `"text"` (défaut), `"number"` (nombre ou montant, envoyé
  avec un point : « 84.50 »), `"date"`, `"email"`, `"tel"`, `"url"`, `"zone"` (texte long),
  `"choix"` (liste déroulante, avec `choix=` : des paires `(valeur, libellé)` que la page passe
  au gabarit, par exemple `categories=[(c.value, c.value.capitalize()) for c in Categorie]`) ou
  `"fichier"` (envoi d'un fichier, `<input type="file">`, avec `accepter=` : les types admis,
  par exemple `accepter="application/pdf,image/png,image/jpeg"`) ; le `<form>` d'un champ
  `"fichier"` porte `enctype="multipart/form-data"` (la page le lit par `lire_envoi`,
  rules/pages.md).
- 100 caractères par ligne (S20) : une balise longue se coupe sur plusieurs lignes, quelques
  paramètres par ligne, jamais en sortant la logique ailleurs :

```jinja
{# app/templates/fragments/demandes/saisie.html #}
{% with nom="depense_le", libelle="Date de la dépense", type_champ="date",
   obligatoire=true, valeur=saisie.depense_le if saisie else "" %}
  {% include "socle/composants/champ.html" %}
{% endwith %}
{% with nom="montant", libelle="Montant en euros", type_champ="number", obligatoire=true %}
  {% include "socle/composants/champ.html" %}
{% endwith %}
{% with nom="categorie", libelle="Catégorie", type_champ="choix", choix=categories,
   valeur=saisie.categorie if saisie else "" %}
  {% include "socle/composants/champ.html" %}
{% endwith %}
{% with nom="justificatif", libelle="Justificatif", type_champ="fichier",
   accepter="application/pdf,image/png,image/jpeg" %}
  {% include "socle/composants/champ.html" %}
{% endwith %}
```

- Pagination d'une liste filtrée (`/demandes?statut=…`) : la page passe le filtre au gabarit
  (`filtre=statut`), que la pagination garde d'une page à l'autre :

```jinja
{# app/templates/fragments/demandes/pages.html #}
{% with page=demandes, adresse="/demandes", parametres={"statut": filtre} %}
  {% include "socle/composants/pagination.html" %}
{% endwith %}
```

- Feuilles et scripts : `{{ statique('css/<r>.css') }}`, `{{ statique('js/<r>.js') }}`.
- Filtres : `date_fr`, `nombre_fr`, `montant`, `texte_multiligne`. Tout calcul (somme, tri,
  regroupement, opération arithmétique) se fait dans le service, jamais dans le gabarit : ni
  `+ - * / // % **` (même `loop.index % 2` : écris `loop.cycle("pair", "impair")`), ni les
  filtres `sum`, `sort`, `groupby`, `map`, `select`, `reject`, `selectattr`, `rejectattr`, `min`,
  `max`, `unique`, `batch`, `slice` (le service passe la liste triée, le total, les groupes).
- Appels : un gabarit n'appelle que des filtres (`x|f(…)`), des tests (`x is t`), ses macros
  (définies ou importées), `caller()`, `super()`, `self.bloc()`, `loop.cycle(…)`,
  `loop.changed(…)`, `statique(…)`, `range(…)`, `dict(…)` et les méthodes `lower`, `upper`,
  `strip`, `title`, `capitalize`, `startswith`, `endswith`, `replace`, `split`, `join` (texte),
  `items`, `keys`, `values`, `get` (dictionnaire), `strftime`, `isoformat` (date), `quantize`
  (Decimal). Jamais une méthode d'un objet passé par la page (`demande.total()`,
  `moi.a_le_role("valideur")`) : la page ou le service calcule la valeur, et le gabarit reçoit un
  texte, un nombre ou un booléen (`peut_valider=True`).
- Lecture : ni `|attr(…)`, ni `x._y`, ni `x["_y"]`, ni nom `__x__` ; un élément se lit par
  `x.champ` ou `x["cle"]` (clé écrite en toutes lettres).
- Texte : jamais `exemple.fr` dans un gabarit (adresse réservée aux données d'essai) ; une aide
  de saisie se dit en mots (« votre adresse professionnelle »).
- Interdit : `|safe`, `{% autoescape %}`, `{% set %}`, `<script>` en ligne ou externe, attributs
  `on...=`, `hx-on`, `javascript:`, `style=` (sauf variables `--x: ...`), `type="password"`.
- Profondeur HTML de 8 au plus, 150 lignes par gabarit : au-delà, sors un composant ou un fragment.
- HTML accessible : `<label>` pour chaque champ, `<th scope="col">`, titres dans l'ordre, textes
  en français pour la personne.
