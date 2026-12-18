"""En-têtes de sécurité sur toutes les réponses, documentation d'API jamais servie,
redirections vers l'app seulement."""

from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient

from socle.identite import Personne
from socle.securite import CSP
from socle.vues import Rendu
from tests.socle.parcours import (
    OK,
    Connecte,
    Remplir,
    Reponse,
    chemins_de_depart,
    constats_de_couverture,
    contexte_socle,
    demander,
    est_reussite,
    parcourir,
    profils,
)

ENTETES_FIXES = (
    ("x-content-type-options", "nosniff"),
    ("referrer-policy", "same-origin"),
    ("x-frame-options", "DENY"),
    ("cross-origin-opener-policy", "same-origin"),
    ("permissions-policy", "camera=(), microphone=(), geolocation=()"),
)
NON_MODIFIE = 304
CACHE_STATIQUE_VERSIONNE = "public, max-age=31536000, immutable"
CACHE_STATIQUE = "no-cache"
CACHE_PAGE = "no-store"
DOCUMENTATION_D_API = ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json")
STATIQUES_DU_SOCLE = ("/static/socle/socle.css", "/static/socle/socle.css?v=essai")
STATUTS_SERVIS = frozenset({OK, NON_MODIFIE})
# Adresses hors de l'app : autre site, adresse sans schéma (« // »), barre oblique inverse lue
# comme « / » par les navigateurs, chemin relatif, caractère de contrôle.
REDIRECTIONS_EXTERNES = (
    "https://ailleurs.exemple/",
    "//ailleurs.exemple/",
    "/\\ailleurs.exemple/",
    "ailleurs",
    "/demandes\r\nLocation: https://ailleurs.exemple/",
)
REDIRIGE = 303


def cache_attendu(url: str, statut: int) -> str:
    """Immuable seulement pour un fichier statique versionné (v=...) réellement servi."""
    parties = urlsplit(url)
    if not parties.path.startswith("/static/"):
        return CACHE_PAGE
    servi = statut in STATUTS_SERVIS
    return CACHE_STATIQUE_VERSIONNE if servi and "v" in parse_qs(parties.query) else CACHE_STATIQUE


def defauts(url: str, reponse: Reponse) -> list[str]:
    """Écarts aux en-têtes posés par GardeReponses (ARCHITECTURE.md, section 5.6)."""
    attendus = [
        ("content-security-policy", CSP),
        *ENTETES_FIXES,
        ("cache-control", cache_attendu(url, reponse.statut)),
    ]
    resultat = [
        f"{nom} = {reponse.entete(nom)!r}, attendu [{valeur!r}]"
        for nom, valeur in attendus
        if reponse.entete(nom) != [valeur]
    ]
    resultat += [
        f"en-tête interdit {nom}"
        for nom, _ in reponse.entetes
        if nom == "set-cookie" or nom.startswith("access-control-")
    ]
    return resultat


def test_en_tetes_sur_les_pages_parcourues(
    app_essai: FastAPI, connecte: Connecte, donnees: Remplir
) -> None:
    donnees(10)
    depart = chemins_de_depart(app_essai)
    parcours = [(p, parcourir(p.client, depart=depart)) for p in profils(app_essai, connecte)]
    vide = constats_de_couverture(app_essai, parcours)
    assert not vide, "Parcours sans objet de comparaison :\n" + "\n".join(vide)
    constats: list[str] = []
    for profil, visite in parcours:
        for page in visite.pages:
            libelle = f"{profil.nom} GET {page.url}"
            constats += [f"{libelle} : {d}" for d in defauts(page.url, page.reponse)]
    assert not constats, "En-têtes de sécurité incorrects :\n" + "\n".join(constats)


def test_en_tetes_sur_les_erreurs_et_le_statique(client: TestClient, essai: TestClient) -> None:
    cas: list[tuple[str, TestClient, str, str, list[tuple[str, str]]]] = [
        ("sans identité", client, "GET", "/", []),
        ("page inexistante", essai, "GET", "/socle-essai-page-inexistante", []),
        ("autre origine", essai, "POST", "/", [("Sec-Fetch-Site", "cross-site")]),
        ("méthode refusée", essai, "DELETE", "/", []),
        ("santé", client, "GET", "/healthz", []),
    ]
    references = parcourir(essai).ressources
    statiques = references | {url.split("?", 1)[0] for url in references} | set(STATIQUES_DU_SOCLE)
    cas += [("statique", essai, "GET", url, []) for url in sorted(statiques)]
    constats = [
        f"{libelle} : {methode} {url} : {defaut}"
        for libelle, navigateur, methode, url, entetes in cas
        for defaut in defauts(url, demander(navigateur, methode, url, entetes))
    ]
    assert not constats, "En-têtes de sécurité incorrects :\n" + "\n".join(constats)


def test_documentation_d_api_jamais_servie(
    client: TestClient, essai: TestClient, admin: TestClient
) -> None:
    servies: list[str] = []
    for nom, navigateur in (("sans identité", client), ("essai", essai), ("admin", admin)):
        for chemin in DOCUMENTATION_D_API:
            statut = demander(navigateur, "GET", chemin).statut
            if est_reussite(statut):
                servies.append(f"{nom} GET {chemin} -> {statut}")
    assert not servies, "Documentation d'API servie :\n" + "\n".join(servies)


def redirection_admise(vue: Rendu, adresse: str) -> bool:
    try:
        vue.rediriger(adresse)
    except ValueError:
        return False
    return True


def test_redirection_hors_de_l_app_refusee(app_essai: FastAPI) -> None:
    """vue.rediriger(…) ne mène qu'à un chemin de l'app (« /… ») : une adresse d'un autre site,
    sans schéma, relative ou à caractère de contrôle est refusée (ValueError, donc 500), jamais
    servie en 303."""
    personne = Personne(
        email="essai@exemple.fr", roles_app=frozenset(), admin=False, _bruts=frozenset()
    )
    vue = Rendu(contexte_socle(app_essai).vues, moi=personne, chemin="/", htmx=False)
    assert vue.rediriger("/demandes?page=2").status_code == REDIRIGE, (
        "Redirection vers un chemin de l'app refusée"
    )
    admises = [a for a in REDIRECTIONS_EXTERNES if redirection_admise(vue, a)]
    assert not admises, "Redirections hors de l'app admises : " + ", ".join(map(repr, admises))
