"""L'accueil répond à une personne connectée."""

from fastapi.testclient import TestClient


def test_accueil_repond(essai: TestClient) -> None:
    reponse = essai.get("/")
    assert reponse.status_code == 200
