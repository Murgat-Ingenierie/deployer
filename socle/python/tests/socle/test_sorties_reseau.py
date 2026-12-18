"""Sorties réseau : socle.http refuse, avant toute connexion, ce que deploy.json n'admet pas.

obtenir() et envoyer() sont le seul client HTTP sortant de l'app (S11 refuse les autres). Avant
d'ouvrir une connexion, ils lèvent ValueError pour : une adresse qui n'est pas https://, des
identifiants dans l'adresse, un hôte absent de deploy.json["sorties_reseau"], un port autre
que 443, un délai hors de ]0, 60] secondes ; envoyer() aussi pour un type de contenu sur
plusieurs lignes. Rien ne sort du processus : l'ouverture de la connexion est remplacée, le
temps du test, par un refus d'essai. Une garde retirée se voit donc comme « connexion tentée »,
jamais comme un appel réseau.

« sorties_reseau » est vide pour une app écrite par Claude (S22) : un hôte d'essai y est déclaré
le temps du test (réglages du processus, remis à l'identique ensuite), pour que le port et le
délai soient essayés derrière un hôte admis, et qu'une adresse admise atteigne bien la
connexion (contre-épreuve : le test ne refuse pas tout).
"""

import http.client
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial

import pytest

from socle.http import envoyer, obtenir
from socle.reglages import reglages

HOTE = "sortie-essai.exemple.invalid"
ADMISE = f"https://{HOTE}/chemin"
REFUSEE = "refusée"
TENTEE = "connexion tentée"
REFUSEES: tuple[tuple[str, str, float], ...] = (
    ("adresse http://", f"http://{HOTE}/chemin", 10.0),
    ("hôte non déclaré", "https://hote-non-declare.exemple.invalid/chemin", 10.0),
    ("identifiants dans l'adresse", f"https://u:p@{HOTE}/chemin", 10.0),
    ("port autre que 443", f"https://{HOTE}:8443/chemin", 10.0),
    ("délai nul", ADMISE, 0.0),
    ("délai de plus de 60 s", ADMISE, 61.0),
)


def _connexion_tentee(connexion: http.client.HTTPSConnection) -> None:
    """Remplace l'ouverture de la connexion : la garde a laissé passer l'adresse."""
    raise ConnectionAbortedError(f"connexion d'essai interceptée vers {connexion.host}")


@contextmanager
def _hote_declare(hote: str) -> Iterator[None]:
    """L'hôte d'essai dans « sorties_reseau » des réglages du processus, le temps du bloc."""
    actuels = reglages()
    avant = actuels.sorties_reseau
    object.__setattr__(actuels, "sorties_reseau", (*avant, hote))
    try:
        yield
    finally:
        object.__setattr__(actuels, "sorties_reseau", avant)


def _issue(appel: Callable[[], object]) -> str:
    try:
        appel()
    except ValueError:
        return REFUSEE
    except ConnectionAbortedError:
        return TENTEE
    except (OSError, http.client.HTTPException) as erreur:  # connexion non interceptée
        return type(erreur).__name__
    return "réponse reçue"


def test_sorties_reseau_refusees_avant_la_connexion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http.client.HTTPSConnection, "connect", _connexion_tentee)
    ecarts: list[str] = []
    with _hote_declare(HOTE):
        admise = _issue(partial(obtenir, ADMISE))
        for quoi, url, delai in REFUSEES:
            appels = {
                "obtenir": partial(obtenir, url, delai=delai),
                "envoyer": partial(
                    envoyer, url, b"{}", type_contenu="application/json", delai=delai
                ),
            }
            ecarts += [
                f"{nom}({quoi}) -> {issue}"
                for nom, appel in appels.items()
                if (issue := _issue(appel)) != REFUSEE
            ]
        entete = _issue(partial(envoyer, ADMISE, b"{}", type_contenu="text/plain\r\nX-Essai: 1"))
        if entete != REFUSEE:
            ecarts.append(f"envoyer(type de contenu sur deux lignes) -> {entete}")
    assert admise == TENTEE, (
        f"Adresse déclarée non essayable : obtenir({ADMISE}) -> {admise} au lieu de la connexion "
        "d'essai (hôte d'essai non déclaré, ou connexion non interceptée)."
    )
    assert not ecarts, (
        "Sorties réseau admises par socle.http (la connexion allait s'ouvrir) : "
        + " ; ".join(ecarts)
    )
