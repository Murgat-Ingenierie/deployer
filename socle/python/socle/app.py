"""Création de l'app : routeurs avec identité, middlewares, pages d'erreur, contrôles.

Toute route doit dépendre de l'identité (sauf /healthz) : sinon l'app refuse de démarrer. Un
chemin sans route répond 401 sans identité, 404 avec. Les contrôles sont refaits au démarrage
(lifespan), après le code de app/principal.py : routes, montages, middlewares (réglages compris)
et leur pile, gestionnaires d'erreurs, chemin inconnu, modules et classes du socle, classes et
fonctions du cadre (Starlette, FastAPI : routage, application, middlewares, requêtes), dépôts.
Tant qu'ils n'ont pas passé, l'app ne sert aucune requête.
"""

import operator
import sys
from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, fields
from http import HTTPStatus
from pathlib import Path
from types import MappingProxyType, MethodType
from typing import override

import anyio.to_thread
from fastapi import FastAPI, params
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, APIRouter, RouteContext, iter_route_contexts
from fastapi.telemetry import TelemetryConfig
from jinja2 import BaseLoader, Environment
from sqlalchemy.orm import configure_mappers
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import HTMLResponse
from starlette.routing import BaseRoute, Mount, Route, Router
from starlette.staticfiles import StaticFiles
from starlette.types import Receive, Scope, Send

from socle import erreurs, sante
from socle.base import Modele, Moteurs, UniteDeTravail, creer_moteurs
from socle.figer import (
    cadre_modifie,
    classes_modifiees,
    figer,
    geler_les_classes,
    modules_non_figes,
)
from socle.formulaires import Formulaire
from socle.identite import lire, personne, roles_exiges
from socle.objets import depots_modifies
from socle.portee import (
    SessionProtegee,
    defauts_des_modeles,
    relever_valeurs_du_code,
    roles_des_regles,
)
from socle.reglages import RACINE, Reglages, reglages
from socle.roles import NOM_RESERVE, Role, valider_roles
from socle.securite import GardeReponses, MemeOrigine
from socle.vues import DOSSIER_SOCLE, _BacASable, creer_environnement

FILS = 8
MAILLONS_MAX = 40  # borne du parcours de la pile des middlewares
DEPENDANCES_PROFONDEUR_MAX = 50  # borne du parcours des sous-dépendances d'une route
METHODES_ADMISES = frozenset({"GET", "POST"})
MIDDLEWARES = (GardeReponses, MemeOrigine, UniteDeTravail)
# Méthodes qui construisent et parcourent la pile des middlewares : celles des bibliothèques,
# relevées à l'import du socle et revérifiées au démarrage (ni remplacées, ni redéfinies).
METHODES_DE_LA_PILE = (
    (FastAPI, "build_middleware_stack"),
    (FastAPI, "__call__"),
    (Starlette, "__call__"),
    (APIRouter, "app"),
    (APIRouter, "handle"),
    (APIRouter, "matches"),
    (Router, "__call__"),
    (Router, "app"),
    (APIRoute, "handle"),
    (APIRoute, "matches"),
    (APIRoute, "get_route_handler"),
    (Route, "handle"),
    (Mount, "handle"),
    (BaseRoute, "__call__"),
)
_METHODES_RELEVEES = tuple(vars(classe).get(nom) for classe, nom in METHODES_DE_LA_PILE)
# Attribut que Starlette pose lui-même au premier appel : seul changement admis après creer_app.
_PILE_CONSTRUITE = frozenset({"middleware_stack"})
# Aucune télémétrie : rien ne doit sortir de l'app sans être déclaré.
SANS_TELEMETRIE: TelemetryConfig = {
    "tracing": False,
    "metrics": False,
    "logs": False,
    "operation_spans": False,
    "auto_configure": False,
}


class Demarrage:
    """Vrai une fois les contrôles du démarrage (lifespan) passés : avant, aucune requête."""

    __slots__ = ("verifie",)

    def __init__(self) -> None:
        self.verifie = False


