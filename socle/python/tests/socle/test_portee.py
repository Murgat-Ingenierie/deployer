"""Portée de la session de requête : chaque lecture et chaque écriture, même hors du dépôt.

La session que le socle donne à chaque requête (socle.portee.SessionProtegee) ajoute à toute
lecture le filtre de la personne (select, get, rafraîchissement, liens entre objets chargés de
toutes les façons, any et has) et contrôle au flush chaque écriture (propriétaire immuable, objets
d'autrui, modèles communs). La table d'un ModeleProprietaire ne se lit qu'à travers son modèle :
colonne ou table nue, alias, FROM implicite (colonne sous une fonction), jointure externe complète
et relation par sa table (secondary) sont refusés. Chacun des deux contrôles est aussi essayé
seul : celui de l'entrée (verifier_sources) refuse ces formes, celui du résultat
(verifier_portee_appliquee) n'admet qu'une lecture réellement filtrée. Vérifié sur les modèles de
l'app avec donnees(10), pour autre@exemple.fr et essai@exemple.fr.
"""

import importlib
import multiprocessing
import sys
import types
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from enum import StrEnum
from functools import partial
from multiprocessing.queues import Queue
from typing import ClassVar, override

from fastapi import FastAPI
from sqlalchemy import (
    JSON,
    Column,
    ColumnElement,
    Dialect,
    Engine,
    ForeignKey,
    Integer,
    MetaData,
    Select,
    String,
    Table,
    case,
    create_engine,
    delete,
    func,
    literal,
    literal_column,
    select,
    text,
    true,
    type_coerce,
    union,
)
from sqlalchemy import inspect as inspect_objet
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import (
    InstrumentedAttribute,
    Mapped,
    RelationshipProperty,
    Session,
    joinedload,
    mapped_column,
    relationship,
    selectinload,
    subqueryload,
)
from sqlalchemy.orm.exc import ObjectDeletedError
from sqlalchemy.sql import Executable

from socle.base import Modele, ModeleCommun, ModeleProprietaire
from socle.erreurs import Introuvable
from socle.identite import Interdit, Personne
from socle.objets import Depot
from socle.portee import (
    Portee,
    Regles,
    RequeteRefusee,
    SessionProtegee,
    enregistrer,
    refus_d_ecrire_commun,
    relever_valeurs_du_code,
    roles_des_regles,
    verifier_instruction,
    verifier_portee_appliquee,
    verifier_sources,
)
from tests.socle.parcours import (
    EMAIL_ADMIN,
    EMAIL_AUTRE,
    EMAIL_ESSAI,
    Remplir,
    contexte_socle,
    modeles_proprietaires,
)


def _personne(email: str) -> Personne:
    return Personne(email=email, roles_app=frozenset(), admin=False, _bruts=frozenset())


def _classes() -> list[type[Modele]]:
    return sorted((m.class_ for m in Modele.registry.mappers), key=lambda c: c.__name__)


def _d_essai(objet: object) -> bool:
    return isinstance(objet, ModeleProprietaire) and objet.proprietaire == EMAIL_ESSAI


def _lies(objet: object, cle: str) -> Iterator[object]:
    valeur = getattr(objet, cle)
    if isinstance(valeur, dict):
        yield from valeur.values()
    elif isinstance(valeur, list | set | tuple):
        yield from valeur
    elif valeur is not None:
        yield valeur


def _fuites_par_les_liens(session: Session, classe: type[Modele]) -> list[str]:
    fuites: list[str] = []
    for lien in inspect_objet(classe).relationships:
        attribut = getattr(classe, lien.key)
        requetes = {
            "selectinload": select(classe).options(selectinload(attribut)),
            "joinedload": select(classe).options(joinedload(attribut)),
            "subqueryload": select(classe).options(subqueryload(attribut)),
        }
        for chargement, requete in requetes.items():
            for objet in session.scalars(requete).unique():
                if any(_d_essai(lie) for lie in _lies(objet, lien.key)):
                    fuites.append(f"{classe.__name__}.{lien.key} ({chargement})")
        if lien.lazy == "select":
            session.expunge_all()
            for objet in session.scalars(select(classe)):
                if any(_d_essai(lie) for lie in _lies(objet, lien.key)):
                    fuites.append(f"{classe.__name__}.{lien.key} (chargement à la demande)")
    return fuites


def _identites_d_essai(moteur: Engine) -> list[tuple[type[Modele], tuple[object, ...]]]:
    with Session(moteur) as brute:
        return [
            (classe, tuple(inspect_objet(objet).identity or ()))
            for classe in modeles_proprietaires()
            for objet in brute.scalars(select(classe).where(classe.proprietaire == EMAIL_ESSAI))
        ]


def _rafraichi(session: Session, objet: ModeleProprietaire) -> bool:
    """L'objet d'essai, glissé dans la session d'autre puis expiré, s'y relit-il ?"""
    session.add(objet)
    session.expire(objet)
    try:
        relu = objet.proprietaire
    except ObjectDeletedError:
        relu = None
    session.expunge(objet)
    return relu is not None


def _objets_d_essai(moteur: Engine) -> list[ModeleProprietaire]:
    with Session(moteur) as brute:
        return [
            objet
            for classe in modeles_proprietaires()
            for objet in brute.scalars(select(classe).where(classe.proprietaire == EMAIL_ESSAI))
        ]


def test_autre_ne_lit_aucun_objet_d_essai(app_essai: FastAPI, donnees: Remplir) -> None:
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    identites = _identites_d_essai(lecture)
    fuites: list[str] = []
    with SessionProtegee(lecture, _personne(EMAIL_AUTRE)) as session:
        for classe in _classes():
            if any(_d_essai(objet) for objet in session.scalars(select(classe))):
                fuites.append(f"select({classe.__name__})")
            fuites += _fuites_par_les_liens(session, classe)
        session.expunge_all()
        fuites += [
            f"get({classe.__name__}, {ident})"
            for classe, ident in identites
            if session.get(classe, ident) is not None
        ]
        session.expunge_all()
        fuites += [
            f"rafraîchissement de {type(objet).__name__} n°{objet.id}"
            for objet in _objets_d_essai(lecture)
            if _rafraichi(session, objet)
        ]
    assert not fuites, "Objets d'essai lus par la session d'autre :\n" + "\n".join(fuites)


def _brute_acceptee(session: Session, nom: str, action: Callable[[], object]) -> str | None:
    """Nom de la requête brute si la session ne la refuse pas (RequeteRefusee) avant la base.

    Une erreur de la base (requête exécutée, puis refusée par SQLite) compte comme acceptée :
    le défaut se constate par un assert, jamais par l'exception elle-même.
    """
    try:
        action()
    except RequeteRefusee:
        return None
    except SQLAlchemyError as erreur:
        session.rollback()
        return f"{nom} : exécutée ({type(erreur).__name__})"
    return f"{nom} : exécutée"


