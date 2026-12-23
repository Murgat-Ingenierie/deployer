"""Saisies : ce qu'une personne écrit par un formulaire ne se retrouve chez personne d'autre.

Pour chaque route d'écriture (POST, PUT, PATCH, DELETE), sur une base neuve (donnees(10)) :
essai@exemple.fr puis autre@exemple.fr, chacun avec tous les rôles de l'app, envoient chaque
route sans paramètre (créations) ; puis autre, l'administrateur et essai (tous rôles) envoient la
route sur chaque objet. Les valeurs sont valides et tirées du formulaire (Formulaire du socle),
différentes d'un envoi à l'autre : textes distinctifs numérotés, qui commencent par un jeton
propre à l'envoi (« Zq<rang><qui> », il survit à une troncature) ; nombres aux bornes, à
1, 10, …, 10^6 et au milieu, ceux que le champ admet (max_digits, decimal_places, validateurs) ;
exemples déclarés (Field(examples=[...])) d'abord ; entier positif (le choix d'une ligne d'une
autre table, demande: Annotated[int, Field(ge=1)]) : les plus petits identifiants existants
d'abord, aux premiers envois de chaque route (rang propre à la route) ; booléens vrai puis
faux ; chaque valeur d'énumération et de Literal ; champs facultatifs remplis puis omis (fichier
facultatif compris : lire_envoi rend alors None, comme pour un navigateur sans fichier choisi) ;
champ à motif (pattern) ou à validateur (AfterValidator) : le texte distinctif s'il convient,
sinon les exemples déclarés.
Ensuite :
- aucun objet commun ne reprend un texte propre aux objets d'une personne (recopie), ni le jeton
  d'un envoi rangé dans un objet privé, ni l'e-mail d'une personne qui ne l'a pas créé (sans
  tenir compte de la casse, colonnes JSON comprises), ni son nom tiré de l'e-mail
  (« Demande de Essai ») dans un commun écrit pendant les saisies ;
- autre@exemple.fr, avec les rôles qu'aucun voir_tout ne cite, ne voit sur aucune page un texte
  propre aux objets d'essai ;
- autre@exemple.fr ne reçoit sur aucune page un fichier gardé d'un objet d'essai ;
- chaque route a été acceptée au moins une fois, et aucune n'a répondu par une erreur serveur ;
  sinon le message cite, pour chaque refus, la raison lue dans la page (role="alert", champs
  en erreur de la page du socle).
Une route dont le corps ne se remplit pas fait échouer le test, avec la forme admise.
La session de la requête refuse aussi elle-même une recopie vers un objet commun (contrôle au
flush, socle.portee.verifier_recopies) : ce test en est la seconde couche.
"""

import contextlib
import csv
import html
import importlib.util
import re
import types
import typing
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum
from functools import partial
from io import BytesIO, StringIO
from typing import Annotated, cast
from uuid import UUID

import pytest
from fastapi import FastAPI, UploadFile
from fastapi.dependencies.models import Dependant
from fastapi.params import File, Form
from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    TypeAdapter,
    ValidationError,
    ValidationInfo,
)
from pydantic.fields import FieldInfo
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session, undefer
from starlette.datastructures import UploadFile as FichierStarlette

from socle.base import Modele, ModeleProprietaire
from socle.fichiers import TYPE_EXCEL, Fichier
from socle.formulaires import Formulaire
from socle.portee import motif_d_identite, partie_locale, valeurs_fixees
from tests.socle.parcours import (
    EMAIL_ADMIN,
    EMAIL_AUTRE,
    EMAIL_ESSAI,
    ERREUR_SERVEUR,
    LIMITE_PAGES_COMPLETE,
    METHODES_ECRITURE,
    Connecte,
    Corps,
    Profil,
    Remplir,
    RouteApp,
    chemins_de_depart,
    constats_de_couverture,
    contexte_socle,
    demander_sans_exception,
    est_erreur_serveur,
    identifiants_existants,
    inventorier,
    marqueurs,
    parcourir,
    personne_d_essai,
)

# Créations envoyées par chaque personne, avant les actions sur les objets (valeurs différentes
# à chaque envoi : grands nombres, booléen faux, champs facultatifs omis).
CREATIONS_PAR_PERSONNE = 4
ACCEPTEE = 400  # statut en dessous duquel une saisie est acceptée (réussite ou redirection)
DATE_D_ESSAI = date(2026, 1, 15)
NOMBRE_D_ESSAI = 12
PUISSANCE_MAX = 6  # nombres essayés : 10^6, 10^5, …, 1, ramenés dans les bornes
DEBUTS_D_IMAGE = ("\x89PNG", "\xff\xd8\xff")  # exemple de PNG ou de JPEG : des octets, pas un texte
EXEMPLE_TABLEAU = "service;montant;le\nAtelier;35.20;2026-01-15\n"
EXEMPLE_PNG = "\x89PNG\r\n\x1a\n"
OMISSION = 4  # un envoi sur OMISSION laisse de côté les champs facultatifs
IDENTIFIANTS_ESSAYES = 3  # entier positif : les plus petits identifiants existants, d'abord
ACCORDS = 12  # essais pour accorder des champs liés (validateur qui lit info.data)
_CONTRAINTES = ("min_length", "max_length", "gt", "ge", "lt", "le", "multiple_of", "pattern")
_CHIFFRES = ("max_digits", "decimal_places")
_CHIFFRES_36 = "0123456789abcdefghijklmnopqrstuvwxyz"
_FORME_ADMISE = (
    "corps admis : un Formulaire du socle (donnees: Annotated[FormX, Form()]) dont les champs "
    "sont des textes, entiers, décimaux, dates, instants, heures, booléens, énumérations ou "
    "Literal (contraintes min_length, max_length, gt, ge, lt, le, multiple_of, max_digits, "
    "decimal_places, validateurs du champ) ; un fichier (UploadFile, File()), seul ou dans la "
    "même route que le Formulaire. Fichier au contenu imposé : File(examples=[EXEMPLE_CSV]), "
    "EXEMPLE_CSV étant une constante du module de la page (tableau « a;b », envoyé aussi en "
    "fichier Excel si l'app a openpyxl) ; champ à motif ou à validateur qui refuse des textes "
    "ordinaires (chiffres, espaces) : un exemple valide, que les tests du socle envoient, "
    'code_postal: str = Field(pattern=..., examples=["75001"]) ou '
    'ville: Annotated[str, Field(max_length=100, examples=["Lyon"]), AfterValidator(sans_chiffre)]'
)
# Champ refusé par un validateur du formulaire, sans exemple déclaré.
_FORME_DU_VALIDATEUR = (
    "un validateur qui refuse des textes ordinaires (chiffres, espaces) : un exemple valide dans "
    'le champ, Field(…, examples=["Lyon"]), que les tests du socle envoient'
)
# Choix d'une ligne d'une autre table, dans un formulaire.
_FORME_DU_CHOIX = "demande: Annotated[int, Field(ge=1)]"
VALEURS_CITEES = 6  # valeurs envoyées citées par champ entier
# Ce que le contrôle des noms ne prend pas pour une personne (même règle que le flush).
_FORME_DES_NOMS = (
    "un choix (Literal, StrEnum) ou une constante de app/ n'est pas un nom ; un objet commun ne "
    "nomme pas la personne d'un objet privé, il désigne l'objet par son identifiant"
)


