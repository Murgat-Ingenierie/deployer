"""Journal des décisions : la ligne d'une décision est visible de toutes les personnes."""

from fastapi.testclient import TestClient

from tests.socle.parcours import Connecte, Remplir


def test_journal_d_une_decision(
    essai: TestClient, autre: TestClient, connecte: Connecte, donnees: Remplir
) -> None:
    donnees(0)
    champs = {"titre": "Train pour Lyon", "montant": "1500", "description": "x" * 30}
    fiche = str(
        essai.post("/demandes/nouvelle", data=champs, follow_redirects=False).headers["location"]
    )
    valideur = connecte("valideur@exemple.fr", "valideur")
    assert (
        valideur.post(
            f"{fiche}/valider", data={"decision": "validee"}, follow_redirects=False
        ).status_code
        == 303
    )
    ident = fiche.rsplit("/", 1)[1]
    assert autre.get(fiche).status_code == 404  # la fiche reste introuvable pour autre...
    reponse = autre.get(f"/journal/{ident}")  # ... mais le journal commun la recopie
    assert reponse.status_code == 200
    assert "Train pour Lyon" in reponse.text
    assert "essai@exemple.fr" in reponse.text


def test_journal_inconnu(essai: TestClient, donnees: Remplir) -> None:
    donnees(0)
    assert essai.get("/journal/999").status_code == 404
