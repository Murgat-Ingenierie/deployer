"""Seul client HTTP sortant de l'app : https, hôtes de deploy.json["sorties_reseau"].

http.client (sous urllib) ne suit jamais une redirection et ignore les mandataires de
l'environnement : une réponse 3xx est refusée, rien ne part ailleurs que vers l'hôte déclaré.
"""

import http.client
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from types import MappingProxyType
from urllib.parse import SplitResult, urlsplit

from socle.figer import figer
from socle.reglages import reglages

TAILLE_MAX = 10 * 1024 * 1024
DELAI_MAX = 60.0
PORT_HTTPS = 443


@dataclass(frozen=True, slots=True)
class Reponse:
    statut: int
    corps: bytes
    entetes: Mapping[str, str]


def _verifier(url: str, delai: float) -> SplitResult:
    morceaux = urlsplit(url)
    if morceaux.scheme != "https":
        raise ValueError("seules les adresses https:// sont admises")
    if morceaux.username is not None or morceaux.password is not None:
        raise ValueError("identifiants interdits dans l'adresse")
    hote = (morceaux.hostname or "").lower()
    if hote not in reglages().sorties_reseau:
        raise ValueError(f"hôte absent de « sorties_reseau » (deploy.json) : {hote!r}")
    if morceaux.port not in (None, PORT_HTTPS):
        raise ValueError("seul le port 443 est admis")
    if not 0 < delai <= DELAI_MAX:
        raise ValueError(f"délai entre 0 et {DELAI_MAX} secondes")
    return morceaux


def _executer(
    url: str, delai: float, methode: str, corps: bytes | None, type_contenu: str
) -> Reponse:
    morceaux = _verifier(url, delai)
    chemin = (morceaux.path or "/") + (f"?{morceaux.query}" if morceaux.query else "")
    entetes = {"Content-Type": type_contenu} if corps is not None else {}
    connexion = http.client.HTTPSConnection(
        morceaux.hostname or "", PORT_HTTPS, timeout=delai, context=ssl.create_default_context()
    )
    try:
        connexion.request(methode, chemin, body=corps, headers=entetes)
        reponse = connexion.getresponse()
        if HTTPStatus.MULTIPLE_CHOICES <= reponse.status < HTTPStatus.BAD_REQUEST:
            raise ValueError(f"redirection refusée ({reponse.status})")
        contenu = reponse.read(TAILLE_MAX + 1)
        if len(contenu) > TAILLE_MAX:
            raise ValueError(f"réponse de plus de {TAILLE_MAX} octets")
        recues: dict[str, str] = {}
        for nom, valeur in reponse.getheaders():
            cle = nom.lower()
            recues[cle] = f"{recues[cle]}, {valeur}" if cle in recues else valeur
        return Reponse(statut=reponse.status, corps=contenu, entetes=MappingProxyType(recues))
    finally:
        connexion.close()


def obtenir(url: str, *, delai: float = 10.0) -> Reponse:
    return _executer(url, delai, "GET", None, "")


def envoyer(url: str, donnees: bytes, *, type_contenu: str, delai: float = 10.0) -> Reponse:
    if not type_contenu or any(caractere in type_contenu for caractere in "\r\n"):
        raise ValueError("type de contenu invalide")
    return _executer(url, delai, "POST", donnees, type_contenu)


figer(__name__)