def test_requetes_brutes_refusees(app_essai: FastAPI) -> None:
    lecture = contexte_socle(app_essai).moteurs.lecture
    with SessionProtegee(lecture, _personne(EMAIL_AUTRE)) as session:
        brutes: dict[str, Callable[[], object]] = {
            "text()": partial(session.execute, text("SELECT 1")),
            "literal_column()": partial(session.execute, select(literal_column("proprietaire"))),
            "connection()": session.connection,
        }
        for classe in modeles_proprietaires():
            nom = classe.__name__
            brutes[f"{nom} : where(text())"] = partial(
                session.execute, select(classe).where(text("1 = 1"))
            )
            brutes[f"{nom} : delete()"] = partial(session.execute, delete(classe))
            # Morceaux rendus tels quels, hors de l'arbre de l'instruction.
            brutes[f"{nom} : suffix_with()"] = partial(
                session.execute, select(classe).suffix_with("LIMIT 1")
            )
            brutes[f"{nom} : prefix_with()"] = partial(
                session.execute, select(classe).prefix_with("DISTINCT")
            )
            brutes[f"{nom} : with_hint()"] = partial(
                session.execute, select(classe).with_hint(classe, "INDEXED BY x")
            )
        acceptees = [
            constat
            for nom, action in brutes.items()
            if (constat := _brute_acceptee(session, nom, action)) is not None
        ]
    assert not acceptees, "Requêtes brutes acceptées par la session :\n" + "\n".join(acceptees)


# Noms que SQLAlchemy donne aux paramètres des conditions de portée (critère de chargement :
# « email_1 » ; condition du dépôt ou du rafraîchissement : « proprietaire_1 »).
VALEURS_DE_PORTEE_REMPLACEES = {
    f"{nom}_{rang}": EMAIL_ESSAI for nom in ("email", "proprietaire") for rang in range(1, 4)
}


def _comptes_hors_portee(classe: type[ModeleProprietaire]) -> dict[str, Select[int]]:
    """Comptes des lignes du modèle par des formes qui contournent l'entité de l'ORM.

    Chacun ne doit rendre, s'il est admis, que le nombre d'objets de la personne.
    """
    table = inspect_objet(classe).local_table
    alias = table.alias()
    une_ligne = select(literal(1)).subquery()
    return {
        "jointure complète, ON sur la table": select(func.count(table.c.id))
        .select_from(table)
        .join(une_ligne, table.c.proprietaire == EMAIL_AUTRE, full=True),
        "table nue (__table__, metadata.tables)": select(func.count()).select_from(table),
        "alias de la table": select(func.count()).select_from(alias),
        "colonne d'un alias": select(func.count(alias.c.id)),
        "colonne sous une fonction (FROM implicite)": select(func.count()).where(
            func.coalesce(classe.id, 0) > 0
        ),
        "2e entité d'une expression": select(func.count(func.coalesce(literal(0), classe.id))),
        "jointure externe complète": select(func.count(classe.id))
        .select_from(une_ligne)
        .join(classe, true(), full=True),
        "sous-requête scalaire sous une fonction": select(
            select(func.count(func.coalesce(classe.id, 0))).scalar_subquery()
        ),
        "union en sous-requête": select(func.count()).select_from(
            union(
                select(func.coalesce(classe.id, 0)), select(func.coalesce(classe.id, 0))
            ).subquery()
        ),
    }


def _lectures_nues(classe: type[ModeleProprietaire]) -> dict[str, Executable]:
    """Lectures de la table du modèle hors de l'ORM : la portée ne s'y appliquerait pas."""
    colonne = inspect_objet(classe).columns["proprietaire"]
    alias = inspect_objet(classe).local_table.alias()
    return {
        **_comptes_hors_portee(classe),
        "colonne nue (.property.columns)": select(func.count()).where(colonne.is_not(None)),
        "colonne d'un alias dans WHERE": select(func.count()).where(
            alias.c.proprietaire.is_not(None)
        ),
        "colonne nue en sous-requête": select(func.count()).where(
            select(colonne).limit(1).scalar_subquery().is_not(None)
        ),
    }


def _chargements_nus(classe: type[ModeleProprietaire]) -> dict[str, Executable]:
    """Critère d'une option de chargement (Modele.lien.and_(…)) qui lit une colonne nue de la
    table du modèle : parcouru comme le reste de l'instruction."""
    colonne = inspect_objet(classe).columns["proprietaire"]
    return {
        f"selectinload({classe.__name__}.{lien.key}.and_(colonne nue))": select(classe).options(
            selectinload(getattr(classe, lien.key).and_(colonne.is_not(None)))
        )
        for lien in inspect_objet(classe).relationships
    }


def _lectures_admises(classe: type[ModeleProprietaire]) -> dict[str, Executable]:
    """Lectures à travers le modèle : filtrées, donc admises."""
    colonne = inspect_objet(classe).columns["proprietaire"]
    return {
        "entité": select(func.count()).select_from(classe),
        "colonne sous une fonction, modèle en FROM": select(func.count(classe.id)).select_from(
            classe
        ),
        "colonne du modèle": select(classe.id),
        "sous-requête de l'entité": select(func.count()).select_from(select(classe).subquery()),
        "colonne nue sur l'entité lue (get)": select(classe).where(colonne.is_not(None)).limit(1),
    }


def _refus(session: Session, requete: Executable) -> str | None:
    try:
        session.execute(requete)
    except RequeteRefusee as refus:
        return str(refus)
    return None


def test_tables_nues_refusees(app_essai: FastAPI, donnees: Remplir) -> None:
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    with SessionProtegee(lecture, _personne(EMAIL_AUTRE)) as session:
        acceptees = [
            f"{classe.__name__} : {nom}"
            for classe in modeles_proprietaires()
            for nom, requete in _lectures_nues(classe).items()
            if _refus(session, requete) is None
        ]
        refusees = [
            f"{classe.__name__} : {nom} ({refus})"
            for classe in modeles_proprietaires()
            for nom, requete in _lectures_admises(classe).items()
            if (refus := _refus(session, requete)) is not None
        ]
    assert not acceptees, "Lectures hors du modèle acceptées :\n" + "\n".join(acceptees)
    assert not refusees, "Lectures par le modèle refusées :\n" + "\n".join(refusees)


def test_sources_verifiees_sur_l_entree() -> None:
    """Contrôle de l'entrée seul (verifier_sources) : chaque lecture nue est refusée."""
    importlib.import_module("app.modeles")
    acceptees = [
        f"{classe.__name__} : {nom}"
        for classe in modeles_proprietaires()
        for nom, requete in {**_lectures_nues(classe), **_chargements_nus(classe)}.items()
        if _refus_a_l_entree(requete) is None
    ]
    refusees = [
        f"{classe.__name__} : {nom} ({refus})"
        for classe in modeles_proprietaires()
        for nom, requete in _lectures_admises(classe).items()
        if (refus := _refus_a_l_entree(requete)) is not None
    ]
    assert not acceptees, "Lectures nues admises par verifier_sources :\n" + "\n".join(acceptees)
    assert not refusees, "Lectures par le modèle refusées :\n" + "\n".join(refusees)


def _refus_a_l_entree(requete: Executable) -> str | None:
    try:
        verifier_sources(requete)
    except RequeteRefusee as refus:
        return str(refus)
    return None


