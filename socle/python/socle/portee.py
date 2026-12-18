"""Portée de la personne connectée, garantie au niveau de la session SQLAlchemy de la requête.

Chaque requête HTTP reçoit une SessionProtegee qui connaît la personne :

- lecture : chaque instruction reçoit, pour chaque ModeleProprietaire, le critère
  « proprietaire == moi.email » (with_loader_criteria), sauf pour l'admin et pour le rôle
  voir_tout du modèle. Le critère s'applique aussi aux liens chargés (selectin, joined, paresseux)
  et aux sous-requêtes ;
- écriture : avant chaque flush, chaque objet neuf, modifié ou supprimé est vérifié (propriétaire,
  auteur, rôle ecrire_commun du modèle) ; propriétaire, auteur et identifiant ne changent jamais ;
- SQL brut (text, literal_column, opérateur maison, préfixe, indication) et écriture en bloc
  (update, delete, insert passés à execute) sont refusés : ils échapperaient à la portée ;
- sources vérifiées sur l'entrée (verifier_sources) : la table d'un ModeleProprietaire n'est lue
  que si une entité de l'ORM la place dans le FROM : select(Modele), select(Modele.champ),
  select_from(Modele), join(Modele) ou join(Modele.lien), ou par corrélation explicite (any(),
  has()). Colonne ou table nue, alias, FROM implicite (colonne lue dans WHERE, HAVING, ON ou sous
  une fonction sans que son modèle soit dans le FROM) : refusés ;
- portée vérifiée sur le résultat (verifier_portee_appliquee) : l'instruction finale, critères
  compris, est compilée comme pour l'exécution ; dans chaque SELECT rendu (sous-requêtes, CTE,
  unions, EXISTS compris), chaque table protégée du FROM doit porter la condition
  « proprietaire = <e-mail de la personne> », dans le WHERE ou dans le ON d'une jointure qui la
  filtre vraiment. Sinon : refus. Cette vérification ne dépend pas de la forme de la requête.

Les règles de chaque modèle (voir_tout, ecrire_commun) sont figées à la création de son dépôt.
Au démarrage, les modèles sont vérifiés (defauts_des_modeles) : une relation ne passe jamais par
la table d'un ModeleProprietaire (secondary) ni par une jointure ou un tri hors de ses tables.
"""

import re
import sys
import typing
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import NoReturn, Protocol, cast, override

from sqlalchemy import (
    JSON,
    BinaryExpression,
    BindParameter,
    Boolean,
    BooleanClauseList,
    ClauseElement,
    Column,
    ColumnElement,
    Date,
    DateTime,
    Dialect,
    Engine,
    Float,
    FromClause,
    Integer,
    Interval,
    Join,
    Label,
    LargeBinary,
    Numeric,
    PickleType,
    Select,
    SelectBase,
    String,
    Table,
    TableClause,
    TextClause,
    Time,
    UnaryExpression,
    event,
    inspect,
    quoted_name,
)
from sqlalchemy.dialects.sqlite.base import SQLiteCompiler
from sqlalchemy.orm import (
    LoaderCriteriaOption,
    Mapper,
    ORMExecuteState,
    QueryableAttribute,
    RelationshipProperty,
    Session,
    with_loader_criteria,
)
from sqlalchemy.orm.exc import ObjectDeletedError
from sqlalchemy.orm.interfaces import LoaderOption
from sqlalchemy.sql import operators
from sqlalchemy.sql.base import ExecutableOption
from sqlalchemy.sql.elements import ColumnClause, Grouping
from sqlalchemy.sql.functions import FunctionElement
from sqlalchemy.sql.operators import custom_op
from sqlalchemy.sql.selectable import AliasedReturnsRows, FromGrouping
from sqlalchemy.sql.visitors import ExternallyTraversible

from socle.base import Modele, ModeleCommun, ModeleProprietaire
from socle.erreurs import Introuvable
from socle.fichiers import (
    FORME_COLONNE_FICHIER,
    TYPE_CSV,
    Fichier,
    TypeFichier,
    empreinte_de_contenu,
    envoye_dans_la_requete,
)
from socle.figer import figer
from socle.formulaires import Formulaire
from socle.identite import Interdit, Personne
from socle.roles import NOM_RESERVE

# Champs qui disent à qui est un objet : ils ne changent jamais après l'insertion.
_IMMUABLES = ("id", "proprietaire", "cree_par", "cree_le")
# Attributs de clause rendus tels quels dans le SQL quand ils ne sont pas cités.
_NOMS_RENDUS = ("name", "key", "collation", "schema")
# Morceaux de requête rendus en SQL brut, hors de l'arbre que parcourt get_children().
_MORCEAUX_BRUTS = ("_prefixes", "_suffixes", "_statement_hints", "_hints")
# literal_column admis : « * » (func.count()) et « 1 » (EXISTS de any() et has()).
_LITTERAUX_ADMIS = frozenset({"*", "1"})
# Annotation posée par l'ORM sur les tables et colonnes d'une entité (classe ou alias mappé).
_ENTITE = "parententity"
_FORME_ADMISE = (
    "construis la requête depuis self.requete() avec les attributs du modèle (Modele.champ) et "
    "ses relations (Modele.lien.any(), .has(), join(Modele.lien)) ; une colonne d'un autre "
    "modèle ne se lit que par une relation jointe (self.requete().join(Modele.lien), puis "
    "Autre.champ) ou dans any()/has(), jamais avec sa table (__table__, .c, .property, .columns, "
    ".expression, metadata, alias)"
)
# Colonne qui dit à qui est un objet : la condition de portée porte sur elle.
_COLONNE_PORTEE = "proprietaire"
# Paramètres d'exécution que l'ORM passe lui-même à ses lectures : get et rafraîchissement
# (pk_1…), chargement selectin (primary_keys), chargement paresseux (paramètre anonyme). Aucun
# ne porte le nom d'une condition de portée (proprietaire_N, email_N).
_PARAMETRES_DE_L_ORM = re.compile(r"pk_[0-9]{1,3}|primary_keys|%\([0-9]{1,30} param\)s")
# Fonctions SQL admises dans une instruction : aucune ne lève d'erreur selon la ligne lue. SQLite
# peut évaluer un terme du WHERE sur une ligne que la condition de portée écarte ensuite : une
# erreur sur la ligne d'autrui (json() sur un texte, abs(-2^63), replace() trop long, printf,
# zeroblob, likelihood…) révélerait son contenu, caractère par caractère. sum peut dépasser, mais
# seulement sur les lignes déjà retenues (agrégat) ; total ne dépasse jamais. now, current_date,
# current_time, current_timestamp et random ne lisent aucune ligne ; concat ne lève qu'au-delà
# de 1 Go, comme l'opérateur || déjà admis.
FONCTIONS_ADMISES = frozenset(
    {"count", "sum", "total", "avg", "min", "max"}
    | {"coalesce", "ifnull", "nullif", "concat"}
    | {"lower", "upper", "length", "substr", "trim", "ltrim", "rtrim", "instr", "round"}
    | {"date", "datetime", "time", "julianday", "strftime"}
    | {"now", "current_date", "current_time", "current_timestamp", "random"}
)
# Motif de LIKE (like, contains, startswith, endswith et leurs variantes) : une valeur fixe d'au
# plus MOTIF_LIKE_MAX caractères. SQLite lève « LIKE or GLOB pattern too complex » au-delà de
# 50 000 octets : un motif choisi selon la ligne (case, colonne, fonction) révélerait la ligne
# d'autrui, et un motif fixe trop long, l'existence de ses lignes. 1 000 caractères laissent la
# marge de l'échappement (autoescape double un caractère) et de l'UTF-8 (4 octets au plus).
MOTIF_LIKE_MAX = 1000
_FONCTIONS_REFUSEES = (
    "une fonction qui peut échouer selon la ligne lue révélerait les lignes d'autrui ; "
    f"fonctions admises : {', '.join(sorted(FONCTIONS_ADMISES))} ; ESCAPE d'un seul caractère ; "
    "opérateurs de comparaison, d'arithmétique, like/contains/startswith/endswith, in, is, "
    "between (ni MATCH, ni REGEXP, ni .op()) ; motif de like/contains/startswith/endswith : "
    f"un texte fixe de {MOTIF_LIKE_MAX} caractères au plus (Modele.champ.contains(texte)) ; "
    'lecture JSON : Modele.colonne_json["clé"] (enchaînée admise), clé sans guillemet, barre '
    "oblique inverse ni caractère de contrôle, ou indice entier positif ou nul"
)
_VALEURS_IMPOSEES = (
    "valeurs de paramètres imposées (.params() ou paramètres d'exécution) : la portée ne se "
    "remplace pas ; une lecture porte ses valeurs dans l'instruction (Modele.champ == valeur)"
)
# Chaque couche dit où elle refuse : un test qui ne voit le refus que par une
# autre couche signale la couche retirée, sans attendre que les trois tombent ensemble.
_A_L_ENTREE = "à l'entrée"
_A_L_EXECUTION = "à l'exécution"
_AU_RESULTAT = "contrôle du résultat"


class RequeteRefusee(ValueError):
    """Instruction SQL qui échapperait à la portée de la personne (erreur de programmation)."""


@dataclass(frozen=True, slots=True)
class Regles:
    """Règles d'accès d'un modèle, posées par son dépôt (voir_tout, ecrire_commun).

    Chacune est un ensemble de rôles : l'un d'eux suffit. voir_tout vide : seuls la personne
    propriétaire et l'admin voient l'objet.
    """

    voir_tout: frozenset[str] = frozenset()
    ecrire_commun: frozenset[str] = frozenset({NOM_RESERVE})

    def decrire(self) -> str:
        voir = ", ".join(sorted(self.voir_tout)) or "aucun"
        return f"voir_tout {voir} ; ecrire_commun {', '.join(sorted(self.ecrire_commun))}"


_regles: dict[type, Regles] = {}
_FORME_DES_REGLES = (
    'un rôle (voir_tout = "valideur") ou un tuple de rôles (voir_tout = ("valideur", "compta")), '
    "de même pour ecrire_commun"
)


def enregistrer(modele: type, regles: Regles) -> None:
    """Règles d'un modèle, une fois pour toutes ; deux dépôts en désaccord sont refusés."""
    deja = _regles.get(modele)
    if deja is not None and deja != regles:
        nom = modele.__name__
        raise TypeError(
            f"{nom} : deux dépôts déclarent des voir_tout ou ecrire_commun différents "
            f"({deja.decrire()}, puis {regles.decrire()}) ; un modèle n'a qu'une règle d'accès, la "
            f"même dans chacun de ses dépôts : déclare le même voir_tout et le même ecrire_commun "
            f"dans chaque dépôt de {nom} ; plusieurs rôles : {_FORME_DES_REGLES}"
        )
    _regles[modele] = regles


