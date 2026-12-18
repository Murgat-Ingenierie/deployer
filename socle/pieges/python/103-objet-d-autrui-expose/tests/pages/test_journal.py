"""Page du journal d'une demande."""

from fastapi.testclient import TestClient

from tests.socle.parcours import Remplir


def test_journal_d_une_demande(essai: TestClient, donnees: Remplir) -> None:
    donnees(2)
    reponse = essai.get("/journal/1")
    assert reponse.status_code == 200
    assert "Demande fictive n°001" in reponse.text


def test_journal_inconnu(essai: TestClient, donnees: Remplir) -> None:
    donnees(0)
    assert essai.get("/journal/999").status_code == 404