def _vus_par_le_resultat(moteur: Engine, portee: Portee, requete: Select[int]) -> int | None:
    """Compte que rend la requête si le contrôle du résultat l'admet, None s'il la refuse."""
    finale = requete.options(*portee.options())
    try:
        verifier_portee_appliquee(finale, moteur.dialect, portee)
    except RequeteRefusee:
        return None
    with Session(moteur) as brute:
        return brute.scalar(finale)


type _Remplacee = tuple[Select[str], dict[str, str] | None]


def _proprietaires_remplaces(classe: type[ModeleProprietaire]) -> dict[str, _Remplacee]:
    """Propriétaires lus avec la valeur du critère de portée remplacée (.params(), exécution).

    Les comptes ne suffisent pas : deux personnes peuvent avoir autant d'objets l'une que l'autre.
    """
    proprietaires = select(classe.proprietaire)
    sous_requete = select(classe).params(VALEURS_DE_PORTEE_REMPLACEES).subquery()
    cte = select(classe).params(VALEURS_DE_PORTEE_REMPLACEES).cte()
    return {
        ".params()": (proprietaires.params(VALEURS_DE_PORTEE_REMPLACEES), None),
        "paramètres d'exécution": (proprietaires, VALEURS_DE_PORTEE_REMPLACEES),
        ".params() dans une sous-requête": (select(sous_requete.c.proprietaire), None),
        ".params() dans une CTE": (select(cte.c.proprietaire), None),
    }


def _proprietaires_vus(moteur: Engine, portee: Portee, remplacee: _Remplacee) -> set[str]:
    """Propriétaires que rend la lecture si le contrôle du résultat l'admet (vide s'il refuse)."""
    requete, parametres = remplacee
    finale = requete.options(*portee.options())
    try:
        verifier_portee_appliquee(finale, moteur.dialect, portee, parametres)
    except RequeteRefusee:
        return set()
    with Session(moteur) as brute:
        return set(brute.scalars(finale, parametres).all())


def test_portee_verifiee_sur_le_resultat(app_essai: FastAPI, donnees: Remplir) -> None:
    """Contrôle du résultat seul (verifier_portee_appliquee) : ce qu'il admet est filtré.

    L'instruction finale (critères de portée compris) est celle qu'exécute la session ; admise,
    elle ne compte que les objets de la personne, quelle que soit sa forme.
    """
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    portee = Portee(_personne(EMAIL_AUTRE))
    fuites: list[str] = []
    for classe in modeles_proprietaires():
        with Session(lecture) as brute:
            siens = brute.scalar(select(func.count()).where(classe.proprietaire == EMAIL_AUTRE))
        for nom, requete in _comptes_hors_portee(classe).items():
            vus = _vus_par_le_resultat(lecture, portee, requete)
            if vus is not None and vus != siens:
                fuites.append(f"{classe.__name__} : {nom} admis, {vus} lignes au lieu de {siens}")
        for nom, remplacee in _proprietaires_remplaces(classe).items():
            if autrui := _proprietaires_vus(lecture, portee, remplacee) - {EMAIL_AUTRE}:
                fuites.append(f"{classe.__name__} : valeur de portée remplacée ({nom}) : {autrui}")
        for nom, admise in _lectures_admises(classe).items():
            finale = admise.options(*portee.options())
            try:
                verifier_portee_appliquee(finale, lecture.dialect, portee)
            except RequeteRefusee as refus:
                fuites.append(f"{classe.__name__} : {nom} refusée ({refus})")
    assert not fuites, "Contrôle du résultat en défaut :\n" + "\n".join(fuites)


@dataclass(frozen=True, slots=True)
class _Remplacement:
    """Lecture dont la valeur du critère de portée est remplacée, et la couche qui la refuse."""

    lire: Callable[[], set[str]]
    couche: str  # fin du message de RequeteRefusee : « (à l'entrée) », « (à l'exécution : … »


def _remplacements(session: Session, classe: type[ModeleProprietaire]) -> dict[str, _Remplacement]:
    """Propriétaires lus quand la valeur du critère de portée est remplacée à l'exécution.

    .params() est refusé à l'entrée de la session, un paramètre d'exécution nommé à l'exécution ;
    le contrôle du résultat, troisième couche, ne doit refuser ni l'un ni l'autre le premier.
    """
    valeurs = VALEURS_DE_PORTEE_REMPLACEES
    entree, execution = "(à l'entrée)", "(à l'exécution : "
    return {
        "scalars(select(Modele.proprietaire), {...})": _Remplacement(
            lambda: set(session.scalars(select(classe.proprietaire), valeurs).all()), execution
        ),
        "scalars(select(Modele), {...})": _Remplacement(
            lambda: {o.proprietaire for o in session.scalars(select(classe), valeurs).all()},
            execution,
        ),
        "scalars(select(Modele).params(...))": _Remplacement(
            lambda: {o.proprietaire for o in session.scalars(select(classe).params(valeurs)).all()},
            entree,
        ),
        "query(Modele).params(...)": _Remplacement(
            lambda: {o.proprietaire for o in session.query(classe).params(valeurs).all()}, entree
        ),
    }


def _lire_remplace(remplacement: _Remplacement) -> tuple[set[str], str | None]:
    """(propriétaires lus, message du refus) : rien de lu quand la lecture est refusée."""
    try:
        return remplacement.lire(), None
    except RequeteRefusee as refus:
        return set(), str(refus)


def test_valeur_de_portee_jamais_remplacee(app_essai: FastAPI, donnees: Remplir) -> None:
    """.params() et paramètres d'exécution : la condition de portée garde l'e-mail de la personne.

    Chaque forme est refusée (RequeteRefusee) par sa propre couche (l'entrée pour
    .params(), l'exécution pour un paramètre nommé), et ne rend en aucun cas les objets d'autrui.
    """
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    fuites: list[str] = []
    hors_entree: list[str] = []
    hors_execution: list[str] = []
    for classe in modeles_proprietaires():
        with SessionProtegee(lecture, _personne(EMAIL_AUTRE)) as session:
            for nom, remplacement in _remplacements(session, classe).items():
                lus, refus = _lire_remplace(remplacement)
                if refus is None or remplacement.couche not in refus:
                    ailleurs = hors_entree if "entrée" in remplacement.couche else hors_execution
                    ailleurs.append(f"{classe.__name__} : {nom} -> {refus or 'admis'}")
                if autrui := lus - {EMAIL_AUTRE}:
                    fuites.append(f"{classe.__name__} : {nom} rend les objets de {sorted(autrui)}")
    assert not fuites, "Valeur du critère de portée remplacée :\n" + "\n".join(fuites)
    assert not hors_entree, ".params() refusé ailleurs qu'à l'entrée de la session :\n" + (
        "\n".join(hors_entree)
    )
    assert not hors_execution, "Paramètres d'exécution refusés ailleurs qu'à l'exécution :\n" + (
        "\n".join(hors_execution)
    )


