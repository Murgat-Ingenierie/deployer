"""Outil partagé des tests imposés : routes de l'app, parcours des pages, mesures.

Tout est découvert à l'exécution (routes, rôles exigés, liens des pages, identifiants en base) :
les tests valent pour n'importe quelle app posée sur le socle. Les parcours partent de l'accueil
et de chaque route GET de l'app, liée ou non. Les paramètres de chemin et de requête sont remplis :
entiers par les identifiants existants (obligatoires ou non), textes par une valeur d'essai,
booléens, dates et énumérations par leurs valeurs. Une route GET dont un paramètre obligatoire ne
se remplit pas est un échec explicite (constats_de_couverture).

Un parcours n'est jamais vide en silence : chaque test qui parcourt vérifie qu'il a vu au moins
une page réussie de chaque route GET à paramètre, des objets d'essai pour chaque personne d'essai,
et, pour chaque personne qui parcourt, au moins une page qui montre l'un de ses objets. Une page
qui lève une exception devient une page 500 qui la nomme : le parcours continue, et chaque test
qui parcourt échoue par un assert qui cite la page et l'exception (constats_de_couverture).
"""

from __future__ import annotations

import gzip
import html
import logging
import re
import tomllib
import types
import typing
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from html.parser import HTMLParser
from pathlib import Path
from typing import Protocol
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from uuid import UUID

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, RouteContext, iter_route_contexts
from fastapi.testclient import TestClient
from pydantic import BaseModel
from pydantic.fields import FieldInfo
from sqlalchemy import JSON, Integer, String, select
from sqlalchemy.orm import Session, class_mapper
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

from socle.app import Contexte
from socle.base import Modele, ModeleCommun, ModeleProprietaire
from socle.fichiers import Fichier, TypeFichier
from socle.mesures import Mesure, mesurer
from socle.portee import regles_enregistrees, valeurs_fixees

RACINE = Path(__file__).resolve().parents[2]
FICHIER_SEUILS = RACINE / ".squelette" / "seuils.toml"

EMAIL_ESSAI = "essai@exemple.fr"
EMAIL_AUTRE = "autre@exemple.fr"
EMAIL_ADMIN = "admin@exemple.fr"

OK = 200
REDIRECTION = 300
ERREUR_CLIENT = 400
NON_CONNECTE = 401
INTERDIT = 403
INTROUVABLE = 404
TROP_VOLUMINEUX = 413
ERREUR_SERVEUR = 500

LIMITE_PAGES = 30
PREFIXES_EXCLUS = ("/static", "/oauth2")
CHEMIN_SANTE = "/healthz"
MONTAGES_STATIQUES = frozenset({"/static", "/static/socle"})
METHODES_ECRITURE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ATTRIBUTS_LIENS = frozenset({"href", "src", "hx-get"})

# Valeurs essayées pour remplir un paramètre de chemin : la première que son convertisseur admet.
VALEURS_DE_CHEMIN = ("1", "1.0", "00000000-0000-0000-0000-000000000001")
# Parcours qui doivent tout voir (écritures pendant un GET, objets d'autrui) : pages au plus.
LIMITE_PAGES_COMPLETE = 300
# Identifiants existants essayés dans chaque route GET à paramètre.
IDENTIFIANTS_MAX = 60
# Routes à plusieurs paramètres entiers : combinaisons au même identifiant essayées en plus.
COUPLES_MAX = 10
# Valeurs d'essai des paramètres qui ne sont pas des identifiants.
TEXTE_D_ESSAI = "1"
# Paramètre texte : le texte d'essai, puis l'e-mail de chaque personne d'essai (un paramètre
# qui désigne une personne ne remplace jamais la portée : la page n'en montre pas plus).
TEXTES_D_ESSAI = (TEXTE_D_ESSAI, EMAIL_ESSAI, EMAIL_AUTRE)
DATE_D_ESSAI = "2026-01-15"
INSTANT_D_ESSAI = "2026-01-15T10:00:00"
VALEURS_MAX = 20
# Sortes de paramètre : identifiant (entiers existants), valeurs (fixes), inconnue (non remplie).
IDENTIFIANT = "identifiant"
VALEURS = "valeurs"
INCONNUE = "inconnue"
# Valeur textuelle propre à un objet : au moins ce nombre de caractères.
MARQUEUR_MIN = 5

_ECRITURE_SQL = re.compile(
    r"\s*(INSERT|UPDATE|DELETE|REPLACE|UPSERT|CREATE|DROP|ALTER)\b", re.IGNORECASE
)
_LECTURE_SQL = re.compile(r"\s*(SELECT|WITH)\b", re.IGNORECASE)
_SEGMENT_NUMERIQUE = re.compile(r"(^|/)[0-9]+(/|$)")

# Replis documentés : valeurs du contrat (ARCHITECTURE.md, section 7.3),
# pour une clé absente du fichier des seuils.
REPLIS_SEUILS = {
    "requetes_par_page": 30,
    "select_repete": 3,
    "ecart_n_plus_1": 1,
    "reponse_octets": 1_048_576,
    "reponse_gzip_octets": 153_600,
    "lignes_tableau": 200,
}


def est_reussite(statut: int) -> bool:
    return OK <= statut < REDIRECTION


def est_redirection(statut: int) -> bool:
    return REDIRECTION <= statut < ERREUR_CLIENT


def est_erreur_serveur(statut: int) -> bool:
    return statut >= ERREUR_SERVEUR


def contexte_socle(app: FastAPI) -> Contexte:
    contexte = app.state.socle
    if not isinstance(contexte, Contexte):
        raise TypeError("app.state.socle doit être le Contexte posé par socle.app.creer_app.")
    return contexte


# --- Requêtes ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Reponse:
    """Réponse figée, indépendante de la bibliothèque HTTP du client de test."""

    statut: int
    entetes: tuple[tuple[str, str], ...]  # noms en minuscules, dans l'ordre reçu
    corps: bytes
    exception: str = ""  # exception levée par l'app (TestClient la relaie), page 500

    def entete(self, nom: str) -> list[str]:
        cle = nom.lower()
        return [valeur for nom_recu, valeur in self.entetes if nom_recu == cle]

    @property
    def est_html(self) -> bool:
        return any(type_.lower().startswith("text/html") for type_ in self.entete("content-type"))


@dataclass(frozen=True, slots=True)
class Corps:
    """Corps d'une requête d'écriture : champs de formulaire et fichiers joints."""

    champs: Mapping[str, str | list[str]] = field(default_factory=dict)
    fichiers: Mapping[str, tuple[str, bytes, str]] = field(default_factory=dict)