@dataclass(frozen=True)
class Contexte:
    reglages: Reglages
    roles: Mapping[str, Role]
    moteurs: Moteurs
    vues: Environment
    demarrage: Demarrage = field(default_factory=Demarrage, compare=False)


# Drapeau posé par creer_app sur chaque Routeur et chacune de ses routes : ensuite, plus aucun
# attribut ne change (réaffecté, ajouté, supprimé) et leurs listes deviennent des tuples.
_MONTE = "_socle_monte"
_ROUTEUR_MONTE = (
    "un routeur ne change plus après creer_app (routes, dépendances, attributs) : une liste du "
    "module partagée entre les requêtes garderait les données d'une personne pour la suivante ; "
    "déclare les routes par les décorateurs (@routeur.get…) avant creer_app"
)


def _refuser_si_monte(objet: object, nom: str) -> None:
    if vars(objet).get(_MONTE) is True:
        raise AttributeError(f"{type(objet).__name__}.{nom} : {_ROUTEUR_MONTE}")


def _figer_conteneurs(objet: object) -> None:
    """Listes en tuples, ensembles en frozenset, dictionnaires en lecture seule, puis drapeau."""
    attributs = vars(objet)
    for nom, valeur in list(attributs.items()):
        if isinstance(valeur, list):
            attributs[nom] = tuple(valeur)
        elif isinstance(valeur, set):
            attributs[nom] = frozenset(valeur)
        elif isinstance(valeur, dict):
            attributs[nom] = MappingProxyType(dict(valeur))
    attributs[_MONTE] = True


class _RouteDeRouteur(APIRoute):
    """Route d'un Routeur : figée par creer_app comme son routeur."""

    @override
    def __setattr__(self, nom: str, valeur: object) -> None:
        _refuser_si_monte(self, nom)
        super().__setattr__(nom, valeur)

    @override
    def __delattr__(self, nom: str) -> None:
        _refuser_si_monte(self, nom)
        super().__delattr__(nom)


class Routeur(APIRouter):
    """Routeur des pages : chaque route exige une personne connectée et répond en HTML.

    creer_app le fige : ni route, ni dépendance, ni attribut ne s'ajoute ou ne change ensuite.
    """

    def __init__(self, *, prefix: str = "") -> None:
        super().__init__(
            prefix=prefix,
            dependencies=[params.Depends(personne)],
            default_response_class=HTMLResponse,
            route_class=_RouteDeRouteur,
        )

    @override
    def __setattr__(self, nom: str, valeur: object) -> None:
        _refuser_si_monte(self, nom)
        super().__setattr__(nom, valeur)

    @override
    def __delattr__(self, nom: str) -> None:
        _refuser_si_monte(self, nom)
        super().__delattr__(nom)


class _DependantFige(Dependant):
    """Dependant d'une route montée : ses attributs ne changent plus (FastAPI y réécrit seulement
    la même valeur, call, à chaque requête)."""

    __slots__ = ()

    @override
    def __setattr__(self, nom: str, valeur: object) -> None:
        if getattr(self, nom, _ABSENT) is not valeur:
            raise AttributeError(f"Dependant.{nom} : {_ROUTEUR_MONTE}")
        super().__setattr__(nom, valeur)

    @override
    def __delattr__(self, nom: str) -> None:
        raise AttributeError(f"Dependant.{nom} : {_ROUTEUR_MONTE}")


_ABSENT = object()


def _figer_dependant(dependant: object, profondeur: int = 0) -> None:
    """Listes du Dependant d'une route en tuples, sur place, sous-dépendances comprises ; puis
    le Dependant lui-même devient immuable (_DependantFige).

    FastAPI ne remplit ces listes qu'en construisant la route ; ensuite il les parcourt
    seulement. Atteintes par le routeur du module (routeur.routes[0].dependant.dependencies),
    elles serviraient sinon d'état partagé entre les requêtes, ou de moyen de retirer une
    dépendance (personne, exiger) d'une route après les contrôles du démarrage.
    """
    if not isinstance(dependant, Dependant) or profondeur > DEPENDANCES_PROFONDEUR_MAX:
        return
    if isinstance(dependant, _DependantFige):
        return
    for champ in fields(dependant):
        valeur = getattr(dependant, champ.name)
        if isinstance(valeur, list):
            setattr(dependant, champ.name, tuple(valeur))
            for element in valeur:
                _figer_dependant(element, profondeur + 1)
    dependant.__class__ = _DependantFige


