"""Déclarations figées par creer_app : modèles, formulaires, routeurs et leurs routes.

Une fois l'app créée, rien de ce qui est déclaré à l'import ne change plus : une colonne
réaffectée sur la classe (Demande.titre = …), un attribut ajouté à un modèle ou à un formulaire,
une liste d'un routeur complétée (routeur.tags.append(…)), une route ajoutée ou remplacée
seraient un état partagé entre les requêtes et les personnes. Chaque tentative lève une erreur.
"""

import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import fields, is_dataclass

from fastapi import FastAPI

from socle.app import Routeur, creer_app
from socle.base import Modele
from socle.formulaires import Formulaire
from tests.socle.parcours import contexte_socle

VALEUR = "donnée gardée d'une requête à l'autre"


def _sous_classes(classe: type) -> list[type]:
    sous_classes: list[type] = type.__subclasses__(classe)
    return [classe, *(c for sous_classe in sous_classes for c in _sous_classes(sous_classe))]


def _nom_propre(classe: type) -> str:
    """Un attribut défini par la classe elle-même (une colonne pour un modèle)."""
    return next((nom for nom in vars(classe) if not nom.startswith("_")), "__doc__")


_ABSENT = object()


def _attributs(objet: object) -> dict[str, object]:
    """Attributs propres de l'objet : son __dict__, ou les champs d'une dataclass à slots
    (Dependant de FastAPI)."""
    if is_dataclass(objet) and not isinstance(objet, type) and not hasattr(objet, "__dict__"):
        return {c.name: getattr(objet, c.name) for c in fields(objet) if hasattr(objet, c.name)}
    return dict(vars(objet))


def _remettre(objet: object, nom: str, valeur: object) -> None:
    if isinstance(objet, type):
        type.__setattr__(objet, nom, valeur)
    elif hasattr(objet, "__dict__"):
        vars(objet)[nom] = valeur
    else:
        object.__setattr__(objet, nom, valeur)


def _retirer(objet: object, nom: str) -> None:
    if isinstance(objet, type):
        type.__delattr__(objet, nom)
    else:
        vars(objet).pop(nom)


@contextmanager
def _remis_en_etat(objet: object) -> Iterator[None]:
    """Remet les attributs d'origine si une tentative passe (le test échoue, sans dégâts)."""
    origine = _attributs(objet)
    try:
        yield
    finally:
        actuels = _attributs(objet)
        for nom in set(actuels) - set(origine):
            _retirer(objet, nom)
        for nom, valeur in origine.items():
            if actuels.get(nom, _ABSENT) is not valeur:
                _remettre(objet, nom, valeur)


def _acceptee(objet: object, tentative: Callable[[], object]) -> bool:
    with _remis_en_etat(objet):
        try:
            tentative()
        except (AttributeError, TypeError, NotImplementedError):
            return False
    return True


def _tentatives_de_classe(classe: type) -> dict[str, Callable[[], object]]:
    nom = _nom_propre(classe)
    return {
        "attribut ajouté": lambda: setattr(classe, "ajout_pendant_la_requete", VALEUR),
        f"{nom} réaffecté": lambda: setattr(classe, nom, VALEUR),
        f"{nom} supprimé": lambda: delattr(classe, nom),
    }


def _classes_acceptees() -> list[str]:
    classes = [*_sous_classes(Modele), *_sous_classes(Formulaire)]
    return [
        f"{classe.__qualname__} : {nom}"
        for classe in classes
        for nom, tentative in _tentatives_de_classe(classe).items()
        if _acceptee(classe, tentative)
    ]


async def _page() -> str:
    return "page"