def demander(
    client: TestClient,
    methode: str,
    chemin: str,
    entetes: Sequence[tuple[str, str]] = (),
    corps: Corps | None = None,
) -> Reponse:
    """Envoie une requête sans suivre les redirections ; `entetes` s'ajoute à ceux du client."""
    reponse = client.request(
        methode,
        chemin,
        headers=list(entetes),
        data=dict(corps.champs) if corps and corps.champs else None,
        files=dict(corps.fichiers) if corps and corps.fichiers else None,
        follow_redirects=False,
    )
    return Reponse(
        statut=reponse.status_code,
        entetes=tuple((nom.lower(), valeur) for nom, valeur in reponse.headers.multi_items()),
        corps=reponse.content,
    )


def entetes_identite(email: str, groupes: Iterable[str] = ()) -> list[tuple[str, str]]:
    """En-têtes d'identité tels que les pose oauth2-proxy."""
    entetes = [("X-Auth-Request-Email", email)]
    liste = ",".join(groupes)
    if liste:
        entetes.append(("X-Auth-Request-Groups", liste))
    return entetes


# --- Routes -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Champ:
    """Paramètre de chemin ou de requête d'une route, et ce qui le remplit."""

    nom: str  # {nom} du chemin, ou clé de la requête (?nom=)
    dans_le_chemin: bool
    requis: bool
    sorte: str  # IDENTIFIANT, VALEURS ou INCONNUE
    valeurs: tuple[str, ...] = ()  # sorte VALEURS : texte d'essai, booléen, date, énumération
    motif: str = "[^/]+"  # convertisseur du chemin
    textes: tuple[str, ...] = ()  # texte libre du chemin : e-mails d'essai, après les entiers

    def remplissages(self, identifiants: Sequence[int]) -> list[str]:
        if self.sorte == VALEURS:
            return list(dict.fromkeys((*self.valeurs, *self.textes)))
        admis = [str(i) for i in identifiants if re.fullmatch(self.motif, str(i))]
        return [*(admis or [_valeur(self.motif)]), *self.textes]


@dataclass(frozen=True, slots=True)
class RouteApp:
    modele: str  # chemin déclaré, ex. "/demandes/{ident}"
    chemin: str  # paramètres de chemin remplis, ex. "/demandes/1"
    methodes: tuple[str, ...]
    roles: frozenset[str]  # rôles cités par les gardes exiger()
    gardes: tuple[frozenset[str], ...] = ()  # chaque garde : ses rôles, dont l'un suffit
    parametres: tuple[tuple[str, str], ...] = ()  # (nom, motif du convertisseur)
    champs: tuple[Champ, ...] = ()  # paramètres de chemin, de requête, d'en-tête et de cookie
    motif_chemin: str = ""  # expression régulière du chemin (Starlette)

    @property
    def a_parametre(self) -> bool:
        """Route qui montre un objet : paramètre de chemin ou de requête obligatoire."""
        return any(c.dans_le_chemin or c.requis for c in self.champs) or bool(self.parametres)

    @property
    def manquants(self) -> tuple[str, ...]:
        """Paramètres obligatoires que les parcours ne savent pas remplir."""
        return tuple(c.nom for c in self.champs if c.requis and c.sorte == INCONNUE)

    def reconnait(self, url: str) -> bool:
        """L'URL est une page de cette route (chemin et paramètres de requête obligatoires)."""
        parties = urlsplit(url)
        if not self.motif_chemin or re.match(self.motif_chemin, parties.path) is None:
            return False
        cles = parse_qs(parties.query, keep_blank_values=True)
        return all(c.nom in cles for c in self.champs if c.requis and not c.dans_le_chemin)

    def chemins(self, identifiants: Sequence[int]) -> list[str]:
        """Les URL de la route, chaque paramètre rempli (identifiants existants, valeurs d'essai).

        Paramètres entiers (de chemin, ou de requête obligatoires ou non) : chaque identifiant ;
        plusieurs entiers : des identifiants distincts d'abord (décalés d'un rang par paramètre),
        puis quelques fois le même. Paramètre de requête facultatif à valeurs (texte, choix,
        booléen, date) : rempli lui aussi, après l'URL sans lui (un chemin de code qui ne sert
        qu'avec lui est parcouru). Route dont un paramètre obligatoire ne se remplit pas :
        aucune URL (constats_de_couverture le dit).
        """
        if self.manquants:
            return []
        champs = [c for c in self.champs if c.dans_le_chemin or c.requis or c.sorte != INCONNUE]
        if not champs:
            return [self.chemin]
        listes = [c.remplissages(identifiants) for c in champs]
        rangs = _rangs_des_entiers(champs)
        combinaisons = [
            [valeurs[(i + rangs[k]) % len(valeurs)] for k, valeurs in enumerate(listes)]
            for i in range(max(len(valeurs) for valeurs in listes))
        ]
        if max(rangs) > 0:
            combinaisons += [
                [valeurs[i % len(valeurs)] for valeurs in listes] for i in range(COUPLES_MAX)
            ]
        urls = [_url(self.modele, champs, combinaison) for combinaison in combinaisons]
        if any(not (c.dans_le_chemin or c.requis) for c in champs):
            requis = [c for c in champs if c.dans_le_chemin or c.requis]
            urls.insert(0, _url(self.modele, requis, [listes[champs.index(c)][0] for c in requis]))
        return list(dict.fromkeys(urls))


def _rangs_des_entiers(champs: Sequence[Champ]) -> list[int]:
    """Décalage de chaque paramètre : 0, 1, 2… pour les entiers, 0 pour les autres."""
    rangs: list[int] = []
    vus = 0
    for champ in champs:
        rangs.append(vus if champ.sorte == IDENTIFIANT else 0)
        vus += champ.sorte == IDENTIFIANT
    return rangs


def _url(modele: str, champs: Sequence[Champ], valeurs: Sequence[str]) -> str:
    chemin = modele
    requete: list[tuple[str, str]] = []
    for champ, valeur in zip(champs, valeurs, strict=True):
        if champ.dans_le_chemin:
            chemin = chemin.replace("{" + champ.nom + "}", valeur)
        else:
            requete.append((champ.nom, valeur))
    return f"{chemin}?{urlencode(requete)}" if requete else chemin