def _figer_routeur(routeur: Routeur) -> None:
    if vars(routeur).get(_MONTE) is True:
        return
    for route in routeur.routes:
        if type(route) is not _RouteDeRouteur:
            nom = getattr(route, "path", type(route).__name__)
            raise RuntimeError(
                f"route non admise dans un Routeur : {nom} ; une page se déclare par "
                "@routeur.get ou @routeur.post, chaque Routeur passe à creer_app(routeurs=[…]) "
                "(ni include_router, ni websocket, ni route_class)"
            )
        _figer_dependant(getattr(route, "dependant", None))
        _figer_conteneurs(route)
    _figer_conteneurs(routeur)


def _sous_classes(classe: type) -> Iterator[type]:
    yield classe
    sous_classes: list[type] = type.__subclasses__(classe)
    for sous_classe in sous_classes:
        yield from _sous_classes(sous_classe)


def _figer_les_declarations(routeurs: Sequence[Routeur]) -> None:
    """Modèles, formulaires et routeurs : déclarés à l'import, immuables une fois l'app créée.

    Les mappers sont configurés d'abord (relations inverses posées sur les classes).
    """
    configure_mappers()
    geler_les_classes([*_sous_classes(Modele), *_sous_classes(Formulaire)])
    for routeur in routeurs:
        _figer_routeur(routeur)


def _appels(dependant: Dependant) -> Iterator[object]:
    yield dependant.call
    for sous_dependant in dependant.dependencies:
        yield from _appels(sous_dependant)


def _contexte_de(scope: Scope) -> Contexte:
    contexte = getattr(getattr(scope.get("app"), "state", None), "socle", None)
    if not isinstance(contexte, Contexte):
        raise RuntimeError("app.state.socle absent : l'app doit être créée par creer_app")
    return contexte


async def chemin_inconnu(scope: Scope, _receive: Receive, _send: Send) -> None:
    """Chemin sans route (app.router.default) : 401 sans identité valable, 404 sinon."""
    if scope["type"] == "http":
        contexte = _contexte_de(scope)
        regl = contexte.reglages
        lire(
            Headers(scope=scope),
            nom_app=regl.nom_app,
            role_admin=regl.role_admin,
            roles=contexte.roles,
        )
    raise HTTPException(HTTPStatus.NOT_FOUND)


def _maillons(pile: object, fin: object) -> list[object]:
    """Middlewares de la pile construite, du plus extérieur au routeur (attribut app)."""
    maillons: list[object] = []
    while pile is not None and len(maillons) < MAILLONS_MAX:
        maillons.append(pile)
        if pile is fin:
            break
        pile = getattr(pile, "app", None)
    return maillons


def _fonction(gestionnaire: object) -> object:
    """Une méthode liée se compare par sa fonction : chaque pile a ses propres instances."""
    return gestionnaire.__func__ if isinstance(gestionnaire, MethodType) else gestionnaire


def _methode_d_origine(classe: type, nom: str, relevee: object) -> bool:
    """Méthode définie par la bibliothèque elle-même (module et fichier de la classe)."""
    fonction = vars(classe).get(nom)
    code = getattr(fonction, "__code__", None)
    fichier = getattr(sys.modules.get(classe.__module__), "__file__", None)
    return (
        fonction is relevee
        and getattr(fonction, "__module__", None) == classe.__module__
        and code is not None
        and fichier is not None
        and Path(code.co_filename) == Path(fichier)
    )


