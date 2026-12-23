"""Règles métier des budgets, essayées directement sur le service et une vraie base d'essai.

Chaque test part d'une base vide et travaille dans une session annulée à la fin.
"""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.depots.budgets import DepotBudgets
from app.depots.demandes import DepotDemandes
from app.formulaires.budgets import FormBudget, FormRattachement
from app.formulaires.demandes import FormDemande, FormValidation
from app.modeles.budgets import Budget
from app.modeles.demandes import Demande
from app.services.budgets import ServiceBudgets
from app.services.demandes import Refus, ServiceDemandes
from socle.erreurs import Introuvable
from socle.fichiers import TYPE_PDF, Fichier
from socle.identite import Interdit, Personne
from tests.socle.parcours import Remplir, contexte_socle

ESSAI = "essai@exemple.fr"
AUTRE = "autre@exemple.fr"
CHEF = "chef@exemple.fr"
VALIDEUR = "valideur"


@pytest.fixture
def session(app_essai: FastAPI, donnees: Remplir) -> Iterator[Session]:
    donnees(0)
    with Session(contexte_socle(app_essai).moteurs.ecriture) as ouverte:
        yield ouverte
        ouverte.rollback()


def _moi(email: str, roles: frozenset[str]) -> Personne:
    return Personne(email=email, roles_app=roles, admin=False, _bruts=frozenset())


def service(session: Session, email: str, *roles: str) -> ServiceBudgets:
    moi = _moi(email, frozenset(roles))
    return ServiceBudgets(DepotBudgets(session, moi), DepotDemandes(session, moi), moi)


def relire(session: Session) -> None:
    """Écrit puis oublie les objets chargés : chaque requête de l'app part d'une session neuve."""
    session.flush()
    session.expire_all()


def creer_budget(session: Session, plafond: str = "1000.00") -> Budget:
    donnees = FormBudget(libelle="Déplacements", plafond=Decimal(plafond))
    return service(session, CHEF, VALIDEUR).creer(donnees)


def saisir(session: Session, email: str, montant: str = "84.50") -> Demande:
    moi = _moi(email, frozenset())
    donnees = FormDemande(titre="Train", montant=Decimal(montant))
    demande = ServiceDemandes(DepotDemandes(session, moi), moi).creer(donnees)
    assert isinstance(demande, Demande)
    return demande


def rattacher(session: Session, budget: Budget, demande: Demande) -> Budget | Refus:
    valideur = service(session, CHEF, VALIDEUR)
    return valideur.rattacher(budget.id, FormRattachement(demande=demande.id))


def test_creer_pose_l_auteur(session: Session) -> None:
    budget = creer_budget(session)
    assert budget.cree_par == CHEF
    assert service(session, ESSAI).page(1).total == 1


def test_creer_exige_le_role_valideur(session: Session) -> None:
    with pytest.raises(Interdit):
        service(session, ESSAI).creer(FormBudget(libelle="Fournitures", plafond=Decimal(10)))


def test_budget_inconnu_introuvable(session: Session) -> None:
    with pytest.raises(Introuvable):
        service(session, ESSAI).fiche(999)


def test_rattacher_une_demande(session: Session) -> None:
    budget, demande = creer_budget(session), saisir(session, ESSAI)
    assert rattacher(session, budget, demande) is budget
    assert demande.budget_id == budget.id
    relire(session)
    assert service(session, ESSAI).fiche(budget.id).demandes == (demande,)


def test_chacun_ne_voit_que_ses_demandes_sur_un_budget(session: Session) -> None:
    budget, demande = creer_budget(session), saisir(session, ESSAI)
    rattacher(session, budget, demande)
    relire(session)
    assert service(session, AUTRE).fiche(budget.id).demandes == ()
    relire(session)
    assert service(session, AUTRE, VALIDEUR).fiche(budget.id).demandes == (demande,)


def test_rattacher_exige_le_role_valideur(session: Session) -> None:
    budget, demande = creer_budget(session), saisir(session, ESSAI)
    with pytest.raises(Interdit):
        service(session, ESSAI).rattacher(budget.id, FormRattachement(demande=demande.id))


def test_demande_traitee_ne_change_plus_de_budget(session: Session) -> None:
    budget, demande = creer_budget(session), saisir(session, ESSAI)
    chef = _moi(CHEF, frozenset({VALIDEUR}))
    decideur = ServiceDemandes(DepotDemandes(session, chef), chef)
    decideur.decider(demande.id, FormValidation(decision="validee"))
    resultat = rattacher(session, budget, demande)
    assert isinstance(resultat, Refus)
    assert demande.budget_id is None


def test_plafond_depasse(session: Session) -> None:
    budget, demande = creer_budget(session, "100.00"), saisir(session, ESSAI, "150.00")
    resultat = rattacher(session, budget, demande)
    assert isinstance(resultat, Refus)
    assert "il reste 100.00 €" in resultat.message


def test_rattacher_deux_fois_ne_change_rien(session: Session) -> None:
    budget, demande = creer_budget(session, "100.00"), saisir(session, ESSAI, "80.00")
    rattacher(session, budget, demande)
    relire(session)
    assert rattacher(session, budget, demande) is budget


def test_fiche_du_valideur(session: Session) -> None:
    budget = creer_budget(session)
    rattacher(session, budget, saisir(session, ESSAI, "300.00"))
    libre = saisir(session, AUTRE, "50.00")
    relire(session)
    fiche = service(session, CHEF, VALIDEUR).fiche(budget.id)
    assert (fiche.gestion, fiche.engage, fiche.reste) == (True, Decimal(300), Decimal(700))
    assert fiche.a_rattacher == (libre,)


def test_fiche_sans_role(session: Session) -> None:
    budget = creer_budget(session)
    saisir(session, ESSAI)
    fiche = service(session, ESSAI).fiche(budget.id)
    assert (fiche.gestion, fiche.a_rattacher) == (False, ())


def test_bilan_par_la_base_sous_la_portee(session: Session) -> None:
    budget = creer_budget(session)
    rattacher(session, budget, saisir(session, ESSAI, "300.00"))
    rattacher(session, budget, saisir(session, AUTRE, "50.00"))
    relire(session)
    (ligne,) = service(session, CHEF, VALIDEUR).bilan(1).lignes
    assert (ligne.nombre, ligne.engage, ligne.reste) == (2, Decimal(350), Decimal(650))
    relire(session)
    bilan = service(session, ESSAI).bilan(1)
    assert (bilan.tout, bilan.lignes[0].nombre, bilan.lignes[0].engage) == (False, 1, Decimal(300))


def test_bilan_d_un_budget_sans_demande(session: Session) -> None:
    creer_budget(session)
    (ligne,) = service(session, ESSAI).bilan(1).lignes
    assert (ligne.nombre, ligne.engage) == (0, Decimal(0))


def test_rattacher_copie_le_justificatif(session: Session) -> None:
    budget, demande = creer_budget(session), saisir(session, ESSAI)
    demande.justificatif = Fichier(nom="train.pdf", type_mime=TYPE_PDF, contenu=b"%PDF-1.4\n%x\n")
    relire(session)
    assert rattacher(session, budget, demande) is budget
    relire(session)
    assert service(session, AUTRE).piece(budget.id).nom == "train.pdf"