@dataclass(frozen=True, slots=True)
class Inventaire:
    routes: tuple[RouteApp, ...]
    hors_controle: tuple[str, ...]  # routes que le socle n'a ni posées ni gardées

    def appels(self, methodes: Iterable[str] | None = None) -> list[tuple[str, str]]:
        """Couples (méthode, chemin rempli), limités à `methodes` si donné."""
        retenues = None if methodes is None else frozenset(methodes)
        return [
            (methode, route.chemin)
            for route in self.routes
            for methode in route.methodes
            if retenues is None or methode in retenues
        ]

    def chemins_get(self, identifiants: Sequence[int]) -> list[str]:
        """Chaque route GET, liée ou non depuis les pages, remplie par chaque identifiant."""
        chemins = (
            chemin
            for route in self.routes
            if "GET" in route.methodes
            for chemin in route.chemins(identifiants)
        )
        return list(dict.fromkeys(chemins))

    def methodes_par_chemin(self) -> dict[str, frozenset[str]]:
        resultat: dict[str, set[str]] = {}
        for route in self.routes:
            resultat.setdefault(route.chemin, set()).update(route.methodes)
        return {chemin: frozenset(methodes) for chemin, methodes in resultat.items()}


def inventorier(app: FastAPI) -> Inventaire:
    """Routes effectives de l'app (depuis FastAPI 0.137, routeurs inclus en arbre)."""
    routes: list[RouteApp] = []
    hors_controle: list[str] = []
    for contexte in iter_route_contexts(app.routes):
        if _est_sante(contexte) or _est_statique(contexte):
            continue
        if isinstance(contexte.route, APIRoute):
            routes.append(_route_app(contexte))
        else:
            hors_controle.append(f"{type(contexte.route).__name__} {contexte.path}")
    return Inventaire(routes=tuple(routes), hors_controle=tuple(hors_controle))


def gardes_exigees(dependant: Dependant) -> tuple[frozenset[str], ...]:
    """Gardes exiger() de l'arbre des dépendances : pour chacune, ses rôles, dont l'un suffit
    (attributs _socle_roles, ou _socle_role pour un seul rôle). Toutes les gardes s'appliquent."""
    gardes: list[frozenset[str]] = []
    a_visiter = [dependant]
    while a_visiter:
        courant = a_visiter.pop()
        role = getattr(courant.call, "_socle_role", None)
        roles = getattr(courant.call, "_socle_roles", None)
        noms = roles if isinstance(roles, tuple) else (role,)
        garde = frozenset(nom for nom in noms if isinstance(nom, str))
        if garde and garde not in gardes:
            gardes.append(garde)
        a_visiter.extend(courant.dependencies)
    return tuple(gardes)


def roles_exiges(dependant: Dependant) -> frozenset[str]:
    """Rôles de toutes les gardes exiger() de l'arbre des dépendances."""
    return frozenset(role for garde in gardes_exigees(dependant) for role in garde)


def _est_sante(contexte: RouteContext) -> bool:
    module = str(getattr(contexte.endpoint, "__module__", "") or "")
    return contexte.path == CHEMIN_SANTE and module.startswith("socle.")


def _est_statique(contexte: RouteContext) -> bool:
    route = contexte.route
    return (
        isinstance(route, Mount)
        and contexte.path in MONTAGES_STATIQUES
        and isinstance(route.app, StaticFiles)
    )


def _route_app(contexte: RouteContext) -> RouteApp:
    dependant = getattr(contexte, "dependant", None)
    if not isinstance(dependant, Dependant):
        raise TypeError(f"Route {contexte.path} : arbre de dépendances introuvable.")
    convertisseurs = getattr(contexte, "param_convertors", None)
    if not isinstance(convertisseurs, dict):
        convertisseurs = {}
    modele = contexte.path_format or contexte.path or "/"
    parametres = tuple(
        (str(nom), str(getattr(convertisseur, "regex", "[^/]+")))
        for nom, convertisseur in convertisseurs.items()
    )
    motif_chemin = getattr(getattr(contexte, "path_regex", None), "pattern", "")
    return RouteApp(
        modele=modele,
        chemin=_remplir(modele, parametres),
        methodes=tuple(sorted(contexte.methods or {"GET"})),
        roles=roles_exiges(dependant),
        gardes=gardes_exigees(dependant),
        parametres=parametres,
        champs=_champs(dependant, dict(parametres)),
        motif_chemin=motif_chemin if isinstance(motif_chemin, str) else "",
    )


# --- Paramètres des routes ---------------------------------------------------------------------


def _dependants(dependant: Dependant) -> list[Dependant]:
    """La route et chacune de ses dépendances (paramètres déclarés à tous les niveaux)."""
    resultat: list[Dependant] = []
    a_visiter = [dependant]
    while a_visiter:
        courant = a_visiter.pop()
        resultat.append(courant)
        a_visiter.extend(courant.dependencies)
    return resultat


def _infos(champs: Iterable[object]) -> list[tuple[str, FieldInfo]]:
    """(clé, description) de chaque paramètre ; un modèle de paramètres est déplié."""
    resultat: list[tuple[str, FieldInfo]] = []
    for champ in champs:
        info = getattr(champ, "field_info", None)
        cle = getattr(champ, "alias", None)
        if not isinstance(info, FieldInfo) or not isinstance(cle, str):
            continue
        annotation = info.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            resultat += [(i.alias or n, i) for n, i in annotation.model_fields.items()]
        else:
            resultat.append((cle, info))
    return resultat


def _exemples(info: FieldInfo) -> tuple[str, ...]:
    """Exemples déclarés du paramètre (Query(examples=[...]), Path(examples=[...]))."""
    admis = str | int | float | Decimal | date
    return tuple(str(e) for e in info.examples or () if isinstance(e, admis))[:VALEURS_MAX]


def _sorte_du_champ(info: FieldInfo) -> tuple[str, tuple[str, ...]]:
    """Sorte du paramètre et ses valeurs d'essai : ses exemples déclarés d'abord (un mois
    « 2026-01 » sous pattern=), puis celles de son type."""
    sorte, valeurs = _sorte(info.annotation)
    if exemples := _exemples(info):
        return VALEURS, tuple(dict.fromkeys((*exemples, *valeurs)))
    return sorte, valeurs