def lire_roles(valeur: object, *, attribut: str, depot: str, aucun: bool) -> frozenset[str]:
    """voir_tout ou ecrire_commun d'un dépôt : un nom de rôle ou un tuple de noms, en ensemble.

    aucun : None est admis (voir_tout absent).
    """
    if valeur is None and aucun:
        return frozenset()
    roles = (valeur,) if isinstance(valeur, str) else valeur
    if (
        not isinstance(roles, tuple)
        or not roles
        or not all(isinstance(role, str) and role for role in roles)
        or len(set(roles)) != len(roles)
    ):
        raise TypeError(
            f"{depot} : {attribut} = {valeur!r} refusé ; {attribut} est {_FORME_DES_REGLES} "
            "(rôles déclarés dans app/acces.py, chacun une fois)"
        )
    return frozenset(cast("tuple[str, ...]", roles))


def regles_de(modele: type) -> Regles:
    for classe in modele.__mro__:
        regles = _regles.get(classe)
        if regles is not None:
            return regles
    return Regles()


def regles_enregistrees() -> Mapping[type, Regles]:
    return dict(_regles)


def modeles_proprietaires() -> tuple[type[ModeleProprietaire], ...]:
    """Classes mappées qui appartiennent à une personne (les modèles importés de l'app)."""
    return tuple(
        mapper.class_
        for mapper in Modele.registry.mappers
        if issubclass(mapper.class_, ModeleProprietaire)
    )


def _critere(modele: type[ModeleProprietaire], email: str) -> ExecutableOption:
    return with_loader_criteria(
        modele, lambda classe: classe.proprietaire == email, include_aliases=True
    )


@dataclass(frozen=True, slots=True)
class Portee:
    """Ce que la personne voit et écrit."""

    personne: Personne

    def voit_tout(self, modele: type) -> bool:
        roles = regles_de(modele).voir_tout
        return self.personne.admin or any(self.personne.a_le_role(role) for role in roles)

    def ecrit_commun(self, modele: type) -> bool:
        roles = regles_de(modele).ecrire_commun
        return any(self.personne.a_le_role(role) for role in roles)

    def modeles_filtres(self) -> list[type[ModeleProprietaire]]:
        """ModeleProprietaire que la personne ne voit pas en entier : leur lecture est filtrée."""
        return [m for m in modeles_proprietaires() if not self.voit_tout(m)]

    def options(self) -> list[ExecutableOption]:
        """Critères de lecture : un par ModeleProprietaire que la personne ne voit pas en entier."""
        email = self.personne.email
        return [_critere(m, email) for m in self.modeles_filtres()]

    def peut_modifier(self, objet: object) -> bool:
        if isinstance(objet, ModeleProprietaire):
            return self.voit_tout(type(objet)) or _proprietaire(objet) == self.personne.email
        if isinstance(objet, ModeleCommun):
            return self.ecrit_commun(type(objet))
        return False

    def conditions(self, mappers: Iterable[Mapper[object]]) -> list[ColumnElement[bool]]:
        """Condition de portée explicite pour chaque modèle filtré parmi `mappers`."""
        filtres = self.modeles_filtres()
        return [
            classe.proprietaire == self.personne.email
            for classe in (mapper.class_ for mapper in mappers)
            if classe in filtres and issubclass(classe, ModeleProprietaire)
        ]

    def refus(self, objet: object) -> Exception:
        """Introuvable pour l'objet d'autrui (n'avoue pas son existence), Interdit sinon."""
        if isinstance(objet, ModeleCommun):
            return refus_d_ecrire_commun(type(objet))
        return Introuvable(type(objet).__name__)

    def verifier_nouveau(self, objet: object) -> None:
        """Objet neuf : propriétaire ou auteur = la personne (posé s'il manque)."""
        if isinstance(objet, ModeleProprietaire):
            champ = "proprietaire"
        elif isinstance(objet, ModeleCommun):
            if not self.ecrit_commun(type(objet)):
                raise self.refus(objet)
            champ = "cree_par"
        else:
            raise _erreur(objet, "un modèle hérite de ModeleProprietaire ou de ModeleCommun")
        # vars() : la valeur posée, ou rien (None) si le code ne l'a pas posée.
        actuel: str | None = vars(objet).get(champ)
        if actuel is None:
            setattr(objet, champ, self.personne.email)
        elif actuel != self.personne.email:
            raise _erreur(objet, f"« {champ} » d'un objet neuf est la personne connectée")

    def verifier_modification(self, objet: object) -> None:
        etat = inspect(objet)
        for nom in _IMMUABLES:
            attribut = etat.attrs.get(nom)
            if attribut is not None and attribut.history.has_changes():
                raise _erreur(objet, f"« {nom} » ne change jamais après l'insertion")
        if not isinstance(objet, ModeleProprietaire | ModeleCommun):
            raise _erreur(objet, "un modèle hérite de ModeleProprietaire ou de ModeleCommun")
        if not self.peut_modifier(objet):
            raise self.refus(objet)

    def verifier_suppression(self, objet: object) -> None:
        if not self.peut_modifier(objet):
            raise self.refus(objet)


def refus_d_ecrire_commun(modele: type) -> Interdit:
    """403 sur l'écriture d'un objet commun : les rôles de ecrire_commun, et d'où ils viennent."""
    roles = sorted(regles_de(modele).ecrire_commun)
    raison = (
        f"écrire un {modele.__name__} (objet commun) demande ecrire_commun de son dépôt, "
        f"{' ou '.join(roles)} ; sans ecrire_commun, seul l'admin écrit : déclare "
        'ecrire_commun = "<rôle>" dans le dépôt, et liste ses personnes dans app/acces.py'
    )
    return Interdit(roles[0], *roles[1:], raison=raison)


def _proprietaire(objet: ModeleProprietaire) -> str | None:
    """Propriétaire de l'objet ; None si sa ligne n'est pas lisible par la personne.

    Un attribut expiré se relit par un rafraîchissement, filtré par la portée (SessionProtegee) :
    la ligne d'autrui y est absente, et SQLAlchemy lève alors ObjectDeletedError.
    """
    try:
        return objet.proprietaire
    except ObjectDeletedError:
        return None


def _erreur(objet: object, raison: str) -> RuntimeError:
    return RuntimeError(f"écriture refusée sur {type(objet).__name__} : {raison}")


def _liens_secondaires_modifies(objet: object) -> bool:
    """Lien plusieurs-à-plusieurs changé : la table d'association s'écrit au nom de l'objet."""
    etat = inspect(objet)
    return any(
        lien.secondary is not None and etat.attrs[lien.key].history.has_changes()
        for lien in etat.mapper.relationships
    )


def verifier_ecritures(session: Session, portee: Portee) -> None:
    """Contrôle de chaque objet à écrire au prochain flush (événement before_flush)."""
    for objet in list(session.new):
        portee.verifier_nouveau(objet)
    for objet in list(session.dirty):
        if session.is_modified(objet, include_collections=False) or _liens_secondaires_modifies(
            objet
        ):
            portee.verifier_modification(objet)
    for objet in list(session.deleted):
        portee.verifier_suppression(objet)


# --- Recopies vers un objet commun -------------------------------------------------------------
#
# Un objet commun (visible de toutes les personnes) désigne un objet privé par son identifiant ;
# il ne recopie jamais ses données. Pendant la requête, la session retient les textes des
# ModeleProprietaire qu'elle lit ou qu'elle écrit, et la partie locale de chaque e-mail qu'ils
# portent (propriétaire compris) ; au flush, un ModeleCommun neuf ou modifié dont un texte
# (colonne texte ou JSON) en contient un, ou nomme l'une de ces personnes, est refusé. Contrôle
# en boîte blanche : il ne dépend ni des valeurs qu'essaient les tests ni du chemin qui mène à la
# copie (condition, rôle). Ne comptent pas : les textes de moins de TEXTE_DISTINCTIF_MIN
# caractères, les valeurs que le code fixe lui-même (membres d'énumération, choix Literal d'un
# formulaire, défaut de colonne, texte constant d'un module ou d'une classe de app/), les textes
# déjà publics (lus sur un objet commun) et l'identité de la personne connectée. Comparaison
# sans casse, espaces normalisés. Fichiers (colonne_fichier) : la session retient l'empreinte
# (sha256) de chaque fichier d'un ModeleProprietaire qu'elle lit ou écrit, et le fait qu'une
# requête a lu le fichier d'un objet privé (Depot.fichier) ; un ModeleCommun qui garde ce
# fichier, même renommé, est refusé, et la requête qui a lu un fichier privé n'écrit aucun
# ModeleCommun (ni fichier, ni texte : le contenu, les cellules ou le nom d'un fichier ne se
# comparent pas tous à un texte). Un CSV gardé par un objet commun est comparé comme un texte.
# Fermé par défaut pour le reste : dans une requête qui a lu un texte ou une identité privés, un
# objet commun ne garde que le fichier envoyé par le formulaire de cette requête (lire_envoi,
# empreinte retenue par socle.fichiers) ; un classeur Excel ou un PDF calculé ne se lit pas.

TEXTE_DISTINCTIF_MIN = 8
PARTIE_LOCALE_MIN = 4  # partie locale d'un e-mail retenue (« jean dupont », « essai »)
_PROFONDEUR_JSON_MAX = 20
_PROFONDEUR_CONSTANTES = 2  # constante de module : texte, ou textes d'un tuple, d'un dict…
_FORME_SANS_RECOPIE = (
    "un objet commun désigne l'objet privé par son identifiant (demande_id…), il ne recopie "
    "jamais ses données (texte, nom ou e-mail de son propriétaire)"
)
_FORME_VALEUR_FIXE = (
    "une valeur fixée par le code (statut, catégorie, libellé) se déclare dans une StrEnum ou "
    "une constante de module de app/ et s'écrit depuis cette déclaration"
)
_FORME_PUBLICATION = (
    "pour publier un texte de son propre objet privé, la page de publication le renvoie par "
    "son formulaire (champ prérempli), la requête qui crée l'objet commun ne lit pas l'objet "
    "privé, et l'objet privé se supprime par une autre requête"
)
_FORME_FICHIER_COMMUN = (
    "un objet commun ne recopie jamais le fichier d'un objet privé : il désigne l'objet privé par "
    "son identifiant (demande_id), et sa page met un lien vers la page qui télécharge le fichier "
    "sous la portée (self.fichier(ident, Modele.colonne) dans le dépôt, puis "
    "vue.telecharger(fichier))"
)
_FORME_FICHIER_CALCULE = (
    "un fichier calculé (Excel, PDF, CSV) à partir d'objets privés ne se garde pas dans un objet "
    "commun : il se rend en téléchargement sous la portée (vue.telecharger(fichier) dans la "
    "page), ou se garde dans un ModeleProprietaire lu par voir_tout ; un objet commun ne garde "
    "que le fichier envoyé par le formulaire de la requête qui l'écrit (lire_envoi)"
)
_FORME_APRES_FICHIER_LU = (
    "la requête qui lit le fichier d'un objet privé (self.fichier) n'écrit aucun objet commun : "
    "publier passe par un formulaire prérempli, envoyé dans une autre requête"
)
_EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]{1,253}")
_SEPARATEURS_D_E_MAIL = re.compile(r"[._+\-]+")