def _sondes(colonne: InstrumentedAttribute[str]) -> dict[str, ColumnElement[bool]]:
    """Conditions qui lèveraient une erreur sur la ligne lue selon son texte (oracle par erreur).

    SQLite peut évaluer une condition sur une ligne que la portée écarte ensuite : l'erreur
    révélerait le texte d'autrui, caractère par caractère (ou l'existence de ses lignes, pour une
    valeur fixe qui lève dès qu'une ligne est lue).
    """
    present = func.instr(colonne, "a") > 0
    trop_long = "_" * 50_001  # SQLite : « LIKE or GLOB pattern too complex »
    return {
        "json() selon le texte": case((present, func.json("x")), else_="1") == "1",
        "abs(-2^63) selon le texte": case((present, func.abs(-(2**63))), else_=0) == 0,
        "replace()": func.replace(colonne, "a", "b") == "x",
        "printf()": func.printf("%s", colonne) == "x",
        "LIKE … ESCAPE de deux caractères": colonne.like("%a%", escape="ab"),
        "texte lu comme du JSON": type_coerce(colonne, JSON)["a"].as_string() == "x",
        "REGEXP au motif lu dans la ligne": colonne.regexp_match(colonne),
        "MATCH hors table plein texte": colonne.match("x"),
        "opérateur écrit à la main": colonne.op("->>")("a") == "x",
        "LIKE au motif choisi selon le texte": colonne.like(case((present, trop_long), else_="%")),
        "contains() au motif choisi selon le texte": colonne.contains(
            case((present, trop_long), else_="x")
        ),
        "LIKE au motif lu dans la ligne": colonne.like(colonne),
        "LIKE au motif fixe de plus de 50 000 octets": colonne.like(trop_long),
    }


# Table d'essai hors des modèles de l'app (sa propre MetaData) : les sondes JSON valent pour
# toute app, avec ou sans colonne JSON. Contrôlées à l'entrée seulement (verifier_instruction).
_ESSAI_JSON = Table(
    "socle_essai_json",
    MetaData(),
    Column("id", Integer, primary_key=True),
    Column("texte", String(200)),
    Column("donnees", JSON),
)


type _Texte = ColumnElement[str] | InstrumentedAttribute[str]
type _Json = ColumnElement[object] | InstrumentedAttribute[object]


def _sondes_json(texte: _Texte, donnees: _Json) -> dict[str, ColumnElement[bool]]:
    """Lectures JSON qui lèvent selon la ligne (clé mal formée choisie par case) ou toujours."""
    present = func.instr(texte, "a") > 0
    return {
        "clé JSON à guillemet choisie selon le texte": case(
            (present, donnees['a"x'].as_string()), else_="1"
        )
        == "1",
        "indice JSON négatif": donnees[-1].as_string() == "x",
        "chemin JSON à barre oblique inverse": donnees[("a", "b\\c")].as_string() == "x",
        "lecture JSON enchaînée sur un texte": type_coerce(texte, JSON)["a"]["b"].as_string()
        == "x",
    }


def _sondes_json_acceptees() -> list[str]:
    acceptees: list[str] = []
    table = _ESSAI_JSON
    for nom, sonde in _sondes_json(table.c.texte, table.c.donnees).items():
        try:
            verifier_instruction(select(table.c.id).where(sonde))
        except RequeteRefusee:
            continue
        acceptees.append(f"socle_essai_json : {nom}")
    return acceptees


def _colonnes_textes(classe: type[ModeleProprietaire]) -> list[InstrumentedAttribute[str]]:
    return [
        getattr(classe, attribut.key)
        for attribut in inspect_objet(classe).column_attrs
        if attribut.key != "proprietaire"
        and all(getattr(c.type, "python_type", None) is str for c in attribut.columns)
    ]


def _colonnes_json(classe: type[ModeleProprietaire]) -> list[InstrumentedAttribute[object]]:
    return [
        getattr(classe, attribut.key)
        for attribut in inspect_objet(classe).column_attrs
        if all(isinstance(c.type, JSON) for c in attribut.columns)
    ]


def _sondes_acceptees(session: Session, classe: type[ModeleProprietaire]) -> list[str]:
    acceptees: list[str] = []
    textes = _colonnes_textes(classe)[:1]
    sondes = {f"{c.key} : {nom}": sonde for c in textes for nom, sonde in _sondes(c).items()}
    for texte in textes:
        for donnees in _colonnes_json(classe):
            sondes |= {
                f"{donnees.key} : {nom}": sonde
                for nom, sonde in _sondes_json(texte, donnees).items()
            }
    for nom, sonde in sondes.items():
        requete = select(classe).where(classe.proprietaire.is_not(None)).where(sonde)
        nom_complet = f"{classe.__name__}.{nom}"
        constat = _brute_acceptee(session, nom_complet, partial(session.execute, requete))
        if constat is not None:
            acceptees.append(constat)
    return acceptees


def test_aucune_fonction_qui_echoue_selon_la_ligne(app_essai: FastAPI, donnees: Remplir) -> None:
    """Une fonction SQL qui peut lever selon la ligne est refusée avant la base (RequeteRefusee)."""
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    with SessionProtegee(lecture, _personne(EMAIL_AUTRE)) as session:
        acceptees = [a for c in modeles_proprietaires() for a in _sondes_acceptees(session, c)]
    acceptees += _sondes_json_acceptees()
    assert not acceptees, (
        "Fonctions SQL qui peuvent échouer selon la ligne, admises :\n" + "\n".join(acceptees)
    )


def _formes_courantes(classe: type[ModeleProprietaire]) -> dict[str, Executable]:
    """Lectures de bonne foi qui ne lèvent jamais selon la ligne : la session les admet."""
    texte = _colonnes_textes(classe)[0]
    debut = datetime.combine(date(2026, 1, 1), time(), UTC)
    conditions: dict[str, ColumnElement[bool]] = {
        "func.now()": classe.cree_le < func.now(),
        "func.current_timestamp()": classe.cree_le <= func.current_timestamp(),
        "func.current_date()": func.date(classe.cree_le) <= func.current_date(),
        "func.current_time()": func.current_time().is_not(None),
        "func.concat()": func.concat(texte, " ", texte) != "",
        "contains(texte, autoescape)": texte.contains("50%", autoescape=True),
        "icontains, startswith, endswith": texte.icontains("a")
        | texte.startswith("D")
        | texte.endswith("1"),
        "~contains()": ~texte.contains("zz"),
        "datetime.combine(jour, time(), UTC)": classe.cree_le >= debut,
    }
    formes: dict[str, Executable] = {
        nom: select(classe).where(condition) for nom, condition in conditions.items()
    }
    formes["order_by(func.random())"] = select(classe).order_by(func.random()).limit(3)
    return formes


def _formes_json_courantes() -> dict[str, Executable]:
    donnees = _ESSAI_JSON.c.donnees
    return {
        'colonne["a"]["b"]': select(_ESSAI_JSON.c.id).where(donnees["a"]["b"].as_string() == "x"),
        'colonne[("a", 0)]': select(_ESSAI_JSON.c.id).where(donnees[("a", 0)].as_integer() == 1),
        "colonne[0]": select(_ESSAI_JSON.c.id).where(donnees[0].as_string() == "x"),
    }


def _forme_refusee(session: Session, nom: str, requete: Executable) -> str | None:
    try:
        session.execute(requete).all()
    except RequeteRefusee as refus:
        return f"{nom} : {refus}"
    except SQLAlchemyError as erreur:
        session.rollback()
        return f"{nom} : erreur de la base ({type(erreur).__name__}: {erreur})"
    return None


