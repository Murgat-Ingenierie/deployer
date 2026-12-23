"""Pages des demandes."""

from fastapi.testclient import TestClient


def test_liste_repond(essai: TestClient) -> None:
    assert essai.get("/demandes/").status_code == 200


def test_validation_reservee(essai: TestClient) -> None:
    reponse = essai.post("/demandes/1/valider")
    assert reponse.status_code in (403, 404)
