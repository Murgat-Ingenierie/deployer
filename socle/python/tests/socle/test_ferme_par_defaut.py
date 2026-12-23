"""Fermé par défaut : sans identité valable, aucune route de l'app ne répond.

Un chemin sans route répond 401 sans identité et 404 avec : rien d'autre ne le sert.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.socle.parcours import (
    EMAIL_ADMIN,
    EMAIL_ESSAI,
    ERREUR_CLIENT,
    ERREUR_SERVEUR,
    INTROUVABLE,
    NON_CONNECTE,
    contexte_socle,
    demander,
    entetes_identite,
    inventorier,
)

ENTETES_FORGES = (
    ("X-Forwarded-Email", "pirate@exemple.fr"),
    ("X-Forwarded-User", "pirate"),
    ("Remote-User", "pirate"),
    ("Authorization", "Bearer essai"),
    ("X_Auth_Request_Email", "pirate@exemple.fr"),
    ("X_Auth_Request_Groups", "role:admin-apps"),
    ("X-Auth-Request-Email", "pirate@exemple.fr"),  # seconde ligne d'e-mail
)
METHODES_NON_ADMISES = ("PUT", "PATCH", "DELETE")
INCONNU = "socle-essai-chemin-inconnu"


def _identite_admin(app: FastAPI) -> list[tuple[str, str]]:
    return entetes_identite(EMAIL_ADMIN, [f"role:{contexte_socle(app).reglages.role_admin}"])


def test_aucune_route_hors_du_controle_du_socle(app_essai: FastAPI) -> None:
    hors_controle = inventorier(app_essai).hors_controle
    assert not hors_controle, (
        "Routes que le socle ne garde pas (route ou montage ajouté hors d'un Routeur) : "
        f"{list(hors_controle)}. Déclarer chaque page dans un Routeur de app/pages."
    )


def test_sans_identite_chaque_route_repond_401(app_essai: FastAPI, client: TestClient) -> None:
    echecs: list[str] = []
    for methode, chemin in inventorier(app_essai).appels():
        statut = demander(client, methode, chemin).statut
        if statut != NON_CONNECTE:
            echecs.append(f"{methode} {chemin} -> {statut}")
    assert not echecs, "Routes ouvertes sans identité (401 attendu) :\n" + "\n".join(echecs)


def test_entetes_forges_repondent_401(app_essai: FastAPI, client: TestClient) -> None:
    identite = _identite_admin(app_essai)
    echecs: list[str] = []
    for methode, chemin in inventorier(app_essai).appels():
        for entete in ENTETES_FORGES:
            statut = demander(client, methode, chemin, [*identite, entete]).statut
            if statut != NON_CONNECTE:
                echecs.append(f"{methode} {chemin} avec {entete[0]} -> {statut}")
    assert not echecs, "En-têtes forgés acceptés (401 attendu) :\n" + "\n".join(echecs)


def test_methodes_non_declarees_jamais_servies(app_essai: FastAPI, client: TestClient) -> None:
    identite = _identite_admin(app_essai)
    echecs: list[str] = []
    for chemin, declarees in inventorier(app_essai).methodes_par_chemin().items():
        for methode in sorted(set(METHODES_NON_ADMISES) - declarees):
            statut = demander(client, methode, chemin, identite).statut
            if not ERREUR_CLIENT <= statut < ERREUR_SERVEUR:
                echecs.append(f"{methode} {chemin} -> {statut}")
    assert not echecs, "Méthodes non déclarées servies (4xx attendu) :\n" + "\n".join(echecs)


def _chemins_inconnus(app: FastAPI) -> list[str]:
    """Chemins sans route : à la racine, et sous chaque préfixe de route de l'app."""
    prefixes = {route.modele.rsplit("/", 1)[0] for route in inventorier(app).routes}
    return sorted({f"/{INCONNU}", f"/{INCONNU}/1", *(f"{p}/{INCONNU}" for p in prefixes)})


def test_chemin_inconnu_401_sans_identite_404_avec(app_essai: FastAPI, client: TestClient) -> None:
    identite = entetes_identite(EMAIL_ESSAI)
    echecs: list[str] = []
    for chemin in _chemins_inconnus(app_essai):
        for methode in ("GET", "POST"):
            sans = demander(client, methode, chemin).statut
            avec = demander(client, methode, chemin, identite).statut
            if (sans, avec) != (NON_CONNECTE, INTROUVABLE):
                echecs.append(f"{methode} {chemin} -> {sans} sans identité, {avec} avec")
    assert not echecs, (
        "Chemins inconnus (401 sans identité, 404 avec) :\n"
        + "\n".join(echecs)
        + "\nUn chemin inconnu sert une route quand son paramètre de chemin admet n'importe "
        "quel texte : dans le chemin, seulement un entier {x:int} ; texte, date, mois → "
        "paramètre de requête Query(pattern=…, examples=[…])."
    )