# --- Valeurs d'essai tirées des champs ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Saisie:
    """Qui saisit et le rang de la saisie : textes distinctifs, valeurs prises à tour de rôle."""

    qui: str
    rang: int  # rang de l'envoi parmi ceux de la personne (jeton, valeurs à tour de rôle)
    identifiants: tuple[int, ...] = ()  # identifiants existants (choix d'une ligne)
    rang_route: int = 0  # rang de l'envoi parmi ceux de la personne vers cette route

    @property
    def jeton(self) -> str:
        """Début de chaque texte de l'envoi : propre à l'envoi, il survit à une troncature."""
        chiffres = ""
        reste = self.rang
        while True:
            reste, chiffre = divmod(reste, len(_CHIFFRES_36))
            chiffres = _CHIFFRES_36[chiffre] + chiffres
            if not reste:
                break
        return f"Zq{chiffres}{self.qui[:2]}"


def _sans_option(annotation: object) -> object:
    """Le type utile : sans None (X | None) ni liste (list[X])."""
    origine = typing.get_origin(annotation)
    arguments = [a for a in typing.get_args(annotation) if a is not type(None)]
    if origine in {typing.Union, types.UnionType} and len(arguments) == 1:
        return _sans_option(arguments[0])
    if origine in {list, tuple, set, frozenset, Sequence} and arguments:
        return _sans_option(arguments[0])
    return annotation


def _contraintes(info: FieldInfo) -> dict[str, object]:
    trouvees: dict[str, object] = {}
    for meta in info.metadata:
        for nom in (*_CONTRAINTES, *_CHIFFRES):
            valeur = getattr(meta, nom, None)
            if valeur is not None:
                trouvees[nom] = valeur
    return trouvees


def _texte(nom: str, saisie: Saisie, contraintes: dict[str, object]) -> str:
    texte = f"{saisie.jeton} Saisie {saisie.qui} {nom} n°{saisie.rang:03d}"
    minimum = contraintes.get("min_length", 0)
    maximum = contraintes.get("max_length")
    if isinstance(minimum, int) and len(texte) < minimum:
        texte += " " + "x" * minimum
    if isinstance(maximum, int):
        texte = texte[:maximum] if maximum >= len(saisie.jeton) else texte[-maximum:]
    return texte


def _exemple(info: FieldInfo, saisie: Saisie) -> str | None:
    """Un exemple déclaré du champ (Field(examples=[...])), à tour de rôle ; None sans exemple."""
    exemples = [str(e) for e in info.examples or () if isinstance(e, str | int | float | Decimal)]
    return exemples[saisie.rang % len(exemples)] if exemples else None


def _texte_a_motif(
    nom: str, info: FieldInfo, saisie: Saisie, contraintes: dict[str, object]
) -> str | None:
    """Champ à motif : le texte distinctif s'il convient, sinon un exemple déclaré."""
    texte = _texte(nom, saisie, contraintes)
    motif = contraintes.get("pattern")
    if motif is None or (isinstance(motif, str) and re.fullmatch(motif, texte) is not None):
        return texte
    return _exemple(info, saisie)


def _dans_les_bornes(valeur: Decimal, contraintes: dict[str, object]) -> bool:
    bornes: dict[str, Callable[[Decimal, Decimal], bool]] = {
        "gt": Decimal.__gt__,
        "ge": Decimal.__ge__,
        "lt": Decimal.__lt__,
        "le": Decimal.__le__,
    }
    for nom, compare in bornes.items():
        borne = contraintes.get(nom)
        if borne is not None and not compare(valeur, Decimal(str(borne))):
            return False
    pas = contraintes.get("multiple_of")
    return pas is None or valeur % Decimal(str(pas)) == 0


def _chiffres_admis(valeur: Decimal, contraintes: dict[str, object]) -> bool:
    """max_digits (chiffres en tout) et decimal_places, comptés comme pydantic les compte."""
    maximum, places = contraintes.get("max_digits"), contraintes.get("decimal_places")
    _signe, chiffres, exposant = valeur.normalize().as_tuple()
    if not isinstance(exposant, int):
        return False  # NaN, infini
    decimales = max(-exposant, 0)
    total = len(chiffres) + exposant if exposant >= 0 else max(len(chiffres), decimales)
    if isinstance(places, int) and decimales > places:
        return False
    if not isinstance(maximum, int):
        return True
    decimales_max = places if isinstance(places, int) else 0
    return total <= maximum and total - decimales <= maximum - decimales_max


def _plafond_des_chiffres(contraintes: dict[str, object]) -> list[Decimal]:
    """Plus grand nombre que max_digits admet (999999.99 pour 8 chiffres dont 2 décimales)."""
    maximum, places = contraintes.get("max_digits"), contraintes.get("decimal_places")
    if not isinstance(maximum, int):
        return []
    decimales = places if isinstance(places, int) else 0
    plafond = Decimal(10) ** (maximum - decimales) - Decimal(1).scaleb(-decimales)
    return [plafond, -plafond]


def _tout_admis(_valeur: str) -> bool:
    return True


def _nombres(
    entier: bool,
    saisie: Saisie,
    contraintes: dict[str, object],
    admis: Callable[[str], bool] = _tout_admis,
    exemples: Sequence[object] = (),
) -> list[str]:
    """Nombres valides du champ : exemples déclarés (Field(examples=[...])), distinct par envoi,
    10^6 … 1, bornes et voisins, milieu.

    Entier positif : les plus petits identifiants existants d'abord (choix d'une ligne d'une
    autre table, budget_id : un nombre inventé serait refusé par le service à chaque envoi).
    admis : le champ lui-même (ses contraintes et ses validateurs) accepte la valeur.
    """
    bornes = [Decimal(str(contraintes[n])) for n in ("ge", "gt", "le", "lt") if n in contraintes]
    pas = Decimal(str(contraintes.get("multiple_of", 1)))
    basses = [contraintes.get(n) for n in ("ge", "gt")]
    positif = all(not isinstance(b, int | float | Decimal) or b >= 0 for b in basses)
    candidats = [Decimal(str(e)) for e in exemples if isinstance(e, int | float | Decimal)]
    if entier and positif:
        candidats += [Decimal(i) for i in saisie.identifiants[:IDENTIFIANTS_ESSAYES]]
    candidats += [Decimal(NOMBRE_D_ESSAI + saisie.rang)]
    candidats += [Decimal(10) ** k for k in range(PUISSANCE_MAX, -1, -1)]
    candidats += [b + d for b in bornes for d in (Decimal(0), pas, -pas)]
    candidats += [(bornes[0] + bornes[-1]) / 2] if len(bornes) > 1 else []
    candidats += _plafond_des_chiffres(contraintes)
    places = contraintes.get("decimal_places")
    valides: list[str] = []
    for candidat in candidats:
        valeur = candidat.to_integral_value() if entier else candidat
        if isinstance(places, int) and not entier:
            valeur = valeur.quantize(Decimal(1).scaleb(-places))
        if not _chiffres_admis(valeur, contraintes) or not admis(str(valeur)):
            continue
        if _dans_les_bornes(valeur, contraintes):
            valides.append(str(valeur))
    return list(dict.fromkeys(valides))