def _champs(dependant: Dependant, motifs: Mapping[str, str]) -> tuple[Champ, ...]:
    """Paramètres de chemin (motif du convertisseur), de requête, d'en-tête et de cookie."""
    dependants = _dependants(dependant)
    trouves: dict[tuple[str, str], Champ] = {}
    for nom, motif in motifs.items():
        infos = [i for d in dependants for cle, i in _infos(d.path_params) if cle == nom]
        exemples = tuple(e for e in _exemples(infos[0]) if re.fullmatch(motif, e)) if infos else ()
        if exemples:
            trouves["chemin", nom] = Champ(nom, True, True, VALEURS, exemples, motif)
            continue
        sorte, valeurs = _sorte(infos[0].annotation) if infos else (INCONNUE, ())
        # Texte libre ou type inconnu : les identifiants existants, si le convertisseur les admet ;
        # texte libre : aussi l'e-mail de chaque personne d'essai (paramètre qui désigne quelqu'un).
        textes: tuple[str, ...] = ()
        if sorte != VALEURS or valeurs == TEXTES_D_ESSAI:
            if valeurs == TEXTES_D_ESSAI:
                textes = tuple(e for e in TEXTES_D_ESSAI[1:] if re.fullmatch(motif, e))
            sorte = IDENTIFIANT if re.fullmatch(motif, "1") else VALEURS
            valeurs = (_valeur(motif),)
        trouves["chemin", nom] = Champ(
            nom,
            dans_le_chemin=True,
            requis=True,
            sorte=sorte,
            valeurs=valeurs,
            motif=motif,
            textes=textes,
        )
    for genre in ("query_params", "header_params", "cookie_params"):
        for d in dependants:
            for cle, info in _infos(getattr(d, genre)):
                sorte, valeurs = (INCONNUE, ())
                if genre == "query_params":
                    sorte, valeurs = _sorte_du_champ(info)
                requis = info.is_required()
                champ = Champ(cle, False, requis, sorte, valeurs)
                trouves.setdefault((genre, cle), champ)
    return tuple(trouves.values())


def _sans_option(annotation: object) -> object:
    """Le type utile : sans None (X | None) ni conteneur (list[X], tuple[X, ...])."""
    origine = typing.get_origin(annotation)
    arguments = [a for a in typing.get_args(annotation) if a is not type(None)]
    if origine in {typing.Union, types.UnionType} and len(arguments) == 1:
        return _sans_option(arguments[0])
    if origine in {list, tuple, set, frozenset, Sequence} and arguments:
        return _sans_option(arguments[0])
    return annotation


def _sorte(annotation: object) -> tuple[str, tuple[str, ...]]:
    """Sorte d'un paramètre selon son type, et ses valeurs d'essai."""
    utile = _sans_option(annotation)
    if typing.get_origin(utile) is typing.Literal:
        return VALEURS, tuple(str(v) for v in typing.get_args(utile))[:VALEURS_MAX]
    if not isinstance(utile, type):
        return INCONNUE, ()
    if issubclass(utile, Enum):
        return VALEURS, tuple(str(m.value) for m in utile)[:VALEURS_MAX]
    fixes: tuple[tuple[type, tuple[str, ...]], ...] = (
        (bool, ("true",)),
        (str, TEXTES_D_ESSAI),
        (datetime, (INSTANT_D_ESSAI,)),
        (date, (DATE_D_ESSAI,)),
        (UUID, (VALEURS_DE_CHEMIN[-1],)),
    )
    for genre, valeurs in fixes:
        if issubclass(utile, genre):
            return VALEURS, valeurs
    if issubclass(utile, int | float | Decimal):
        return IDENTIFIANT, ()
    return INCONNUE, ()


def _valeur(motif: str) -> str:
    return next((v for v in VALEURS_DE_CHEMIN if re.fullmatch(motif, v)), "1")


def _remplir(modele: str, parametres: Sequence[tuple[str, str]]) -> str:
    chemin = modele
    for nom, motif in parametres:
        chemin = chemin.replace("{" + nom + "}", _valeur(motif))
    return chemin


def identifiants_existants(app: FastAPI) -> list[int]:
    """Identifiants (colonne id entière) présents dans les tables de l'app, les plus petits."""
    trouves: set[int] = set()
    with contexte_socle(app).moteurs.lecture.connect() as connexion:
        for table in Modele.metadata.sorted_tables:
            colonne = table.columns.get("id")
            if colonne is not None and isinstance(colonne.type, Integer):
                trouves.update(int(v) for v in connexion.scalars(select(colonne)) if v is not None)
    return sorted(trouves)[:IDENTIFIANTS_MAX]


def chemins_de_depart(app: FastAPI) -> list[str]:
    """Accueil puis chaque route GET, remplie par les identifiants existants."""
    return ["/", *inventorier(app).chemins_get(identifiants_existants(app))]


# --- Parcours des pages -----------------------------------------------------------------------


type Remplir = Callable[[int], None]  # fixture `donnees` de conftest.py


class Connecte(Protocol):
    """Fabrique `connecte` de conftest.py."""

    def __call__(self, email: str = ..., *roles: str, admin: bool = False) -> TestClient: ...


@dataclass(frozen=True, slots=True)
class Profil:
    nom: str
    client: TestClient
    email: str = EMAIL_ESSAI  # personne connectée
    roles: frozenset[str] = frozenset()  # rôles de l'app qu'elle a
    admin: bool = False

    def accede(self, route: RouteApp) -> bool:
        """Chaque garde de la route admet l'un de ses rôles (exiger("chef", "direction"))."""
        return self.admin or all(garde & self.roles for garde in route.gardes)


@dataclass(frozen=True, slots=True)
class PageVue:
    url: str  # chemin et requête, sans fragment
    reponse: Reponse
    requetes: int  # requêtes SQL émises pendant la page
    select_repete: int  # nombre maximal d'exécutions d'un même SELECT
    ecritures: tuple[str, ...]  # instructions SQL d'écriture émises pendant la page
    liens: tuple[str, ...]  # liens internes à suivre
    ressources: tuple[str, ...]  # fichiers sous /static référencés
    lignes_tableau: int  # balises <tr>

    @property
    def motif(self) -> str:
        return motif_url(self.url)


@dataclass(frozen=True, slots=True)
class Visite:
    pages: tuple[PageVue, ...]
    liens_vus: frozenset[str]  # tous les liens internes rencontrés, visités ou non
    ressources: frozenset[str]


def roles_sans_voir_tout(app: FastAPI) -> frozenset[str]:
    """Rôles de l'app qu'aucun dépôt ne cite dans voir_tout : qui les a ne voit que ses objets.

    essai et autre s'y connectent pour comparer leurs pages : une liste ou une fiche réservée à un
    rôle (exiger("chefchantier")) est parcourue, et l'isolement reste vérifié (la portée filtre).
    """
    voir_tout = {role for regles in regles_enregistrees().values() for role in regles.voir_tout}
    return frozenset(set(contexte_socle(app).roles) - voir_tout)


def personne_d_essai(app: FastAPI, connecte: Connecte, nom: str, email: str) -> Profil:
    """essai ou autre, connecté avec les rôles qui ne montrent que ses objets."""
    roles = roles_sans_voir_tout(app)
    return Profil(nom, connecte(email, *sorted(roles)), email, roles)


def profils(app: FastAPI, connecte: Connecte) -> list[Profil]:
    """Profils à parcourir : sans rôle, chaque rôle déclaré, administrateur."""
    roles = sorted(contexte_socle(app).roles)
    return [
        Profil("sans rôle", connecte(EMAIL_ESSAI)),
        *(
            Profil(f"rôle {role}", connecte(EMAIL_ESSAI, role), roles=frozenset({role}))
            for role in roles
        ),
        Profil("admin", connecte(EMAIL_ADMIN, admin=True), EMAIL_ADMIN, admin=True),
    ]