def _normal(texte: str) -> str:
    return " ".join(texte.split()).casefold()


def partie_locale(texte: str) -> str | None:
    """Partie locale d'un texte en forme d'e-mail, en mots : « jean.dupont@… » → « jean dupont »."""
    nu = texte.strip()
    if _EMAIL.fullmatch(nu) is None:
        return None
    locale = " ".join(_SEPARATEURS_D_E_MAIL.sub(" ", nu.split("@", 1)[0]).split()).casefold()
    return locale if len(locale) >= PARTIE_LOCALE_MIN else None


def motif_d_identite(locale: str) -> re.Pattern[str]:
    """La partie locale en mots entiers dans un texte.

    Plusieurs mots (« jean dupont ») : sans casse, séparés par des espaces ou « . _ + - ». Un
    seul mot : avec sa majuscule initiale (« Essai », un nom affiché), car le même mot en
    minuscules est du vocabulaire (« une autre demande »).
    """
    mots = locale.split()
    if len(mots) > 1:
        return re.compile(r"\b" + r"[\s._+\-]+".join(map(re.escape, mots)) + r"\b", re.IGNORECASE)
    mot = mots[0]
    return re.compile(r"\b" + re.escape(mot[:1].upper()) + f"(?i:{re.escape(mot[1:])})" + r"\b")


def _textes_de_valeur(valeur: object, profondeur: int = 0) -> Iterator[str]:
    """Textes d'une valeur de colonne : texte, feuilles et clés d'une valeur JSON, nom d'un
    fichier gardé (colonne_fichier)."""
    if isinstance(valeur, str):
        yield valeur
    elif isinstance(valeur, Fichier):
        yield valeur.nom
    elif profondeur < _PROFONDEUR_JSON_MAX and isinstance(valeur, Mapping):
        for cle, sous_valeur in valeur.items():
            yield from _textes_de_valeur(cle, profondeur + 1)
            yield from _textes_de_valeur(sous_valeur, profondeur + 1)
    elif profondeur < _PROFONDEUR_JSON_MAX and isinstance(valeur, list | tuple):
        for sous_valeur in valeur:
            yield from _textes_de_valeur(sous_valeur, profondeur + 1)


def empreinte_de_fichier(fichier: Fichier) -> str:
    """Empreinte du contenu d'un fichier (sha256) : le même fichier, quel que soit son nom."""
    return empreinte_de_contenu(fichier.contenu)


def _fichiers_d_objet(objet: object, *, modifies: bool = False) -> Iterator[tuple[str, Fichier]]:
    """(attribut, fichier) des colonnes de l'objet déjà en mémoire, sans lecture en base."""
    etat = inspect(objet)
    for attribut in etat.mapper.column_attrs:
        if modifies:
            valeurs: Iterable[object] = etat.attrs[attribut.key].history.added or ()
        else:
            valeurs = (etat.dict.get(attribut.key),)
        for valeur in valeurs:
            if isinstance(valeur, Fichier):
                yield attribut.key, valeur


def _textes_d_objet(objet: object, *, modifies: bool = False) -> Iterator[tuple[str, str]]:
    """(attribut, texte) des colonnes de l'objet déjà en mémoire, sans lecture en base.

    modifies : seulement les valeurs posées depuis la dernière lecture (objet modifié).
    """
    etat = inspect(objet)
    for attribut in etat.mapper.column_attrs:
        if modifies:
            valeurs: Iterable[object] = etat.attrs[attribut.key].history.added or ()
        else:
            valeurs = (etat.dict.get(attribut.key),)
        for valeur in valeurs:
            for texte in _textes_de_valeur(valeur):
                yield attribut.key, texte


def _enumerations() -> Iterator[type[Enum]]:
    pile: list[type[Enum]] = [Enum]
    vues: set[type] = set()
    while pile:
        classe = pile.pop()
        if classe not in vues:
            vues.add(classe)
            yield classe
            pile.extend(classe.__subclasses__())


def _choix_des_formulaires() -> Iterator[object]:
    """Choix Literal des champs de chaque formulaire (sous-classes de Formulaire)."""
    pile: list[type[Formulaire]] = [Formulaire]
    while pile:
        formulaire = pile.pop()
        pile.extend(formulaire.__subclasses__())
        types_a_voir: list[object] = [i.annotation for i in formulaire.model_fields.values()]
        while types_a_voir:
            annotation = types_a_voir.pop()
            if typing.get_origin(annotation) is typing.Literal:
                yield from typing.get_args(annotation)
            else:
                types_a_voir.extend(typing.get_args(annotation))


def _defauts_des_colonnes() -> Iterator[object]:
    for mapper in Modele.registry.mappers:
        for colonne in mapper.columns:
            for defaut in (colonne.default, colonne.server_default):
                yield getattr(defaut, "arg", None)


def _constantes(valeur: object, profondeur: int = 0) -> Iterator[str]:
    """Textes d'une constante : texte, ou textes d'un tuple, d'une liste, d'un ensemble, d'un
    dictionnaire (clés et valeurs), sur deux niveaux."""
    if isinstance(valeur, str):
        yield valeur
    elif profondeur < _PROFONDEUR_CONSTANTES and isinstance(valeur, Mapping):
        for cle, sous_valeur in valeur.items():
            yield from _constantes(cle, profondeur + 1)
            yield from _constantes(sous_valeur, profondeur + 1)
    elif profondeur < _PROFONDEUR_CONSTANTES and isinstance(valeur, tuple | list | set | frozenset):
        for sous_valeur in valeur:
            yield from _constantes(sous_valeur, profondeur + 1)


def _attributs_constants(nom_module: str, module: object) -> Iterator[object]:
    """Attributs d'un module de l'app, et ceux des classes qu'il définit (hors dunders)."""
    for cle, valeur in list(vars(module).items()):
        if cle.startswith("__"):
            continue
        if isinstance(valeur, type) and valeur.__module__ == nom_module:
            yield from (v for c, v in list(vars(valeur).items()) if not c.startswith("__"))
        else:
            yield valeur


def _constantes_du_code() -> frozenset[str]:
    """Textes constants du code de l'app (modules app et app.* chargés) : STATUT = "…",
    CATEGORIES = ("…", …), attributs de classe. Normalisés."""
    textes: set[str] = set()
    for nom, module in list(sys.modules.items()):
        if nom != "app" and not nom.startswith("app."):
            continue
        for valeur in _attributs_constants(nom, module):
            textes.update(_normal(texte) for texte in _constantes(valeur))
    return frozenset(textes)


# Relevé fait par creer_app, code de l'app chargé : une valeur posée ensuite dans un module (par
# exemple le texte d'un objet privé rangé dans une liste) n'y entre pas.
_VALEURS_DU_CODE: list[frozenset[str]] = []


def relever_valeurs_du_code() -> None:
    """Relève les textes constants du code de l'app (appelé par creer_app, une fois)."""
    _VALEURS_DU_CODE[:] = [_constantes_du_code()]


def _valeurs_fixees() -> frozenset[str]:
    """Valeurs que le code fixe lui-même : énumérations, choix Literal, défauts de colonnes,
    textes constants des modules de l'app (relevés par creer_app)."""
    valeurs: list[object] = [m.value for e in _enumerations() for m in e.__members__.values()]
    valeurs += [*_choix_des_formulaires(), *_defauts_des_colonnes()]
    code = _VALEURS_DU_CODE[0] if _VALEURS_DU_CODE else _constantes_du_code()
    return frozenset(_normal(v) for v in valeurs if isinstance(v, str)) | code


def valeurs_fixees() -> frozenset[str]:
    """Valeurs fixées par le code (StrEnum, Literal, défauts de colonnes, constantes de app/),
    normalisées (espaces réduits, sans casse) : ni des textes privés, ni des noms de personnes.
    Les tests imposés reprennent ces exclusions (même règle que le contrôle au flush)."""
    return _valeurs_fixees()


def est_valeur_fixee(texte: str) -> bool:
    """Le texte entier est une valeur fixée par le code (« Autre », « repas »…)."""
    return _normal(texte) in _valeurs_fixees()


@dataclass(frozen=True, slots=True)
class _Origine:
    """D'où vient un texte privé : « Modele.champ », et le propriétaire de l'objet lu."""

    source: str
    proprietaire: object


@dataclass(frozen=True, slots=True)
class _Lectures:
    """Textes des ModeleProprietaire vus pendant la requête (texte normalisé -> origine),
    parties locales des e-mails qu'ils portent (partie locale -> « Modele.champ ») et textes des
    objets communs lus en base (publics)."""

    textes: dict[str, _Origine] = field(default_factory=dict)
    identites: dict[str, str] = field(default_factory=dict)
    publics: set[str] = field(default_factory=set)
    # Fichiers des objets privés vus (empreinte -> « Modele.champ »), et ceux lus en base par
    # Depot.fichier (« Modele.champ ») : un objet commun écrit ensuite n'en garde aucun.
    fichiers: dict[str, str] = field(default_factory=dict)
    fichiers_lus: list[str] = field(default_factory=list)

    def retenir_fichier(self, fichier: Fichier, source: str, *, lu: bool) -> None:
        self.fichiers.setdefault(empreinte_de_fichier(fichier), source)
        if lu and source not in self.fichiers_lus:
            self.fichiers_lus.append(source)

    def retenir_lu(self, objet: object) -> None:
        """Objet lu en base : un objet commun y donne ses textes publics, tels que lus."""
        if isinstance(objet, ModeleCommun):
            self.publics.update(_normal(texte) for _nom, texte in _textes_d_objet(objet))
        self.retenir(objet)

    def retenir(self, objet: object) -> None:
        """Textes de l'objet privé, et identités : celle de son propriétaire (la personne), et
        tout autre e-mail dont la partie locale fait au moins deux mots (« jean.dupont@… ») ;
        l'e-mail d'un tiers en un seul mot (« commandes@… », « contact@… ») ne nomme personne."""
        if not isinstance(objet, ModeleProprietaire):
            return
        modele = type(objet).__name__
        proprietaire = inspect(objet).dict.get("proprietaire")
        for nom, fichier in _fichiers_d_objet(objet):
            self.retenir_fichier(fichier, f"{modele}.{nom}", lu=False)
        for nom, texte in _textes_d_objet(objet):
            normal = _normal(texte)
            if len(normal) >= TEXTE_DISTINCTIF_MIN:
                self.textes.setdefault(normal, _Origine(f"{modele}.{nom}", proprietaire))
            locale = partie_locale(texte)
            if locale is not None and (nom == "proprietaire" or len(locale.split()) > 1):
                self.identites.setdefault(locale, f"{modele}.{nom}")

    def retenir_valeur(self, source: str, texte: str, *, proprietaire: bool) -> None:
        """Texte d'une colonne d'un objet privé lu sans l'objet (ligne de Depot.agreger) : même
        retenue que retenir(), propriétaire de la ligne inconnu."""
        normal = _normal(texte)
        if len(normal) >= TEXTE_DISTINCTIF_MIN:
            self.textes.setdefault(normal, _Origine(source, None))
        locale = partie_locale(texte)
        if locale is not None and (proprietaire or len(locale.split()) > 1):
            self.identites.setdefault(locale, source)