def methodes_remplacees() -> list[str]:
    """Méthodes de la pile des middlewares qui ne sont plus celles de FastAPI ou de Starlette."""
    return [
        f"{classe.__name__}.{nom}"
        for (classe, nom), relevee in zip(METHODES_DE_LA_PILE, _METHODES_RELEVEES, strict=True)
        if not _methode_d_origine(classe, nom, relevee)
    ]


def _attributs(objet: object, sauf: frozenset[str] = frozenset()) -> dict[str, object]:
    return {nom: valeur for nom, valeur in vars(objet).items() if nom not in sauf}


def _memes_attributs(
    objet: object, releves: Mapping[str, object], sauf: frozenset[str] = frozenset()
) -> bool:
    """Aucun attribut ajouté, retiré ni remplacé depuis le relevé (comparaison par identité)."""
    actuels = _attributs(objet, sauf)
    return actuels.keys() == releves.keys() and all(actuels[n] is v for n, v in releves.items())


def _reglage(valeur: object) -> tuple[object, ...]:
    """Attribut d'un middleware, à comparer par identité : un dictionnaire par clés et valeurs.

    Une méthode liée se compare par sa fonction (chaque pile a ses propres instances).
    """
    if isinstance(valeur, Mapping):
        return (Mapping, *valeur.keys(), *(_fonction(v) for v in valeur.values()))
    return (_fonction(valeur),)


def _identiques(a: Sequence[object], b: Sequence[object]) -> bool:
    return len(a) == len(b) and all(map(operator.is_, a, b))


def _memes_maillons(pile: object, attendu: object) -> bool:
    """Même classe et mêmes attributs (hors lien « app » vers le maillon suivant), par identité."""
    actuels = {n: v for n, v in getattr(pile, "__dict__", {}).items() if n != "app"}
    voulus = {n: v for n, v in getattr(attendu, "__dict__", {}).items() if n != "app"}
    return (
        type(pile) is type(attendu)
        and actuels.keys() == voulus.keys()
        and all(_identiques(_reglage(v), _reglage(voulus[n])) for n, v in actuels.items())
    )


ETAT_PROFONDEUR_MAX = 6
# Attributs que la bibliothèque change elle-même en servant : cache des gabarits compilés,
# configuration de StaticFiles vérifiée à la première requête.
_CHANGES_EN_SERVANT = frozenset({"cache", "config_checked"})


def _etat(valeur: object, profondeur: int = 0) -> object:
    """Valeur comparable par == : dictionnaires, listes, ensembles et chargeurs de gabarits
    dépliés (une liste complétée sur place se voit) ; le reste se compare tel quel (fonctions et
    objets par identité)."""
    if profondeur > ETAT_PROFONDEUR_MAX:
        return valeur
    if isinstance(valeur, Mapping):
        return (Mapping, tuple((cle, _etat(v, profondeur + 1)) for cle, v in valeur.items()))
    if isinstance(valeur, list | tuple):
        return (type(valeur), tuple(_etat(v, profondeur + 1) for v in valeur))
    if isinstance(valeur, set | frozenset):
        return (frozenset, frozenset(valeur))
    if isinstance(valeur, BaseLoader | StaticFiles | Mount):
        return (type(valeur), _etat(_attributs(valeur, _CHANGES_EN_SERVANT), profondeur + 1))
    return valeur


def _etat_des_vues(vues: Environment) -> object:
    """Tout le bac à sable : échappement, chargeur, politiques, finalize, undefined, tables."""
    return (type(vues), _etat(_attributs(vues, _CHANGES_EN_SERVANT)))


def _etat_des_montages(app: FastAPI) -> object:
    """Chaque montage (chemin, nom) et ses fichiers statiques (dossiers, liens, index)."""
    return _etat([route for route in app.router.routes if isinstance(route, Mount)])


def _appels_des_gabarits(vues: _BacASable) -> tuple[object, ...]:
    """Globales, filtres et tests des gabarits (noms et valeurs), puis les appels admis."""
    tables = (vues.globals, vues.filters, vues.tests)
    paires = tuple(morceau for table in tables for paire in table.items() for morceau in paire)
    return (*paires, _BacASable, *vues._appels_du_socle)


