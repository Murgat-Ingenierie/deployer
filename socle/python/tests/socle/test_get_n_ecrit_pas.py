"""GET n'écrit jamais : moteur de lecture en query_only, parcours des pages sans trace en base.

Le parcours part de l'accueil et de chaque route GET de l'app, liée ou non depuis les pages,
paramètres remplis par les identifiants présents en base. Il vérifie d'abord qu'il a servi
chaque route à paramètre et vu des objets (constats_de_couverture).
"""

from collections import Counter
from dataclasses import dataclass

import pytest
from fastapi import FastAPI
from sqlalchemy import Connection
from sqlalchemy.exc import DBAPIError

from socle.base import Modele
from tests.socle.parcours import (
    LIMITE_PAGES_COMPLETE,
    Connecte,
    Profil,
    Remplir,
    Visite,
    chemins_de_depart,
    constats_de_couverture,
    contexte_socle,
    est_erreur_serveur,
    parcourir,
    profils,
)


@dataclass(frozen=True, slots=True)
class EtatDeLaBase:
    version: int  # PRAGMA data_version : change si une autre connexion a validé une écriture
    contenu: dict[str, Counter[str]]


def _etat(temoin: Connection) -> EtatDeLaBase:
    """Lu sur une connexion gardée ouverte tout le test, transaction refermée aussitôt."""
    version = int(temoin.exec_driver_sql("PRAGMA data_version").scalar_one())
    contenu = {
        table.name: Counter(repr(tuple(ligne)) for ligne in temoin.execute(table.select()))
        for table in Modele.metadata.sorted_tables
    }
    temoin.rollback()
    return EtatDeLaBase(version, contenu)


def _constats(profil: Profil, visite: Visite) -> list[str]:
    constats: list[str] = []
    for page in visite.pages:
        if est_erreur_serveur(page.reponse.statut):
            exception = f" ({page.reponse.exception})" if page.reponse.exception else ""
            constats.append(f"{profil.nom} GET {page.url} -> {page.reponse.statut}{exception}")
        constats += [f"{profil.nom} GET {page.url} écrit : {texte}" for texte in page.ecritures]
    return constats


def test_le_moteur_de_lecture_refuse_d_ecrire(app_essai: FastAPI) -> None:
    lecture = contexte_socle(app_essai).moteurs.lecture
    with lecture.connect() as connexion:
        assert connexion.exec_driver_sql("PRAGMA query_only").scalar_one() == 1
        with pytest.raises(DBAPIError):
            connexion.exec_driver_sql("CREATE TABLE socle_essai_ecriture (x INTEGER)")


def test_parcourir_les_pages_ne_change_pas_la_base(
    app_essai: FastAPI, connecte: Connecte, donnees: Remplir
) -> None:
    donnees(10)
    depart = chemins_de_depart(app_essai)
    lecture = contexte_socle(app_essai).moteurs.lecture
    with lecture.connect() as temoin:
        avant = _etat(temoin)
        parcours = [
            (profil, parcourir(profil.client, limite=LIMITE_PAGES_COMPLETE, depart=depart))
            for profil in profils(app_essai, connecte)
        ]
        apres = _etat(temoin)
    constats = [c for profil, visite in parcours for c in _constats(profil, visite)]
    assert not constats, "Pages GET en erreur ou qui écrivent :\n" + "\n".join(constats)
    vide = constats_de_couverture(app_essai, parcours)
    assert not vide, "Parcours sans objet de comparaison :\n" + "\n".join(vide)
    assert apres.version == avant.version, "Une écriture a été validée pendant le parcours GET."
    assert apres.contenu == avant.contenu, "Le contenu de la base a changé pendant le parcours GET."
