"""Règles métier des demandes, essayées directement sur le service et une vraie base d'essai.

Chaque test part d'une base vide et travaille dans une session annulée à la fin.
"""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.depots.demandes import DepotDemandes
from app.formulaires.demandes import FormDemande, FormValidation
from app.modeles.budgets import Budget
from app.modeles.demandes import Demande, Statut
from app.services.demandes import LigneDeBilan, Refus, ServiceDemandes
from socle.erreurs import Introuvable
from socle.identite import Interdit, Personne
from tests.socle.parcours import Remplir, contexte_socle

ESSAI = "essai@exemple.fr"
AUTRE = "autre@exemple.fr"
VALIDEUR = "valideur"


@pytest.fixture
def session(app_essai: FastAPI, donnees: Remplir) -> Iterator[Session]:
    donnees(0)
    with Session(contexte_socle(app_essai).moteurs.ecriture) as ouverte:
        yield ouverte
        ouverte.rollback()


def service(session: Session, email: str, *roles: str) -> ServiceDemandes:
    moi = Personne(email=email, roles_app=frozenset(roles), admin=False, _bruts=frozenset())
    return ServiceDemandes(DepotDemandes(session, moi), moi)


def saisir(session: Session, email: str, montant: str = "84.50", description: str = "") -> Demande:
    """Crée une demande valide au nom de `email`."""
    donnees = FormDemande(titre="Train", montant=Decimal(montant), description=description)
    demande = service(session, email).creer(donnees)
    assert isinstance(demande, Demande)
    return demande


def test_creer_pose_l_auteur_et_le_statut(session: Session) -> None:
    demande = saisir(session, ESSAI)
    assert demande.proprietaire == ESSAI
    assert demande.statut == Statut.A_VALIDER
    assert demande.libelle_statut == "À valider"


def test_gros_montant_sans_explication_refuse(session: Session) -> None:
    donnees = FormDemande(titre="Ordinateur", montant=Decimal("1500"))
    resultat = service(session, ESSAI).creer(donnees)
    assert isinstance(resultat, Refus)
    assert resultat.message.startswith("Au-delà de 1 000 €")


def test_gros_montant_explique_accepte(session: Session) -> None:
    demande = saisir(session, ESSAI, "1500", "Remplacement du poste de l'accueil, tombé en panne.")
    assert demande.montant == Decimal("1500")


def test_chacun_voit_ses_demandes_le_valideur_toutes(session: Session) -> None:
    saisir(session, ESSAI)
    saisir(session, AUTRE)
    assert service(session, ESSAI).page(1).total == 1
    assert service(session, ESSAI, VALIDEUR).page(1).total == 2


def test_fiche_d_autrui_introuvable(session: Session) -> None:
    demande = saisir(session, ESSAI)
    with pytest.raises(Introuvable):
        service(session, AUTRE).fiche(demande.id)


def test_valideur_valide_la_demande_d_un_autre(session: Session) -> None:
    demande = saisir(session, ESSAI)
    valideur = service(session, AUTRE, VALIDEUR)
    resultat = valideur.decider(demande.id, FormValidation(decision="validee"))
    assert resultat is demande
    assert demande.statut == Statut.VALIDEE
    assert demande.valide_par == AUTRE


def test_valideur_refuse(session: Session) -> None:
    demande = saisir(session, ESSAI)
    service(session, AUTRE, VALIDEUR).decider(demande.id, FormValidation(decision="refusee"))
    assert demande.statut == Statut.REFUSEE


def test_pas_de_decision_sur_sa_propre_demande(session: Session) -> None:
    demande = saisir(session, ESSAI)
    resultat = service(session, ESSAI, VALIDEUR).decider(
        demande.id, FormValidation(decision="validee")
    )
    assert isinstance(resultat, Refus)
    assert demande.statut == Statut.A_VALIDER