type _Middlewares = tuple[tuple[object, tuple[object, ...], dict[str, object]], ...]


def _middlewares(app: FastAPI) -> _Middlewares:
    """Classe, arguments et réglages de chaque middleware déclaré (copie des dictionnaires)."""
    return tuple((m.cls, tuple(m.args), dict(m.kwargs)) for m in app.user_middleware)


def _memes_middlewares(actuels: _Middlewares, releves: _Middlewares) -> bool:
    """Aucun middleware, argument ni réglage changé depuis creer_app (par identité)."""
    return len(actuels) == len(releves) and all(
        classe is classe_r
        and _identiques(args, args_r)
        and reglages_.keys() == reglages_r.keys()
        and all(reglages_[n] is reglages_r[n] for n in reglages_)
        for (classe, args, reglages_), (classe_r, args_r, reglages_r) in zip(
            actuels, releves, strict=True
        )
    )


@dataclass
class _Garde:
    """Contrôles de l'app, faits à la création puis à chaque démarrage (lifespan)."""

    roles: Mapping[str, Role]
    fonction_sante: object = None
    montages: tuple[object, ...] = field(default_factory=tuple)
    contexte: object = None
    routeur: object = None
    gestionnaires: Mapping[object, object] = field(default_factory=dict)
    attributs_app: Mapping[str, object] = field(default_factory=dict)
    attributs_routeur: Mapping[str, object] = field(default_factory=dict)
    origine: str = ""
    middlewares: _Middlewares = ()
    appels_gabarits: tuple[object, ...] = ()
    etat_des_vues: object = None
    etat_des_montages: object = None

    def _verifier_role(self, role: str) -> None:
        if role != NOM_RESERVE and role not in self.roles:
            raise RuntimeError(f"rôle exigé mais absent de app/acces.py : {role}")

    def _verifier_route(self, contexte: RouteContext) -> None:
        route = contexte.original_route
        if isinstance(route, Mount):
            if not any(route.app is montage for montage in self.montages):
                raise RuntimeError(f"montage non admis : {route.path}")
            return
        if not isinstance(route, APIRoute):
            raise RuntimeError(f"type de route non admis : {type(route).__name__}")
        chemin = contexte.path or ""
        methodes = contexte.methods or set()
        if not methodes <= METHODES_ADMISES:
            raise RuntimeError(
                f"méthodes non admises sur {chemin} : {sorted(methodes)} ; seules GET (lire) et "
                "POST (écrire) sont admises : une modification ou une suppression est un POST "
                f'sur son propre chemin (@routeur.post("{chemin.rstrip("/")}/modifier"), '
                f'@routeur.post("{chemin.rstrip("/")}/supprimer"))'
            )
        if chemin == sante.CHEMIN and route.endpoint is self.fonction_sante:
            return
        self._verifier_dependances(chemin, getattr(contexte, "dependant", None))

    def _verifier_dependances(self, chemin: str, dependant: object) -> None:
        """La route dépend de personne (identité) ; chaque rôle exigé est déclaré."""
        if not isinstance(dependant, Dependant):
            raise RuntimeError(f"route illisible : {chemin}")
        appels = list(_appels(dependant))
        if not any(appel is personne for appel in appels):
            raise RuntimeError(f"route sans identité : {chemin} (utilise socle.app.Routeur)")
        for appel in appels:
            role = getattr(appel, "_socle_role", None)
            roles = getattr(appel, "_socle_roles", ())
            for nom in (role, *(roles if isinstance(roles, tuple) else ())):
                if isinstance(nom, str):
                    self._verifier_role(nom)

    def _verifier_cadre(self, app: FastAPI) -> None:
        """Objets posés par creer_app : ni remplacés, ni modifiés par le code de l'app."""
        if type(app) is not FastAPI or app.router is not self.routeur:
            raise RuntimeError("l'app et son routeur sont ceux de creer_app")
        if getattr(app.state, "socle", None) is not self.contexte:
            raise RuntimeError("app.state.socle a été remplacé")
        if app.router.default is not chemin_inconnu or app.router.redirect_slashes:
            raise RuntimeError("le routage des chemins inconnus est celui du socle")
        if app.exception_handlers != self.gestionnaires:
            raise RuntimeError("les pages d'erreur du socle ont été modifiées")
        if app.dependency_overrides:
            raise RuntimeError("app.dependency_overrides doit rester vide")
        vues = getattr(self.contexte, "vues", None)
        if type(vues) is not _BacASable or not _identiques(
            _appels_des_gabarits(vues), self.appels_gabarits
        ):
            raise RuntimeError(
                "les gabarits passent par le bac à sable du socle (fonctions et filtres d'origine)"
            )
        if _etat_des_vues(vues) != self.etat_des_vues:
            raise RuntimeError(
                "le bac à sable des gabarits a changé après creer_app (échappement, chargeur, "
                "politiques, finalize ou undefined)"
            )
        if _etat_des_montages(app) != self.etat_des_montages:
            raise RuntimeError("les fichiers statiques ont changé après creer_app (montages)")
        self._verifier_attributs(app)

    def _verifier_attributs(self, app: FastAPI) -> None:
        """Ni l'app ni son routeur ne changent après creer_app (pile, méthodes, crochets)."""
        if not _memes_attributs(app, self.attributs_app, _PILE_CONSTRUITE):
            raise RuntimeError("l'app a été modifiée après creer_app (attribut ajouté ou remplacé)")
        routeur = app.router
        if type(routeur) is not APIRouter or not _memes_attributs(routeur, self.attributs_routeur):
            raise RuntimeError("le routeur de l'app a été modifié après creer_app")
        if routeur.middleware_stack != routeur.app:
            raise RuntimeError("la pile du routeur a été remplacée")
        if routeur.on_startup or routeur.on_shutdown or routeur.dependencies:
            raise RuntimeError("crochets de démarrage et dépendances globales non admis")
        if remplacees := methodes_remplacees():
            raise RuntimeError(f"méthodes de la pile remplacées : {', '.join(remplacees)}")
        if modifie := cadre_modifie():
            raise RuntimeError(f"classes ou fonctions du cadre modifiées : {', '.join(modifie)}")

    def _verifier_middlewares(self, app: FastAPI) -> None:
        declares = _middlewares(app)
        classes = tuple(classe for classe, _args, _reglages in declares)
        if len(classes) != len(MIDDLEWARES) or not all(map(operator.is_, classes, MIDDLEWARES)):
            raise RuntimeError("les middlewares du socle ont été modifiés")
        if not _memes_middlewares(declares, self.middlewares) or not self._reglages_du_socle(
            declares
        ):
            raise RuntimeError("les réglages des middlewares du socle ont été modifiés")
        pile = app.middleware_stack
        if pile is None:
            return  # à la création : Starlette construit la pile au premier appel
        # Pile attendue : construite par la méthode de FastAPI, jamais par celle de l'instance.
        construite = _maillons(FastAPI.build_middleware_stack(app), app.router)
        en_place = _maillons(pile, app.router)
        if len(en_place) != len(construite) or not all(map(_memes_maillons, en_place, construite)):
            raise RuntimeError("la pile des middlewares a été remplacée")

    def _reglages_du_socle(self, declares: _Middlewares) -> bool:
        """MemeOrigine garde l'origine de l'app, UniteDeTravail la session protégée."""
        reglages_ = {classe: valeurs for classe, _args, valeurs in declares}
        return (
            reglages_.get(MemeOrigine) == {"origine": self.origine}
            and reglages_.get(UniteDeTravail, {}).get("fabrique") is SessionProtegee
            and reglages_.get(GardeReponses) == {}
            and all(not args for _classe, args, _valeurs in declares)
        )

    def _verifier_socle(self) -> None:
        if non_figes := modules_non_figes():
            raise RuntimeError(f"modules du socle non figés : {', '.join(non_figes)}")
        if modifies := depots_modifies():
            raise RuntimeError(f"dépôts modifiés après leur création : {', '.join(modifies)}")
        if classes := classes_modifiees():
            raise RuntimeError(f"classes du socle modifiées : {', '.join(classes)}")
        for role in roles_des_regles():
            self._verifier_role(role)
        if defauts := defauts_des_modeles():
            raise RuntimeError("modèles refusés : " + " ; ".join(defauts))

    def verifier(self, app: FastAPI, *, registre: bool = False) -> None:
        """registre=True : vérifie aussi chaque rôle passé à exiger() (à la création)."""
        self._verifier_cadre(app)
        self._verifier_middlewares(app)
        self._verifier_socle()
        if next(iter(app.router._iter_low_priority_routes()), None) is not None:
            raise RuntimeError("routes de secours (frontend) non admises")
        for contexte in iter_route_contexts(app.routes):
            self._verifier_route(contexte)
        for role in roles_exiges() if registre else ():
            self._verifier_role(role)

    @asynccontextmanager
    async def cycle(self, app: FastAPI) -> AsyncIterator[None]:
        anyio.to_thread.current_default_thread_limiter().total_tokens = FILS
        self.verifier(app)
        contexte = getattr(app.state, "socle", None)
        if isinstance(contexte, Contexte):
            contexte.demarrage.verifie = True
        try:
            yield
        finally:
            if isinstance(contexte, Contexte):
                contexte.demarrage.verifie = False
                contexte.moteurs.ecriture.dispose()
                contexte.moteurs.lecture.dispose()