def parcourir(
    client: TestClient, *, limite: int = LIMITE_PAGES, depart: Iterable[str] = ("/",)
) -> Visite:
    """Visite en GET les pages liées depuis `depart`.

    Un motif d'URL (chiffres → {id}) sans page réussie passe devant, chacun son tour : chaque
    route a sa chance avant la limite, même si ses premiers identifiants sont introuvables.
    depart=chemins_de_depart(app) : l'accueil et chaque route GET, même non liée.
    """
    file = _FileDeLiens()
    for chemin in depart:
        file.ajouter(chemin)
    origine = str(client.base_url).rstrip("/")
    pages: list[PageVue] = []
    while file and len(pages) < limite:
        page = visiter(client, file.prendre(), origine)
        pages.append(page)
        reussie = est_reussite(page.reponse.statut)
        file.noter(page.url, reussie=reussie)
        for lien in page.liens:
            file.ajouter(lien, lu=reussie)
    return Visite(
        pages=tuple(pages),
        liens_vus=file.vus,
        ressources=frozenset(ressource for page in pages for ressource in page.ressources),
    )


def mesurer_get(client: TestClient, url: str) -> tuple[Reponse, Mesure]:
    """GET mesuré ; une exception de l'app (TestClient la relaie) devient une page 500.

    La page garde le nom et le message de l'exception : constats_de_couverture la signale, et le
    test qui parcourt échoue par un assert (pas par une erreur qui arrêterait le parcours).
    """
    with mesurer() as mesure:
        reponse = demander_sans_exception(client, "GET", url)
    return reponse, mesure


# Exceptions de chargement (raiseload des essais) : la forme admise, ajoutée au constat.
_FORMES_DES_CHARGEMENTS = (
    (
        "lazy='raise_on_sql'",
        "une relation se charge avec l'objet : self.obtenir(ident, charger=(Modele.lien,)) "
        "pour une fiche, self.requete().options(selectinload(Modele.lien)) pour une liste",
    ),
    (
        "raiseload=True",
        "un fichier (colonne_fichier) ne se charge jamais avec l'objet : "
        "self.fichier(ident, Modele.colonne) dans le dépôt, puis vue.telecharger(fichier) ; "
        "savoir si un fichier est joint : self.a_un_fichier(ident, Modele.colonne), ou le filtre "
        "self.requete().where(Modele.colonne.is_not(None)) ; son nom : une colonne texte à côté "
        "(justificatif_nom)",
    ),
)


def _forme(exception: str) -> str:
    formes = [forme for indice, forme in _FORMES_DES_CHARGEMENTS if indice in exception]
    return f" [forme admise : {' ; '.join(formes)}]" if formes else ""


def demander_sans_exception(
    client: TestClient, methode: str, chemin: str, corps: Corps | None = None
) -> Reponse:
    """demander(), ou une page 500 qui nomme l'exception levée par l'app (journalisée)."""
    try:
        return demander(client, methode, chemin, corps=corps)
    except Exception as erreur:
        logging.getLogger(__name__).exception("%s %s : exception de l'app", methode, chemin)
        nom = f"{type(erreur).__name__}: {erreur}"
        return Reponse(statut=ERREUR_SERVEUR, entetes=(), corps=b"", exception=nom + _forme(nom))


def visiter(client: TestClient, url: str, origine: str) -> PageVue:
    reponse, mesure = mesurer_get(client, url)
    lecteur = _LecteurHtml()
    if reponse.est_html:
        lecteur.feed(reponse.corps.decode("utf-8", errors="replace"))
        lecteur.close()
    bruts = lecteur.liens + (reponse.entete("location") if est_redirection(reponse.statut) else [])
    internes = [chemin for chemin in (interne(lien, url, origine) for lien in bruts) if chemin]
    return PageVue(
        url=url,
        reponse=reponse,
        requetes=mesure.requetes,
        select_repete=repetition_des_selects(mesure.textes),
        ecritures=tuple(sorted(texte for texte in mesure.textes if est_ecriture_sql(texte))),
        liens=tuple(dict.fromkeys(c for c in internes if not _sous(c, PREFIXES_EXCLUS))),
        ressources=tuple(dict.fromkeys(c for c in internes if c.startswith("/static/"))),
        lignes_tableau=lecteur.lignes_tableau,
    )


def interne(lien: str, page: str, origine: str) -> str | None:
    """Chemin et requête visés par `lien` depuis `page`, ou None s'il sort de l'app."""
    cible = urlsplit(urljoin(origine + page, lien.strip()))
    base = urlsplit(origine)
    if (cible.scheme, cible.netloc) != (base.scheme, base.netloc):
        return None
    chemin = cible.path or "/"
    return f"{chemin}?{cible.query}" if cible.query else chemin


def motif_url(url: str) -> str:
    """Motif d'une URL : chaque suite de chiffres devient {id}."""
    return re.sub(r"[0-9]+", "{id}", url)


def est_fiche(url: str) -> bool:
    """Vrai si le chemin (hors requête) a un segment entièrement numérique."""
    return _SEGMENT_NUMERIQUE.search(urlsplit(url).path) is not None


def est_ecriture_sql(texte: str) -> bool:
    return _ECRITURE_SQL.match(texte) is not None


def repetition_des_selects(textes: Mapping[str, int]) -> int:
    return max((nombre for texte, nombre in textes.items() if _LECTURE_SQL.match(texte)), default=0)


def taille_gzip(corps: bytes) -> int:
    return len(gzip.compress(corps, compresslevel=6, mtime=0))


def _sous(chemin: str, prefixes: Iterable[str]) -> bool:
    sans_requete = chemin.split("?", 1)[0]
    return any(sans_requete == p or sans_requete.startswith(p + "/") for p in prefixes)


