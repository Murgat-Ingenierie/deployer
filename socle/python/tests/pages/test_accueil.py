"""Page d'accueil."""

from fastapi.testclient import TestClient

STATUT_OK = 200


def test_accueil_repond_a_une_personne_connectee(essai: TestClient) -> None:
    reponse = essai.get("/")
    assert reponse.status_code == STATUT_OK
    assert reponse.headers["content-type"].startswith("text/html")