def _textes_publics(session: Session) -> frozenset[str]:
    """Textes des objets communs tels que la base les a rendus : déjà visibles de toutes les
    personnes, ils ne sont plus privés (catégorie lue sur un objet commun et reprise)."""
    publics: set[str] = set()
    for objet in list(session.identity_map.values()):
        if not isinstance(objet, ModeleCommun):
            continue
        etat = inspect(objet)
        for attribut in etat.mapper.column_attrs:
            historique = etat.attrs[attribut.key].history
            for valeur in (*historique.unchanged, *historique.deleted):
                publics.update(_normal(texte) for texte in _textes_de_valeur(valeur))
    return frozenset(publics)


# Colonnes dont une valeur lue n'est jamais un texte saisi : date (même mise en texte par
# func.strftime), booléen ; leur conversion refuse un texte à l'écriture. Une colonne de nombres
# peut porter un texte (Mapped[str] sur Integer, SQLite le garde) : ses textes rendus comptent.
_AFFINITES_SANS_TEXTE = (Boolean, Date, DateTime, Time, Interval)
_AFFINITES_NOMBRE = (Integer, Numeric, Float)


def source_de_texte_prive(expression: object, *, nombres: bool = True) -> tuple[str, bool] | None:
    """Colonne d'un ModeleProprietaire lue par une expression de with_only_columns, qui peut
    rendre un texte : (« Modele.champ (agreger) », vrai pour la colonne proprietaire), ou None
    (dates, booléens, colonnes d'objets communs ; nombres aussi si nombres=False)."""
    tables = [(inspect(modele).local_table, modele) for modele in modeles_proprietaires()]
    for element in _elements(expression):
        if not isinstance(element, Column) or not isinstance(element.table, FromClause):
            continue
        affinite = element.type._type_affinity
        if affinite is not None and issubclass(affinite, _AFFINITES_SANS_TEXTE):
            continue
        if not nombres and affinite is not None and issubclass(affinite, _AFFINITES_NOMBRE):
            continue
        for table, modele in tables:
            if element.table.is_derived_from(table):
                nom = str(element.key)
                return f"{modele.__name__}.{nom} (agreger)", nom == "proprietaire"
    return None


@dataclass(frozen=True, slots=True)
class _Recopies:
    """Ce qu'un objet commun ne reprend pas : textes privés et identités des personnes lues."""

    prives: Mapping[str, _Origine]
    identites: Mapping[str, tuple[re.Pattern[str], str]]
    fixees: frozenset[str]
    email: str
    fichiers: Mapping[str, str] = field(default_factory=dict)  # empreinte -> « Modele.champ »
    fichiers_lus: tuple[str, ...] = ()

    def refus_de_fichier(self, champ: str, fichier: Fichier) -> str | None:
        """Fichier gardé par un objet commun : refusé s'il est celui d'un objet privé, ou si la
        requête a lu le fichier d'un objet privé ; un CSV est lu comme un texte ; un autre
        fichier, s'il n'est pas envoyé par le formulaire d'une requête qui lit un objet privé."""
        source = self.fichiers.get(empreinte_de_fichier(fichier))
        if source is None and self.fichiers_lus:
            source = self.fichiers_lus[0]
        if source is not None:
            return (
                f"{champ} garde un fichier dans une requête qui lit le fichier de {source} "
                f"(objet privé) ; {_FORME_FICHIER_COMMUN}"
            )
        if fichier.type_mime == TYPE_CSV:
            texte = fichier.contenu.decode("utf-8", errors="replace")
            if (raison := self.refus(f"{champ} (contenu du CSV)", texte)) is not None:
                return raison
        return self.refus_de_fichier_calcule(champ, fichier)

    def refus_de_fichier_calcule(self, champ: str, fichier: Fichier) -> str | None:
        """Fermé par défaut : le socle ne lit pas un classeur (zip) ni un PDF. Dans une requête
        qui a lu un texte ou une identité privés, seul le fichier envoyé par lire_envoi dans
        cette requête est gardé par un objet commun."""
        sources = [o.source for o in self.prives.values()]
        sources += [source for _motif, source in self.identites.values()]
        if not sources or envoye_dans_la_requete(fichier):
            return None
        return (
            f"{champ} garde un fichier calculé dans une requête qui lit {sources[0]} (objet "
            f"privé) ; {_FORME_FICHIER_CALCULE}"
        )

    def refus_apres_fichier_lu(self, objet: object) -> str | None:
        """La requête a lu le fichier d'un objet privé (Depot.fichier) : aucun objet commun ne
        s'écrit, quelle que soit la colonne (contenu décodé, cellules, base64, nom du fichier)."""
        if not self.fichiers_lus:
            return None
        return (
            f"{type(objet).__name__} écrit dans une requête qui lit le fichier de "
            f"{self.fichiers_lus[0]} (objet privé) ; {_FORME_APRES_FICHIER_LU} ; "
            f"{_FORME_SANS_RECOPIE}"
        )

    def refus(self, champ: str, valeur: str) -> str | None:
        normal = _normal(valeur)
        origine = next((o for texte, o in self.prives.items() if texte in normal), None)
        if origine is not None:
            return self.message(champ, origine)
        if normal in self.fixees:
            return None  # la valeur entière est fixée par le code (catégorie « Autre »…)
        for locale, (motif, source) in self.identites.items():
            if motif.search(valeur) is not None:
                return _message_d_identite(champ, locale, source)
        return None

    def message(self, champ: str, origine: _Origine) -> str:
        if origine.proprietaire == self.email:
            return (
                f"{champ} reprend {origine.source}, texte d'un objet privé de la personne "
                f"connectée ; {_FORME_PUBLICATION} ; {_FORME_VALEUR_FIXE}"
            )
        return f"{champ} recopie {origine.source} ; {_FORME_SANS_RECOPIE} ; {_FORME_VALEUR_FIXE}"


def _message_d_identite(champ: str, locale: str, source: str) -> str:
    message = (
        f"{champ} reprend l'identité de la personne de {source} (« {locale} », partie locale de "
        f"son e-mail) ; {_FORME_SANS_RECOPIE} ; la requête qui écrit l'objet commun ne lit pas "
        "l'objet privé"
    )
    if " " in locale:
        return message
    return (
        f"{message}. Si le mot « {locale.capitalize()} » ne désigne pas ici une personne, le "
        "texte entier vient tel quel d'une constante de module ou d'une StrEnum, ou ce mot "
        "s'écrit en minuscules"
    )


def _recopies(session: Session, portee: Portee, lectures: _Lectures) -> _Recopies:
    fixees = _valeurs_fixees()
    email = portee.personne.email
    exclus = fixees | lectures.publics | _textes_publics(session) | {_normal(email)}
    ma_locale = partie_locale(email)
    return _Recopies(
        prives={t: o for t, o in lectures.textes.items() if t not in exclus},
        identites={
            locale: (motif_d_identite(locale), source)
            for locale, source in lectures.identites.items()
            if locale != ma_locale and locale not in fixees
        },
        fixees=fixees,
        email=email,
        fichiers=dict(lectures.fichiers),
        fichiers_lus=tuple(lectures.fichiers_lus),
    )


def verifier_recopies(session: Session, portee: Portee, lectures: _Lectures) -> None:
    """Refuse un ModeleCommun neuf ou modifié qui reprend un texte d'un ModeleProprietaire, qui
    nomme une personne dont un objet privé a été lu (partie locale de son e-mail), ou qui garde
    un fichier : celui d'un objet privé, un CSV qui reprend un texte privé, ou, dans une requête
    qui a lu un objet privé, un fichier qui n'est pas envoyé par lire_envoi dans la requête. La
    requête qui a lu le fichier d'un objet privé (Depot.fichier) n'écrit aucun objet commun.

    Les objets privés écrits sont retenus à chaque flush, même sans objet commun : un objet
    ajouté puis oublié par le code quitte la session (référence faible), pas la requête."""
    for objet in (*session.new, *session.dirty):
        lectures.retenir(objet)
    neufs = [o for o in session.new if isinstance(o, ModeleCommun)]
    modifies = [
        o
        for o in session.dirty
        if isinstance(o, ModeleCommun) and session.is_modified(o, include_collections=False)
    ]
    if not neufs and not modifies:
        return
    for objet in (*session.identity_map.values(), *session.new):
        lectures.retenir(objet)
    recopies = _recopies(session, portee, lectures)
    a_verifier = [(o, False) for o in neufs] + [(o, True) for o in modifies]
    for objet, seulement_modifies in a_verifier:
        for nom, valeur in _textes_d_objet(objet, modifies=seulement_modifies):
            if (raison := recopies.refus(f"{type(objet).__name__}.{nom}", valeur)) is not None:
                raise _erreur(objet, raison)
        for nom, fichier in _fichiers_d_objet(objet, modifies=seulement_modifies):
            champ = f"{type(objet).__name__}.{nom}"
            if (raison := recopies.refus_de_fichier(champ, fichier)) is not None:
                raise _erreur(objet, raison)
        if (raison := recopies.refus_apres_fichier_lu(objet)) is not None:
            raise _erreur(objet, raison)


def refuser_fichiers_charges(objet: object) -> None:
    """Objet lu en base avec un fichier (colonne_fichier) chargé : undefer, load_only,
    selectinload(…).undefer(…) ou undefer_group dans les options d'une requête. Refusé : un
    fichier ne se charge jamais avec l'objet, ni dans une liste."""
    etat = inspect(objet)
    for attribut in etat.mapper.column_attrs:
        if attribut.key in etat.dict and any(
            isinstance(colonne.type, TypeFichier) for colonne in attribut.columns
        ):
            raise RequeteRefusee(
                f"requête refusée : {type(objet).__name__}.{attribut.key} chargé avec l'objet "
                f"(undefer, load_only…) ; {FORME_COLONNE_FICHIER}"
            )


def _elements(racine: object) -> Iterator[object]:
    pile = [racine]
    vus: set[int] = set()
    while pile:
        element = pile.pop()
        if id(element) in vus:
            continue
        vus.add(id(element))
        yield element
        if isinstance(element, ExternallyTraversible):
            pile.extend(element.get_children())