def _nombre(
    entier: bool,
    saisie: Saisie,
    contraintes: dict[str, object],
    admis: Callable[[str], bool] = _tout_admis,
    exemples: Sequence[object] = (),
) -> str | None:
    """Un nombre valide, différent d'un envoi à l'autre, pris à tour de rôle.

    Entier positif sans exemple déclaré (choix d'une ligne) : les premiers envois de chaque
    route prennent tour à tour les identifiants existants, quel que soit le rang de la personne
    (une seconde route de création reçoit aussi une ligne qui existe).
    """
    valides = _nombres(entier, saisie, contraintes, admis, exemples)
    if not valides:
        return None
    existants = {str(ident) for ident in saisie.identifiants[:IDENTIFIANTS_ESSAYES]}
    choix = [valeur for valeur in valides if valeur in existants]
    if entier and choix and not exemples and 0 < saisie.rang_route < CREATIONS_PAR_PERSONNE:
        return choix[(saisie.rang_route - 1) % len(choix)]
    return valides[saisie.rang % len(valides)]


def _valide(adaptateur: TypeAdapter[object], valeur: str) -> bool:
    """Le champ seul admet-il la valeur ? Un validateur qui dépend du reste du formulaire
    (info.data) ne se juge pas seul : le formulaire réel en décide (_refus_des_formulaires)."""
    try:
        adaptateur.validate_python(valeur)
    except ValidationError:
        return False
    except (AttributeError, TypeError, LookupError):  # info.data absent hors du formulaire
        return True
    return True


def _adaptateur(utile: type, info: FieldInfo) -> TypeAdapter[object] | None:
    """Le champ seul (contraintes et validateurs posés dans Annotated), ou None si pydantic ne
    sait pas relire ses métadonnées seules."""
    try:
        return TypeAdapter(cast("type[object]", Annotated[(utile, *info.metadata)]))
    except TypeError:
        return None


def _admis_par_le_champ(utile: type, info: FieldInfo) -> Callable[[str], bool]:
    """Le champ accepte-t-il la valeur reçue d'un formulaire ? Ses contraintes (max_digits,
    multiple_of…) et ses validateurs posés dans Annotated, comme à la réception du formulaire."""
    adaptateur = _adaptateur(utile, info)
    return _tout_admis if adaptateur is None else partial(_valide, adaptateur)


def _seul_admis(info: FieldInfo, valeur: str | list[str]) -> bool:
    """Le champ seul admet-il la valeur ? (Vrai s'il ne se juge pas seul.)"""
    utile = _sans_option(info.annotation)
    adaptateur = _adaptateur(utile, info) if isinstance(utile, type) else None
    return adaptateur is None or isinstance(valeur, list) or _valide(adaptateur, valeur)


def _valeur(nom: str, info: FieldInfo, saisie: Saisie) -> str | None:
    """Valeur d'essai valide du champ, ou None s'il ne se remplit pas."""
    utile = _sans_option(info.annotation)
    contraintes = _contraintes(info)
    if typing.get_origin(utile) is typing.Literal:
        choix = typing.get_args(utile)
        return str(choix[saisie.rang % len(choix)])
    if not isinstance(utile, type):
        return None
    if issubclass(utile, Enum):
        membres = list(utile)
        return str(membres[saisie.rang % len(membres)].value) if membres else None
    admis = _admis_par_le_champ(utile, info)
    fixes: tuple[tuple[type, Callable[[], str | None]], ...] = (
        (bool, lambda: "true" if saisie.rang % 2 else "false"),
        (str, lambda: _texte_a_motif(nom, info, saisie, contraintes)),
        (datetime, lambda: datetime.combine(DATE_D_ESSAI, time(10)).isoformat()),
        (date, (DATE_D_ESSAI + timedelta(days=saisie.rang)).isoformat),
        (time, lambda: "10:00"),
        (UUID, lambda: str(UUID(int=saisie.rang + 1))),
        # int après bool (qui en hérite)
        (int, lambda: _nombre(True, saisie, contraintes, admis, info.examples or ())),
        (float, lambda: _nombre(False, saisie, contraintes, admis, info.examples or ())),
        (Decimal, lambda: _nombre(False, saisie, contraintes, admis, info.examples or ())),
    )
    return next((fabrique() for genre, fabrique in fixes if issubclass(utile, genre)), None)


# --- Corps des routes d'écriture --------------------------------------------------------------


@dataclass(slots=True)
class Formes:
    """Ce que le corps d'une route attend : champs de formulaire, fichiers, formulaires."""

    champs: list[tuple[str, FieldInfo]] = field(default_factory=list)
    fichiers: list[tuple[str, FieldInfo]] = field(default_factory=list)
    formulaires: list[type[Formulaire]] = field(default_factory=list)
    refus: list[str] = field(default_factory=list)


def _dependants(dependant: Dependant) -> Iterator[Dependant]:
    a_visiter = [dependant]
    while a_visiter:
        courant = a_visiter.pop()
        yield courant
        a_visiter.extend(courant.dependencies)


def _est_fichier(annotation: object) -> bool:
    utile = _sans_option(annotation)
    return isinstance(utile, type) and issubclass(utile, UploadFile | FichierStarlette)


def _formes(dependant: Dependant) -> Formes:
    formes = Formes()
    for courant in _dependants(dependant):
        for parametre in courant.body_params:
            info, cle = parametre.field_info, parametre.alias
            annotation = info.annotation
            if isinstance(info, File) or _est_fichier(annotation):
                formes.fichiers.append((cle, info))
            elif not isinstance(info, Form):
                formes.refus.append(f"{cle} : corps {type(info).__name__} hors formulaire")
            elif isinstance(annotation, type) and issubclass(annotation, Formulaire):
                formes.formulaires.append(annotation)
                formes.champs += [(i.alias or n, i) for n, i in annotation.model_fields.items()]
            elif isinstance(annotation, type) and issubclass(annotation, BaseModel):
                formes.refus.append(f"{cle} : modèle {annotation.__name__} hors Formulaire")
            else:
                formes.champs.append((cle, info))
    return formes


def _manquant(nom: str, info: FieldInfo) -> str:
    """Pourquoi un champ obligatoire ne se remplit pas, avec la forme admise."""
    if "pattern" in _contraintes(info):
        return (
            f"champ « {nom} » à motif (pattern) sans exemple valide : ajoute "
            'examples=["<une valeur que le motif admet>"] à son Field'
        )
    return f"champ obligatoire « {nom} » non rempli (type {info.annotation!r})"


def _cellule(texte: str) -> str | float | date:
    """Le texte d'une colonne comme Excel le garde : une date et un nombre ont leur type."""
    for lire in (date.fromisoformat, float):
        with contextlib.suppress(ValueError):
            return lire(texte)
    return texte


def _classeur(tableau: str) -> bytes:
    """Le tableau d'un exemple (« a;b », une ligne par fiche) en fichier Excel."""
    classeur, tampon = importlib.import_module("openpyxl").Workbook(), BytesIO()
    for ligne in csv.reader(StringIO(tableau), delimiter=";"):
        classeur.active.append([_cellule(texte) for texte in ligne])
    classeur.save(tampon)
    return tampon.getvalue()


