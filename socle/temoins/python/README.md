# Témoin : demandes de dépense

App témoin du socle. Elle n'est jamais mise en ligne : elle montre une app complète et conforme,
et sert de modèle à imiter. La CI du socle l'assemble (socle posé, puis ce dossier par-dessus)
et exige qu'elle passe tous les contrôles.

## À quoi sert l'app

Chaque personne saisit ses demandes de dépense (titre, montant, description) et suit leur
statut. Les valideurs voient toutes les demandes et les valident ou les refusent. Ils créent
aussi des budgets (libellé, plafond), visibles de tous, et y rattachent les demandes ; sur la
fiche d'un budget, chacun ne voit que ses propres demandes (toutes pour un valideur). Le bilan
des budgets donne, par budget, le nombre et le montant des demandes engagées, calculés par la
base (agrégation groupée du dépôt, sous la portée de chacun). La personne qui a saisi une
demande y joint un justificatif (PDF, PNG ou JPEG, 5 Mo au plus) tant qu'elle attend sa
décision ; qui voit la demande le télécharge.

## Pour qui

- Toute personne qui a accès à l'app : elle voit et saisit ses propres demandes.
- Rôle `valideur` (voir `app/acces.py`) : voit toutes les demandes et décide ; crée les budgets
  et y rattache les demandes. Les personnes qui l'ont sont listées par e-mail dans
  `app/acces.py`, comme les admins de l'app : en ajouter une passe par une PR.

## Règles métier

- Au-delà de 1 000 €, la description doit expliquer la dépense (20 caractères au moins).
- Une demande se décide une seule fois, et jamais par la personne qui l'a saisie.
- Une demande se rattache à un budget tant qu'elle est à valider, et si le budget la couvre
  encore (plafond moins les demandes à valider ou validées qui y sont déjà).
- Un justificatif se joint par l'auteur de la demande seulement, tant qu'elle est à valider ;
  il remplace le précédent.

## Ce que l'app garde

- Les demandes, avec l'adresse e-mail de leur auteur et celle du valideur qui a décidé, et leur
  justificatif éventuel (colonne_fichier : jamais chargé avec la demande, relu seulement pour
  le téléchargement).
- Les budgets (objets communs, `ModeleCommun`), avec l'adresse e-mail du valideur qui les a
  créés. Un budget ne recopie rien d'une demande : c'est la demande qui désigne son budget.
- Données personnelles : ces adresses e-mail seulement.

## Où est chaque chose

| Couche | Fichier |
|---|---|
| Modèles | `app/modeles/demandes.py`, `app/modeles/budgets.py` |
| Migration | `migrations/versions/0001_demandes.py` (demandes et budgets) |
| Formulaires | `app/formulaires/demandes.py`, `app/formulaires/budgets.py`, `app/formulaires/justificatifs.py` |
| Dépôts (seul accès à la base) | `app/depots/demandes.py`, `app/depots/budgets.py` |
| Services (règles et totaux) | `app/services/demandes.py`, `app/services/budgets.py`, `app/services/justificatifs.py` |
| Pages | `app/pages/demandes.py`, `app/pages/budgets.py`, `app/pages/justificatifs.py`, gabarits sous `app/templates/` |
| Style | `app/static/css/demandes.css`, `app/static/css/budgets.css` |
| Tests | `tests/pages/`, `tests/services/`, données fictives `tests/donnees_fictives/` |
