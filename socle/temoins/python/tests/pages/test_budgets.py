"""Pages des budgets, vues par des personnes connectées (fixtures de tests/conftest.py)."""

import pytest
from fastapi.testclient import TestClient

from tests.socle.parcours import Connecte, Remplir

VALIDEUR = "valideur@exemple.fr"


@pytest.fixture(autouse=True)
def base_vide(donnees: Remplir) -> None:
    donnees(0)


@pytest.fixture
def valideur(connecte: Connecte) -> TestClient:
    return connecte(VALIDEUR, "valideur")


def creer_budget(client: TestClient, plafond: str = "1 000,00") -> str:
    """Crée un budget par le formulaire ; renvoie l'adresse de sa fiche."""
    champs = {"libelle": "Déplacements", "plafond": plafond}
    reponse = client.post("/budgets/nouveau", data=champs, follow_redirects=False)
    assert reponse.status_code == 303
    return str(reponse.headers["location"])


def creer_demande(client: TestClient, montant: str = "84,50") -> str:
    """Saisit une demande ; renvoie son numéro."""
    champs = {"titre": "Train pour Lyon", "montant": montant}
    reponse = client.post("/demandes/nouvelle", data=champs, follow_redirects=False)
    return str(reponse.headers["location"]).rsplit("/", 1)[-1]


@pytest.fixture
def budget(valideur: TestClient) -> str:
    """Un budget créé par le valideur : l'adresse de sa fiche."""
    return creer_budget(valideur)


@pytest.mark.usefixtures("budget")
def test_budget_dans_la_liste(essai: TestClient) -> None:
    assert "Déplacements" in essai.get("/budgets").text


def test_liste_vide(essai: TestClient) -> None:
    reponse = essai.get("/budgets")
    assert reponse.status_code == 200
    assert "Aucun budget" in reponse.text
    assert "Nouveau budget" not in reponse.text


def test_creation_reservee_aux_valideurs(essai: TestClient) -> None:
    assert essai.get("/budgets/nouveau").status_code == 403
    champs = {"libelle": "Déplacements", "plafond": "100"}
    assert essai.post("/budgets/nouveau", data=champs).status_code == 403


def test_formulaire_de_creation(valideur: TestClient) -> None:
    assert 'name="plafond"' in valideur.get("/budgets/nouveau").text
    assert "Nouveau budget" in valideur.get("/budgets").text


def test_budget_visible_de_tous(valideur: TestClient, essai: TestClient) -> None:
    fiche = creer_budget(valideur)
    assert "Déplacements" in essai.get(fiche).text
    assert "Déplacements" in essai.get("/budgets").text


def test_plafond_illisible(valideur: TestClient) -> None:
    champs = {"libelle": "Déplacements", "plafond": "beaucoup"}
    assert valideur.post("/budgets/nouveau", data=champs).status_code == 422


def test_libelle_avec_un_chiffre(valideur: TestClient) -> None:
    champs = {"libelle": "Déplacements 2026", "plafond": "100"}
    reponse = valideur.post("/budgets/nouveau", data=champs)
    assert reponse.status_code == 422
    assert "Un libellé de budget n&#39;a pas de chiffre" in reponse.text


def test_rattachement_vu_du_seul_auteur(
    valideur: TestClient, essai: TestClient, autre: TestClient
) -> None:
    fiche, demande = creer_budget(valideur), creer_demande(essai)
    assert "Train pour Lyon" in valideur.get(fiche).text
    reponse = valideur.post(f"{fiche}/rattacher", data={"demande": demande})
    assert reponse.status_code == 200
    assert "Train pour Lyon" in essai.get(fiche).text
    assert "Train pour Lyon" not in autre.get(fiche).text


def test_rattachement_au_dela_du_plafond(valideur: TestClient, essai: TestClient) -> None:
    fiche, demande = creer_budget(valideur, "100"), creer_demande(essai, "150")
    reponse = valideur.post(f"{fiche}/rattacher", data={"demande": demande})
    assert reponse.status_code == 409
    assert "il reste 100.00 €" in reponse.text


def test_rattachement_reserve_aux_valideurs(valideur: TestClient, essai: TestClient) -> None:
    fiche, demande = creer_budget(valideur), creer_demande(essai)
    assert essai.post(f"{fiche}/rattacher", data={"demande": demande}).status_code == 403


def test_budget_inconnu(essai: TestClient) -> None:
    assert essai.get("/budgets/999").status_code == 404


def test_bilan_des_engagements(valideur: TestClient, essai: TestClient, autre: TestClient) -> None:
    fiche, demande = creer_budget(valideur), creer_demande(essai, "300")
    valideur.post(f"{fiche}/rattacher", data={"demande": demande})
    assert "300,00" in valideur.get("/budgets/bilan").text
    assert "Tes demandes" in essai.get("/budgets/bilan").text
    assert "300,00" not in autre.get("/budgets/bilan").text