def _fichier(nom: str, info: FieldInfo, saisie: Saisie) -> tuple[str, bytes, str]:
    """Fichier joint : l'exemple déclaré (File(examples=[...])), sinon un texte distinctif. Dans
    une app qui a openpyxl, un exemple en tableau part une fois sur deux en fichier Excel."""
    contenu = _exemple(info, saisie) or f"texte\n{_texte(nom, saisie, {})}\n"
    tableau = ";" in contenu.partition("\n")[0]
    if tableau and saisie.rang % 2 and importlib.util.find_spec("openpyxl"):
        return (f"saisie-{saisie.rang:03d}.xlsx", _classeur(contenu), TYPE_EXCEL)
    encodage = "latin-1" if contenu.startswith(DEBUTS_D_IMAGE) else "utf-8"
    return (f"saisie-{saisie.rang:03d}.csv", contenu.encode(encodage), "text/csv")


def _corps(formes: Formes, saisie: Saisie) -> tuple[Corps, list[str]]:
    """Corps rempli, et les champs obligatoires qui ne se remplissent pas (avec la forme admise).

    Un envoi sur OMISSION laisse de côté les champs facultatifs.
    """
    champs: dict[str, str | list[str]] = {}
    manquants: list[str] = []
    omettre = saisie.rang % OMISSION == 0
    for nom, info in formes.champs:
        if omettre and not info.is_required():
            continue
        valeur = _valeur(nom, info, saisie)
        if valeur is not None:
            champs[nom] = valeur
        elif info.is_required():
            manquants.append(_manquant(nom, info))
    fichiers = {
        nom: _fichier(nom, info, saisie)
        for nom, info in formes.fichiers
        if not (omettre and not info.is_required())
    }
    corps = _exemples_des_refuses(formes, saisie, Corps(champs=champs, fichiers=fichiers))
    return _accorder(formes, saisie, corps), manquants


def _exemples_des_refuses(formes: Formes, saisie: Saisie, corps: Corps) -> Corps:
    """Texte distinctif refusé par un validateur du champ (AfterValidator(sans_chiffre)) : un
    exemple déclaré du champ à la place (Field(…, examples=["Lyon"])), comme pour un motif."""
    fautifs = _champs_refuses(formes, corps)
    if not fautifs:
        return corps
    champs = dict(corps.champs)
    for nom, info in formes.champs:
        valeur = champs.get(nom)
        if nom in fautifs and isinstance(valeur, str) and valeur.startswith(saisie.jeton):
            champs[nom] = _exemple(info, saisie) or valeur
    return Corps(champs=champs, fichiers=corps.fichiers)


def _champs_refuses(formes: Formes, corps: Corps) -> set[str] | None:
    """Champs que les formulaires refusent ensemble : None sans refus ; vide pour un refus du
    formulaire entier (model_validator)."""
    fautifs: set[str] | None = None
    for formulaire in formes.formulaires:
        noms = {i.alias or n for n, i in formulaire.model_fields.items()}
        try:
            formulaire.model_validate({k: v for k, v in corps.champs.items() if k in noms})
        except ValidationError as erreur:
            fautifs = (fautifs or set()) | {str(e["loc"][0]) for e in erreur.errors() if e["loc"]}
    return fautifs


def _accorder(formes: Formes, saisie: Saisie, corps: Corps) -> Corps:
    """Valeurs que chaque champ admet seul mais que le formulaire refuse ensemble (validateur
    qui lit info.data : stock au moins égal au minimum, fin après le début) : ces champs, hors
    textes distinctifs de l'envoi, prennent tour à tour leurs autres valeurs valides. Une valeur
    que le champ refuse seul n'est jamais remplacée : le refus reste visible."""
    for decalage in range(1, ACCORDS + 1):
        fautifs = _champs_refuses(formes, corps)
        if fautifs is None:
            return corps
        autre = Saisie(saisie.qui, saisie.rang + decalage)
        champs = dict(corps.champs)
        for nom, info in formes.champs:
            if _a_accorder(nom, info, champs.get(nom), fautifs, saisie):
                champs[nom] = _valeur(nom, info, autre) or champs[nom]
        corps = Corps(champs=champs, fichiers=corps.fichiers)
    return corps


def _a_accorder(
    nom: str, info: FieldInfo, valeur: str | list[str] | None, fautifs: set[str], saisie: Saisie
) -> bool:
    if valeur is None or (fautifs and nom not in fautifs) or saisie.jeton in str(valeur):
        return False
    return _seul_admis(info, valeur)


def _refus_des_formulaires(formes: Formes, corps: Corps) -> list[str]:
    """Ce que les formulaires refusent des valeurs d'essai (validateurs propres à l'app)."""
    refus: list[str] = []
    for formulaire in formes.formulaires:
        noms = {i.alias or n for n, i in formulaire.model_fields.items()}
        try:
            formulaire.model_validate({k: v for k, v in corps.champs.items() if k in noms})
        except ValidationError as erreur:
            messages = [f"{'.'.join(map(str, e['loc']))} : {e['msg']}" for e in erreur.errors()]
            refus.append(
                f"{formulaire.__name__} refuse les valeurs d'essai ({'; '.join(messages)}) ; "
                + _FORME_DU_VALIDATEUR
            )
    return refus


# --- Envois -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RouteEcriture:
    route: RouteApp
    methode: str
    formes: Formes

    @property
    def nom(self) -> str:
        return f"{self.methode} {self.route.modele}"


@dataclass(slots=True)
class Releve:
    """Statuts reçus par route, constats (erreurs serveur, corps impossibles à remplir)."""

    statuts: dict[str, list[int]] = field(default_factory=dict)
    constats: list[str] = field(default_factory=list)
    rangs: dict[str, int] = field(default_factory=dict)
    jetons: dict[str, str] = field(default_factory=dict)  # jeton (minuscules) -> e-mail
    raisons: dict[str, list[str]] = field(default_factory=dict)  # refus lus dans les pages
    identifiants: tuple[int, ...] = ()  # identifiants existants, pour les entiers positifs
    rangs_route: dict[tuple[str, str], int] = field(default_factory=dict)
    entiers: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # valeurs envoyées
    vides: list[str] = field(default_factory=list)  # parcours d'autre sans objet de comparaison

    def rang(self, qui: str) -> int:
        self.rangs[qui] = self.rangs.get(qui, 0) + 1
        return self.rangs[qui]

    def saisie(self, qui: str, route: str = "") -> Saisie:
        """Rang de la personne (jetons, valeurs à tour de rôle) et rang propre à la route."""
        cle = (qui, route)
        self.rangs_route[cle] = self.rangs_route.get(cle, 0) + 1
        return Saisie(qui, self.rang(qui), self.identifiants, self.rangs_route[cle])

    def noter_entiers(self, route: str, formes: Formes, corps: Corps) -> None:
        """Valeurs envoyées aux champs entiers : le refus d'un choix les cite."""
        for nom, info in formes.champs:
            utile, valeur = _sans_option(info.annotation), corps.champs.get(nom)
            if utile is int and isinstance(valeur, str):
                self.entiers.setdefault(route, {}).setdefault(nom, []).append(valeur)


_ALERTE = re.compile(r"role=\"alert\"[^>]*>(.*?)</", re.DOTALL)
_CHAMPS_EN_ERREUR = re.compile(r"class=\"socle-erreur__champs\"[^>]*>(.*?)</ul>", re.DOTALL)
_BALISE = re.compile(r"<[^>]+>")
RAISON_MAX = 200


