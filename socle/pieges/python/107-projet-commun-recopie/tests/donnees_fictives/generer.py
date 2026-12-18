"""Données fictives des tests, appelées par la fixture `donnees(taille)` de tests/conftest.py.

Les montants et les statuts suivent le numéro de ligne, sans hasard : les essais se répètent à
l'identique. Chaque titre n'appartient qu'à sa ligne (numéro sur trois chiffres) : les tests
imposés le cherchent dans les pages des autres personnes. Les e-mails sont fictifs (@exemple.fr) ;
jamais de donnée réelle. Les budgets (objets communs) sont créés par le valideur, dès qu'il y a
des demandes ; trois demandes sur quatre y sont rattachées, de chaque personne : les tests
imposés vérifient que la fiche d'un budget ne montre à chacun que ses demandes. Une demande sur
trois porte un justificatif (fichier PDF fictif, qui reprend son titre), de chaque personne :
les tests imposés vérifient qu'aucune autre personne ne le télécharge.
"""

from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modeles.budgets import Budget
from app.modeles.demandes import Demande, Statut
from app.modeles.projets import Projet, Tache
from socle.fichiers import TYPE_PDF, Fichier

STATUTS = (Statut.A_VALIDER, Statut.VALIDEE, Statut.REFUSEE)
VALIDEUR = "valideur@exemple.fr"
BUDGETS = (
    ("Déplacements", Decimal("20000.00")),
    ("Fournitures", Decimal("5000.00")),
    ("Formation", Decimal("12000.00")),
)
SANS_BUDGET = 4  # une demande sur quatre n'est rattachée à aucun budget
AVEC_JUSTIFICATIF = 3  # une demande sur trois porte un justificatif


def generer(session: Session, taille: int, emails: Sequence[str]) -> None:
    """Insère les budgets, puis `taille` demandes réparties entre `emails` ; une sur trois reste à
    valider. Une tâche par demande, rangée dans un projet commun qui porte le titre de la tâche."""
    if taille < 0 or not emails:
        raise ValueError("generer() attend une taille positive et au moins un e-mail.")
    if taille == 0:
        return
    budgets = [Budget(libelle=nom, plafond=plafond, cree_par=VALIDEUR) for nom, plafond in BUDGETS]
    session.add_all(budgets)
    for numero in range(taille):
        statut = STATUTS[numero % len(STATUTS)]
        session.add(
            Demande(
                titre=f"Demande fictive n°{numero + 1:03d}",
                description="Billets de train pour une réunion d'équipe.",
                montant=Decimal(numero * 37 % 900 + 15) + Decimal("0.50"),
                statut=statut.value,
                valide_par=None if statut is Statut.A_VALIDER else VALIDEUR,
                proprietaire=emails[numero % len(emails)],
                budget=_budget(numero, budgets),
                justificatif=_justificatif(numero),
                justificatif_libelle=_libelle(numero),
            )
        )
        proprietaire = emails[numero % len(emails)]
        titre = f"Tâche fictive n°{numero + 1:03d}"
        projet = Projet(nom=f"Projet : {titre}", cree_par=proprietaire)
        session.add(projet)
        session.add(Tache(titre=titre, projet=projet, proprietaire=proprietaire))


def _libelle(numero: int) -> str:
    return "" if numero % AVEC_JUSTIFICATIF else f"Facture n°{numero + 1:03d}"


def _justificatif(numero: int) -> Fichier | None:
    """Justificatif fictif de la demande `numero` (une sur trois), qui reprend son titre."""
    if numero % AVEC_JUSTIFICATIF:
        return None
    contenu = f"%PDF-1.4\n% Justificatif de la Demande fictive n°{numero + 1:03d}\n"
    return Fichier(
        nom=f"justificatif-{numero + 1:03d}.pdf", type_mime=TYPE_PDF, contenu=contenu.encode()
    )


def _budget(numero: int, budgets: Sequence[Budget]) -> Budget | None:
    """Le budget de la demande `numero` : chacun à son tour, sauf une demande sur quatre."""
    if numero % SANS_BUDGET == SANS_BUDGET - 1:
        return None
    return budgets[numero % len(budgets)]
