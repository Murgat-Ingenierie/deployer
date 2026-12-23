"""Performances : coût SQL et poids de chaque page, stabilité entre 10 et 50 lignes par table.

Seuils lus dans .squelette/seuils.toml, section [performances].
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from socle.mesures import mesurer
from tests.socle.parcours import (
    OK,
    Connecte,
    PageVue,
    Remplir,
    Seuils,
    Visite,
    chemins_de_depart,
    constats_de_couverture,
    contexte_socle,
    demander,
    est_erreur_serveur,
    lire_seuils,
    parcourir,
    profils,
    taille_gzip,
)

PETIT = 10
GRAND = 50


def _defauts_de_page(page: PageVue, seuils: Seuils) -> list[str]:
    corps = page.reponse.corps
    mesures = (
        ("requêtes SQL", page.requetes, seuils.requetes_par_page),
        ("exécutions d'un même SELECT", page.select_repete, seuils.select_repete),
        ("octets", len(corps), seuils.reponse_octets),
        ("octets compressés (gzip)", taille_gzip(corps), seuils.reponse_gzip_octets),
        ("lignes de tableau <tr>", page.lignes_tableau, seuils.lignes_tableau),
    )
    defauts = [f"{nom} : {valeur} > {limite}" for nom, valeur, limite in mesures if valeur > limite]
    if est_erreur_serveur(page.reponse.statut):
        defauts.append(f"erreur {page.reponse.statut}")
    return defauts


def _requetes_par_motif(visite: Visite) -> dict[str, int]:
    resultat: dict[str, int] = {}
    for page in visite.pages:
        resultat[page.motif] = max(resultat.get(page.motif, 0), page.requetes)
    return resultat


def _ecarts(petite: Visite, grande: Visite, seuil: int) -> list[str]:
    """Motifs d'URL dont le nombre de requêtes grandit avec les données (N+1)."""
    avant, apres = _requetes_par_motif(petite), _requetes_par_motif(grande)
    return [
        f"{motif} : {avant[motif]} requêtes avec {PETIT} lignes, {apres[motif]} avec {GRAND}"
        for motif in sorted(avant.keys() & apres.keys())
        if apres[motif] - avant[motif] > seuil
    ]


def test_le_compteur_sql_voit_les_requetes_des_pages(
    app_essai: FastAPI, client: TestClient
) -> None:
    """Témoin : sans compteur actif, les tests de performances passeraient à vide."""
    assert contexte_socle(app_essai).reglages.essais, "Réglages d'essai inactifs (SOCLE_ESSAIS)."
    with mesurer() as mesure:
        statut = demander(client, "GET", "/healthz").statut
    assert statut == OK, f"/healthz -> {statut}"
    assert mesure.requetes >= 1, "Le SELECT 1 de /healthz n'a pas été compté par mesurer()."


def test_performances_des_pages(app_essai: FastAPI, connecte: Connecte, donnees: Remplir) -> None:
    seuils = lire_seuils()
    parcourus = profils(app_essai, connecte)
    donnees(PETIT)
    depart = chemins_de_depart(app_essai)
    petites = [parcourir(profil.client, depart=depart) for profil in parcourus]
    vide = constats_de_couverture(app_essai, list(zip(parcourus, petites, strict=True)))
    donnees(GRAND)
    depart = chemins_de_depart(app_essai)
    grandes = [parcourir(profil.client, depart=depart) for profil in parcourus]
    vide += constats_de_couverture(app_essai, list(zip(parcourus, grandes, strict=True)))
    assert not vide, "Parcours sans objet de comparaison :\n" + "\n".join(vide)
    constats: list[str] = []
    for profil, petite, grande in zip(parcourus, petites, grandes, strict=True):
        for taille, visite in ((PETIT, petite), (GRAND, grande)):
            constats += [
                f"{profil.nom}, {taille} lignes, GET {page.url} : {defaut}"
                for page in visite.pages
                for defaut in _defauts_de_page(page, seuils)
            ]
        constats += [f"{profil.nom} {e}" for e in _ecarts(petite, grande, seuils.ecart_n_plus_1)]
    assert not constats, "Seuils de performances dépassés :\n" + "\n".join(constats)
