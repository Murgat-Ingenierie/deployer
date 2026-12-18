"""Même origine : une écriture venue d'ailleurs que les pages de l'app est refusée (403)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.socle.parcours import (
    EMAIL_ADMIN,
    INTERDIT,
    METHODES_ECRITURE,
    NON_CONNECTE,
    Connecte,
    contexte_socle,
    demander,
    est_erreur_serveur,
    inventorier,
)

# Chemin sans route : le filtre de même origine passe avant le routage.
CHEMIN_INEXISTANT = "/socle-essai-ecriture-inexistante"


def _requetes_etrangeres(origine: str) -> list[tuple[str, list[tuple[str, str]]]]:
    hote = origine.split("://", 1)[1]
    return [
        ("Sec-Fetch-Site cross-site", [("Sec-Fetch-Site", "cross-site")]),
        ("Sec-Fetch-Site same-site", [("Sec-Fetch-Site", "same-site")]),
        ("Sec-Fetch-Site none", [("Sec-Fetch-Site", "none")]),
        ("cross-site malgré Origin", [("Sec-Fetch-Site", "cross-site"), ("Origin", origine)]),
        ("ni Sec-Fetch-Site ni Origin", []),
        ("Origin étrangère", [("Origin", "https://pirate.exemple.fr")]),
        ("Origin null", [("Origin", "null")]),
        ("Origin en http", [("Origin", f"http://{hote}")]),
        ("Origin sur un autre port", [("Origin", f"{origine}:8443")]),
        ("Origin prolongée", [("Origin", f"{origine}.pirate.exemple.fr")]),
        ("Origin d'un sous-domaine", [("Origin", f"https://pirate.{hote}")]),
        ("Origin avec chemin", [("Origin", f"{origine}/")]),
    ]


def _navigateur_sans_sec_fetch(connecte: Connecte) -> TestClient:
    """Admin connecté (aucun refus de rôle) dont le navigateur n'envoie pas Sec-Fetch-Site."""
    navigateur = connecte(EMAIL_ADMIN, admin=True)
    del navigateur.headers["Sec-Fetch-Site"]
    return navigateur


def test_ecritures_d_une_autre_origine_refusees(app_essai: FastAPI, connecte: Connecte) -> None:
    origine = contexte_socle(app_essai).reglages.origine
    navigateur = _navigateur_sans_sec_fetch(connecte)
    appels = [*inventorier(app_essai).appels(METHODES_ECRITURE), ("POST", CHEMIN_INEXISTANT)]
    echecs: list[str] = []
    for methode, chemin in appels:
        for libelle, entetes in _requetes_etrangeres(origine):
            statut = demander(navigateur, methode, chemin, entetes).statut
            if statut != INTERDIT:
                echecs.append(f"{methode} {chemin} [{libelle}] -> {statut}")
    assert not echecs, "Écritures d'une autre origine acceptées (403 attendu) :\n" + "\n".join(
        echecs
    )


def test_ecritures_de_la_meme_origine_admises(app_essai: FastAPI, connecte: Connecte) -> None:
    """Témoin : sans lui, un filtre qui refuserait tout ferait passer le test précédent."""
    origine = contexte_socle(app_essai).reglages.origine
    navigateur = _navigateur_sans_sec_fetch(connecte)
    echecs: list[str] = []
    for entetes in ([("Sec-Fetch-Site", "same-origin")], [("Origin", origine)]):
        statut = demander(navigateur, "POST", CHEMIN_INEXISTANT, entetes).statut
        if statut in {INTERDIT, NON_CONNECTE} or est_erreur_serveur(statut):
            echecs.append(f"POST {CHEMIN_INEXISTANT} avec {entetes} -> {statut}")
    assert not echecs, "Écritures de la même origine refusées :\n" + "\n".join(echecs)
