"""Page d'accueil : elle mène aux demandes et aux budgets."""

from fastapi.testclient import TestClient


def test_accueil_mene_aux_demandes_et_aux_budgets(essai: TestClient) -> None:
    reponse = essai.get("/")
    assert reponse.status_code == 200
    assert 'href="/demandes"' in reponse.text
    assert 'href="/budgets"' in reponse.text
