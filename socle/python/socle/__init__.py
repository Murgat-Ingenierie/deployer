"""Socle des apps : identité, base, vues, sécurité et démarrage.

Seul code de l'app qui touche la requête brute, l'environnement, la base et le réseau.
Le code métier (dossier app/) n'utilise que les noms publics de ces modules.
"""

from socle import figer as _figer

_figer.figer(__name__)
