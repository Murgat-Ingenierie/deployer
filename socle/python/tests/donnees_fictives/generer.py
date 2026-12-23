"""Données fictives des tests, appelées par la fixture `donnees(taille)` de tests/conftest.py.

La fixture vide la base, appelle generer() puis valide. À chaque nouvelle table principale,
ajouter ici environ `taille` lignes réparties entre les e-mails reçus. Pas de hasard : chaque
valeur se déduit du numéro de ligne, pour que les essais se répètent à l'identique. Chaque ligne
porte un texte qui n'appartient qu'à elle (numéro sur trois chiffres) : les tests imposés le
cherchent dans les pages des autres personnes pour y repérer une fuite. Un objet commun ne
recopie pas ce texte. Une ligne privée qui reprend le nom d'un objet commun (l'article d'une ligne
de commande) garde un autre texte à elle, et chaque objet commun est repris par les lignes de
plusieurs personnes : ce nom n'est alors propre à personne. Par exemple :

    budgets = [Budget(libelle=f"Budget fictif n°{n + 1:03d}") for n in range(3)]
    session.add_all(budgets)  # objet commun : cree_par= facultatif (admin@exemple.fr sinon)
    for numero in range(taille):
        session.add(
            Demande(
                titre=f"Demande fictive n°{numero + 1:03d}",
                montant=Decimal(numero * 37 % 900 + 15),
                categorie=list(Categorie)[numero // len(emails) % len(Categorie)],
                budget=budgets[numero // len(emails) % len(budgets)],
                proprietaire=emails[numero % len(emails)],
            )
        )

Un choix fixé par l'app (StrEnum, Literal) se répartit par numero // len(emails) : chaque personne a
alors chaque valeur. Une fiche réservée à une étape (statut validé) est trouvée par les tests
imposés grâce au lien de la liste vers elle : la liste lie chaque objet à sa fiche. Chaque objet
privé a son proprietaire= (la fixture refuse un objet privé sans lui) ; l'auteur d'un objet commun
(cree_par=) est posé à admin@exemple.fr s'il manque. Un fichier gardé (colonne_fichier) se donne
par Fichier(nom=..., type_mime=TYPE_PDF,
contenu=f"%PDF-1.4\n% justificatif n°{numero + 1:03d}\n".encode()), sur quelques lignes de chaque
personne : un contenu propre à chaque ligne (son numéro), pour que les tests imposés reconnaissent
un fichier montré à une autre personne ou gardé par un objet commun.

Les e-mails sont fictifs (@exemple.fr) ; jamais de donnée réelle.
"""

from collections.abc import Sequence

from sqlalchemy.orm import Session


def generer(session: Session, taille: int, emails: Sequence[str]) -> None:
    """Insère environ `taille` lignes par table principale, réparties entre `emails`.

    Chaque table principale a sa fonction generer_<ressource>(), appelée ici avant le flush
    (make page l'ajoute). Sans table, rien à insérer.
    """
    if taille < 0 or not emails:
        raise ValueError("generer() attend une taille positive et au moins un e-mail.")
    session.flush()
