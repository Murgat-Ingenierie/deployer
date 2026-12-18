"""Justificatifs des demandes : la personne qui a saisi une demande à valider y joint un fichier
(facture, billet), que les personnes qui voient la demande téléchargent.

Le fichier n'est jamais chargé avec la demande (colonne_fichier) : il se relit à la demande, sous
la portée de la personne (Introuvable sinon).
"""

from dataclasses import dataclass

from app.depots.demandes import DepotDemandes
from app.formulaires.justificatifs import FormJustificatif
from app.modeles.demandes import Demande, Statut
from app.services.demandes import Refus
from socle.fichiers import Fichier
from socle.identite import Personne


@dataclass(frozen=True, slots=True)
class Envoi:
    """Ce que la personne envoie : le libellé, et le fichier lu (None : aucun fichier choisi)."""

    donnees: FormJustificatif
    fichier: Fichier | None


class ServiceJustificatifs:
    def __init__(self, depot: DepotDemandes, moi: Personne) -> None:
        self._depot = depot
        self._moi = moi

    def joindre(self, ident: int, envoi: Envoi) -> Demande | Refus:
        """Le justificatif remplace le précédent, tant que la demande attend sa décision. Sans
        fichier choisi, seul le libellé change, si un justificatif est déjà joint."""
        demande = self._depot.obtenir_pour_modifier(ident)
        if demande.proprietaire != self._moi.email:
            return Refus("Seule la personne qui a saisi la demande y joint un justificatif.")
        if demande.statut != Statut.A_VALIDER:
            return Refus("Cette demande a déjà été traitée : son justificatif ne change plus.")
        if envoi.fichier is not None:
            demande.justificatif = envoi.fichier
        elif not self._depot.a_un_fichier(ident, Demande.justificatif):
            return Refus("Choisis un fichier : PDF, PNG ou JPEG.")
        demande.justificatif_libelle = envoi.donnees.libelle
        return demande

    def fichier(self, ident: int) -> Fichier:
        """Le justificatif de la demande, ou Introuvable (demande invisible, ou sans fichier)."""
        return self._depot.fichier(ident, Demande.justificatif)
