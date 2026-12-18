"""socle_check : contrôleur maison du socle, bibliothèque standard seulement (ARCHITECTURE.md §7).

Lancement : « python3 outillage/socle_check verifier … » ou, avec PYTHONPATH=outillage,
« python3 -m socle_check verifier … ». API réutilisée par les scripts et les hooks :

    from socle_check.structure import charger_structure, classer
    from socle_check.manifeste import calculer_manifeste
"""

VERSION = "0.1.0"