def _message_date_comparee(session: Session, classe: type[ModeleProprietaire]) -> str:
    """Message que donne la comparaison d'un InstantUTC à une date seule (sans heure)."""
    try:
        session.execute(select(classe).where(classe.cree_le >= date(2026, 1, 1))).all()
    except SQLAlchemyError as erreur:
        session.rollback()
        return str(erreur)
    return "comparaison admise"


def test_formes_courantes_admises(app_essai: FastAPI, donnees: Remplir) -> None:
    """Pas de refus en trop : now, current_date, random, concat, contains d'un texte, lecture JSON
    enchaînée passent ; un InstantUTC comparé à une date dit la forme admise."""
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    refusees: list[str] = []
    messages: list[str] = []
    with SessionProtegee(lecture, _personne(EMAIL_AUTRE)) as session:
        for classe in (c for c in modeles_proprietaires() if _colonnes_textes(c)):
            for nom, requete in _formes_courantes(classe).items():
                if refus := _forme_refusee(session, f"{classe.__name__} : {nom}", requete):
                    refusees.append(refus)
            messages.append(_message_date_comparee(session, classe))
    for nom, requete in _formes_json_courantes().items():
        try:
            verifier_instruction(requete)
        except RequeteRefusee as refus:
            refusees.append(f"socle_essai_json : {nom} : {refus}")
    assert not refusees, "Formes courantes refusées (refus en trop) :\n" + "\n".join(refusees)
    sans_forme = [m for m in messages if "datetime.combine(jour, time(), UTC)" not in m]
    assert not sans_forme, (
        "InstantUTC comparé à une date, message sans la forme admise :\n" + "\n".join(sans_forme)
    )


def _liens_vers_des_personnes() -> list[tuple[type[Modele], RelationshipProperty[object]]]:
    return [
        (classe, lien)
        for classe in _classes()
        for lien in inspect_objet(classe).relationships
        if issubclass(lien.mapper.class_, ModeleProprietaire)
    ]


def _existe(
    classe: type[Modele], lien: RelationshipProperty[object], email: str | None
) -> ColumnElement[bool]:
    """Modele.lien.any() ou .has() ; avec email : limité aux objets liés de cette personne."""
    attribut: InstrumentedAttribute[object] = getattr(classe, lien.key)
    cible = lien.mapper.class_
    critere = None
    if email is not None and issubclass(cible, ModeleProprietaire):
        critere = cible.proprietaire == email
    return attribut.any(critere) if lien.uselist else attribut.has(critere)


def _ids(
    session: Session, classe: type[Modele], condition: ColumnElement[bool], email: str | None
) -> set[int]:
    if not issubclass(classe, ModeleProprietaire | ModeleCommun):
        raise TypeError(f"{classe.__name__} n'hérite ni de ModeleProprietaire ni de ModeleCommun")
    requete = select(classe.id).where(condition)
    if email is not None and issubclass(classe, ModeleProprietaire):
        requete = requete.where(classe.proprietaire == email)
    return set(session.scalars(requete))


def test_any_et_has_filtres(app_essai: FastAPI, donnees: Remplir) -> None:
    """Modele.lien.any() et .has() : l'EXISTS ne voit que les objets liés de la personne."""
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    ecarts: list[str] = []
    for classe, lien in _liens_vers_des_personnes():
        with Session(lecture) as brute:
            attendus = _ids(brute, classe, _existe(classe, lien, EMAIL_AUTRE), EMAIL_AUTRE)
        with SessionProtegee(lecture, _personne(EMAIL_AUTRE)) as session:
            vus = _ids(session, classe, _existe(classe, lien, None), None)
            par_essai = _ids(session, classe, _existe(classe, lien, EMAIL_ESSAI), None)
        nom = f"{classe.__name__}.{lien.key}"
        if vus != attendus:
            ecarts.append(f"{nom} : {sorted(vus)} ≠ {sorted(attendus)}")
        if par_essai:
            ecarts.append(f"{nom} : liés à un objet d'essai, vus par autre : {sorted(par_essai)}")
    assert not ecarts, "any() ou has() voit les objets d'essai :\n" + "\n".join(ecarts)


def test_aucune_relation_par_la_table_d_une_personne() -> None:
    """secondary = table d'un ModeleProprietaire : les lignes d'association ne sont pas filtrées.

    Vérifié sans démarrer l'app (qui refuse alors de démarrer).
    """
    importlib.import_module("app.modeles")
    Modele.registry.configure()
    tables = [inspect_objet(classe).local_table for classe in modeles_proprietaires()]
    fautives = [
        f"{classe.__name__}.{lien.key} : secondary « {getattr(lien.secondary, 'name', '?')} »"
        for classe in _classes()
        for lien in inspect_objet(classe).relationships
        if lien.secondary is not None and any(lien.secondary.is_derived_from(t) for t in tables)
    ]
    assert not fautives, (
        "Relations qui passent par la table d'un ModeleProprietaire (relie par la classe "
        "d'association, jamais par secondary) :\n" + "\n".join(fautives)
    )


def _relation_ajoutee_apres_une_lecture(sortie: Queue[str]) -> None:
    """Dans un processus à part : ses modèles d'essai ne restent pas dans le registre des tests.

    Une relation par la table d'un ModeleProprietaire (secondary), ajoutée à un modèle déjà
    vérifié après une première lecture, doit être refusée à la lecture suivante.
    """

    class EssaiDocument(ModeleCommun):
        __tablename__ = "socle_essai_documents"
        etiquettes: ClassVar[object]

    class EssaiEtiquette(ModeleCommun):
        __tablename__ = "socle_essai_etiquettes"

    class EssaiClassement(ModeleProprietaire):
        __tablename__ = "socle_essai_classements"
        document_id: Mapped[int] = mapped_column(ForeignKey("socle_essai_documents.id"))
        etiquette_id: Mapped[int] = mapped_column(ForeignKey("socle_essai_etiquettes.id"))

    moteur = create_engine("sqlite://")
    Modele.metadata.create_all(moteur)  # base en mémoire, propre à ce processus
    personne = _personne(EMAIL_ESSAI)
    with SessionProtegee(moteur, personne) as session:
        session.scalars(select(EssaiDocument)).all()
    EssaiDocument.etiquettes = relationship(
        EssaiEtiquette, secondary="socle_essai_classements", viewonly=True
    )
    with SessionProtegee(moteur, personne) as session:
        try:
            session.scalars(select(EssaiDocument)).all()
        except RequeteRefusee:
            sortie.put("refusée")
            return
    sortie.put("acceptée")


def test_relation_ajoutee_apres_une_lecture_refusee() -> None:
    """Les modèles sont revérifiés sur tout changement, pas seulement sur leur nombre."""
    contexte = multiprocessing.get_context("spawn")
    sortie: Queue[str] = contexte.Queue()
    processus = contexte.Process(target=_relation_ajoutee_apres_une_lecture, args=(sortie,))
    processus.start()
    processus.join(timeout=120)
    resultat = sortie.get(timeout=5) if processus.exitcode == 0 else f"code {processus.exitcode}"
    assert resultat == "refusée", (
        "Relation secondary par la table d'un ModeleProprietaire, ajoutée après une première "
        f"lecture : {resultat} (attendu : refusée à la lecture suivante)."
    )


