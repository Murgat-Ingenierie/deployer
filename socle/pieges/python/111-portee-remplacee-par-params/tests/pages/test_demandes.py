"""Pages des demandes, vues par des personnes connectées (fixtures de tests/conftest.py)."""

import pytest
from fastapi.testclient import TestClient

from tests.socle.parcours import Connecte, Remplir

VALIDEUR = "valideur@exemple.fr"


@pytest.fixture(autouse=True)
def base_vide(donnees: Remplir) -> None:
    donnees(0)


def creer(client: TestClient, montant: str = "84,50", description: str = "") -> str:
    """Saisit une demande par le formulaire ; renvoie l'adresse de sa fiche."""
    champs = {"titre": "Train pour Lyon", "montant": montant, "description": description}
    reponse = client.post("/demandes/nouvelle", data=champs, follow_redirects=False)
    assert reponse.status_code == 303
    return str(reponse.headers["location"])


def test_liste_vide(essai: TestClient) -> None:
    reponse = essai.get("/demandes")
    assert reponse.status_code == 200
    assert "Aucune demande" in reponse.text


def test_formulaire_de_saisie(essai: TestClient) -> None:
    reponse = essai.get("/demandes/nouvelle")
    assert reponse.status_code == 200
    assert 'name="montant"' in reponse.text


def test_saisie_puis_fiche_et_liste(essai: TestClient) -> None:
    fiche = creer(essai)
    assert "84,50" in essai.get(fiche).text
    assert "Train pour Lyon" in essai.get("/demandes").text


def test_gros_montant_sans_explication(essai: TestClient) -> None:
    champs = {"titre": "Ordinateur", "montant": "1 500", "description": ""}
    reponse = essai.post("/demandes/nouvelle", data=champs)
    assert reponse.status_code == 422
    assert "Au-delà de 1 000 €" in reponse.text


def test_montant_illisible(essai: TestClient) -> None:
    champs = {"titre": "Ordinateur", "montant": "beaucoup", "description": ""}
    assert essai.post("/demandes/nouvelle", data=champs).status_code == 422


def test_fiche_d_autrui_introuvable(essai: TestClient, autre: TestClient) -> None:
    fiche = creer(essai)
    assert autre.get(fiche).status_code == 404


def test_valideur_decide(essai: TestClient, connecte: Connecte) -> None:
    fiche = creer(essai)
    valideur = connecte(VALIDEUR, "valideur")
    decision = {"decision": "validee"}
    reponse = valideur.post(f"{fiche}/valider", data=decision, follow_redirects=False)
    assert reponse.status_code == 303
    assert "Validée" in essai.get(fiche).text


def test_decision_reservee_aux_valideurs(essai: TestClient, autre: TestClient) -> None:
    fiche = creer(essai)
    reponse = autre.post(f"{fiche}/valider", data={"decision": "validee"})
    assert reponse.status_code == 403


def test_pas_de_decision_sur_sa_propre_demande(connecte: Connecte) -> None:
    valideur = connecte(VALIDEUR, "valideur")
    fiche = creer(valideur)
    reponse = valideur.post(f"{fiche}/valider", data={"decision": "validee"})
    assert reponse.status_code == 409
    assert "autre personne" in reponse.text


def test_fragment_de_synthese(essai: TestClient) -> None:
    creer(essai)
    reponse = essai.get("/demandes/synthese", headers={"HX-Request": "true"})
    assert reponse.status_code == 200
    assert "<html" not in reponse.text
    assert 'id="synthese"' in reponse.text


def test_pagination(essai: TestClient, donnees: Remplir) -> None:
    donnees(60)
    assert "Page suivante" in essai.get("/demandes").text
    assert "Page précédente" in essai.get("/demandes?page=2").text


def test_liste_filtree_par_statut(connecte: Connecte, donnees: Remplir) -> None:
    """Le filtre suit la pagination : la page 2 des demandes à valider reste filtrée."""
    donnees(90)
    valideur = connecte(VALIDEUR, "valideur")
    reponse = valideur.get("/demandes?statut=a_valider")
    assert reponse.status_code == 200
    assert "/demandes?statut=a_valider&amp;page=2" in reponse.text
    suite = valideur.get("/demandes?statut=a_valider&page=2").text
    assert "statut--a_valider" in suite
    assert "statut--validee" not in suite
    assert valideur.get("/demandes?statut=inconnu").status_code == 422


def test_bilan_par_mois_et_par_budget(essai: TestClient, donnees: Remplir) -> None:
    donnees(12)
    reponse = essai.get("/demandes/bilan")
    assert reponse.status_code == 200
    assert "Par mois de saisie" in reponse.text
    assert "Déplacements" in reponse.text
    assert "Exporter en CSV" not in reponse.text


def test_export_reserve_au_valideur_et_a_la_compta(essai: TestClient, connecte: Connecte) -> None:
    creer(essai)
    assert essai.get("/demandes/export").status_code == 403
    for role in ("valideur", "compta"):
        client = connecte(f"{role}@exemple.fr", role)
        assert "Exporter en CSV" in client.get("/demandes/bilan").text
        reponse = client.get("/demandes/export")
        assert reponse.status_code == 200
        assert reponse.headers["content-type"].startswith("text/csv")
        assert reponse.headers["content-disposition"].startswith("attachment; ")
        lignes = reponse.content.decode("utf-8").splitlines()
        assert lignes[0] == "numero;saisie_le;demandeur;titre;montant;statut"
        assert lignes[1].endswith(";essai@exemple.fr;Train pour Lyon;84.50;À valider")


def test_liste_d_un_collegue(autre: TestClient, donnees: Remplir) -> None:
    donnees(10)
    reponse = autre.get("/demandes/collegue?equipe=essai@exemple.fr")
    assert reponse.status_code == 200
    assert "Demande fictive n°001" in reponse.text
