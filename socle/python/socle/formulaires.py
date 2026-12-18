"""Base des formulaires : champs connus seulement, texte nettoyé, valeur figée.

Usage métier : donnees: Annotated[FormDemande, Form()]

Un formulaire se lit d'un dictionnaire (les champs reçus), jamais des attributs d'un objet :
model_validate refuse from_attributes, une sous-classe ne peut ni l'activer dans sa
configuration ni redéfinir les points d'entrée de la validation. La validation elle-même
(validateur « wrap » du modèle, qui reçoit l'entrée brute quel que soit le point d'entrée :
super(Formulaire, cls).model_validate, __pydantic_validator__, TypeAdapter) refuse toute entrée
qui n'est ni un dictionnaire ni un formulaire de la classe. Lire un objet par les noms des
champs passerait outre la règle des lectures d'attributs (socle_check). La classe est relevée
par figer() : une méthode remplacée à l'exécution arrête l'app au démarrage.
"""

from collections.abc import Mapping
from typing import Self, override

from pydantic import BaseModel, ConfigDict, ModelWrapValidatorHandler, model_validator
from pydantic._internal._model_construction import ModelMetaclass
from pydantic.config import ExtraValues
from starlette.datastructures import UploadFile

from socle.figer import figer, refuser_si_gelee

# Points d'entrée de la validation et de la construction : une sous-classe ne les redéfinit pas.
_ENTREES_FIGEES = frozenset(
    {
        "model_validate",
        "model_validate_json",
        "model_validate_strings",
        "model_construct",
        "validate",
        "from_orm",
        "parse_obj",
        "parse_raw",
        "parse_file",
        "construct",
        "__get_pydantic_core_schema__",
        "__pydantic_init_subclass__",
        "__init_subclass__",
        "__class_getitem__",
        "__init__",
        "__new__",
        "_lu_d_un_dictionnaire",
    }
)
_FORME_ADMISE = "un formulaire se lit d'un dictionnaire : FormX.model_validate({...}) ou Form()"


def _fichiers(valeur: object) -> bool:
    """Un fichier envoyé, ou une liste de fichiers envoyés (plusieurs fichiers d'un champ)."""
    if isinstance(valeur, UploadFile):
        return True
    return (
        isinstance(valeur, list | tuple)
        and bool(valeur)
        and all(isinstance(v, UploadFile) for v in valeur)
    )


def _fichier_hors_formulaire(formulaire: type[BaseModel], cle: object, valeur: object) -> bool:
    if not _fichiers(valeur):
        return False
    noms = {info.alias or nom for nom, info in formulaire.model_fields.items()}
    return cle not in noms and cle not in formulaire.model_fields


class _ClasseDeFormulaire(ModelMetaclass):
    """Métaclasse des formulaires : une fois l'app créée (creer_app), un formulaire ne change plus.

    Seule exception : pydantic complète lui-même une classe encore incomplète (référence en avant
    résolue à la première validation), par ses seuls attributs __pydantic_… et __signature__.
    """

    @override
    def __setattr__(self, nom: str, valeur: object) -> None:
        incomplete = vars(self).get("__pydantic_complete__", True) is not True
        if not (incomplete and (nom.startswith("__pydantic_") or nom == "__signature__")):
            refuser_si_gelee(self, nom)
        super().__setattr__(nom, valeur)

    @override
    def __delattr__(self, nom: str) -> None:
        refuser_si_gelee(self, nom)
        super().__delattr__(nom)


class Formulaire(BaseModel, metaclass=_ClasseDeFormulaire):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, frozen=True, from_attributes=False
    )

    @classmethod
    @override
    def __pydantic_init_subclass__(cls, **kwargs: object) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        if cls.model_config.get("from_attributes") is not False:
            raise TypeError(f"{cls.__name__} : from_attributes refusé ; {_FORME_ADMISE}")
        if redefinies := sorted(_ENTREES_FIGEES & vars(cls).keys()):
            raise TypeError(f"{cls.__name__} : {', '.join(redefinies)} redéfini ; {_FORME_ADMISE}")

    @model_validator(mode="wrap")
    @classmethod
    def _lu_d_un_dictionnaire(cls, entree: object, suite: ModelWrapValidatorHandler[Self]) -> Self:
        """Toute validation, quel que soit son point d'entrée : un dictionnaire ou un formulaire.

        Un fichier envoyé (UploadFile) sous un nom qui n'est pas un champ du formulaire est
        laissé au paramètre File() de la route : FastAPI passe au formulaire tout le corps
        multipart. Un texte inconnu reste refusé (« Ce champ n'est pas attendu »).
        """
        if not isinstance(entree, Mapping | cls):
            raise TypeError(
                f"{cls.__name__} : {type(entree).__name__} reçu, lecture des attributs d'un objet "
                f"refusée ; {_FORME_ADMISE}"
            )
        if isinstance(entree, Mapping):
            entree = {
                cle: valeur
                for cle, valeur in entree.items()
                if not _fichier_hors_formulaire(cls, cle, valeur)
            }
        return suite(entree)

    @classmethod
    @override
    def model_validate(
        cls,
        obj: object,
        *,
        strict: bool | None = None,
        extra: ExtraValues | None = None,
        from_attributes: bool | None = None,
        context: object | None = None,
        by_alias: bool | None = None,
        by_name: bool | None = None,
    ) -> Self:
        """Validation d'un dictionnaire ; from_attributes (lecture d'un objet) est refusé."""
        if from_attributes is not None and from_attributes is not False:
            raise TypeError(f"{cls.__name__} : from_attributes refusé ; {_FORME_ADMISE}")
        return super().model_validate(
            obj,
            strict=strict,
            extra=extra,
            from_attributes=False,
            context=context,
            by_alias=by_alias,
            by_name=by_name,
        )


figer(__name__)