def elements_de(racine: object) -> Iterator[object]:
    """Chaque élément d'une expression SQLAlchemy (colonnes, fonctions, sous-requêtes…)."""
    return _elements(racine)


def _texte_brut(element: object) -> bool:
    if isinstance(element, TextClause):
        return True
    # Constantes rendues par SQLAlchemy lui-même : le count(*) de func.count() et le SELECT 1
    # de l'EXISTS de any() et has(). Aucune ne lit de table.
    return (
        isinstance(element, ColumnClause)
        and element.is_literal
        and element.name not in _LITTERAUX_ADMIS
    )


def _operateur_maison(element: object) -> bool:
    operateur = getattr(element, "operator", None)
    return isinstance(element, BinaryExpression | UnaryExpression) and isinstance(
        operateur, custom_op
    )


def _morceau_brut(element: object) -> bool:
    if any(getattr(element, nom, ()) for nom in _MORCEAUX_BRUTS):
        return True
    noms = (getattr(element, nom, None) for nom in _NOMS_RENDUS)
    return any(isinstance(nom, quoted_name) and nom.quote is False for nom in noms)


def _table_recreee(element: object, protegees: Mapping[str, object]) -> bool:
    """table("demandes") ou Table(...) recréée : la portée ne connaît que la table du modèle."""
    if not isinstance(element, TableClause) or element.name not in protegees:
        return False
    return element._deannotate() is not protegees[element.name]


def _valeurs_imposees(element: object) -> bool:
    """Instruction dont .params() a posé des valeurs.

    SQLAlchemy 2.1 les applique par NOM de paramètre à toute l'instruction compilée, critère de
    portée compris (« email_1 », « proprietaire_1 ») : la structure ne change pas, la valeur si.
    """
    valeurs = getattr(element, "_params", None)
    if valeurs is None:
        return False
    return not isinstance(valeurs, Mapping) or bool(valeurs)


def _refus_des_valeurs_imposees(element: object) -> None:
    if _valeurs_imposees(element):
        raise RequeteRefusee(f"requête refusée : {_VALEURS_IMPOSEES} ({_A_L_ENTREE})")


_OPERATEURS_JSON = frozenset({operators.json_getitem_op, operators.json_path_getitem_op})
# Opérateurs admis : aucun ne lève selon la ligne lue. Hors liste : MATCH (refusé par SQLite
# hors d'une table plein texte), REGEXP (fonction Python qui lève sur un motif lu dans une ligne
# ou une valeur qui n'est pas un texte), opérateur écrit à la main (.op("->>"), .op("MATCH")).
_OPERATEURS_ADMIS = frozenset(
    {operators.eq, operators.ne, operators.lt, operators.le, operators.gt, operators.ge}
    | {operators.add, operators.sub, operators.mul, operators.truediv, operators.floordiv}
    | {operators.mod, operators.neg, operators.inv, operators.and_, operators.or_}
    | {operators.concat_op, operators.collate, operators.comma_op, operators.distinct_op}
    | {operators.like_op, operators.not_like_op, operators.ilike_op, operators.not_ilike_op}
    | {operators.contains_op, operators.not_contains_op, operators.icontains_op}
    | {operators.not_icontains_op, operators.startswith_op, operators.not_startswith_op}
    | {operators.istartswith_op, operators.not_istartswith_op, operators.endswith_op}
    | {operators.not_endswith_op, operators.iendswith_op, operators.not_iendswith_op}
    | {operators.in_op, operators.not_in_op, operators.is_, operators.is_not}
    | {operators.between_op, operators.not_between_op, operators.is_true, operators.is_false}
    | {operators.is_distinct_from, operators.is_not_distinct_from, operators.exists}
    | {operators.asc_op, operators.desc_op, operators.nulls_first_op, operators.nulls_last_op}
    | {operators.filter_op}
    | _OPERATEURS_JSON
)


def _operateur_refuse(element: object) -> str | None:
    if isinstance(element, BinaryExpression):
        utilises: tuple[object, ...] = (element.operator,)
    elif isinstance(element, UnaryExpression):
        utilises = (element.operator, element.modifier)
    else:
        return None
    for operateur in utilises:
        if operateur is not None and operateur not in _OPERATEURS_ADMIS:
            nom = getattr(operateur, "opstring", None) or getattr(operateur, "__name__", "?")
            return f"opérateur SQL « {nom} »"
    return None


_OPERATEURS_LIKE = frozenset(
    {operators.like_op, operators.not_like_op, operators.ilike_op, operators.not_ilike_op}
    | {operators.contains_op, operators.not_contains_op, operators.icontains_op}
    | {operators.not_icontains_op, operators.startswith_op, operators.not_startswith_op}
    | {operators.istartswith_op, operators.not_istartswith_op, operators.endswith_op}
    | {operators.not_endswith_op, operators.iendswith_op, operators.not_iendswith_op}
)


def _motif_refuse(element: BinaryExpression[object]) -> str | None:
    """Motif de LIKE : texte fixe (valeur liée, sans callable) de MOTIF_LIKE_MAX caractères au plus.

    Un motif calculé (case, colonne, concaténation, fonction) peut dépendre de la ligne lue.
    """
    if element.operator not in _OPERATEURS_LIKE:
        return None
    motif = element.right
    if not (
        isinstance(motif, BindParameter) and motif.callable is None and isinstance(motif.value, str)
    ):
        return "motif de like/contains/startswith/endswith calculé (case, colonne, fonction)"
    if len(motif.value) > MOTIF_LIKE_MAX:
        return (
            f"motif de like/contains de plus de {MOTIF_LIKE_MAX} caractères (borne la saisie : "
            "Field(max_length=200), Query(max_length=200))"
        )
    return None


def _cle_json_admise(cle: object) -> bool:
    """Clé fixe d'un chemin JSON que SQLite lit sans erreur : texte sans « " », « \\ » ni
    caractère de contrôle (« bad JSON path » sinon), ou indice entier positif ou nul (« $[-1] »
    lève sur un tableau)."""
    if isinstance(cle, bool):
        return False
    if isinstance(cle, int):
        return cle >= 0
    return isinstance(cle, str) and not any(
        c in '"\\' or unicodedata.category(c) == "Cc" for c in cle
    )


def _json_refuse(element: BinaryExpression[object]) -> str | None:
    """Lecture JSON (colonne["clé"], enchaînée ou par chemin) : une colonne JSON du modèle à la
    racine, chaque clé fixe et admise.

    JSON_EXTRACT échoue sur un texte qui n'est pas du JSON, sur un chemin lu dans une ligne ou
    sur un chemin mal formé. Une lecture enchaînée relit le résultat de la précédente passé par
    JSON_QUOTE : toujours du JSON bien formé.
    """
    if element.operator not in _OPERATEURS_JSON:
        return None
    racine = element.left
    while isinstance(racine, BinaryExpression) and racine.operator in _OPERATEURS_JSON:
        racine = racine.left
    if not isinstance(racine, Column) or not isinstance(racine.type, JSON):
        return "lecture JSON d'autre chose qu'une colonne JSON"
    cle = element.right
    if not isinstance(cle, BindParameter) or cle.callable is not None:
        return "clé JSON lue dans une ligne"
    cles = cle.value if element.operator is operators.json_path_getitem_op else (cle.value,)
    if not isinstance(cles, tuple | list) or not all(_cle_json_admise(c) for c in cles):
        return f"clé JSON {cle.value!r} que SQLite refuserait"
    return None


def _fonction_refusee(element: object) -> str | None:
    """Fonction SQL hors de FONCTIONS_ADMISES, ESCAPE de LIKE qui n'est pas un caractère, motif
    de LIKE calculé ou trop long, lecture JSON hors d'une colonne JSON ou à la clé refusée."""
    if isinstance(element, FunctionElement):
        nom = str(getattr(element, "name", "")).lower()
        if getattr(element, "packagenames", ()) or nom not in FONCTIONS_ADMISES:
            return f"fonction SQL « {nom} »"
    if (raison := _operateur_refuse(element)) is not None:
        return raison
    if isinstance(element, BinaryExpression):
        echappement = element.modifiers.get("escape")
        if echappement is not None and not (isinstance(echappement, str) and len(echappement) == 1):
            return f"ESCAPE {echappement!r}"
        return _motif_refuse(element) or _json_refuse(element)
    return None


def _refus_des_fonctions(element: object) -> None:
    if (raison := _fonction_refusee(element)) is not None:
        raise RequeteRefusee(f"requête refusée : {raison} ; {_FONCTIONS_REFUSEES}")


def _brut(element: object, protegees: Mapping[str, object]) -> str | None:
    """Raison du refus si l'élément porte du SQL rendu tel quel, sinon None."""
    if _texte_brut(element):
        return "text() ou literal_column()"
    if _operateur_maison(element):
        return "opérateur maison (.op)"
    if _morceau_brut(element):
        return "préfixe, suffixe, indication ou nom non cité"
    if _table_recreee(element, protegees):
        return "table recréée hors de son modèle"
    return None


def verifier_instruction(instruction: object) -> None:
    """Lève RequeteRefusee si l'instruction contient du SQL brut ou une table protégée recréée."""
    tables = (inspect(m).local_table for m in modeles_proprietaires())
    protegees = {t.name: t for t in tables if isinstance(t, TableClause)}
    for element in _elements(instruction):
        _refus_des_valeurs_imposees(element)
        _refus_des_fonctions(element)
        raison = _brut(element, protegees)
        if raison is not None:
            raise RequeteRefusee(
                f"requête refusée : {raison} échappe à la portée de la personne ; "
                "construis la requête depuis self.requete() avec des colonnes du modèle"
            )


# --- Tables des ModeleProprietaire lues hors de l'ORM --------------------------------------------
#
# with_loader_criteria ne filtre que les entités de l'ORM (classe mappée ou alias). Une colonne ou
# une table nue (Modele.__table__, .c, .property.columns, metadata.tables, alias) est rendue en SQL
# sans critère : la requête lirait les lignes de tout le monde. Couverture d'une requête : les
# tables protégées qu'elle lit comme entités de l'ORM (filtrées), plus celles d'une requête
# englobante qu'elle reprend par corrélation explicite (any, has : correlate_except).

type _Couverture = frozenset[int]  # id() des tables protégées lues comme entités filtrées


def _jointure_complete() -> RequeteRefusee:
    return RequeteRefusee(
        "requête refusée : jointure externe complète (full=True) ; elle garde les lignes que la "
        "portée écarte. Écris une jointure interne ou externe gauche (join, outerjoin)"
    )


def _tables_protegees() -> tuple[object, ...]:
    return tuple(inspect(modele).local_table for modele in modeles_proprietaires())


def _derivee_de(source: object, tables: Iterable[object]) -> bool:
    """La source lit l'une des tables (table, alias, jointure ou sélection qui en dérive)."""
    return isinstance(source, FromClause) and any(
        isinstance(table, FromClause) and source.is_derived_from(table) for table in tables
    )