def test_une_demande_se_decide_une_seule_fois(session: Session) -> None:
    demande = saisir(session, ESSAI)
    valideur = service(session, AUTRE, VALIDEUR)
    valideur.decider(demande.id, FormValidation(decision="refusee"))
    resultat = valideur.decider(demande.id, FormValidation(decision="validee"))
    assert isinstance(resultat, Refus)
    assert demande.statut == Statut.REFUSEE


def test_decider_exige_le_role_valideur(session: Session) -> None:
    demande = saisir(session, ESSAI)
    with pytest.raises(Interdit):
        service(session, AUTRE).decider(demande.id, FormValidation(decision="validee"))


def test_qui_peut_decider(session: Session) -> None:
    demande = saisir(session, ESSAI)
    assert service(session, AUTRE, VALIDEUR).peut_decider(demande)
    assert not service(session, ESSAI, VALIDEUR).peut_decider(demande)
    assert not service(session, AUTRE).peut_decider(demande)


def test_synthese_des_montants(session: Session) -> None:
    saisir(session, ESSAI, "84.50")
    saisir(session, ESSAI, "15.50")
    validee = saisir(session, ESSAI, "200")
    service(session, AUTRE, VALIDEUR).decider(validee.id, FormValidation(decision="validee"))
    synthese = service(session, ESSAI).synthese()
    assert synthese.nombre == 3
    assert synthese.a_valider == 2
    assert synthese.montant_a_valider == Decimal("100.00")
    assert synthese.montant_valide == Decimal("200.00")


def resume(lignes: list[LigneDeBilan]) -> list[tuple[str, int, Decimal]]:
    return [(ligne.cle, ligne.nombre, ligne.montant) for ligne in lignes]


def test_bilans_par_mois_et_par_budget(session: Session) -> None:
    budget = Budget(libelle="Déplacements", plafond=Decimal("1000"), cree_par=AUTRE)
    session.add(budget)
    saisir(session, ESSAI, "84.50").budget = budget
    saisir(session, ESSAI, "15.50")
    saisir(session, AUTRE, "10").budget = budget
    session.flush()
    ((mois, nombre, montant),) = resume(service(session, ESSAI).bilan_par_mois())
    assert (len(mois), nombre, montant) == (len("2026-01"), 2, Decimal("100.00"))
    assert resume(service(session, ESSAI, "compta").bilan_par_mois()) == [
        (mois, 3, Decimal("110.00"))
    ]
    assert resume(service(session, ESSAI).bilan_par_budget()) == [
        ("Déplacements", 1, Decimal("84.50"))
    ]
    assert resume(service(session, AUTRE, VALIDEUR).bilan_par_budget()) == [
        ("Déplacements", 2, Decimal("94.50"))
    ]


def test_export_csv_des_demandes_visibles(session: Session) -> None:
    saisir(session, ESSAI, "84.50")
    donnees = FormDemande(titre="=SOMME(A1:A9)", montant=Decimal("10.00"))
    assert isinstance(service(session, AUTRE).creer(donnees), Demande)
    session.flush()
    session.expire_all()
    lignes = service(session, ESSAI, "compta").export().contenu.decode("utf-8").splitlines()
    assert lignes[0] == "numero;saisie_le;demandeur;titre;montant;statut"
    assert len(lignes) == 3
    assert lignes[2].endswith(";autre@exemple.fr;'=SOMME(A1:A9);10.00;À valider")
    assert len(service(session, ESSAI).export().contenu.decode("utf-8").splitlines()) == 2
    assert service(session, AUTRE, "compta").peut_exporter()
    assert not service(session, AUTRE).peut_exporter()


def test_titre_sans_les_espaces_autour() -> None:
    """Le formulaire retire les espaces autour du titre (str_strip_whitespace du socle)."""
    saisie = FormDemande(titre="  Train pour Lyon  ", montant=Decimal("10"))
    assert saisie.titre == "Train pour Lyon"


def test_titre_fait_d_espaces_refuse_par_le_formulaire() -> None:
    """Un titre fait d'espaces est refusé avant le service (min_length après le retrait)."""
    with pytest.raises(ValidationError):
        FormDemande(titre="      ", montant=Decimal("10"))