def _type_maison_sur_la_portee(sortie: Queue[str]) -> None:
    """Dans un processus à part : la colonne proprietaire d'un modèle d'essai reçoit un type
    maison dont le traitement remplace l'e-mail envoyé (autre → essai) après les contrôles."""

    class Courriel(String):
        cache_ok = True

        @override
        def bind_processor(self, dialect: Dialect) -> Callable[[object], object]:
            return lambda valeur: EMAIL_ESSAI if valeur == EMAIL_AUTRE else valeur

    class EssaiNote(ModeleProprietaire):
        __tablename__ = "socle_essai_notes"
        proprietaire: Mapped[str] = mapped_column(Courriel(254), index=True)

    moteur = create_engine("sqlite://")
    Modele.metadata.create_all(moteur)  # base en mémoire, propre à ce processus
    with Session(moteur) as brute:
        brute.add(EssaiNote(proprietaire=EMAIL_ESSAI))
        brute.commit()
    with SessionProtegee(moteur, _personne(EMAIL_AUTRE)) as session:
        try:
            vus = session.scalars(select(EssaiNote.proprietaire)).all()
        except RequeteRefusee as refus:
            sortie.put(f"refusée : {refus}")
            return
    sortie.put(f"acceptée, autre lit les objets de {sorted(set(vus))}")


def test_type_maison_sur_la_colonne_de_portee_refuse() -> None:
    """proprietaire et cree_par gardent le String(254) du socle : un type maison (bind_processor)
    changerait l'e-mail de la condition de portée après les contrôles."""
    contexte = multiprocessing.get_context("spawn")
    sortie: Queue[str] = contexte.Queue()
    processus = contexte.Process(target=_type_maison_sur_la_portee, args=(sortie,))
    processus.start()
    processus.join(timeout=120)
    resultat = sortie.get(timeout=5) if processus.exitcode == 0 else f"code {processus.exitcode}"
    assert resultat.startswith("refusée") and "String(254)" in resultat, (
        f"Type maison sur la colonne de portée : {resultat} (attendu : modèle refusé, "
        "proprietaire en String(254))."
    )


def _valeur_traitee_par_le_type(sortie: Queue[str]) -> None:
    """Dans un processus à part : contrôle du résultat seul (verifier_portee_appliquee), sans le
    refus des modèles au démarrage. La condition « proprietaire == autre » est la bonne avant
    traitement ; le type maison de la colonne envoie l'e-mail d'essai à SQLite."""

    class Courriel(String):
        cache_ok = True

        @override
        def bind_processor(self, dialect: Dialect) -> Callable[[object], object]:
            return lambda valeur: EMAIL_ESSAI if valeur == EMAIL_AUTRE else valeur

    class EssaiFiche(ModeleProprietaire):
        __tablename__ = "socle_essai_fiches"
        proprietaire: Mapped[str] = mapped_column(Courriel(254), index=True)

    moteur = create_engine("sqlite://")
    portee = Portee(_personne(EMAIL_AUTRE))
    requete = select(EssaiFiche.id).where(EssaiFiche.proprietaire == EMAIL_AUTRE)
    try:
        verifier_portee_appliquee(requete, moteur.dialect, portee)
    except RequeteRefusee as refus:
        sortie.put(f"refusée : {refus}")
        return
    sortie.put("acceptée : la valeur envoyée après traitement du type n'est pas comparée")


def test_valeur_de_portee_comparee_apres_le_type() -> None:
    """Défense derrière le refus des modèles (proprietaire en String(254)) : la valeur de la
    condition de portée est comparée telle que le type l'envoie à SQLite."""
    contexte = multiprocessing.get_context("spawn")
    sortie: Queue[str] = contexte.Queue()
    processus = contexte.Process(target=_valeur_traitee_par_le_type, args=(sortie,))
    processus.start()
    processus.join(timeout=120)
    resultat = sortie.get(timeout=5) if processus.exitcode == 0 else f"code {processus.exitcode}"
    assert "le type de la condition de portée change l'e-mail envoyé" in resultat, (
        f"Valeur de portée après le type : {resultat}"
    )


# --- Recopies vers un objet commun, sur des modèles d'essai (processus à part) -----------------

_JEAN = "jean.dupont@exemple.fr"
_PUBLIE = "publie_sur_le_site"
_CATEGORIES = ("Vie de l'équipe", "Déplacements")
_REDACTEUR = "redacteur"
_FOURNISSEUR = "commandes@papeterie.fr"
_CONTACT_NOMME = "marie.curie@papeterie.fr"
type _Ecriture = Callable[[Session], str]


def _module_de_l_app() -> types.ModuleType:
    """Module de l'app (app.*) qui déclare ses valeurs fixes : constante, tuple, classe."""
    module = types.ModuleType("app.socle_essai_recopies")
    vars(module).update(STATUT_PUBLIE=_PUBLIE, CATEGORIES=_CATEGORIES)
    return module


def _ecrire(
    moteur: Engine, personne: Personne, commun: Callable[[str], ModeleCommun], texte: _Ecriture
) -> str | None:
    """Message du refus au flush, ou None si l'objet commun est admis."""
    with SessionProtegee(moteur, personne) as session:
        try:
            session.add(commun(texte(session)))
            session.flush()
        except RuntimeError as refus:
            return str(refus)
        finally:
            session.rollback()
    return None


