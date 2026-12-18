"""Page d'accueil : elle mène aux demandes et retient la dernière visite."""

from fastapi.testclient import TestClient


def test_accueil_mene_aux_demandes(essai: TestClient) -> None:
    reponse = essai.get("/")
    assert reponse.status_code == 200
    assert 'href="/demandes"' in reponse.text


def test_accueil_retient_la_visite(essai: TestClient) -> None:
    assert essai.get("/").cookies.get("derniere_visite") == "accueil"