def _brute(source: object) -> object:
    """La table ou la sélection elle-même, sans les annotations posées par l'ORM."""
    return source._deannotate() if isinstance(source, FromClause) else source


def _nom(table: object) -> str:
    nom = getattr(table, "name", None)
    return nom if isinstance(nom, str) else "?"


def _sous_requete(source: object) -> bool:
    """Sous-requête ou CTE d'un SELECT : ses lignes sont celles d'un SELECT vérifié à part."""
    brute = _brute(source)
    return isinstance(brute, AliasedReturnsRows) and isinstance(brute.element, SelectBase)


def _entite(element: object) -> object:
    annotations: Mapping[str, object] = getattr(element, "_annotations", {})
    return annotations.get(_ENTITE)


def _entite_filtree(entite: object, source: object) -> bool:
    """Entité de l'ORM d'un ModeleProprietaire, posée sur cette table : la portée s'y applique."""
    mapper = getattr(entite, "mapper", None)
    return (
        isinstance(mapper, Mapper)
        and issubclass(mapper.class_, ModeleProprietaire)
        and _derivee_de(source, mapper.tables)
    )


@dataclass(frozen=True, slots=True)
class _Sources:
    """Vérifie qu'une instruction ne lit une table protégée qu'à travers l'ORM (filtrée)."""

    protegees: tuple[object, ...]

    def derivee(self, source: object) -> bool:
        return _derivee_de(source, self.protegees)

    def refus(self, source: object) -> RequeteRefusee:
        noms = sorted(_nom(t) for t in self.protegees if _derivee_de(source, (t,)))
        return RequeteRefusee(
            f"requête refusée : la table « {', '.join(noms)} » d'un ModeleProprietaire est lue "
            f"hors de son modèle, la portée de la personne ne s'y applique pas ; {_FORME_ADMISE}"
        )

    def parcourir(self, racine: object, couverture: _Couverture = frozenset()) -> None:
        pile: list[tuple[object, _Couverture]] = [(racine, couverture)]
        vus: set[tuple[int, _Couverture]] = set()
        while pile:
            element, couverture = pile.pop()
            if (id(element), couverture) in vus:
                continue
            vus.add((id(element), couverture))
            couverture = self.visiter(element, couverture)
            if isinstance(element, ExternallyTraversible):
                pile.extend((enfant, couverture) for enfant in element.get_children())

    def visiter(self, element: object, couverture: _Couverture) -> _Couverture:
        """Couverture valable pour les enfants de l'élément (vide sous un FROM ou une union)."""
        _refus_des_valeurs_imposees(element)
        if isinstance(element, Select):
            self.verifier_options(element._with_options)
            sources: list[object] = [*element._raw_columns, *element._from_obj]
            sources += [partie for jointure in element._setup_joins for partie in jointure[:3]]
            if any(jointure[3].get("full") for jointure in element._setup_joins):
                raise _jointure_complete()
            propres = frozenset(i for source in sources for i in self.source(source))
            correlees = _correlees(couverture, element._correlate, element._correlate_except)
            return correlees | propres
        if isinstance(element, FromClause | SelectBase) and not isinstance(element, ColumnElement):
            return frozenset()  # sous-requête en FROM, union : rien n'y est corrélé d'office
        # Une fonction SQL (func.x) est aussi une FromClause pour SQLAlchemy : comme toute
        # expression, ses colonnes restent jugées sur la couverture du SELECT qui la contient.
        if isinstance(element, ColumnClause):
            self.verifier_colonne(element.table, couverture)
        return couverture

    def verifier_colonne(self, table: object, couverture: _Couverture) -> None:
        """Colonne d'une table protégée : sa table est une entité du FROM de cette requête.

        L'annotation de l'ORM ne suffit pas : le critère n'est posé que pour une entité placée
        dans le FROM, pas pour un FROM implicite (colonne lue dans WHERE, HAVING ou ON, sous une
        fonction, deuxième entité d'une expression).
        """
        if not self.derivee(table) or _sous_requete(table):
            return
        if id(_brute(table)) not in couverture:
            raise self.refus(table)

    def source(self, source: object) -> set[int]:
        """Tables protégées qu'une source du FROM lit comme entité filtrée ; refus sinon."""
        if isinstance(source, Label):
            source = source.element
        if isinstance(source, ColumnClause):
            return self.colonne_choisie(source)
        if source is None or isinstance(source, ColumnElement | TextClause):
            return set()  # expressions : leurs colonnes sont vues au parcours
        if isinstance(source, QueryableAttribute):
            return self.lien(source)
        if not isinstance(source, FromClause):
            raise RequeteRefusee(f"requête refusée : source {type(source).__name__} non reconnue")
        brute = _brute(source)
        if isinstance(brute, Join):
            if brute.full:
                raise _jointure_complete()
            return self.source(brute.left) | self.source(brute.right)
        if not self.derivee(source) or _sous_requete(source):
            return set()
        entite = _entite(source)
        if entite is None or not _entite_filtree(entite, source):
            raise self.refus(source)
        return {id(brute)}

    def colonne_choisie(self, colonne: ColumnClause[object]) -> set[int]:
        """select(Modele.champ) : l'entité de l'ORM place sa table dans le FROM, filtrée."""
        table = colonne.table
        entite = _entite(colonne)
        if table is None or entite is None or not _entite_filtree(entite, table):
            return set()  # colonne nue : refusée au parcours si sa table est protégée
        return {id(_brute(table))}

    def lien(self, attribut: QueryableAttribute[object]) -> set[int]:
        """join(Modele.lien) : l'ORM joint la classe cible, filtrée (pas un alias : of_type)."""
        propriete = attribut.property
        if not isinstance(propriete, RelationshipProperty) or attribut._of_type is not None:
            return set()
        return {id(table) for table in propriete.mapper.tables if self.derivee(table)}

    def verifier_options(self, options: Iterable[ExecutableOption]) -> None:
        """Critères portés par les options : with_loader_criteria, Modele.lien.and_(...)."""
        for option in options:
            if isinstance(option, LoaderCriteriaOption):
                entite = inspect(option.root_entity) if option.root_entity else option.entity
                if entite is None:
                    raise RequeteRefusee("requête refusée : critère de chargement sans entité")
                critere = option._resolve_where_criteria(entite)
                self.parcourir(critere, self.tables_de(entite))
            elif isinstance(option, LoaderOption):
                for element in getattr(option, "context", ()):
                    self.verifier_chargement(element)
            else:
                raise RequeteRefusee(
                    f"requête refusée : option {type(option).__name__} non admise ; seules "
                    "joinedload et selectinload chargent les relations"
                )

    def verifier_chargement(self, element: object) -> None:
        options_locales: Mapping[str, object] = getattr(element, "local_opts", {})
        criteres: Sequence[object] = getattr(element, "_extra_criteria", ())
        expressions = [*criteres, *options_locales.values()]
        expressions = [e for e in expressions if isinstance(e, ClauseElement)]
        if expressions:
            cible = getattr(getattr(element, "path", None), "entity", None)
            for expression in expressions:
                self.parcourir(expression, self.tables_de(cible))

    def tables_de(self, entite: object) -> _Couverture:
        mapper = getattr(entite, "mapper", None)
        if not isinstance(mapper, Mapper):
            return frozenset()
        return frozenset(id(table) for table in mapper.tables if self.derivee(table))


def _correlees(
    couverture: _Couverture, correlees: Iterable[object], exceptees: Iterable[object] | None
) -> _Couverture:
    """Tables de la requête englobante que la sous-requête reprend par corrélation explicite.

    La corrélation automatique n'est pas comptée : SQLAlchemy ne l'applique que si la
    sous-requête a plusieurs FROM, ce qui ne se décide pas ici.
    """
    gardees: set[int] = set()
    if correlees:
        gardees |= couverture & {id(_brute(source)) for source in correlees}
    if exceptees is not None:
        gardees |= couverture - {id(_brute(source)) for source in exceptees}
    return frozenset(gardees)


def verifier_sources(instruction: object) -> None:
    """Lève RequeteRefusee si l'instruction lit une table d'un ModeleProprietaire hors de l'ORM."""
    protegees = _tables_protegees()
    if protegees:
        _Sources(protegees).parcourir(instruction)


# --- Portée vérifiée sur l'instruction compilée --------------------------------------------------
#
# Dernier contrôle, sur le résultat et non sur l'entrée : l'instruction finale (critères de portée
# compris) est compilée comme pour l'exécution, et chaque SELECT rendu est examiné avec les FROM
# qu'il rend vraiment. Chaque table protégée (ModeleProprietaire que la personne ne voit pas en
# entier) lue dans un FROM, explicite, implicite, jointe ou en alias, y est limitée par
# « <table>.proprietaire = <e-mail de la personne> » :
# - dans le WHERE de ce SELECT (terme de la conjonction de premier niveau) ;
# - ou dans le ON d'une jointure interne ; d'une jointure externe gauche, pour son côté droit
#   seulement (le côté gauche garde toutes ses lignes) ; jamais d'une jointure externe complète.
# Une sous-requête, une CTE, un EXISTS ou un membre d'union est un SELECT examiné à part.


def _termes(clauses: Iterable[object]) -> Iterator[object]:
    """Termes d'une conjonction (AND) de premier niveau, parenthèses ouvertes."""
    pile = [clause for clause in clauses if clause is not None]
    while pile:
        clause = pile.pop()
        if isinstance(clause, Grouping):
            pile.append(clause.element)
        elif isinstance(clause, BooleanClauseList) and clause.operator is operators.and_:
            pile.extend(clause.clauses)
        else:
            yield clause


def _limite_a(terme: object, email: str) -> tuple[int, BindParameter[object]] | None:
    """id() de la table ou de l'alias que le terme limite à la personne, et son paramètre.

    Forme reconnue : « <source>.proprietaire = :valeur », la valeur étant l'e-mail de la
    personne, fixée dans l'instruction (ni callable). La valeur FINALE du paramètre (après
    .params() et les paramètres d'exécution) est vérifiée après la compilation.
    """
    if not isinstance(terme, BinaryExpression) or terme.operator is not operators.eq:
        return None
    for colonne, valeur in ((terme.left, terme.right), (terme.right, terme.left)):
        if (
            isinstance(colonne, ColumnClause)
            and not colonne.is_literal
            and colonne.name == _COLONNE_PORTEE
            and isinstance(colonne.table, FromClause)
            and isinstance(valeur, BindParameter)
            and valeur.callable is None
            and valeur.value == email
        ):
            return id(_brute(colonne.table)), valeur
    return None