def _routeur(objet: object) -> Routeur:
    if not isinstance(objet, Routeur):
        nom = type(objet).__name__
        raise TypeError(f"{nom} reçu : chaque routeur doit être un socle.app.Routeur")
    return objet


def _monter_statiques(app: FastAPI) -> tuple[StaticFiles, ...]:
    """/static/socle (fichiers du socle) puis /static (app/static), sans index de dossier."""
    montages = [StaticFiles(directory=DOSSIER_SOCLE / "static" / "socle")]
    app.mount("/static/socle", montages[0])
    dossier_app = RACINE / "app" / "static"
    if dossier_app.is_dir():
        montages.append(StaticFiles(directory=dossier_app))
        app.mount("/static", montages[1])
    return tuple(montages)


def creer_app(*, titre: str, routeurs: Sequence[Routeur], roles: Mapping[str, Role]) -> FastAPI:
    valider_roles(roles)
    roles = MappingProxyType(dict(roles))
    regl = reglages()
    moteurs = creer_moteurs(regl)
    vues = creer_environnement(RACINE)
    vues.globals.update(app_titre=titre, app_nom=regl.nom_app)
    garde = _Garde(roles=roles)
    app = FastAPI(
        title=titre,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
        lifespan=garde.cycle,
        telemetry=SANS_TELEMETRIE,
    )
    contexte = Contexte(reglages=regl, roles=roles, moteurs=moteurs, vues=vues)
    app.state.socle = contexte
    garde.montages = _monter_statiques(app)
    garde.fonction_sante = sante.ajouter_sante(app, moteurs, regl)
    for routeur in routeurs:
        app.include_router(_routeur(routeur))
    erreurs.installer(app, vues)
    app.router.default = chemin_inconnu
    app.add_middleware(UniteDeTravail, fabrique=SessionProtegee)
    app.add_middleware(MemeOrigine, origine=regl.origine)
    app.add_middleware(GardeReponses)
    garde.contexte = contexte
    garde.routeur = app.router
    garde.gestionnaires = dict(app.exception_handlers)
    garde.attributs_app = _attributs(app, _PILE_CONSTRUITE)
    garde.attributs_routeur = _attributs(app.router)
    garde.origine = regl.origine
    garde.middlewares = _middlewares(app)
    garde.appels_gabarits = _appels_des_gabarits(vues)
    garde.etat_des_vues = _etat_des_vues(vues)
    garde.etat_des_montages = _etat_des_montages(app)
    _figer_les_declarations(routeurs)
    relever_valeurs_du_code()
    garde.verifier(app, registre=True)
    return app


figer(__name__)
