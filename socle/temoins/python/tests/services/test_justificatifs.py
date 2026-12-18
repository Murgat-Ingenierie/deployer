"""Règles des justificatifs, essayées sur le service et une vraie base d'essai."""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.depots.demandes import DepotDemandes
from app.formulaires.demandes import FormDemande
from app.formulaires.justificatifs import FormJustificatif
from app.modeles.demandes import Demande, Statut
from app.services.demandes import Refus, ServiceDemandes
from app.services.justificatifs import Envoi, ServiceJustificatifs
from socle.erreurs import Introuvable
from socle.fichiers import TYPE_PDF, Fichier
from socle.identite import Personne
from tests.socle.parcours import Remplir, contexte_socle

ESSAI = "essai@exemple.fr"
AUTRE = "autre@exemple.fr"
FACTURE = b"%PDF-1.4 facture"


def envoi(fichier: bytes | None = FACTURE) -> Envoi:
    """Libellé et fichier envoyés ; fichier=None : aucun fichier choisi."""
    if fichier is None:
        return Envoi(FormJustificatif(libelle="Facture du train"), None)
    lu = Fichier(nom="facture.pdf", type_mime=TYPE_PDF, contenu=fichier)
    return Envoi(FormJustificatif(libelle="Facture du train"), lu)


@pytest.fixture
def session(app_essai: FastAPI, donnees: Remplir) -> Iterator[Session]:
    donnees(0)
    with Session(contexte_socle(app_essai).moteurs.ecriture) as ouverte:
        yield ouverte
        ouverte.rollback()


def _moi(email: str, roles: frozenset[str] = frozenset()) -> Personne:
    return Personne(email=email, roles_app=roles, admin=False, _bruts=frozenset())


def service(
    session: Session, email: str, roles: frozenset[str] = frozenset()
) -> ServiceJustificatifs:
    moi = _moi(email, roles)
    return ServiceJustificatifs(DepotDemandes(session, moi), moi)


def saisir(session: Session) -> Demande:
    moi = _moi(ESSAI)
    donnees = FormDemande(titre="Train", montant=Decimal("84.50"))
    demande = ServiceDemandes(DepotDemandes(session, moi), moi).creer(donnees)
    assert isinstance(demande, Demande)
    session.flush()
    return demande


def test_joindre_puis_relire(session: Session) -> None:
    demande = saisir(session)
    assert service(session, ESSAI).joindre(demande.id, envoi()) is demande
    session.flush()
    session.expire_all()
    assert service(session, ESSAI).fichier(demande.id).contenu == FACTURE


def test_regles_du_justificatif(session: Session) -> None:
    demande = saisir(session)
    assert isinstance(service(session, ESSAI).joindre(demande.id, envoi(fichier=None)), Refus)
    valideur = service(session, "valideur@exemple.fr", frozenset({"valideur"}))
    assert isinstance(valideur.joindre(demande.id, envoi()), Refus)
    demande.statut = Statut.VALIDEE.value
    assert isinstance(service(session, ESSAI).joindre(demande.id, envoi()), Refus)


def test_justificatif_invisible_pour_autrui(session: Session) -> None:
    demande = saisir(session)
    service(session, ESSAI).joindre(demande.id, envoi())
    session.flush()
    with pytest.raises(Introuvable):
        service(session, AUTRE).fichier(demande.id)
    with pytest.raises(Introuvable):
        service(session, AUTRE).joindre(demande.id, envoi())


def test_sans_fichier_seul_le_libelle_change(session: Session) -> None:
    demande = saisir(session)
    assert service(session, ESSAI).joindre(demande.id, envoi()) is demande
    session.flush()
    corrige = Envoi(FormJustificatif(libelle="Facture corrigée"), None)
    assert service(session, ESSAI).joindre(demande.id, corrige) is demande
    session.flush()
    session.expire_all()
    assert demande.justificatif_libelle == "Facture corrigée"
    assert service(session, ESSAI).fichier(demande.id).contenu == FACTURE