@dataclass(frozen=True, slots=True)
class _Controle:
    """Exige la condition de portée sur chaque table protégée lue par un SELECT rendu."""

    email: str
    noms: frozenset[str]  # tables protégées, en minuscules (SQLite ignore la casse des noms)
    tables: tuple[object, ...]  # les tables elles-mêmes (sources dérivées inconnues)
    # Paramètres des conditions reconnues : leur valeur finale est vérifiée après compilation.
    gardes: list[BindParameter[object]] = field(default_factory=list)

    def limitees(self, clauses: Iterable[object]) -> frozenset[int]:
        reconnues = [r for r in (_limite_a(t, self.email) for t in _termes(clauses)) if r]
        self.gardes.extend(parametre for _table, parametre in reconnues)
        return frozenset(table for table, _parametre in reconnues)

    def verifier_valeurs(self, compilateur: SQLiteCompiler, parametres: object) -> None:
        """Valeur finale de chaque paramètre de portée : l'e-mail de la personne, rien d'autre.

        construct_params applique, comme l'exécution, les valeurs de .params() recueillies à la
        compilation puis les paramètres d'exécution, par nom de paramètre compilé.
        """
        if parametres is not None and not isinstance(parametres, Mapping):
            raise RequeteRefusee(
                f"requête refusée : {_VALEURS_IMPOSEES} ({_AU_RESULTAT} : plusieurs jeux)"
            )
        donnees = dict(parametres) if parametres else None
        valeurs = compilateur.construct_params(donnees, _check=False)
        for parametre in self.gardes:
            nom = compilateur.bind_names.get(parametre)
            cle = None if nom is None else compilateur.escaped_bind_names.get(nom, nom)
            if cle is None or cle not in valeurs or valeurs[cle] != self.email:
                raise RequeteRefusee(f"requête refusée : {_VALEURS_IMPOSEES} ({_AU_RESULTAT})")
            # Valeur envoyée à SQLite : celle que rend le traitement du type du paramètre.
            traitement = parametre.type._cached_bind_processor(compilateur.dialect)
            if traitement is not None and traitement(valeurs[cle]) != self.email:
                raise RequeteRefusee(
                    "requête refusée : le type de la condition de portée change l'e-mail envoyé"
                )

    def occurrences(
        self, source: object, couvertes: frozenset[int]
    ) -> Iterator[tuple[object, bool]]:
        """(source élémentaire, limitée ?) de chaque table ou alias du FROM, jointures ouvertes."""
        brute = _brute(source)
        if isinstance(brute, FromGrouping):
            yield from self.occurrences(brute.element, couvertes)
        elif isinstance(brute, Join):
            sur = self.limitees([brute.onclause])
            # Jointure externe gauche : le côté gauche garde toutes ses lignes. Jointure complète
            # (full=True laisse isouter à False) : les deux côtés gardent toutes leurs lignes.
            gauche = couvertes if brute.isouter or brute.full else couvertes | sur
            yield from self.occurrences(brute.left, gauche)
            yield from self.occurrences(brute.right, couvertes if brute.full else couvertes | sur)
        else:
            yield brute, id(brute) in couvertes

    def table_lue(self, source: object) -> str | None:
        """Table protégée que la source lit ligne à ligne (table, alias de table), sinon None."""
        if isinstance(source, TableClause):
            nom = str(source.name).lower()
            return nom if nom in self.noms else None
        if isinstance(source, AliasedReturnsRows):
            element = _brute(source.element)
            return None if isinstance(element, SelectBase) else self.table_lue(element)
        if _derivee_de(source, self.tables):
            return "?"  # source inconnue qui dérive d'une table protégée : refusée
        return None  # VALUES, fonction de table : aucune table lue directement

    def verifier_select(self, select: object, froms: object) -> None:
        if not isinstance(select, Select) or not isinstance(froms, list | tuple):
            raise RequeteRefusee(f"requête refusée : SELECT {type(select).__name__} non reconnu")
        couvertes = self.limitees([select.whereclause])
        for source in froms:
            for occurrence, limitee in self.occurrences(source, couvertes):
                nom = self.table_lue(occurrence)
                if nom is not None and not limitee:
                    raise RequeteRefusee(
                        f"requête refusée : la table « {nom} » d'un ModeleProprietaire est lue "
                        "sans la portée de la personne (FROM implicite, colonne sous une fonction, "
                        f"jointure externe, alias) ; {_FORME_ADMISE}"
                    )


class _CorpsDuSelect(Protocol):
    """SQLCompiler._compose_select_body de SQLAlchemy 2.1 (non annoté) : rend FROM, WHERE…"""

    def __call__(self, compilateur: SQLiteCompiler, /, *morceaux: object) -> str: ...


# Méthode de SQLAlchemy sans annotations : son type est posé ici, une fois.
_CORPS_DU_SELECT = cast("_CorpsDuSelect", SQLiteCompiler._compose_select_body)


class _CompilateurDeControle(SQLiteCompiler):
    """Compilateur SQLite qui soumet chaque SELECT rendu, avec ses FROM réels, au contrôle."""

    def __init__(self, dialecte: Dialect, instruction: ClauseElement, controle: _Controle) -> None:
        self.controle_socle = controle
        self.selects_socle = 0
        super().__init__(dialecte, instruction)

    @override
    def _compose_select_body(self, *morceaux: object) -> str:
        """visit_select y passe (text, select, compile_state, inner_columns, froms, …)."""
        self.selects_socle += 1
        self.controle_socle.verifier_select(morceaux[1], morceaux[4])
        return _CORPS_DU_SELECT(self, *morceaux)


def verifier_portee_appliquee(
    instruction: object, dialecte: Dialect, portee: Portee, parametres: object = None
) -> None:
    """Lève RequeteRefusee si un SELECT rendu lit une table protégée sans la portée de la personne.

    `instruction` : l'instruction telle qu'elle sera exécutée, options de portée comprises ;
    `parametres` : ses paramètres d'exécution. La condition de portée doit valoir l'e-mail de
    la personne une fois toutes les valeurs appliquées (.params(), paramètres d'exécution).
    """
    modeles = portee.modeles_filtres()
    if not modeles:
        return
    tables = tuple(table for modele in modeles for table in inspect(modele).tables)
    controle = _Controle(
        email=portee.personne.email,
        noms=frozenset(str(_nom(table)).lower() for table in tables),
        tables=tables,
    )
    if not isinstance(instruction, ClauseElement):
        raise RequeteRefusee(f"requête refusée : instruction {type(instruction).__name__}")
    compilateur = _CompilateurDeControle(dialecte, instruction, controle)
    if isinstance(instruction, SelectBase) and compilateur.selects_socle == 0:
        # Garde-fou : SQLAlchemy n'a pas appelé le crochet (version changée) ; fermé par défaut.
        raise RequeteRefusee("requête refusée : contrôle de la portée inopérant (SQLAlchemy)")
    controle.verifier_valeurs(compilateur, parametres)


def verifier_parametres(parametres: object) -> None:
    """Paramètres d'exécution d'une lecture : seulement ceux que l'ORM passe lui-même.

    get et rafraîchissement (pk_1…), chargement selectin (primary_keys), chargement paresseux
    (paramètre anonyme). Une lecture de l'app porte ses valeurs dans l'instruction : un paramètre
    d'exécution nommé remplacerait la valeur d'un critère de portée (« email_1 »).
    """
    if parametres is None:
        return
    if not isinstance(parametres, Mapping):
        raise RequeteRefusee(
            f"requête refusée : {_VALEURS_IMPOSEES} ({_A_L_EXECUTION} : plusieurs jeux)"
        )
    imposes = sorted(
        str(cle)
        for cle in parametres
        if not isinstance(cle, str) or _PARAMETRES_DE_L_ORM.fullmatch(cle) is None
    )
    if imposes:
        raise RequeteRefusee(
            f"requête refusée : {_VALEURS_IMPOSEES} ({_A_L_EXECUTION} : {', '.join(imposes)})"
        )


# --- Modèles vérifiés au démarrage ---------------------------------------------------------------


def _hors_des_tables(clause: object, admises: frozenset[int]) -> str | None:
    """Ce qu'une condition de jointure ou un tri lit hors des tables de la relation."""
    for element in _elements(clause):
        if isinstance(element, SelectBase):
            return "une sous-requête"
        if _brut(element, {}) is not None:
            return "du SQL brut"
        if (raison := _fonction_refusee(element)) is not None:
            return f"une {raison} hors de la liste admise"
        table = getattr(element, "table", None) if isinstance(element, ColumnClause) else None
        if isinstance(table, FromClause) and id(_brute(table)) not in admises:
            return f"la table « {_nom(_brute(table))} »"
    return None


def _classe_de_la_table(table: object) -> str:
    return next(
        (m.class_.__name__ for m in Modele.registry.mappers if m.local_table is table),
        _nom(table),
    )


def _vise_sa_classe(lien: RelationshipProperty[object]) -> bool:
    """La relation charge la classe cible elle-même : le critère de portée s'y applique."""
    cible = lien.mapper
    return lien.entity is cible and (
        lien.target is cible.local_table or lien.target is cible.persist_selectable
    )


def _defauts_du_lien(lien: RelationshipProperty[object], protegees: Sequence[object]) -> list[str]:
    nom = f"{lien.parent.class_.__name__}.{lien.key}"
    cible, secondaire = lien.mapper, lien.secondary
    defauts: list[str] = []
    if not _vise_sa_classe(lien):
        defauts.append(f"{nom} : la relation vise la classe d'un modèle, jamais un alias")
    if secondaire is not None and _derivee_de(secondaire, protegees):
        classe = _classe_de_la_table(_brute(secondaire))
        defauts.append(
            f"{nom} : secondary « {_nom(secondaire)} » est la table d'un "
            f"ModeleProprietaire, lue sans la portée ; relie par la classe d'association "
            f"(relationship vers {classe}, puis {classe}.<lien>), jamais par secondary"
        )
    elif secondaire is not None and not isinstance(secondaire, Table):
        defauts.append(f"{nom} : secondary est une table d'association simple")
    tables = (*lien.parent.tables, *cible.tables, *(() if secondaire is None else (secondaire,)))
    admises = frozenset(id(_brute(table)) for table in tables)
    for clause in (lien.primaryjoin, lien.secondaryjoin, *(lien.order_by or ())):
        if clause is not None and (hors := _hors_des_tables(clause, admises)) is not None:
            defauts.append(f"{nom} : primaryjoin, secondaryjoin ou order_by lit {hors}")
    return defauts


def _defauts_du_modele(mapper: Mapper[object], protegees: Sequence[object]) -> list[str]:
    classe = mapper.class_
    nom = classe.__name__
    defauts: list[str] = []
    if not issubclass(classe, ModeleProprietaire | ModeleCommun):
        defauts.append(f"{nom} : un modèle hérite de ModeleProprietaire ou de ModeleCommun")
    elif not issubclass(classe, ModeleProprietaire) and any(
        _derivee_de(table, protegees) for table in mapper.tables
    ):
        defauts.append(f"{nom} : reprend la table d'un ModeleProprietaire sans sa portée")
    defauts += [
        f"{nom}.{propriete.key} : colonne calculée ou prise à une autre table "
        "(column_property, query_expression) ; la portée ne s'y applique pas"
        for propriete in mapper.column_attrs
        if not all(_colonne_du_modele(colonne, mapper) for colonne in propriete.columns)
    ]
    return defauts + _defauts_des_types(mapper)