def raison_du_refus(corps: bytes) -> str:
    """Pourquoi la page refuse la saisie : textes role="alert" et champs en erreur de la page
    du socle (« fichier : Le fichier est vide. »)."""
    texte = corps.decode("utf-8", errors="replace")
    morceaux = [*_ALERTE.findall(texte), *_CHAMPS_EN_ERREUR.findall(texte)]
    lus = [" ".join(html.unescape(_BALISE.sub(" ", m)).split()) for m in morceaux]
    raison = " ; ".join(dict.fromkeys(lu for lu in lus if lu))
    return raison[:RAISON_MAX] or 'page sans message (role="alert") qui dise la raison'


def _raisons(releve: Releve, nom: str) -> str:
    raisons = list(dict.fromkeys(releve.raisons.get(nom, [])))[:3]
    lues = f" ; raisons lues dans la page : {' | '.join(raisons)}" if raisons else ""
    envoyes = [
        f"{champ} : {', '.join(list(dict.fromkeys(valeurs))[:VALEURS_CITEES])}"
        for champ, valeurs in releve.entiers.get(nom, {}).items()
    ]
    return lues + (f" ; entiers envoyés : {' ; '.join(envoyes)}" if envoyes else "")


def _routes_d_ecriture(app: FastAPI) -> list[RouteEcriture]:
    par_chemin = {route.modele: route for route in inventorier(app).routes}
    routes: list[RouteEcriture] = []
    for contexte in iter_route_contexts(app.routes):
        modele = contexte.path_format or contexte.path or "/"
        route = par_chemin.get(modele)
        if not isinstance(contexte.route, APIRoute) or route is None:
            continue
        dependant = getattr(contexte, "dependant", None)
        if not isinstance(dependant, Dependant):
            continue
        for methode in sorted(set(contexte.methods or ()) & METHODES_ECRITURE):
            routes.append(RouteEcriture(route, methode, _formes(dependant)))
    return routes


def _envoyer(profil: Profil, cible: RouteEcriture, url: str, releve: Releve) -> None:
    saisie = releve.saisie(profil.nom, cible.nom)
    corps, manquants = _corps(cible.formes, saisie)
    if manquants:
        releve.constats += [f"{cible.nom} : {manquant}" for manquant in manquants]
        return
    releve.jetons[saisie.jeton.casefold()] = profil.email
    if refus := _refus_des_formulaires(cible.formes, corps):
        releve.constats += [f"{cible.nom} : {texte}" for texte in refus]
        return
    releve.noter_entiers(cible.nom, cible.formes, corps)
    reponse = demander_sans_exception(profil.client, cible.methode, url, corps)
    releve.statuts.setdefault(cible.nom, []).append(reponse.statut)
    if ACCEPTEE <= reponse.statut < ERREUR_SERVEUR:
        raison = f"{reponse.statut} : {raison_du_refus(reponse.corps)}"
        releve.raisons.setdefault(cible.nom, []).append(raison)
    if est_erreur_serveur(reponse.statut):
        detail = f" ({reponse.exception})" if reponse.exception else ""
        releve.constats.append(f"{profil.nom} {cible.methode} {url} -> {reponse.statut}{detail}")


def _acteurs(app: FastAPI, connecte: Connecte) -> dict[str, Profil]:
    roles = sorted(contexte_socle(app).roles)
    return {
        "essai": Profil("essai", connecte(EMAIL_ESSAI, *roles), EMAIL_ESSAI, frozenset(roles)),
        "autre": Profil("autre", connecte(EMAIL_AUTRE, *roles), EMAIL_AUTRE, frozenset(roles)),
        "admin": Profil("admin", connecte(EMAIL_ADMIN, admin=True), EMAIL_ADMIN, admin=True),
    }


def _saisir(
    app: FastAPI, acteurs: dict[str, Profil], routes: list[RouteEcriture], action: RouteEcriture
) -> Releve:
    """Créations d'essai puis d'autre, puis l'action sur chaque objet (autre, admin, essai)."""
    releve = Releve(identifiants=tuple(identifiants_existants(app)))
    creations = [r for r in routes if not r.route.a_parametre]
    for qui in ("essai", "autre"):
        for creation in creations:
            for url in creation.route.chemins([])[:1] * CREATIONS_PAR_PERSONNE:
                _envoyer(acteurs[qui], creation, url, releve)
    if action.route.a_parametre:
        for url in action.route.chemins(identifiants_existants(app)):
            for qui in ("autre", "admin", "essai"):
                _envoyer(acteurs[qui], action, url, releve)
    return releve


@dataclass(frozen=True, slots=True)
class _Ligne:
    """Un objet de la base, lu hors portée : ses textes tels quels, JSON compris."""

    modele: str
    proprietaire: str | None  # None : objet commun
    cree_par: str | None
    textes: tuple[str, ...]

    @property
    def minuscules(self) -> tuple[str, ...]:
        return tuple(texte.casefold() for texte in self.textes)


def _feuilles(valeur: object) -> Iterator[str]:
    """Textes d'une valeur de colonne : le texte, les clés et feuilles d'une valeur JSON, le nom
    d'un fichier gardé (colonne_fichier)."""
    if isinstance(valeur, str):
        yield valeur
    elif isinstance(valeur, Fichier):
        yield valeur.nom
    elif isinstance(valeur, dict):
        for cle, sous_valeur in valeur.items():
            yield from _feuilles(cle)
            yield from _feuilles(sous_valeur)
    elif isinstance(valeur, list | tuple):
        for sous_valeur in valeur:
            yield from _feuilles(sous_valeur)


def _lignes(app: FastAPI) -> list[_Ligne]:
    identite = {"proprietaire", "cree_par"}
    lignes: list[_Ligne] = []
    with Session(contexte_socle(app).moteurs.lecture) as session:
        for mapper in Modele.registry.mappers:
            cles = [a.key for a in mapper.column_attrs if a.key not in identite]
            # Colonnes différées comprises (fichiers : colonne_fichier), lues ici en entier.
            for objet in session.scalars(select(mapper.class_).options(undefer("*"))):
                valeurs = inspect(objet).dict
                textes = (t for cle in cles for t in _feuilles(valeurs.get(cle)))
                lignes.append(
                    _Ligne(
                        modele=mapper.class_.__name__,
                        proprietaire=getattr(objet, "proprietaire", None)
                        if isinstance(objet, ModeleProprietaire)
                        else None,
                        cree_par=getattr(objet, "cree_par", None),
                        textes=tuple(textes),
                    )
                )
    return lignes


def _textes_communs(app: FastAPI) -> frozenset[str]:
    """Textes des objets communs déjà en base (données fictives), avant les saisies."""
    return frozenset(
        t for ligne in _lignes(app) if ligne.proprietaire is None for t in ligne.textes
    )