class _FileDeLiens:
    """File des liens à visiter, par motif d'URL.

    D'abord les motifs sans page réussie, celui qui a eu le moins de pages d'abord (à égalité,
    l'ordre d'arrivée) ; puis les autres, de la même façon. Dans un motif encore sans page
    réussie, un lien lu sur une page servie passe en tête : il désigne un objet que la personne
    voit (la fiche d'une demande validée, liée depuis la liste), même si l'URL attendait déjà,
    venue des chemins de départ (identifiants 1, 2, 3… introuvables pour elle).
    """

    def __init__(self) -> None:
        self._par_motif: dict[str, deque[str]] = {}
        self._pris: dict[str, int] = {}
        self._reussis: set[str] = set()
        self._vus: set[str] = set()

    def __bool__(self) -> bool:
        return any(self._par_motif.values())

    @property
    def vus(self) -> frozenset[str]:
        return frozenset(self._vus)

    def ajouter(self, lien: str, *, lu: bool = False) -> None:
        """lu : lien lu sur une page servie (réussie)."""
        motif = motif_url(lien)
        file = self._par_motif.setdefault(motif, deque())
        en_tete = lu and motif not in self._reussis
        if lien in self._vus:
            if en_tete and lien in file:
                file.remove(lien)
                file.appendleft(lien)
            return
        self._vus.add(lien)
        if en_tete:
            file.appendleft(lien)
        else:
            file.append(lien)

    def noter(self, url: str, *, reussie: bool) -> None:
        if reussie:
            self._reussis.add(motif_url(url))

    def prendre(self) -> str:
        en_attente = [motif for motif, liens in self._par_motif.items() if liens]
        sans_reussite = [motif for motif in en_attente if motif not in self._reussis]
        motif = min(sans_reussite or en_attente, key=lambda m: self._pris.get(m, 0))
        self._pris[motif] = self._pris.get(motif, 0) + 1
        return self._par_motif[motif].popleft()


class _LecteurHtml(HTMLParser):
    """Relève les liens (href, src, hx-get) et compte les lignes de tableau."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.liens: list[str] = []
        self.lignes_tableau = 0

    # Noms des paramètres imposés par HTMLParser.
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.lignes_tableau += 1
        self.liens.extend(v for nom, v in attrs if v is not None and nom in ATTRIBUTS_LIENS)


# --- Objets d'autrui -------------------------------------------------------------------------


_CHAMPS_D_IDENTITE = frozenset({"proprietaire", "cree_par"})
# Une valeur qui n'est que l'e-mail d'une personne d'essai (« validée par ») la désigne : ce n'est
# pas un texte propre à l'objet, et chaque page montre l'e-mail de la personne connectée.
_IDENTITES_D_ESSAI = frozenset({EMAIL_ESSAI, EMAIL_AUTRE, EMAIL_ADMIN})


def _champs_textes(classe: type[Modele]) -> list[str]:
    """Colonnes textuelles d'un modèle, hors propriétaire et auteur."""
    return [
        attribut.key
        for attribut in class_mapper(classe).column_attrs
        if attribut.key not in _CHAMPS_D_IDENTITE
        and any(isinstance(colonne.type, String) for colonne in attribut.columns)
    ]


def _champs_json(classe: type[Modele]) -> list[str]:
    return [
        attribut.key
        for attribut in class_mapper(classe).column_attrs
        if any(isinstance(colonne.type, JSON) for colonne in attribut.columns)
    ]


def _feuilles_json(valeur: object) -> list[object]:
    """Clés et feuilles d'une valeur JSON (une recopie peut s'y ranger)."""
    if isinstance(valeur, dict):
        return [x for cle, v in valeur.items() for x in (cle, *_feuilles_json(v))]
    if isinstance(valeur, list | tuple):
        return [x for v in valeur for x in _feuilles_json(v)]
    return [valeur]


def _textes(objet: Modele) -> list[str]:
    """Textes de l'objet : colonnes textuelles, et textes de ses colonnes JSON."""
    valeurs = [getattr(objet, champ) for champ in _champs_textes(type(objet))]
    valeurs += [f for c in _champs_json(type(objet)) for f in _feuilles_json(getattr(objet, c))]
    return [v.strip() for v in valeurs if isinstance(v, str) and len(v.strip()) >= MARQUEUR_MIN]


@dataclass(frozen=True, slots=True)
class Marqueurs:
    """Textes propres aux objets d'une personne : absents de tout objet des autres."""

    textes: frozenset[str]
    sans_objet: tuple[str, ...]  # ModeleProprietaire où la personne n'a aucun objet
    sans_marqueur: tuple[str, ...]  # ses objets (« Modele n°id ») sans aucun texte propre
    recopies: tuple[str, ...]  # modèles communs qui reprennent un texte propre à ses objets
    identifiants: frozenset[int] = frozenset()  # identifiants de ses objets
    # Fichiers gardés de ses objets (colonne_fichier) qu'aucun autre objet ne garde : « Modele
    # n°id » et contenu ; une page qui en rend un le montre.
    fichiers: tuple[tuple[str, bytes], ...] = ()
    # Ses fichiers gardés au contenu partagé (avec un autre de ses objets ou celui d'une autre
    # personne) : ni marqueur, ni recopie reconnaissable.
    fichiers_partages: tuple[str, ...] = ()

    def dans(self, corps: bytes) -> list[str]:
        """Marqueurs que la page montre, sans tenir compte de la casse, et fichiers gardés de
        la personne que la page rend (téléchargement, contenu recopié)."""
        texte = html.unescape(corps.decode("utf-8", errors="replace")).casefold()
        trouves = sorted(marqueur for marqueur in self.textes if marqueur.casefold() in texte)
        trouves += [f"fichier de {nom}" for nom, contenu in self.fichiers if contenu in corps]
        return trouves


def modeles_proprietaires() -> list[type[ModeleProprietaire]]:
    return sorted(
        (m.class_ for m in Modele.registry.mappers if issubclass(m.class_, ModeleProprietaire)),
        key=lambda classe: classe.__name__,
    )


@dataclass(frozen=True, slots=True)
class _Objet:
    """Un objet de la base, lu hors portée : ses textes et son propriétaire."""

    modele: type
    ident: int
    textes: tuple[str, ...]
    proprietaire: str | None  # None : objet commun


def _objets(app: FastAPI) -> list[_Objet]:
    objets: list[_Objet] = []
    with Session(contexte_socle(app).moteurs.lecture) as session:
        for mapper in Modele.registry.mappers:
            for objet in session.scalars(select(mapper.class_)):
                proprietaire = objet.proprietaire if isinstance(objet, ModeleProprietaire) else None
                objets.append(
                    _Objet(
                        modele=type(objet),
                        ident=int(getattr(objet, "id", 0) or 0),
                        textes=tuple(_textes(objet)),
                        proprietaire=proprietaire,
                    )
                )
    return objets


def _normal(texte: str) -> str:
    """Comme socle.portee : espaces réduits, sans casse (comparaison aux valeurs fixées)."""
    return " ".join(texte.split()).casefold()


def _absents(textes: Iterable[str], ailleurs: Sequence[str]) -> set[str]:
    """Textes qu'aucun texte d'`ailleurs` ne contient (sans tenir compte de la casse)."""
    autres = [a.casefold() for a in ailleurs]
    return {t for t in textes if not any(t.casefold() in a for a in autres)}


