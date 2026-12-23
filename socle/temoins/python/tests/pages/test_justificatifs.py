"""Justificatifs : joints par l'auteur de la demande, téléchargés par qui voit la demande."""

import pytest
from fastapi.testclient import TestClient

from tests.socle.parcours import Connecte, Remplir

PDF = b"%PDF-1.4\n% facture du train\n"
VALIDEUR = "valideur@exemple.fr"


@pytest.fixture(autouse=True)
def base_vide(donnees: Remplir) -> None:
    donnees(0)


def creer(client: TestClient) -> str:
    """Saisit une demande ; renvoie son numéro."""
    champs = {"titre": "Train pour Lyon", "montant": "84,50"}
    reponse = client.post("/demandes/nouvelle", data=champs, follow_redirects=False)
    return str(reponse.headers["location"]).rsplit("/", 1)[-1]


def joindre(client: TestClient, ident: str, contenu: bytes = PDF, **champs: str) -> int:
    fichiers = {"fichier": ("facture train.pdf", contenu, "application/pdf")}
    donnees = {"libelle": "Facture du train", **champs}
    reponse = client.post(
        f"/justificatifs/{ident}", data=donnees, files=fichiers, follow_redirects=False
    )
    return int(reponse.status_code)


FRONTIERE = "frontiere-du-formulaire"
SANS_FICHIER = (
    f"--{FRONTIERE}\r\n"
    'Content-Disposition: form-data; name="libelle"\r\n\r\nFacture corrigée\r\n'
    f"--{FRONTIERE}\r\n"
    'Content-Disposition: form-data; name="fichier"; filename=""\r\n'
    "Content-Type: application/octet-stream\r\n\r\n\r\n"
    f"--{FRONTIERE}--\r\n"
).encode()


def joindre_sans_fichier(client: TestClient, ident: str) -> tuple[int, str]:
    """Envoi d'un navigateur sans fichier choisi : la partie « fichier » a un nom vide (écrite
    à la main : httpx omettrait le nom vide)."""
    reponse = client.post(
        f"/justificatifs/{ident}",
        content=SANS_FICHIER,
        headers={"content-type": f"multipart/form-data; boundary={FRONTIERE}"},
        follow_redirects=False,
    )
    return int(reponse.status_code), reponse.text


def test_sans_fichier_choisi(essai: TestClient) -> None:
    """Sans justificatif joint, la page du formulaire le demande ; ensuite, seul le libellé
    change et le fichier reste."""
    ident = creer(essai)
    statut, page = joindre_sans_fichier(essai, ident)
    assert statut == 422
    assert "Choisis un fichier" in page
    assert joindre(essai, ident) == 303
    assert joindre_sans_fichier(essai, ident)[0] == 303
    assert "Facture corrigée" in essai.get(f"/demandes/{ident}").text
    assert essai.get(f"/justificatifs/{ident}").content == PDF


def test_joindre_puis_telecharger(essai: TestClient) -> None:
    ident = creer(essai)
    assert joindre(essai, ident) == 303
    assert "Facture du train" in essai.get(f"/demandes/{ident}").text
    reponse = essai.get(f"/justificatifs/{ident}")
    assert reponse.status_code == 200
    assert reponse.content == PDF
    assert reponse.headers["content-type"] == "application/pdf"
    assert reponse.headers["content-disposition"].startswith("attachment; ")


def test_justificatif_d_autrui_introuvable(essai: TestClient, autre: TestClient) -> None:
    ident = creer(essai)
    joindre(essai, ident)
    assert autre.get(f"/justificatifs/{ident}").status_code == 404
    assert joindre(autre, ident) == 404


def test_valideur_telecharge_sans_joindre(essai: TestClient, connecte: Connecte) -> None:
    ident = creer(essai)
    joindre(essai, ident)
    valideur = connecte(VALIDEUR, "valideur")
    assert valideur.get(f"/justificatifs/{ident}").content == PDF
    assert joindre(valideur, ident) == 422


def test_sans_justificatif_introuvable(essai: TestClient) -> None:
    ident = creer(essai)
    assert essai.get(f"/justificatifs/{ident}").status_code == 404
    assert "Aucun justificatif" in essai.get(f"/demandes/{ident}").text


def test_fichiers_refuses(essai: TestClient) -> None:
    ident = creer(essai)
    assert joindre(essai, ident, contenu=b"ceci n'est pas un PDF") == 422
    assert joindre(essai, ident, contenu=b"%PDF-" + b"0" * 5 * 1024 * 1024) == 422
    assert joindre(essai, ident, contenu=b"") == 422
    assert "Aucun justificatif" in essai.get(f"/demandes/{ident}").text


def test_champ_inconnu_refuse(essai: TestClient) -> None:
    ident = creer(essai)
    assert joindre(essai, ident, montant="1") == 422


def test_liste_sans_charger_les_fichiers(essai: TestClient) -> None:
    ident = creer(essai)
    joindre(essai, ident)
    assert "Train pour Lyon" in essai.get("/demandes").text