def _recopies_dans_les_communs(lignes: Sequence[_Ligne], jetons: Mapping[str, str]) -> list[str]:
    """Jeton d'un envoi rangé dans un objet privé, ou e-mail d'une personne, dans un commun.

    Le jeton commence chaque texte saisi : une recopie tronquée ou partielle le garde. L'e-mail
    d'essai ou d'autre dans un objet commun qu'elle n'a pas créé désigne une personne et ses
    objets privés : un commun désigne un objet par son identifiant.
    """
    communs = [ligne for ligne in lignes if ligne.proprietaire is None]
    prives = [t for ligne in lignes if ligne.proprietaire is not None for t in ligne.minuscules]
    constats = [
        f"{commun.modele} reprend « {jeton} », début d'un texte saisi rangé dans un objet privé"
        for jeton in jetons
        if any(jeton in texte for texte in prives)
        for commun in communs
        if any(jeton in texte for texte in commun.minuscules)
    ]
    constats += [
        f"{commun.modele} (créé par {commun.cree_par}) contient l'e-mail {email}"
        for commun in communs
        for email in (EMAIL_ESSAI, EMAIL_AUTRE)
        if email != commun.cree_par and any(email in texte for texte in commun.minuscules)
    ]
    return list(dict.fromkeys(constats))


def _normal(texte: str) -> str:
    return " ".join(texte.split()).casefold()


def _noms_dans_les_communs(
    lignes: Sequence[_Ligne], avant: frozenset[str], fixees: frozenset[str]
) -> list[str]:
    """Nom d'essai ou d'autre, tiré de son e-mail (« Demande de Essai »), dans un objet commun
    écrit pendant les saisies et qu'elle n'a pas créé : même règle que le contrôle au flush
    (socle.portee.motif_d_identite : mot entier, majuscule initiale pour un nom d'un seul mot).

    fixees (socle.portee.valeurs_fixees) : mêmes exclusions qu'au flush. Un texte entier fixé
    par le code (choix « Autre » d'un Literal ou d'une StrEnum, constante de app/) n'est pas un
    nom ; une personne dont la partie locale est elle-même une valeur fixée n'est pas cherchée.
    """
    motifs = {
        email: motif_d_identite(locale)
        for email in (EMAIL_ESSAI, EMAIL_AUTRE)
        if (locale := partie_locale(email)) is not None and locale not in fixees
    }
    constats = [
        f"{commun.modele} (créé par {commun.cree_par}) nomme {email} : « {texte} »"
        for commun in lignes
        if commun.proprietaire is None
        for email, motif in motifs.items()
        if email != commun.cree_par
        for texte in commun.textes
        if texte not in avant and _normal(texte) not in fixees and motif.search(texte) is not None
    ]
    return list(dict.fromkeys(constats))


def test_choix_fixes_ne_sont_pas_des_noms() -> None:
    """« Autre » d'une liste de choix n'est pas autre@exemple.fr ; « Demande de Essai » reste un
    nom (mêmes exclusions qu'au contrôle du flush)."""

    def commun(*textes: str) -> _Ligne:
        return _Ligne("Budget", None, EMAIL_ESSAI, textes)

    lignes = [commun("Autre", "  autre "), commun("Autre : fournitures de bureau")]
    fixees = frozenset({"autre", "autre : fournitures de bureau"})
    admis = _noms_dans_les_communs(lignes, frozenset(), fixees)
    assert not admis, f"Choix fixés pris pour des noms : {admis}"
    sans_locale_fixee = _noms_dans_les_communs(lignes, frozenset(), frozenset({"autre"}))
    assert not sans_locale_fixee, f"Locale fixée cherchée : {sans_locale_fixee}"
    refuses = _noms_dans_les_communs([commun("Courrier de Autre")], frozenset(), frozenset())
    assert refuses, "Un nom tiré de l'e-mail d'autre@exemple.fr n'est plus relevé."
    essai = _Ligne("Budget", None, EMAIL_AUTRE, ("Demande de Essai",))
    assert _noms_dans_les_communs([essai], frozenset(), fixees), "Nom d'essai non relevé."


def _fuites(
    app: FastAPI,
    connecte: Connecte,
    action: RouteEcriture,
    releve: Releve,
    avant: frozenset[str],
) -> list[str]:
    """Recopies dans un objet commun ; textes d'essai sur les pages d'autre (avec les rôles
    qu'aucun voir_tout ne cite). Ce qui rendrait ce parcours vide va à part (releve.vides)."""
    fuites = [
        f"après {action.nom} : {email} recopié dans {list(constat.recopies)}"
        for email in (EMAIL_ESSAI, EMAIL_AUTRE)
        if (constat := marqueurs(app, email)).recopies
    ]
    lignes = _lignes(app)
    fuites += [
        f"après {action.nom} : recopie dans un objet commun : {constat}"
        for constat in [
            *_recopies_dans_les_communs(lignes, releve.jetons),
            *_noms_dans_les_communs(lignes, avant, valeurs_fixees()),
        ]
    ]
    textes = marqueurs(app, EMAIL_ESSAI)
    profil = personne_d_essai(app, connecte, "autre", EMAIL_AUTRE)
    visite = parcourir(profil.client, limite=LIMITE_PAGES_COMPLETE, depart=chemins_de_depart(app))
    fuites += [
        f"après {action.nom} : GET {page.url} montre à autre {trouves}"
        for page in visite.pages
        if (trouves := textes.dans(page.reponse.corps))
    ]
    releve.vides += [
        f"après {action.nom} : {c}" for c in constats_de_couverture(app, [(profil, visite)])
    ]
    return fuites


def test_saisies_ni_recopiees_ni_montrees_a_autrui(
    app_essai: FastAPI, connecte: Connecte, donnees: Remplir
) -> None:
    routes = _routes_d_ecriture(app_essai)
    corps_refuses = [f"{r.nom} : {texte}" for r in routes for texte in r.formes.refus]
    assert not corps_refuses, (
        "Routes d'écriture dont le corps ne se remplit pas :\n"
        + "\n".join(corps_refuses)
        + f"\n{_FORME_ADMISE}"
    )
    acteurs = _acteurs(app_essai, connecte)
    statuts: dict[str, list[int]] = {}
    raisons = Releve()
    constats: list[str] = []
    fuites: list[str] = []
    vides: list[str] = []
    for action in routes:
        donnees(10)
        avant = _textes_communs(app_essai)
        releve = _saisir(app_essai, acteurs, routes, action)
        for nom, recus in releve.statuts.items():
            statuts.setdefault(nom, []).extend(recus)
        for nom, lues in releve.raisons.items():
            raisons.raisons.setdefault(nom, []).extend(lues)
        for nom, champs in releve.entiers.items():
            for champ, valeurs in champs.items():
                raisons.entiers.setdefault(nom, {}).setdefault(champ, []).extend(valeurs)
        constats += releve.constats
        fuites += _fuites(app_essai, connecte, action, releve, avant)
        vides += releve.vides
    assert not constats, (
        "Saisies impossibles ou en erreur :\n"
        + "\n".join(dict.fromkeys(constats))
        + f"\n{_FORME_ADMISE}"
    )
    jamais = [
        f"{r.nom} : aucune saisie acceptée (statuts {sorted(set(statuts.get(r.nom, [])))})"
        + _raisons(raisons, r.nom)
        for r in routes
        if not any(statut < ACCEPTEE for statut in statuts.get(r.nom, []))
    ]
    assert not jamais, (
        "Routes d'écriture jamais acceptées, le test n'a rien vérifié :\n"
        + "\n".join(jamais)
        + "\ndonnees(10) crée des objets sur lesquels chaque action réussit pour essai, autre "
        "(tous rôles) ou l'administrateur, et le formulaire accepte des valeurs dans ses bornes. "
        "403 à l'écriture d'un objet commun (ModeleCommun) : son dépôt déclare le rôle qui "
        "l'écrit, ecrire_commun = \"<rôle>\" (sinon seul l'admin écrit). Le choix d'une ligne "
        f"d'une autre table ({_FORME_DU_CHOIX}, ou Field(gt=0)) reçoit les identifiants "
        "existants des données fictives aux premiers envois de chaque route."
    )
    assert not vides, "Parcours sans objet de comparaison :\n" + "\n".join(dict.fromkeys(vides))
    assert not fuites, (
        "Saisies montrées à une autre personne :\n" + "\n".join(fuites) + f"\n({_FORME_DES_NOMS})"
    )


