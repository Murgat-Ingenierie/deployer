---
name: ranger
description: Découpe et range le code quand un contrôle signale un fichier, une fonction ou un gabarit trop gros ou trop complexe, ou un fichier mal placé. À utiliser dès un avertissement à 80 % d'un seuil, plutôt que de faire taire le contrôle.
---

# Ranger le code

Un seuil (taille, complexité, imbrication, paramètres) ne se lève jamais et ne se contourne pas.
On découpe en restant dans la liste fermée de `.squelette/structure.toml`.

## Où couper

- Gestionnaire de route trop long ou trop complexe : la logique va dans le service ; le
  gestionnaire ne fait plus qu'appeler et rendre.
- Service trop gros : un service par sous-sujet, chacun dans son fichier
  `app/services/<r>.py` (ex. `demandes.py` et `validations.py`), et non `utils.py`.
- Fonction trop complexe : extrais des fonctions nommées pour chaque règle ; remplace une
  cascade de `if` par un retour anticipé ou par une table : `MappingProxyType({…})` au niveau du
  module (jamais un dict nu, partagé entre requêtes : S12), ou un dict local à la fonction.

```python
# app/services/demandes.py
from types import MappingProxyType

from app.modeles.demandes import Statut

SUITES = MappingProxyType(
    {
        Statut.A_VALIDER: "Le valideur doit répondre.",
        Statut.VALIDEE: "Tu peux engager la dépense.",
        Statut.REFUSEE: "Corrige la demande, puis renvoie-la.",
    }
)


def suite(statut: Statut) -> str:
    """Ce que la personne lit sous sa demande."""
    return SUITES[statut]
```
- Liste de valeurs ou tableau trop long (S29), taux ou barème qui change : ce sont des données, qui
  ne se coupent pas ; une table et un écran pour les saisir (skill `ajouter-une-page`).
- Trop de paramètres : regroupe-les dans une `dataclass` ou un `Formulaire`.
- Dépôt trop gros : une méthode par requête nommée ; un second dépôt pour une autre table.
- Gabarit trop long ou trop profond : sors une macro dans `app/templates/composants/<r>.html`
  ou un morceau dans `app/templates/fragments/<r>/<v>.html`.
- CSS trop long : une feuille par ressource ; réutilise les variables et classes du socle.
- Fichier de test trop long : un fichier par couche (`tests/pages`, `tests/services`,
  `tests/depots`), des fonctions d'aide en tête du fichier.

## Fichier mal placé

Déplace-le à l'emplacement prévu (`CLAUDE.md`, « Où va chaque chose ») et corrige les imports.
Pas de dossier nouveau, pas de nom `utils`, `helpers`, `commun`, `divers`, pas de suffixe `_v2`.

## Ensuite

`make verifier`. Les tests doivent passer sans changement de comportement ; ajoute un test si
une règle était mal couverte.