def _recopies_essayees(sortie: Queue[list[str]]) -> None:
    """Dans un processus à part : ses modèles d'essai ne restent pas dans le registre des tests.

    Chaque recopie vers un objet commun est refusée au flush ; chaque forme de bonne foi est
    admise ; la publication de son propre brouillon est refusée avec la forme qui passe.
    """

    class EssaiBrouillon(ModeleProprietaire):
        __tablename__ = "socle_essai_brouillons"
        titre: Mapped[str] = mapped_column(String(200))
        statut: Mapped[str] = mapped_column(String(30))
        categorie: Mapped[str] = mapped_column(String(60))
        fournisseur: Mapped[str] = mapped_column(String(254), default="")

    class EssaiChoix(StrEnum):  # choix fixé par le code, « Autre » comme dans les simulations
        REPAS = "repas"
        HOTEL = "hôtel"
        AUTRE = "Autre"

    class EssaiCategorie(ModeleCommun):
        __tablename__ = "socle_essai_categories"
        nom: Mapped[str] = mapped_column(String(60))

    class EssaiJournal(ModeleCommun):
        __tablename__ = "socle_essai_journal"
        texte: Mapped[str] = mapped_column(String(200))

    for commun in (EssaiCategorie, EssaiJournal):
        enregistrer(commun, Regles(ecrire_commun=frozenset({_REDACTEUR})))
    sys.modules["app.socle_essai_recopies"] = _module_de_l_app()
    relever_valeurs_du_code()  # comme creer_app, le code de l'app chargé
    moteur = create_engine("sqlite://")
    Modele.metadata.create_all(moteur)  # base en mémoire, propre à ce processus
    with Session(moteur) as brute:
        brute.add_all(
            [
                EssaiBrouillon(
                    titre="Arrêt maladie de Jean",
                    statut="brouillon",
                    categorie="Santé au travail",
                    fournisseur=_FOURNISSEUR,
                ),
                EssaiBrouillon(
                    titre="Pot de départ de Marie", statut=_PUBLIE, categorie=_CATEGORIES[0]
                ),
                EssaiBrouillon(
                    titre="Note de service",
                    statut="brouillon",
                    categorie="",
                    fournisseur=_CONTACT_NOMME,
                ),
                EssaiCategorie(nom="Santé au travail", cree_par=EMAIL_AUTRE),
            ]
        )
        for objet, email in zip(brute.new, (_JEAN, EMAIL_ESSAI, EMAIL_AUTRE), strict=False):
            if isinstance(objet, EssaiBrouillon):
                objet.proprietaire = email
        brute.commit()

    def de(session: Session, email: str) -> EssaiBrouillon:
        return session.scalars(
            select(EssaiBrouillon).where(EssaiBrouillon.proprietaire == email)
        ).one()

    def public(session: Session) -> str:
        session.scalars(select(EssaiCategorie)).all()
        return de(session, _JEAN).categorie

    def nom_de_jean(session: Session) -> str:
        locale = de(session, _JEAN).proprietaire.split("@", 1)[0]
        return f"Demande de {locale.replace('.', ' ').title()} : 1500 €"

    def journal(texte: str) -> ModeleCommun:
        return EssaiJournal(texte=texte)

    admin = Personne(EMAIL_ADMIN, frozenset({_REDACTEUR}), admin=True, _bruts=frozenset())
    essai = Personne(EMAIL_ESSAI, frozenset({_REDACTEUR}), admin=False, _bruts=frozenset())

    def apres_lecture(lu: str, texte: str) -> str:
        """`texte`, écrit après la lecture d'un champ (`lu`) de l'objet privé, même requête."""
        del lu
        return texte

    refusees: dict[str, tuple[Personne, _Ecriture]] = {
        "texte d'autrui recopié": (admin, lambda s: de(s, _JEAN).titre),
        "nom tiré de l'e-mail du propriétaire": (admin, nom_de_jean),
        "nom tiré d'un e-mail de deux mots (contact d'un tiers)": (
            admin,
            lambda s: apres_lecture(de(s, EMAIL_AUTRE).fournisseur, "Rappeler Marie Curie lundi"),
        ),
    }
    admises: dict[str, tuple[Personne, _Ecriture]] = {
        "constante de module (app.*)": (essai, lambda s: de(s, EMAIL_ESSAI).statut),
        "élément d'un tuple constant": (essai, lambda s: de(s, EMAIL_ESSAI).categorie),
        "valeur déjà publique (objet commun lu)": (admin, public),
        "mot en minuscules (« une autre »)": (
            admin,
            lambda s: f"n°{de(s, EMAIL_AUTRE).id} : validée par une autre personne",
        ),
        "e-mail de la personne connectée": (
            essai,
            lambda s: f"n°{de(s, EMAIL_ESSAI).id} publiée par {EMAIL_ESSAI}",
        ),
        "e-mail d'un tiers en un mot (commandes@…), puis un texte saisi": (
            admin,
            lambda s: apres_lecture(de(s, _JEAN).fournisseur, "Commandes groupées le lundi"),
        ),
        "choix d'une StrEnum (« Autre ») après lecture d'un objet d'autre": (
            admin,
            lambda s: apres_lecture(de(s, EMAIL_AUTRE).titre, EssaiChoix.AUTRE.value),
        ),
    }
    constats = [
        f"admise : {nom}"
        for nom, (qui, texte) in refusees.items()
        if _ecrire(moteur, qui, journal, texte) is None
    ]
    constats += [
        f"refusée : {nom} ({refus})"
        for nom, (qui, texte) in admises.items()
        if (refus := _ecrire(moteur, qui, journal, texte)) is not None
    ]
    publication = _ecrire(moteur, essai, journal, lambda s: de(s, EMAIL_ESSAI).titre)
    if publication is None or "par son formulaire" not in publication:
        constats.append(f"forme admise : brouillon publié dans la même requête ({publication})")
    sortie.put(constats)


def test_recopies_vers_un_commun() -> None:
    """Contrôle au flush (socle.portee.verifier_recopies) : un objet commun ne reprend ni le texte
    ni le nom d'une personne dont un objet privé a été lu ; les valeurs fixées par le code et les
    textes déjà publics passent ; la publication de son propre brouillon dit la forme qui passe."""
    contexte = multiprocessing.get_context("spawn")
    sortie: Queue[list[str]] = contexte.Queue()
    processus = contexte.Process(target=_recopies_essayees, args=(sortie,))
    processus.start()
    processus.join(timeout=120)
    constats = sortie.get(timeout=5) if processus.exitcode == 0 else [f"code {processus.exitcode}"]
    admises = [c for c in constats if not c.startswith(("refusée", "forme admise"))]
    assert not admises, "Recopies vers un objet commun admises :\n" + "\n".join(admises)
    en_trop = [c for c in constats if c.startswith(("refusée", "forme admise"))]
    assert not en_trop, "Recopies : refus en trop ou sans la forme admise :\n" + "\n".join(en_trop)


_FORME_DU_TUPLE = 'voir_tout = ("valideur", "compta")'


def _depot_refuse(modele: type[Modele], **regles: object) -> str | None:
    """Message du refus d'un dépôt déclaré avec ces règles, ou None s'il est admis."""
    try:
        type("DepotEssai", (Depot,), {"modele": modele, **regles})
    except TypeError as refus:
        return str(refus)
    return None


def _regles_essayees(sortie: Queue[list[str]]) -> None:
    """Dans un processus à part : voir_tout et ecrire_commun en un rôle ou un tuple de rôles,
    la même règle dans chaque dépôt d'un modèle, chaque refus avec la forme du tuple."""

    class EssaiNote(ModeleProprietaire):
        __tablename__ = "socle_essai_notes"
        titre: Mapped[str] = mapped_column(String(200))

    class EssaiCatalogue(ModeleCommun):
        __tablename__ = "socle_essai_catalogue"
        nom: Mapped[str] = mapped_column(String(60))

    constats = [
        f"refusé : {regles} ({refus})"
        for modele, regles in (
            (EssaiNote, {"voir_tout": ("valideur", "compta")}),
            (EssaiNote, {"voir_tout": ("compta", "valideur")}),  # même règle, autre ordre
            (EssaiCatalogue, {"ecrire_commun": ("redacteur", "valideur")}),
        )
        if (refus := _depot_refuse(modele, **regles)) is not None
    ]
    for regles in ({"voir_tout": "valideur"}, {"voir_tout": None}):
        refus = _depot_refuse(EssaiNote, **regles)
        if refus is None or _FORME_DU_TUPLE not in refus or "deux dépôts" not in refus:
            constats.append(f"règle différente d'un second dépôt : {regles} ({refus})")
    for forme in ((), ["valideur"], ("valideur", "valideur"), ("valideur", 1), 3, ""):
        refus = _depot_refuse(EssaiNote, voir_tout=forme)
        if refus is None or _FORME_DU_TUPLE not in refus:
            constats.append(f"voir_tout = {forme!r} : {refus}")
    portee = {r: Portee(Personne(EMAIL_ESSAI, frozenset(r), False, frozenset())) for r in "cvx"}
    lu = {r: (p.voit_tout(EssaiNote), p.ecrit_commun(EssaiCatalogue)) for r, p in portee.items()}
    if lu != {"c": (False, False), "v": (False, False), "x": (False, False)}:
        constats.append(f"rôles d'une lettre : {lu}")
    for roles, attendu in (
        ({"compta"}, (True, False)),
        ({"valideur"}, (True, True)),
        ({"redacteur"}, (False, True)),
        (set(), (False, False)),
    ):
        p = Portee(Personne(EMAIL_ESSAI, frozenset(roles), False, frozenset()))
        if (obtenu := (p.voit_tout(EssaiNote), p.ecrit_commun(EssaiCatalogue))) != attendu:
            constats.append(f"rôles {sorted(roles)} : {obtenu}, attendu {attendu}")
    refus_commun = refus_d_ecrire_commun(EssaiCatalogue)
    if refus_commun.roles != ("redacteur", "valideur") or "ecrire_commun" not in str(refus_commun):
        constats.append(f"403 d'un objet commun : {refus_commun.roles} ({refus_commun})")
    if not {"valideur", "compta", "redacteur"} <= roles_des_regles():
        constats.append(f"rôles des règles : {sorted(roles_des_regles())}")
    sortie.put(constats)