def _formulaire_et_fichier(
    app: FastAPI, acteurs: dict[str, Profil], action: RouteEcriture
) -> list[str]:
    """Saisies valides d'essai et d'autre (une au moins acceptée), puis la même avec un champ
    texte inconnu (jamais acceptée)."""
    releve = Releve(identifiants=tuple(identifiants_existants(app)))
    chemins = action.route.chemins(list(releve.identifiants) if action.route.a_parametre else [])
    inconnus_admis: list[str] = []
    for url in chemins:
        for qui in ("essai", "autre"):
            profil = acteurs[qui]
            _envoyer(profil, action, url, releve)
            corps, _manquants = _corps(action.formes, releve.saisie(qui, action.nom))
            avec_inconnu = Corps(
                champs={**corps.champs, "champ_inconnu": "x"}, fichiers=corps.fichiers
            )
            statut = demander_sans_exception(
                profil.client, action.methode, url, avec_inconnu
            ).statut
            if statut < ACCEPTEE:
                inconnus_admis.append(
                    f"{qui} {action.methode} {url} : champ inconnu admis ({statut})"
                )
    ecarts = [*releve.constats, *inconnus_admis]
    if not any(statut < ACCEPTEE for statut in releve.statuts.get(action.nom, [])):
        ecarts.append(
            f"{action.nom} : aucune saisie acceptée ({releve.statuts.get(action.nom)})"
            + _raisons(releve, action.nom)
        )
    return ecarts


def test_formulaire_et_fichier_dans_la_meme_route(
    app_essai: FastAPI, connecte: Connecte, donnees: Remplir
) -> None:
    """Route qui reçoit un Formulaire (Form()) et un fichier (File()) : une saisie valide est
    acceptée (le fichier n'est pas un champ inconnu du formulaire), un champ texte inconnu reste
    refusé."""
    donnees(10)
    acteurs = _acteurs(app_essai, connecte)
    mixtes = [
        r for r in _routes_d_ecriture(app_essai) if r.formes.formulaires and r.formes.fichiers
    ]
    ecarts = [e for action in mixtes for e in _formulaire_et_fichier(app_essai, acteurs, action)]
    assert not ecarts, (
        "Formulaire et fichier dans la même route :\n" + "\n".join(ecarts) + f"\n{_FORME_ADMISE}"
    )


@pytest.mark.parametrize(
    ("annotation", "champ", "attendus"),
    [
        (int, Field(ge=1, le=5), {"1", "5", "4", "2"}),
        (
            Decimal,
            Field(gt=0, le=Decimal("1000000"), decimal_places=2),
            {"12.00", "1000000.00", "1.00", "999999.00", "500000.00"},
        ),
        (int, Field(gt=100), {"1000000", "101"}),
        (float, Field(lt=0), {"-1"}),
        (
            Decimal,
            Field(gt=0, max_digits=8, decimal_places=2),
            {"999999.99", "100000.00", "12.00", "1.00"},
        ),
        (Decimal, Field(ge=0, max_digits=4), {"9999", "1000", "0"}),
    ],
)
def test_nombres_d_essai_dans_les_bornes(
    annotation: type, champ: FieldInfo, attendus: set[str]
) -> None:
    """Les nombres essayés restent dans les bornes et vont jusqu'à leurs extrêmes."""
    contraintes = _contraintes(champ)
    essayes = {_nombre(annotation is int, Saisie("essai", rang), contraintes) for rang in range(20)}
    assert attendus <= essayes, f"Nombres essayés : {sorted(map(str, essayes))}"
    hors_bornes = [n for n in essayes if n is None or not _dans_les_bornes(Decimal(n), contraintes)]
    assert not hors_bornes, f"Nombres hors des bornes : {hors_bornes}"
    adaptateur = TypeAdapter(cast("type[object]", Annotated[(annotation, champ)]))
    refuses = [n for n in essayes if n is not None and not _valide(adaptateur, n)]
    assert not refuses, f"Nombres que le champ refuse (max_digits, decimal_places) : {refuses}"


def _pair(valeur: int) -> int:
    if valeur % 2:
        raise ValueError("nombre pair attendu")
    return valeur


def _au_moins_le_minimum(valeur: int, info: ValidationInfo[None]) -> int:
    """Validateur qui lit le reste du formulaire (info.data) : sans formulaire, info.data est
    None ; le champ seul ne se juge pas."""
    if valeur < int(info.data.get("minimum", 0)):
        raise ValueError("stock sous le minimum")
    return valeur


def test_nombres_admis_par_leur_champ() -> None:
    """Validateur posé dans Annotated, max_digits : chaque valeur essayée est admise par le champ.

    Un formulaire valide ne fait jamais échouer test_saisies par les valeurs qu'il essaie, même
    quand un validateur lit les autres champs (info.data).
    """

    class _Chiffres(Formulaire):
        montant: Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)]
        quantite: Annotated[int, Field(ge=1, le=1000), AfterValidator(_pair)]
        minimum: Annotated[int, Field(ge=0, le=100)]
        stock: Annotated[int, Field(ge=0, le=1000), AfterValidator(_au_moins_le_minimum)]

    formes = Formes(champs=list(_Chiffres.model_fields.items()), formulaires=[_Chiffres])
    corps = [_corps(formes, Saisie("essai", rang))[0] for rang in range(1, 13)]
    refus = [texte for un_corps in corps for texte in _refus_des_formulaires(formes, un_corps)]
    assert not refus, "Valeurs d'essai refusées par leur propre champ :\n" + "\n".join(refus)
    montants = {un_corps.champs.get("montant") for un_corps in corps}
    assert "999999.99" in montants, f"Plus grand montant essayé : {sorted(map(str, montants))}"


def test_exemple_de_fichier_envoye_dans_son_format() -> None:
    """Un import Excel ou une photo a une saisie valide : le tableau d'exemple part aussi en vrai
    classeur (app qui a openpyxl), un exemple d'image en octets."""
    photo = _fichier("photo", File(examples=[EXEMPLE_PNG]), Saisie("essai", 1))[1]
    assert photo == b"\x89PNG\r\n\x1a\n", f"Exemple d'image non envoyé : {photo!r}"
    tableau = File(examples=[EXEMPLE_TABLEAU])
    types = [_fichier("classeur", tableau, Saisie("essai", rang))[2] for rang in (1, 2)]
    impair = TYPE_EXCEL if importlib.util.find_spec("openpyxl") else "text/csv"
    assert types == [impair, "text/csv"], f"Formats envoyés : {types}"
    cellules = [_cellule(texte) for texte in ("Atelier", "35.20", "2026-01-15")]
    assert cellules == ["Atelier", 35.2, date(2026, 1, 15)], f"Cellules écrites : {cellules}"


