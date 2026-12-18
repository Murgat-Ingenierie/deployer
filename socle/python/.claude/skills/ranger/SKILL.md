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
from decimal import Decimal
from types import MappingProxyType

TAUX_DE_REMBOURSEMENT = MappingProxyType(
    {"repas": Decimal("1"), "transport": Decimal("1"), "hotel": Decimal("0.8")}
)


def rembourse(categorie: str, montant: Decimal) -> Decimal:
    """Part remboursée d'une dépense ; une catégorie inconnue n'est pas remboursée."""
    return montant * TAUX_DE_REMBOURSEMENT.get(categorie, Decimal(0))
```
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