def _modeles_qui_contiennent(textes: Iterable[str], objets: Sequence[_Objet]) -> set[str]:
    cherches = [t.casefold() for t in textes]
    return {
        o.modele.__name__
        for t in cherches
        for o in objets
        if any(t in x.casefold() for x in o.textes)
    }


@dataclass(frozen=True, slots=True)
class FichierGarde:
    """Fichier gardé (colonne_fichier) d'un objet de la base, lu hors portée."""

    modele: type[ModeleProprietaire | ModeleCommun]
    colonne: str
    ident: int
    proprietaire: str | None  # None : objet commun
    contenu: bytes

    @property
    def nom(self) -> str:
        return f"{self.modele.__name__}.{self.colonne} n°{self.ident}"


def _fichiers_de_la_colonne(
    session: Session, classe: type[ModeleProprietaire | ModeleCommun], cle: str
) -> list[FichierGarde]:
    colonne = getattr(classe, cle)
    a_qui = (classe.proprietaire,) if issubclass(classe, ModeleProprietaire) else ()
    requete = select(colonne, classe.id, *a_qui).where(colonne.is_not(None))
    requete = requete.order_by(classe.id)
    trouves: list[FichierGarde] = []
    for ligne in session.execute(requete):
        fichier, ident, *qui = tuple(ligne)
        if isinstance(fichier, Fichier):
            proprietaire = str(qui[0]) if qui else None
            trouves.append(FichierGarde(classe, cle, int(ident), proprietaire, fichier.contenu))
    return trouves


def fichiers_gardes(app: FastAPI) -> list[FichierGarde]:
    """Chaque fichier gardé de la base (colonne_fichier), avec son objet, lu hors portée."""
    trouves: list[FichierGarde] = []
    with Session(contexte_socle(app).moteurs.lecture) as session:
        for mapper in Modele.registry.mappers:
            trouves += [
                fichier
                for propriete in mapper.column_attrs
                if any(isinstance(c.type, TypeFichier) for c in propriete.columns)
                for fichier in _fichiers_de_la_colonne(session, mapper.class_, propriete.key)
            ]
    return trouves


@dataclass(frozen=True, slots=True)
class _FichiersPropres:
    """Fichiers gardés d'une personne : propres, partagés, recopiés par un commun."""

    propres: tuple[tuple[str, bytes], ...]
    partages: tuple[str, ...]
    recopies: frozenset[str]


def _fichiers_propres(app: FastAPI, email: str) -> _FichiersPropres:
    """Fichiers gardés des objets de `email` qu'aucun objet d'une autre personne ni un autre de
    ses objets ne garde, et les modèles communs qui en gardent un (recopie : le commun montre le
    fichier à tous)."""
    fichiers = fichiers_gardes(app)
    prives = [f.contenu for f in fichiers if f.proprietaire not in {None, email}]
    communs = [f for f in fichiers if f.proprietaire is None]
    siens = [f for f in fichiers if f.proprietaire == email]
    propres = [
        f
        for f in siens
        if f.contenu
        and not any(f.contenu in autre for autre in prives)
        and not any(f.contenu in g.contenu for g in siens if g is not f)
    ]
    recopies = {
        f"{c.modele.__name__} (fichier de {f.nom})"
        for f in propres
        for c in communs
        if f.contenu in c.contenu
    }
    return _FichiersPropres(
        propres=tuple((f.nom, f.contenu) for f in propres),
        partages=tuple(f.nom for f in siens if f not in propres),
        recopies=frozenset(recopies),
    )


def marqueurs(app: FastAPI, email: str) -> Marqueurs:
    """Textes des objets de `email` (ModeleProprietaire) qu'aucun autre objet ne contient.

    Objet par objet : chaque objet de `email` doit garder au moins un texte propre. Un texte
    propre à ses objets (absent des objets des autres personnes) qui se retrouve dans un objet
    commun signale une recopie (le commun montre le privé), quel que soit le sens des clés
    étrangères : le sens de la copie ne se lit pas dans la structure. Un texte commun que des
    objets de plusieurs personnes reprennent (le nom d'un article commandé par chacune) n'est
    propre à personne : ni marqueur, ni recopie. Les fichiers gardés (colonne_fichier) suivent
    la même règle, par leur contenu.
    """
    objets = _objets(app)
    siens = [o for o in objets if o.proprietaire == email]
    communs = [o for o in objets if o.proprietaire is None]
    prives = [t for o in objets if o.proprietaire not in {None, email} for t in o.textes]
    textes_communs = [t for o in communs for t in o.textes]
    propres: set[str] = set()
    recopies: set[str] = set()
    sans_marqueur: list[str] = []
    fixees = valeurs_fixees()
    for objet in siens:
        # Un choix fixé par le code (StrEnum, Literal, constante de app/) n'est propre à
        # personne, même si les données fictives ne le donnent qu'à une personne.
        distinctifs = {
            t for t in _absents(objet.textes, prives) if _normal(t) not in fixees
        } - _IDENTITES_D_ESSAI
        siens_propres = _absents(distinctifs, textes_communs)
        recopies |= _modeles_qui_contiennent(distinctifs - siens_propres, communs)
        propres |= siens_propres
        if not siens_propres and _champs_textes(objet.modele):
            sans_marqueur.append(f"{objet.modele.__name__} n°{objet.ident}")
    a_lui = {o.modele for o in siens}
    fichiers = _fichiers_propres(app, email)
    recopies |= fichiers.recopies
    return Marqueurs(
        textes=frozenset(propres),
        sans_objet=tuple(m.__name__ for m in modeles_proprietaires() if m not in a_lui),
        sans_marqueur=tuple(sans_marqueur),
        recopies=tuple(sorted(recopies)),
        identifiants=frozenset(o.ident for o in siens),
        fichiers=fichiers.propres,
        fichiers_partages=fichiers.partages,
    )


# --- Parcours jamais vides -------------------------------------------------------------------


