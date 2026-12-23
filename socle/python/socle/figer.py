"""Modules du socle figés : leurs noms se lisent, ne se remplacent pas à l'exécution.

Chaque module du socle appelle figer(__name__) en dernière ligne. Une affectation comme
« base.METHODES_SURES = ... » ou « securite.CSP = ... » lève alors AttributeError : le code
métier ne peut pas changer une décision de sécurité du socle. creer_app et le démarrage (lifespan)
vérifient que chaque module du socle chargé est bien figé.

Les classes, elles, ne se figent pas (SQLAlchemy et pydantic les complètent) : figer() relève
l'empreinte de chaque classe définie dans le module (chaque attribut, et pour une fonction son
code, ses valeurs par défaut et sa fermeture), et le démarrage la compare (classes_modifiees) :
une méthode remplacée, ajoutée, retirée ou dont le code a changé arrête l'app.

De même pour le cadre (MODULES_DU_CADRE : routage, application, middlewares et requêtes de
Starlette et FastAPI) : chacune de ses classes et fonctions est relevée au premier import du
socle, avant tout code de l'app, et le démarrage la compare (cadre_modifie).
"""

import importlib
import sys
from collections.abc import Iterable, Mapping
from types import FunctionType, ModuleType
from weakref import WeakSet

PAQUET = "socle"
_MORCEAUX_DE_FONCTION = ("__code__", "__defaults__", "__kwdefaults__", "__closure__")


class ModuleFige(ModuleType):
    """Module du socle : aucun nom ne s'ajoute, ne se réaffecte ni ne se supprime."""

    def __setattr__(self, nom: str, valeur: object) -> None:
        # Seule exception : le système d'import inscrit un sous-module neuf dans son paquet.
        sous_module = isinstance(valeur, ModuleType) and valeur.__name__ == f"{self.__name__}.{nom}"
        if not sous_module or nom in self.__dict__:
            raise AttributeError(f"{self.__name__}.{nom} : le socle ne se modifie pas")
        super().__setattr__(nom, valeur)

    def __delattr__(self, nom: str) -> None:
        raise AttributeError(f"{self.__name__}.{nom} : le socle ne se modifie pas")


type Empreinte = Mapping[str, tuple[object, ...]]


def _fonctions(valeur: object) -> tuple[object, ...]:
    """Fonctions que porte un attribut de classe (méthode, propriété, méthode de classe)."""
    if isinstance(valeur, staticmethod | classmethod):
        return (valeur.__func__,)
    if isinstance(valeur, property):
        return (valeur.fget, valeur.fset, valeur.fdel)
    return (valeur,)


def empreinte(classe: type) -> Empreinte:
    """Chaque attribut de la classe, et pour chaque fonction son code, ses défauts, sa fermeture."""
    return {
        nom: (
            valeur,
            *(
                getattr(f, morceau, None)
                for f in _fonctions(valeur)
                for morceau in _MORCEAUX_DE_FONCTION
            ),
        )
        for nom, valeur in vars(classe).items()
    }


def differences(classe: type, releve: Empreinte) -> list[str]:
    """Attributs de la classe ajoutés, retirés ou changés depuis le relevé (par identité)."""
    actuelle = empreinte(classe)
    noms = sorted(actuelle.keys() ^ releve.keys())
    noms += sorted(
        nom
        for nom in actuelle.keys() & releve.keys()
        if len(actuelle[nom]) != len(releve[nom])
        or any(a is not b for a, b in zip(actuelle[nom], releve[nom], strict=True))
    )
    return [f"{classe.__module__}.{classe.__qualname__}.{nom}" for nom in noms]


# Classes définies dans les modules du socle, relevées par figer() à la fin de leur module.
_CLASSES_RELEVEES: dict[type, Empreinte] = {}


def classes_modifiees() -> list[str]:
    """Attributs des classes du socle changés depuis leur relevé (vide si tout va bien)."""
    return [d for classe, releve in _CLASSES_RELEVEES.items() for d in differences(classe, releve)]


def figer(nom_module: str) -> None:
    """Fige le module et relève ses classes (dernière ligne de chaque module du socle)."""
    module = sys.modules[nom_module]
    for valeur in list(vars(module).values()):
        if isinstance(valeur, type) and valeur.__module__ == nom_module:
            _CLASSES_RELEVEES.setdefault(valeur, empreinte(valeur))
    if type(module) is not ModuleFige:
        module.__class__ = ModuleFige


# Modules du cadre dont dépendent le routage, l'identité et les middlewares du socle.
MODULES_DU_CADRE = (
    "starlette.applications",
    "starlette.routing",
    "starlette.middleware",
    "starlette.middleware.errors",
    "starlette.middleware.exceptions",
    "starlette._exception_handler",
    "starlette.requests",
    "starlette.datastructures",
    "starlette.staticfiles",
    "fastapi.applications",
    "fastapi.routing",
    "fastapi.dependencies.utils",
    "fastapi.middleware.asyncexitstack",
    "fastapi.telemetry._asgi",
    "fastapi._body_limit",
)


def _releve_du_module(nom: str) -> tuple[ModuleType, dict[str, object], dict[type, Empreinte]]:
    """Fonctions et classes du module (par identité), empreinte de chacune de ses classes."""
    module = importlib.import_module(nom)
    noms: dict[str, object] = {
        n: v for n, v in vars(module).items() if isinstance(v, FunctionType | type)
    }
    classes = {
        v: empreinte(v) for v in noms.values() if isinstance(v, type) and v.__module__ == nom
    }
    return module, noms, classes


_RELEVE_DU_CADRE = tuple(_releve_du_module(nom) for nom in MODULES_DU_CADRE)


def cadre_modifie() -> list[str]:
    """Classes et fonctions du cadre changées depuis l'import du socle (vide si tout va bien)."""
    modifies: list[str] = []
    for module, noms, classes in _RELEVE_DU_CADRE:
        actuels = vars(module)
        modifies += [f"{module.__name__}.{n}" for n, v in noms.items() if actuels.get(n) is not v]
        modifies += [d for classe, releve in classes.items() for d in differences(classe, releve)]
    return modifies


# Classes gelées par creer_app : modèles, formulaires. Leurs attributs ne se réaffectent, ne
# s'ajoutent ni ne se suppriment plus (métaclasses de socle.base et socle.formulaires). Une
# colonne réaffectée ou un attribut de classe ajouté pendant une requête serait un état partagé
# entre les personnes, et l'ORM ou la validation changeraient sous l'app.
_CLASSES_GELEES: WeakSet[type] = WeakSet()


def geler_les_classes(classes: Iterable[type]) -> None:
    _CLASSES_GELEES.update(classes)


def refuser_si_gelee(classe: type, nom: str) -> None:
    """Lève AttributeError si la classe est gelée (appelée par __setattr__ de sa métaclasse)."""
    if classe in _CLASSES_GELEES:
        raise AttributeError(
            f"{classe.__name__}.{nom} : un modèle ou un formulaire ne se modifie pas après "
            "creer_app (état partagé entre les personnes) ; garde la valeur dans un objet de la "
            "requête ou en base"
        )


def modules_non_figes() -> list[str]:
    """Modules du socle chargés qui ne sont pas figés (vide si tout va bien)."""
    return sorted(
        nom
        for nom, module in list(sys.modules.items())
        if (nom == PAQUET or nom.startswith(PAQUET + ".")) and type(module) is not ModuleFige
    )


figer(__name__)