def _tentatives_de_routeur(routeur: Routeur) -> dict[str, tuple[object, Callable[[], object]]]:
    tentatives: dict[str, tuple[object, Callable[[], object]]] = {
        "tags.append": (routeur, lambda: routeur.tags.append(VALEUR)),
        "dependencies.append": (
            routeur,
            lambda: routeur.dependencies.append(routeur.dependencies[0]),
        ),
        "add_api_route": (routeur, lambda: routeur.add_api_route("/ajout", _page)),
        "prefix réaffecté": (routeur, lambda: setattr(routeur, "prefix", "/autre")),
        "attribut ajouté": (routeur, lambda: setattr(routeur, "ajout", VALEUR)),
    }
    if routeur.routes:
        route = routeur.routes[0]
        tentatives["routes.append"] = (routeur, lambda: routeur.routes.append(route))
        tentatives["route : endpoint réaffecté"] = (
            route,
            lambda: setattr(route, "endpoint", _page),
        )
        tentatives["route : app réaffectée"] = (route, lambda: setattr(route, "app", _page))
        tentatives["route : tags.append"] = (
            route,
            lambda: getattr(route, "tags", []).append(VALEUR),
        )
        dependant = getattr(route, "dependant", None)
        dependances = getattr(dependant, "dependencies", ())
        tentatives["route : dependant.dependencies.append"] = (
            route,
            lambda: _ajoute_puis_retire(dependances),
        )
        if dependant is not None:
            # Tentatives sur le Dependant lui-même (_DependantFige), remis en état ensuite.
            tentatives["route : dependant.dependencies réaffecté"] = (
                dependant,
                lambda: setattr(dependant, "dependencies", list(dependances)),
            )
            tentatives["route : dependant, attribut réaffecté"] = (
                dependant,
                lambda: setattr(dependant, "call", VALEUR),
            )
            tentatives["route : dependant, attribut supprimé"] = (
                dependant,
                lambda: delattr(dependant, "path_params"),
            )
        sous_dependances = [getattr(d, "dependencies", None) for d in dependances[:1]]
        if sous_dependances:
            tentatives["route : sous-dépendance, dependencies.append"] = (
                route,
                lambda: _ajoute_puis_retire(sous_dependances[0]),
            )
    return tentatives


def _ajoute_puis_retire(liste: object) -> None:
    """Une liste qui accepte un ajout servirait d'état partagé (l'ajout est aussitôt retiré)."""
    if not isinstance(liste, list):
        raise TypeError(f"{type(liste).__name__} figé")
    liste.append(VALEUR)
    liste.pop()


def _routeurs_de_l_app() -> list[Routeur]:
    modules = [module for nom, module in list(sys.modules.items()) if nom.startswith("app.")]
    return [
        valeur
        for module in modules
        for valeur in vars(module).values()
        if isinstance(valeur, Routeur)
    ]


def test_modeles_et_formulaires_figes(app_essai: FastAPI) -> None:
    assert contexte_socle(app_essai).demarrage.verifie, "L'app n'a pas démarré."
    acceptees = _classes_acceptees()
    assert not acceptees, (
        "Modèle ou formulaire modifié après creer_app (état partagé) :\n" + "\n".join(acceptees)
    )


def test_routeurs_figes(app_essai: FastAPI) -> None:
    essai = Routeur(prefix="/essai-fige")
    essai.add_api_route("", _page, methods=["GET"])
    creer_app(titre="essai", routeurs=[essai], roles=contexte_socle(app_essai).roles)
    acceptees = [
        f"{type(objet).__name__} {getattr(routeur, 'prefix', '')} : {nom}"
        for routeur in [essai, *_routeurs_de_l_app()]
        for nom, (objet, tentative) in _tentatives_de_routeur(routeur).items()
        if _acceptee(objet, tentative)
    ]
    assert not acceptees, "Routeur modifié après creer_app :\n" + "\n".join(acceptees)


def _routeur_imbrique() -> Routeur:
    routeur, sous_routeur = Routeur(prefix="/dehors"), Routeur(prefix="/dedans")
    sous_routeur.add_api_route("", _page, methods=["GET"])
    routeur.include_router(sous_routeur)
    return routeur


def _routeur_a_websocket() -> Routeur:
    routeur = Routeur(prefix="/canal")
    routeur.add_api_websocket_route("", _page)
    return routeur


def test_routeur_hors_forme_refuse(app_essai: FastAPI) -> None:
    """Une route qui n'est pas celle du socle (routeur imbriqué, websocket) arrête creer_app."""
    roles = contexte_socle(app_essai).roles
    admis: list[str] = []
    for nom, fabrique in {
        "routeur imbriqué": _routeur_imbrique,
        "websocket": _routeur_a_websocket,
    }.items():
        try:
            creer_app(titre="essai", routeurs=[fabrique()], roles=roles)
        except RuntimeError:
            continue
        admis.append(nom)
    assert not admis, "Routeur hors forme admis par creer_app : " + ", ".join(admis)