def _routes_sans_page(app: FastAPI, parcours: Sequence[tuple[Profil, Visite]]) -> list[str]:
    """Routes GET à paramètre dont aucun profil qui y accède n'a eu de page réussie."""
    constats: list[str] = []
    for route in inventorier(app).routes:
        if "GET" not in route.methodes:
            continue
        if route.manquants:
            constats.append(
                f"GET {route.modele} : paramètre obligatoire {list(route.manquants)} que les "
                "tests imposés ne savent pas remplir ; dans le chemin, seulement un entier "
                "({x:int}) ; texte, date, mois → paramètre de requête "
                "Query(pattern=…, examples=[…]) (un booléen, une date ou une énumération s'y "
                "remplissent aussi)"
            )
        elif route.a_parametre and _sans_page(route, parcours):
            noms = ", ".join(profil.nom for profil, _ in parcours if profil.accede(route))
            constats.append(
                f"GET {route.modele} : aucune page réussie parmi celles parcourues ({noms}), "
                f"la route n'a pas servi{_essayees(route, parcours)}. Les parcours suivent "
                "d'abord les liens lus sur les pages servies (un lien de la liste vers chaque "
                "fiche), puis remplissent ses paramètres par les "
                f"identifiants existants (entiers), « {TEXTE_D_ESSAI} » et les e-mails d'essai "
                "(textes), true, "
                f"{DATE_D_ESSAI}, les valeurs des énumérations et les exemples déclarés : dans le "
                "chemin, seulement un entier ({x:int}) ; texte, date, mois → paramètre de "
                "requête Query(pattern=…, examples=[…]) ; si la route montre un objet, "
                "tests/donnees_fictives/generer.py en crée pour chaque personne d'essai, et une "
                "fiche réservée à une étape (statut) en a parmi les premiers numéros de chacune"
            )
    return constats


ESSAYEES_MAX = 4  # URL essayées citées par constat


def _essayees(route: RouteApp, parcours: Sequence[tuple[Profil, Visite]]) -> str:
    """URL essayées pour la route et leur statut (« /commandes/1 : 404 »), les premières."""
    essayees = dict.fromkeys(
        f"{page.url} : {page.reponse.statut}"
        for profil, visite in parcours
        if profil.accede(route)
        for page in visite.pages
        if route.reconnait(page.url)
    )
    return f" (essayées : {', '.join(list(essayees)[:ESSAYEES_MAX])})" if essayees else ""


def _sans_page(route: RouteApp, parcours: Sequence[tuple[Profil, Visite]]) -> bool:
    """Aucune page réussie de la route, alors qu'un parcours l'a essayée ou pouvait l'essayer.

    Route jamais essayée parce que chaque parcours a atteint sa limite de pages : pas de constat
    (les parcours complets, LIMITE_PAGES_COMPLETE, l'essaient). Un parcours vide en est un.
    """
    visites = [visite for profil, visite in parcours if profil.accede(route)]
    if not visites:
        return False
    if any(_page_de(route, page) for visite in visites for page in visite.pages):
        return False
    essayee = any(route.reconnait(page.url) for visite in visites for page in visite.pages)
    return essayee or not all(len(v.pages) < len(v.liens_vus) for v in visites)


def _page_de(route: RouteApp, page: PageVue) -> bool:
    """Page réussie (ou redirigée) de la route ; une fiche si la route a un paramètre de chemin."""
    statut = page.reponse.statut
    servie = est_reussite(statut) or est_redirection(statut)
    return servie and route.reconnait(page.url) and (not route.parametres or est_fiche(page.url))


def constats_de_couverture(app: FastAPI, parcours: Sequence[tuple[Profil, Visite]]) -> list[str]:
    """Ce qui rendrait un test de parcours vide : il échoue s'il n'a rien vu.

    - chaque route GET à paramètre : au moins une page réussie (une fiche) ;
    - chaque personne d'essai : des objets dans chaque ModeleProprietaire ;
    - chaque personne qui parcourt et qui a des objets : au moins une page qui en montre un, dans
      l'un de ses parcours (le profil « sans rôle » peut ne rien voir si la liste est réservée à
      un rôle par exiger : celui du rôle la voit) ;
    - aucune page n'a levé d'exception (page 500 qui la nomme).
    """
    constats = [
        f"{profil.nom} GET {page.url} -> {page.reponse.statut} ({page.reponse.exception})"
        for profil, visite in parcours
        for page in visite.pages
        if page.reponse.exception
    ]
    constats += _routes_sans_page(app, parcours)
    for email in (EMAIL_ESSAI, EMAIL_AUTRE):
        manquants = marqueurs(app, email).sans_objet
        if manquants:
            constats.append(
                f"{email} n'a aucun objet dans {list(manquants)} : tests/donnees_fictives/"
                "generer.py crée des lignes pour chaque e-mail reçu"
            )
    par_email: dict[str, list[tuple[Profil, Visite]]] = {}
    for profil, visite in parcours:
        par_email.setdefault(profil.email, []).append((profil, visite))
    for email, siens_parcours in par_email.items():
        siens = marqueurs(app, email)
        if siens.textes and not any(
            siens.dans(page.reponse.corps) for _, visite in siens_parcours for page in visite.pages
        ):
            noms = ", ".join(
                f"{profil.nom} ({len(visite.pages)} pages, rôles {sorted(profil.roles) or 'aucun'})"
                for profil, visite in siens_parcours
            )
            constats.append(
                f"{email} : aucune page parcourue ne montre l'un de ses objets ({noms}) ; le "
                "parcours n'a rien vu. Une liste ou une fiche montre le texte des objets de la "
                "personne connectée ; réservée à un rôle (exiger), elle est parcourue avec les "
                "rôles qu'aucun voir_tout ne cite"
            )
    return constats


def liens_vers_l_introuvable(visite: Visite, identifiants: Iterable[int]) -> list[str]:
    """Liens d'une page servie vers une page introuvable (404) qui porte l'un des identifiants.

    Pour la personne qui parcourt, un tel lien désigne l'objet d'une autre, même quand cet objet
    n'a aucun texte à reconnaître.
    """
    cherches = {str(ident) for ident in identifiants}
    statuts = {page.url: page.reponse.statut for page in visite.pages}
    return [
        f"GET {page.url} : lien vers {lien}, introuvable pour cette personne"
        for page in visite.pages
        if est_reussite(page.reponse.statut)
        for lien in page.liens
        if statuts.get(lien) == INTROUVABLE
        and cherches & set(re.findall(r"[0-9]+", urlsplit(lien).path))
    ]


# --- Seuils -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Seuils:
    requetes_par_page: int
    select_repete: int
    ecart_n_plus_1: int
    reponse_octets: int
    reponse_gzip_octets: int
    lignes_tableau: int


def lire_seuils(fichier: Path = FICHIER_SEUILS) -> Seuils:
    """Seuils [performances] de .squelette/seuils.toml ; fichier absent = erreur."""
    with fichier.open("rb") as flux:
        section = tomllib.load(flux).get("performances", {})
    if not isinstance(section, dict):
        raise TypeError(f"{fichier} : [performances] doit être une table.")
    valeurs: dict[str, int] = {}
    for nom, repli in REPLIS_SEUILS.items():
        valeur = section.get(nom, repli)
        if not isinstance(valeur, int) or isinstance(valeur, bool) or valeur < 0:
            raise TypeError(f"{fichier} : performances.{nom} doit être un entier positif.")
        valeurs[nom] = valeur
    return Seuils(**valeurs)