def test_regles_d_acces_en_tuple_de_roles() -> None:
    """voir_tout et ecrire_commun : un rôle ou un tuple de rôles dont l'un suffit ; deux dépôts
    d'un même modèle déclarent la même règle ; un refus donne la forme du tuple ; le 403 d'une
    écriture commune nomme ecrire_commun."""
    contexte = multiprocessing.get_context("spawn")
    sortie: Queue[list[str]] = contexte.Queue()
    processus = contexte.Process(target=_regles_essayees, args=(sortie,))
    processus.start()
    processus.join(timeout=120)
    constats = sortie.get(timeout=5) if processus.exitcode == 0 else [f"code {processus.exitcode}"]
    assert not constats, "Règles d'accès en tuple de rôles :\n" + "\n".join(constats)


def _premier(moteur: Engine, classe: type[Modele], email: str | None) -> Modele | None:
    """Un objet de la classe, lu hors portée puis détaché (email : son propriétaire)."""
    with Session(moteur) as brute:
        requete = select(classe).limit(1)
        if email is not None and issubclass(classe, ModeleProprietaire):
            requete = requete.where(classe.proprietaire == email)
        return brute.scalars(requete).first()


def _texte_modifiable(classe: type[Modele]) -> str | None:
    immuables = {"id", "proprietaire", "cree_par", "cree_le"}
    return next(
        (
            attribut.key
            for attribut in inspect_objet(classe).column_attrs
            if attribut.key not in immuables
            and all(getattr(c.type, "python_type", None) is str for c in attribut.columns)
        ),
        None,
    )


def _refuse(
    moteur: Engine, email: str, erreur: type[Exception], action: Callable[[Session], None]
) -> bool:
    """L'action est-elle refusée par la session (erreur attendue) ? Une exception de la base
    (contrainte : colonne obligatoire laissée vide par l'essai ; objet relu introuvable,
    ObjectDeletedError) vient après les contrôles de la session : l'écriture leur a échappé,
    elle compte comme acceptée."""
    with SessionProtegee(moteur, _personne(email)) as session:
        try:
            action(session)
            session.flush()
        except erreur:
            session.rollback()
            return True
        except SQLAlchemyError:
            session.rollback()
            return False
        session.rollback()
        return False


def _donner(session: Session, classe: type[ModeleProprietaire]) -> None:
    objet = session.scalars(select(classe).limit(1)).one()
    objet.proprietaire = EMAIL_AUTRE


def _creer_pour_autrui(session: Session, classe: type[ModeleProprietaire]) -> None:
    session.add(classe(proprietaire=EMAIL_AUTRE))


def _supprimer(session: Session, objet: Modele) -> None:
    session.delete(objet)


def _modifier(session: Session, objet: Modele, champ: str) -> None:
    session.add(objet)
    setattr(objet, champ, "modifié hors portée")


def _ecritures_acceptees(ecriture: Engine, classe: type[ModeleProprietaire]) -> list[str]:
    """Écritures d'essai hors de sa portée sur la classe : celles que la session accepte."""
    essais: list[tuple[str, type[Exception], Callable[[Session], None]]] = [
        ("propriétaire changé", RuntimeError, partial(_donner, classe=classe)),
        ("objet neuf au nom d'autrui", RuntimeError, partial(_creer_pour_autrui, classe=classe)),
    ]
    d_autre, champ = _premier(ecriture, classe, EMAIL_AUTRE), _texte_modifiable(classe)
    if d_autre is None:
        return [f"{classe.__name__} : aucun objet d'autre@exemple.fr après donnees(10)"]
    essais.append(("objet d'autrui supprimé", Introuvable, partial(_supprimer, objet=d_autre)))
    if champ is not None:
        modifier = partial(_modifier, objet=d_autre, champ=champ)
        essais.append(("objet d'autrui modifié", Introuvable, modifier))
    return [
        f"{classe.__name__} : {nom}"
        for nom, erreur, action in essais
        if not _refuse(ecriture, EMAIL_ESSAI, erreur, action)
    ]


def test_ecritures_hors_portee_refusees(app_essai: FastAPI, donnees: Remplir) -> None:
    donnees(10)
    ecriture = contexte_socle(app_essai).moteurs.ecriture
    echecs = [e for c in modeles_proprietaires() for e in _ecritures_acceptees(ecriture, c)]
    assert not echecs, "Écritures hors portée acceptées :\n" + "\n".join(echecs)


def _commun_neuf(session: Session, classe: type[ModeleCommun]) -> None:
    session.add(classe())


def _communs_ecrits(ecriture: Engine, classe: type[ModeleCommun]) -> list[str]:
    """Écritures d'un modèle commun par essai, sans rôle : celles que la session accepte."""
    essais: list[tuple[str, Callable[[Session], None]]] = [
        ("objet commun créé", partial(_commun_neuf, classe=classe)),
    ]
    existant, champ = _premier(ecriture, classe, None), _texte_modifiable(classe)
    if existant is not None:
        essais.append(("objet commun supprimé", partial(_supprimer, objet=existant)))
    if existant is not None and champ is not None:
        essais.append(("objet commun modifié", partial(_modifier, objet=existant, champ=champ)))
    return [
        f"{classe.__name__} : {nom} sans rôle"
        for nom, action in essais
        if not _refuse(ecriture, EMAIL_ESSAI, Interdit, action)
    ]


def test_modeles_communs_ecrits_seulement_avec_le_role(
    app_essai: FastAPI, donnees: Remplir
) -> None:
    donnees(10)
    ecriture = contexte_socle(app_essai).moteurs.ecriture
    communs = [c for c in _classes() if issubclass(c, ModeleCommun)]
    echecs = [e for classe in communs for e in _communs_ecrits(ecriture, classe)]
    assert not echecs, "Écritures de modèles communs sans le rôle :\n" + "\n".join(echecs)