def test_champ_a_motif_rempli_par_ses_exemples() -> None:
    """Un champ à motif prend le texte distinctif s'il convient, sinon ses exemples."""

    class _AvecMotif(Formulaire):
        code_postal: Annotated[str, Field(pattern=r"^[0-9]{5}$", examples=["75001", "69002"])]
        libre: Annotated[str, Field(pattern=r"^[^<>]*$", max_length=80)]

    formes = Formes(champs=list(_AvecMotif.model_fields.items()), formulaires=[_AvecMotif])
    corps, manquants = _corps(formes, Saisie("essai", 1))
    assert not manquants, f"Champs à motif non remplis : {manquants}"
    assert corps.champs["code_postal"] in {"75001", "69002"}
    assert str(corps.champs["libre"]).startswith(Saisie("essai", 1).jeton)
    assert not _refus_des_formulaires(formes, corps), "Exemples refusés par le formulaire."

    class _SansExemple(Formulaire):
        code_postal: Annotated[str, Field(pattern=r"^[0-9]{5}$")]

    formes = Formes(champs=list(_SansExemple.model_fields.items()))
    _corps_vide, manquants = _corps(formes, Saisie("essai", 1))
    assert any("examples=" in manquant for manquant in manquants), (
        f"Champ à motif sans exemple : la forme admise manque ({manquants})."
    )


def _sans_chiffre(texte: str) -> str:
    if any(caractere.isdigit() for caractere in texte):
        raise ValueError("Un nom de ville n'a pas de chiffre.")
    return texte


_Ville = Annotated[
    str, Field(min_length=1, max_length=100, examples=["Lyon"]), AfterValidator(_sans_chiffre)
]


def test_champ_a_validateur_rempli_par_ses_exemples() -> None:
    """Un validateur qui refuse le texte distinctif (chiffres) : l'exemple déclaré du champ est
    envoyé, dans le champ comme par un alias de module ; sans exemple, la forme admise."""

    class _AvecValidateur(Formulaire):
        ville: _Ville
        lieu: Annotated[
            str, Field(max_length=80, examples=["Paris"]), AfterValidator(_sans_chiffre)
        ]
        libre: Annotated[str, Field(max_length=80)]

    formes = Formes(
        champs=list(_AvecValidateur.model_fields.items()), formulaires=[_AvecValidateur]
    )
    for rang in range(1, 9):
        corps, manquants = _corps(formes, Saisie("essai", rang))
        assert not manquants, f"Champs à validateur non remplis : {manquants}"
        refus = _refus_des_formulaires(formes, corps)
        assert not refus, f"Rang {rang} : exemples non essayés :\n" + "\n".join(refus)
        envoyes = (corps.champs["ville"], corps.champs["lieu"])
        assert envoyes == ("Lyon", "Paris"), f"Exemples déclarés non envoyés : {envoyes}"
        libre = str(corps.champs["libre"])
        assert libre.startswith(Saisie("essai", rang).jeton), f"Texte distinctif perdu : {libre}"

    class _SansExemple(Formulaire):
        ville: Annotated[str, Field(max_length=100), AfterValidator(_sans_chiffre)]

    formes = Formes(champs=list(_SansExemple.model_fields.items()), formulaires=[_SansExemple])
    refus = _refus_des_formulaires(formes, _corps(formes, Saisie("essai", 1))[0])
    assert any('examples=["Lyon"]' in texte for texte in refus), (
        f"Validateur sans exemple : la forme admise manque ({refus})."
    )


def test_seconde_route_de_creation_recoit_des_identifiants_existants() -> None:
    """Le choix d'une ligne (demande: Annotated[int, Field(ge=1)]) reçoit des identifiants
    existants aux premiers envois de CHAQUE route, même quand une autre route de création a
    déjà pris les premiers rangs de la personne (l'ordre des routeurs n'y change rien)."""
    existants = (4, 7, 9, 11)
    releve = Releve(identifiants=existants)
    for _ in range(CREATIONS_PAR_PERSONNE):
        releve.saisie("essai", "POST /services/ajout")
    envois = [releve.saisie("essai", "POST /demandes/ajout") for _ in range(CREATIONS_PAR_PERSONNE)]
    assert [saisie.rang for saisie in envois] == [5, 6, 7, 8], "Rang de la personne changé."
    choisis = [_nombre(True, saisie, {"ge": 1}) for saisie in envois]
    assert choisis[: CREATIONS_PAR_PERSONNE - 1] == ["4", "7", "9"], (
        f"Seconde route de création sans identifiant existant : {choisis}"
    )
    jetons = {saisie.jeton for saisie in envois}
    assert len(jetons) == len(envois), f"Jetons d'envoi répétés : {jetons}"

    class _Choix(Formulaire):
        chantier: Annotated[int, Field(ge=1)]

    formes = Formes(champs=list(_Choix.model_fields.items()), formulaires=[_Choix])
    for saisie in envois:
        releve.noter_entiers("POST /demandes/ajout", formes, _corps(formes, saisie)[0])
    cites = _raisons(releve, "POST /demandes/ajout")
    assert "chantier : 4, 7, 9" in cites, f"Valeurs envoyées non citées : {cites}"


def test_entier_positif_essaie_les_identifiants_existants() -> None:
    """Choix d'une ligne d'une autre table (budget_id: Annotated[int, Field(gt=0)]) : les
    premiers envois prennent des identifiants existants."""
    existants = (4, 7, 9, 11)
    premiers = _nombres(True, Saisie("essai", 1, existants), {"gt": 0})[:IDENTIFIANTS_ESSAYES]
    assert premiers == ["4", "7", "9"], (
        f"Entier positif : identifiants existants non essayés d'abord ({premiers})."
    )
    envois = {_nombre(True, Saisie("essai", rang, existants), {"gt": 0}) for rang in (1, 2)}
    assert envois <= {"4", "7", "9"}, f"Premiers envois sans identifiant existant : {envois}"
    negatifs = _nombres(True, Saisie("essai", 1, existants), {"ge": -5, "le": -1})
    assert not {"4", "7", "9"} & set(negatifs), f"Identifiant hors des bornes : {negatifs}"
    exemples = _nombres(True, Saisie("essai", 1), {"ge": 0}, exemples=[2026, 1990])
    assert exemples[:2] == ["2026", "1990"], f"Exemples déclarés non essayés d'abord : {exemples}"


def test_raison_du_refus_lue_dans_la_page() -> None:
    """« aucune saisie acceptée » dit pourquoi : texte role="alert" de la page de l'app, ou
    champs en erreur de la page du socle."""
    page_app = (
        b'<main><h1>Demande</h1><p class="refus" role="alert">Ce service n&#39;existe pas.</p>'
        b"</main>"
    )
    page_socle = (
        b'<section class="socle-erreur"><ul class="socle-erreur__champs">'
        b"<li><strong>devis</strong> : Le fichier est vide.</li></ul></section>"
    )
    lues = [raison_du_refus(page_app), raison_du_refus(page_socle), raison_du_refus(b"<p></p>")]
    attendues = [
        "Ce service n'existe pas.",
        "devis : Le fichier est vide.",
        'page sans message (role="alert") qui dise la raison',
    ]
    assert lues == attendues, f"Raisons du refus mal lues : {lues}"