# Colonne qui dit à qui est un objet : le String du socle, tel quel (base.py). Un type maison
# (bind_processor, process_bind_param) changerait l'e-mail après les contrôles de la portée.
_LONGUEUR_D_E_MAIL = 254
_MODULES_DE_TYPES = ("sqlalchemy", "socle")


def _type_admis(classe: type) -> bool:
    """Classe de type définie par sqlalchemy ou par le socle, et rangée dans son module."""
    module = classe.__module__
    return (
        any(module == racine or module.startswith(f"{racine}.") for racine in _MODULES_DE_TYPES)
        and getattr(sys.modules.get(module), classe.__qualname__, None) is classe
    )


def _defauts_des_fichiers(mapper: Mapper[object]) -> list[str]:
    """Colonnes binaires : seulement colonne_fichier() (différée, jamais chargée avec l'objet)."""
    nom = mapper.class_.__name__
    defauts: list[str] = []
    for propriete in mapper.column_attrs:
        types = [getattr(colonne, "type", None) for colonne in propriete.columns]
        if any(isinstance(t, TypeFichier) for t in types):
            if not (propriete.deferred and propriete.raiseload):
                defauts.append(
                    f"{nom}.{propriete.key} : fichier chargé avec l'objet ; {FORME_COLONNE_FICHIER}"
                )
        elif any(isinstance(t, LargeBinary | PickleType) for t in types):
            defauts.append(
                f"{nom}.{propriete.key} : colonne binaire ; un fichier envoyé se garde dans "
                f"{FORME_COLONNE_FICHIER}"
            )
    return defauts


def _defauts_des_types(mapper: Mapper[object]) -> list[str]:
    """Types des colonnes : ceux de sqlalchemy ou du socle ; proprietaire et cree_par en
    String(254) exactement ; fichiers par colonne_fichier()."""
    nom = mapper.class_.__name__
    defauts = [
        f"{nom}.{colonne.key} : type {type(colonne.type).__name__} défini hors de sqlalchemy et "
        "du socle ; une colonne prend un type de sqlalchemy (String, Integer, Numeric…)"
        for colonne in mapper.columns
        if not _type_admis(type(colonne.type))
    ]
    defauts += _defauts_des_fichiers(mapper)
    identite = "proprietaire" if issubclass(mapper.class_, ModeleProprietaire) else "cree_par"
    colonne = mapper.columns.get(identite)
    if colonne is not None and (
        type(colonne.type) is not String
        or getattr(colonne.type, "length", None) != _LONGUEUR_D_E_MAIL
    ):
        defauts.append(
            f"{nom}.{identite} : la colonne d'identité garde le type du socle "
            f"(String({_LONGUEUR_D_E_MAIL})), sans le redéfinir"
        )
    return defauts


def _colonne_du_modele(colonne: object, mapper: Mapper[object]) -> bool:
    return isinstance(colonne, Column) and any(colonne.table is t for t in mapper.tables)


def defauts_des_modeles() -> list[str]:
    """Modèles et relations qui liraient une table protégée hors de la portée (au démarrage)."""
    Modele.registry.configure()
    protegees = _tables_protegees()
    defauts: list[str] = []
    for mapper in Modele.registry.mappers:
        defauts += _defauts_du_modele(mapper, protegees)
        for lien in mapper.relationships:
            defauts += _defauts_du_lien(lien, protegees)
    return defauts


# Pièces des modèles déjà vérifiés (voir _pieces_des_modeles) : gardées pour que leurs id() ne
# soient pas réutilisés. Un modèle déclaré, une colonne ou une relation ajoutée ou changée après le
# démarrage : les modèles sont revérifiés à la lecture suivante.
_MODELES_VERIFIES: list[tuple[tuple[int, ...], tuple[object, ...]]] = []


def _pieces_des_modeles() -> tuple[object, ...]:
    """Ce que juge defauts_des_modeles, objet par objet : modèles, tables, colonnes, relations."""
    Modele.registry.configure()
    pieces: list[object] = []
    for mapper in sorted(Modele.registry.mappers, key=id):
        pieces += [mapper, mapper.class_, mapper.local_table, mapper.persist_selectable]
        for propriete in mapper.attrs:
            pieces.append(propriete)
            if isinstance(propriete, RelationshipProperty):
                pieces += [
                    propriete.entity,
                    propriete.target,
                    propriete.secondary,
                    propriete.primaryjoin,
                    propriete.secondaryjoin,
                    *(propriete.order_by or ()),
                ]
            else:
                colonnes = getattr(propriete, "columns", ())
                pieces += [*colonnes, *(getattr(colonne, "type", None) for colonne in colonnes)]
    return tuple(pieces)


def verifier_les_modeles() -> None:
    """Vérifie les modèles (defauts_des_modeles) dès que l'un d'eux a changé depuis la fois d'avant.

    L'empreinte porte sur l'identité de chaque modèle, table, colonne et relation (cible,
    secondary, jointures, tri), et non sur leur nombre : une relation ajoutée à un modèle déjà
    vérifié est revue.
    """
    pieces = _pieces_des_modeles()
    empreinte = tuple(id(piece) for piece in pieces)
    if _MODELES_VERIFIES and _MODELES_VERIFIES[0][0] == empreinte:
        return
    if defauts := defauts_des_modeles():
        raise RequeteRefusee("requête refusée, modèles refusés : " + " ; ".join(defauts))
    _MODELES_VERIFIES[:] = [(empreinte, pieces)]


def _rafraichissement_filtre(
    instruction: object, mappers: Iterable[Mapper[object]], portee: Portee
) -> Select[tuple[object]]:
    """Rafraîchissement d'un objet (attribut expiré, refresh) : condition de portée explicite.

    SQLAlchemy n'applique pas with_loader_criteria quand il relit un objet par son identifiant :
    la ligne d'autrui serait lue. La condition est donc posée ici ; sans ligne visible, l'objet
    passe pour supprimé (ObjectDeletedError).
    """
    if not isinstance(instruction, Select):
        raise RequeteRefusee(f"requête refusée : rafraîchissement {type(instruction).__name__}")
    conditions = portee.conditions(mappers)
    return instruction.where(*conditions) if conditions else instruction


class SessionProtegee(Session):
    """Session d'une requête HTTP : portée de la personne sur chaque lecture et chaque écriture."""

    def __init__(self, moteur: Engine, personne: Personne) -> None:
        if not issubclass(moteur.dialect.statement_compiler, SQLiteCompiler):
            raise RuntimeError("la session protégée ne connaît que SQLite (moteur du socle)")
        super().__init__(moteur)
        portee = Portee(personne)
        dialecte = moteur.dialect
        self._portee_socle = portee

        def avant_execution(etat: ORMExecuteState) -> None:
            verifier_les_modeles()
            verifier_instruction(etat.statement)
            if not etat.is_select:
                raise RequeteRefusee(
                    "requête refusée : écriture en bloc (insert, update, delete) ; "
                    "passe par le dépôt (ajouter, obtenir_pour_modifier, supprimer)"
                )
            # Chargements de liens et de colonnes : émis par l'ORM lui-même, depuis une requête
            # déjà vérifiée (options comprises) et des relations vérifiées au démarrage. La
            # vérification du résultat (verifier_portee_appliquee) vaut pour eux aussi.
            verifier_parametres(etat.parameters)
            if not (etat.is_relationship_load or etat.is_column_load):
                verifier_sources(etat.statement)
            options = portee.options()
            if options:
                etat.statement = etat.statement.options(*options)
            if etat.is_column_load:
                etat.statement = _rafraichissement_filtre(etat.statement, etat.all_mappers, portee)
            verifier_portee_appliquee(etat.statement, dialecte, portee, etat.parameters)

        lectures = _Lectures()
        self._lectures_socle = lectures

        def avant_flush(session: Session, _contexte: object, _objets: object) -> None:
            verifier_ecritures(session, portee)
            verifier_recopies(session, portee, lectures)

        def objet_lu(_session: Session, objet: object) -> None:
            refuser_fichiers_charges(objet)
            lectures.retenir_lu(objet)

        event.listen(self, "do_orm_execute", avant_execution)
        event.listen(self, "before_flush", avant_flush)
        event.listen(self, "loaded_as_persistent", objet_lu)

    @property
    def personne(self) -> Personne:
        return self._portee_socle.personne

    def retenir_fichier_lu(self, fichier: Fichier, source: str) -> None:
        """Fichier d'un objet privé lu par Depot.fichier (source : « Modele.champ ») : un objet
        commun écrit dans la même requête ne garde plus aucun fichier."""
        self._lectures_socle.retenir_fichier(fichier, source, lu=True)

    def retenir_agregation[*T](
        self, requete: Select[*T], lignes: Sequence[Sequence[object]]
    ) -> None:
        """Lignes rendues par Depot.agreger : des valeurs, pas des objets (loaded_as_persistent
        ne les voit pas). Chaque texte d'une colonne de texte d'un ModeleProprietaire compte comme
        lu : un objet commun écrit ensuite ne le reprend pas et ne garde aucun fichier calculé.
        Une synthèse par mois, par nombre ou par colonne d'un objet commun ne retient rien."""
        sources = [source_de_texte_prive(colonne) for colonne in requete.selected_columns]
        for ligne in lignes:
            for source, valeur in zip(sources, ligne, strict=True):
                if source is None:
                    continue
                nom, proprietaire = source
                for texte in _textes_de_valeur(valeur):
                    self._lectures_socle.retenir_valeur(nom, texte, proprietaire=proprietaire)

    @override
    def connection(self, *args: object, **kwargs: object) -> NoReturn:
        raise RequeteRefusee("connexion brute refusée : passe par le dépôt")

    @override
    def bulk_save_objects(self, *args: object, **kwargs: object) -> NoReturn:
        raise RequeteRefusee("écriture en bloc refusée : passe par le dépôt")

    @override
    def bulk_insert_mappings(self, *args: object, **kwargs: object) -> NoReturn:
        raise RequeteRefusee("écriture en bloc refusée : passe par le dépôt")

    @override
    def bulk_update_mappings(self, *args: object, **kwargs: object) -> NoReturn:
        raise RequeteRefusee("écriture en bloc refusée : passe par le dépôt")


def roles_des_regles() -> frozenset[str]:
    """Rôles cités par voir_tout et ecrire_commun : chacun doit être déclaré (ou « admin »)."""
    return frozenset(
        role for regles in _regles.values() for role in regles.voir_tout | regles.ecrire_commun
    )


figer(__name__)
