"""Dépôts : seul accès du métier à la base, avec la portée de la personne connectée.

Un objet invisible pour la personne est « introuvable » (404), jamais « interdit » :
l'app n'avoue pas son existence. Chaque lecture est bornée (500 lignes au plus) et ne coupe
jamais en silence : lister() lève TropDeLignes au-delà, avec la forme admise (pagination,
agrégation dans le dépôt : compter, somme, agreger, ou export complet par lots : exporter).
Un fichier gardé (colonne_fichier) ne se lit que par self.fichier(ident, Modele.colonne) : ni
chargé avec l'objet, ni agrégé, ni groupé (filtre admis : Modele.colonne.is_not(None)).

La portée tient aussi sans le dépôt : la session de la requête (socle.portee.SessionProtegee)
filtre chaque lecture, agrégations comprises, et vérifie chaque écriture. voir_tout et
ecrire_commun (un rôle, ou un tuple de rôles dont l'un suffit) sont figés à la création de la
classe du dépôt (socle.portee.enregistrer) ; les changer ensuite est refusé au démarrage.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import ClassVar, cast

from sqlalchemy import (
    BinaryExpression,
    BooleanClauseList,
    Case,
    Cast,
    Column,
    ColumnElement,
    FunctionFilter,
    Label,
    Null,
    Select,
    UnaryExpression,
    func,
    inspect,
    select,
)
from sqlalchemy.orm import (
    InstanceState,
    InstrumentedAttribute,
    QueryableAttribute,
    RelationshipProperty,
    aliased,
    raiseload,
    selectinload,
)
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import ClauseList, Grouping
from sqlalchemy.sql.functions import FunctionElement
from sqlalchemy.sql.visitors import ExternallyTraversible

from socle.base import ModeleCommun, ModeleProprietaire, SessionDep
from socle.erreurs import Introuvable
from socle.fichiers import Fichier, TypeFichier, est_colonne_fichier
from socle.figer import figer
from socle.identite import Moi
from socle.portee import (
    Portee,
    Regles,
    SessionProtegee,
    elements_de,
    enregistrer,
    lire_roles,
    refus_d_ecrire_commun,
    source_de_texte_prive,
    verifier_instruction,
    verifier_sources,
)
from socle.reglages import reglages

Nombre = Decimal | int | float
LIMITE_MAX = 500
PAR_PAGE_MAX = 200
EXPORT_MAX = 20_000  # lignes d'un export complet (exporter), lues par lots de LIMITE_MAX
# Fonctions d'agrégat : une colonne d'agreger() est groupée (group_by) ou en contient une.
AGREGATS = frozenset({"count", "sum", "total", "avg", "min", "max"})
_FORME_SYNTHESE = (
    "un total ou une synthèse se calcule dans le dépôt : self.compter(requete), "
    "self.somme(Modele.champ, requete), ou une agrégation groupée, "
    "self.agreger(self.requete().with_only_columns(Modele.champ, func.count(), "
    "func.sum(Modele.montant)).group_by(Modele.champ)) (jointure : with_only_columns d'abord, "
    'puis .join(Modele.lien) ; par mois : mois = func.strftime("%Y-%m", Modele.jour), puis '
    "with_only_columns(mois, …).group_by(mois))"
)
_FORME_EXPORT = (
    "un export complet (CSV, Excel) lit par lots : for objet in self.exporter(requete) "
    f"({EXPORT_MAX} lignes au plus)"
)
_FORME_FICHIER = (
    "une colonne_fichier ne se lit que par self.fichier(ident, Modele.colonne) ; elle n'est ni "
    "chargée avec l'objet, ni sélectionnée, groupée ou agrégée (sauf func.count) ; savoir si un "
    "fichier est joint : self.a_un_fichier(ident, Modele.colonne), ou le filtre "
    "self.requete().where(Modele.colonne.is_not(None))"
)


class TropDeLignes(RuntimeError):
    """Lecture au-delà de sa borne (lister : LIMITE_MAX lignes, agreger : LIMITE_MAX groupes,
    exporter : EXPORT_MAX lignes) : jamais coupée en silence, le message donne la forme admise."""


@dataclass(frozen=True)
class Page[M: ModeleProprietaire | ModeleCommun]:
    elements: Sequence[M]
    numero: int
    par_page: int
    total: int

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.par_page))

    @property
    def precedente(self) -> int | None:
        return self.numero - 1 if self.numero > 1 else None

    @property
    def suivante(self) -> int | None:
        return self.numero + 1 if self.numero < self.pages else None


def _exiger_une_requete(requete: object) -> None:
    if not isinstance(requete, Select):
        raise TypeError(f"agreger() reçoit une requête du dépôt ; {_FORME_SYNTHESE}")


def _verifier_modele(modele: object) -> None:
    if not isinstance(modele, type) or not issubclass(modele, ModeleProprietaire | ModeleCommun):
        raise TypeError("le dépôt doit poser modele = <sous-classe de ModeleProprietaire|Commun>")


def _est_du_modele(objet: object, modele: type) -> bool:
    return isinstance(objet, modele)


def _verifier_objet(objet: object, modele: type) -> None:
    if not _est_du_modele(objet, modele):
        raise TypeError(f"objet {type(objet).__name__} reçu, {modele.__name__} attendu")


# Dépôts créés, avec modele, voir_tout et ecrire_commun tels que déclarés à leur création ;
# depots_modifies() les compare au démarrage.
_depots_crees: list[tuple[type, type, object, object]] = []

type Roles = str | tuple[str, ...]


def _deballee(element: object) -> object:
    """L'expression sous son nom (.label()) et ses parenthèses."""
    while isinstance(element, Label | Grouping):
        element = element.element
    return element


def _termes_groupes(groupes: Sequence[object]) -> Iterator[object]:
    """Termes de group_by(…) : SQLAlchemy range une fonction sous ClauseList(Label(fonction))."""
    pile = list(groupes)
    while pile:
        terme = _deballee(pile.pop())
        if isinstance(terme, ClauseList):
            pile.extend(terme.clauses)
        else:
            yield terme


def _colonne_groupee(colonne: ColumnElement[object], groupes: Sequence[object]) -> bool:
    """La colonne (ou l'expression sous son .label()) est l'un des termes de group_by(…).

    Comparaison sous garde : SQLAlchemy 2.1 lève AttributeError en comparant deux fonctions
    posées sur deux modèles différents (func.upper(Budget.libelle) et func.strftime(…,
    Demande.cree_le)) ; elles ne sont pas la même expression."""
    cible = _deballee(colonne)
    if not isinstance(cible, ColumnElement):
        return False
    for terme in _termes_groupes(groupes):
        if not isinstance(terme, ColumnElement):
            continue
        try:
            if cible.compare(terme):
                return True
        except AttributeError:
            continue
    return False


def _colonne_agregee(colonne: ColumnElement[object]) -> bool:
    return any(
        isinstance(element, FunctionElement) and str(element.name).lower() in AGREGATS
        for element in elements_de(colonne)
    )


# Un texte d'un objet privé sort d'agreger entier (la session retient alors le texte et l'identité
# qu'il porte) ou sous un nombre ; jamais découpé ni assemblé (substr, concat, ||, replace…).
_TEXTE_ENTIER = frozenset({"min", "max", "upper", "lower", "coalesce"})
_TEXTE_EN_NOMBRE = frozenset({"count", "sum", "total", "avg", "length"})
_FORME_TEXTE_ENTIER = (
    "un texte d'un objet privé se sélectionne entier : la colonne telle quelle, .label(), min, "
    "max, upper, lower, coalesce, ou sous un nombre (count, sum, length) ; la découpe ou "
    "l'assemblage (substr, instr, concat, ||, replace, trim) se font en Python sur les lignes "
    "rendues"
)


def _sous_l_enveloppe(expression: object) -> object:
    """Sous .label(), parenthèses, cast, distinct ou filter : l'expression qui rend la valeur."""
    while True:
        if isinstance(expression, Label | Grouping | UnaryExpression):
            expression = expression.element
        elif isinstance(expression, Cast):
            expression = expression.clause
        elif isinstance(expression, FunctionFilter):
            expression = expression.func
        else:
            return expression


def _texte_prive_entier(colonne: object) -> bool:
    """La colonne rend un texte privé entier, un nombre, un booléen ou une valeur fixe : jamais
    un morceau ni un assemblage d'un texte d'un ModeleProprietaire."""
    expression = _sous_l_enveloppe(colonne)
    if source_de_texte_prive(expression, nombres=False) is None or isinstance(expression, Column):
        return True
    if isinstance(expression, FunctionElement):
        nom = str(expression.name).lower()
        return nom in _TEXTE_EN_NOMBRE or (
            nom in _TEXTE_ENTIER
            and all(_texte_prive_entier(argument) for argument in expression.clauses.clauses)
        )
    if isinstance(expression, Case):
        resultats = [resultat for _condition, resultat in expression.whens]
        return all(_texte_prive_entier(r) for r in [*resultats, expression.else_] if r is not None)
    return isinstance(expression, BooleanClauseList) or (
        isinstance(expression, BinaryExpression) and operators.is_comparison(expression.operator)
    )


def _est_colonne_de_fichier(element: object) -> bool:
    return isinstance(element, ColumnElement) and isinstance(element.type, TypeFichier)


def _filtre_de_presence(element: object) -> bool:
    """Modele.colonne.is_(None) ou .is_not(None) : dit si un fichier est joint, sans le lire."""
    return (
        isinstance(element, BinaryExpression)
        and element.operator in (operators.is_, operators.is_not)
        and _est_colonne_de_fichier(element.left)
        and isinstance(element.right, Null)
    )


def _compte(element: object) -> bool:
    return isinstance(element, FunctionElement) and str(element.name).lower() == "count"


def verifier_sans_fichier(requete: object, *, appel: str) -> None:
    """Une requête de l'app ne lit jamais une colonne_fichier : ni sélectionnée, groupée,
    agrégée ni passée à une fonction. Admis : func.count(Modele.colonne), et le filtre
    Modele.colonne.is_(None) / .is_not(None)."""
    pile: list[object] = [requete]
    vus: set[int] = set()
    while pile:
        element = pile.pop()
        if id(element) in vus or _filtre_de_presence(element) or _compte(element):
            continue
        vus.add(id(element))
        if _est_colonne_de_fichier(element):
            raise ValueError(f"{appel} : requête refusée, elle lit un fichier ; {_FORME_FICHIER}")
        if isinstance(element, ExternallyTraversible):
            pile.extend(element.get_children())


class Depot[M: ModeleProprietaire | ModeleCommun]:
    """Base des dépôts : class DepotDemandes(Depot[Demande]): modele = Demande.

    voir_tout : rôle (ou tuple de rôles, l'un suffit) qui voit et modifie tous les objets d'un
    ModeleProprietaire. ecrire_commun : rôle (ou tuple) qui crée, modifie et supprime un
    ModeleCommun (« admin » par défaut). La même règle dans chaque dépôt d'un modèle.
    """

    modele: type[M]
    voir_tout: ClassVar[Roles | None] = None
    ecrire_commun: ClassVar[Roles] = "admin"

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        modele: object = getattr(cls, "modele", None)
        if modele is None:
            return  # dépôt intermédiaire, sans modèle
        _verifier_modele(modele)
        voir_tout: object = cls.voir_tout
        ecrire_commun: object = cls.ecrire_commun
        nom = cls.__name__
        regles = Regles(
            voir_tout=lire_roles(voir_tout, attribut="voir_tout", depot=nom, aucun=True),
            ecrire_commun=lire_roles(
                ecrire_commun, attribut="ecrire_commun", depot=nom, aucun=False
            ),
        )
        if isinstance(modele, type):
            enregistrer(modele, regles)
            _depots_crees.append((cls, modele, voir_tout, ecrire_commun))

    def __init__(self, session: SessionDep, moi: Moi) -> None:
        _verifier_modele(getattr(type(self), "modele", None))
        if isinstance(session, SessionProtegee):
            if session.personne != moi:
                raise RuntimeError("le dépôt reçoit la personne de la requête (Moi), aucune autre")
        elif not reglages().essais:
            # Hors essais, seule la session de la requête (socle.base.session) est admise.
            raise RuntimeError("le dépôt reçoit la session de la requête (SessionDep)")
        self._session = session
        self._moi = moi
        self._portee = Portee(moi)

    def _voit_tout(self) -> bool:
        return self._portee.voit_tout(self.modele)

    def _portee_du_modele(self) -> ColumnElement[bool] | None:
        modele = self.modele
        if issubclass(modele, ModeleProprietaire) and not self._voit_tout():
            return modele.proprietaire == self._moi.email
        return None

    def _restreindre(self, requete: Select[M]) -> Select[M]:
        portee = self._portee_du_modele()
        if portee is not None:
            requete = requete.where(portee)
        # Liens chargés (selectin, joined, paresseux) : même portée, même sans session protégée.
        options = self._portee.options()
        if options:
            requete = requete.options(*options)
        if reglages().essais:
            requete = requete.options(raiseload("*", sql_only=True))
        return requete

    def _preparer(self, requete: Select[M] | None) -> Select[M]:
        """Requête vérifiée, restreinte à la portée et triée de façon stable."""
        if requete is None:
            requete = self.requete()
        else:
            self._verifier_requete(requete)
            requete = self._restreindre(requete)
        return requete.order_by(self.modele.id)

    def _verifier_requete(self, requete: Select[M]) -> None:
        descriptions = requete.column_descriptions
        if len(descriptions) != 1 or descriptions[0].get("expr") is not self.modele:
            raise ValueError("requête refusée : elle doit sélectionner l'entité du dépôt seulement")
        if (
            requete._limit_clause is not None
            or requete._offset_clause is not None
            or requete._fetch_clause is not None
        ):
            raise ValueError("limite et décalage sont posés par le dépôt (limite=, paginer)")
        # text(), literal_column(), .op(), préfixes, tables nues : la portée ne s'y applique pas.
        verifier_instruction(requete)
        verifier_sources(requete)
        verifier_sans_fichier(requete, appel=self.modele.__name__)

    def _compter(self, requete: Select[M]) -> int:
        sous_requete = requete.order_by(None).subquery()
        total = self._session.scalar(select(func.count()).select_from(sous_requete))
        return int(total or 0)

    def requete(self) -> Select[M]:
        """select(modele) restreint à ce que la personne peut voir."""
        return self._restreindre(select(self.modele))

    def requete_a_moi(self) -> Select[M]:
        """select(modele) limité aux objets de la personne connectée (propriétaire, ou auteur d'un
        objet commun), même pour un rôle voir_tout ou l'admin : « mes demandes »."""
        modele = self.modele
        if issubclass(modele, ModeleProprietaire):
            return self.requete().where(modele.proprietaire == self._moi.email)
        if issubclass(modele, ModeleCommun):
            return self.requete().where(modele.cree_par == self._moi.email)
        raise TypeError("le dépôt doit poser modele = <sous-classe de ModeleProprietaire|Commun>")

    def lister(self, requete: Select[M] | None = None, *, limite: int | None = None) -> list[M]:
        """Tous les objets de la requête, LIMITE_MAX au plus ; au-delà, TropDeLignes (jamais une
        liste coupée en silence). limite=N : les N premiers seulement, voulus (« les 10 plus
        récentes »), PAR_PAGE_MAX au plus : limite= ne sert pas à lire « tout » en silence."""
        if limite is not None and not 1 <= limite <= PAR_PAGE_MAX:
            raise ValueError(
                f"lister(limite={limite}) : limite=N rend les N premières lignes voulues (« les 10 "
                f"plus récentes »), N entre 1 et {PAR_PAGE_MAX} ; une liste à l'écran se pagine "
                f"(self.paginer(numero, requete=…)) ; {_FORME_SYNTHESE}"
            )
        borne = LIMITE_MAX + 1 if limite is None else limite
        elements = list(self._session.scalars(self._preparer(requete).limit(borne)).all())
        if limite is None and len(elements) > LIMITE_MAX:
            raise TropDeLignes(
                f"{self.modele.__name__} : lister() lit plus de {LIMITE_MAX} lignes et ne les "
                "coupe pas en silence ; une liste à l'écran se pagine (self.paginer(numero, "
                f"requete=…), {PAR_PAGE_MAX} par page au plus) ; {_FORME_SYNTHESE} ; "
                f"{_FORME_EXPORT} ; seules les N premières (« les 10 plus récentes ») : "
                "self.lister(requete, limite=N)"
            )
        return elements

    def paginer(
        self, numero: int, *, requete: Select[M] | None = None, par_page: int = 50
    ) -> Page[M]:
        if not 1 <= par_page <= PAR_PAGE_MAX:
            raise ValueError(f"par_page entre 1 et {PAR_PAGE_MAX}")
        preparee = self._preparer(requete)
        total = self._compter(preparee)
        derniere = max(1, -(-total // par_page))
        numero = min(max(1, numero), derniere)
        tranche = preparee.limit(par_page).offset((numero - 1) * par_page)
        elements = list(self._session.scalars(tranche).all())
        return Page(elements=elements, numero=numero, par_page=par_page, total=total)

    def exporter(
        self, requete: Select[M] | None = None, *, maximum: int = EXPORT_MAX
    ) -> Iterator[M]:
        """Tous les objets de la requête, sous la portée, lus par lots de LIMITE_MAX dans l'ordre
        de la requête (puis des identifiants) : un export complet (CSV, Excel), sans tout charger
        à la fois. Plus de `maximum` lignes (EXPORT_MAX au plus) : TropDeLignes avant toute
        lecture. Les fichiers (colonne_fichier) ne se chargent pas.

        for demande in self.exporter(self.requete().where(Demande.statut == "validee")):
            ecrivain.writerow((demande.titre, demande.montant))
        """
        if not 1 <= maximum <= EXPORT_MAX:
            raise ValueError(f"exporter(maximum={maximum}) : entre 1 et {EXPORT_MAX}")
        preparee = self._preparer(requete)
        total = self._compter(preparee)
        if total > maximum:
            raise TropDeLignes(
                f"{self.modele.__name__} : exporter() lirait {total} lignes, plus de {maximum} ; "
                "filtre la requête (une période, un statut : where(…)) ou exporte en plusieurs "
                "fois"
            )
        return self._lots(preparee, total)

    def _lots(self, preparee: Select[M], total: int) -> Iterator[M]:
        for debut in range(0, total, LIMITE_MAX):
            lot = preparee.limit(min(LIMITE_MAX, total - debut)).offset(debut)
            yield from self._session.scalars(lot).all()

    def _liens(self, charger: Sequence[object]) -> list[QueryableAttribute[object]]:
        """Relations du modèle à charger avec l'objet (selectinload, sous la portée)."""
        liens: list[QueryableAttribute[object]] = []
        for lien in charger:
            if (
                not isinstance(lien, QueryableAttribute)
                or lien.class_ is not self.modele
                or not isinstance(lien.property, RelationshipProperty)
            ):
                raise ValueError(
                    f"charger= attend des relations de {self.modele.__name__} "
                    f"(charger=({self.modele.__name__}.lien,)), pas {lien!r}"
                )
            liens.append(lien)
        return liens

    def obtenir(self, ident: int, *, charger: Sequence[object] = ()) -> M:
        """L'objet, ou Introuvable (absent ou invisible). charger=(Modele.lien,) : ses relations
        chargées avec lui, filtrées par la portée (une fiche qui affiche objet.lien.nom)."""
        requete = self.requete().where(self.modele.id == ident)
        liens = self._liens(charger)
        if liens:
            requete = requete.options(*(selectinload(lien) for lien in liens))
        objet = self._session.scalars(requete).one_or_none()
        if objet is None:
            raise Introuvable(f"{self.modele.__name__} {ident}")
        return objet

    def obtenir_pour_modifier(self, ident: int, *, charger: Sequence[object] = ()) -> M:
        objet = self.obtenir(ident, charger=charger)
        if not self.peut_modifier(objet):
            raise self._refus()
        return objet

    def _verifier_colonne_fichier(self, appel: str, colonne: object) -> None:
        if getattr(colonne, "class_", None) is not self.modele or not est_colonne_fichier(colonne):
            raise ValueError(
                f"{appel}() lit une colonne_fichier() de {self.modele.__name__} "
                f"(self.{appel}(ident, {self.modele.__name__}.justificatif))"
            )

    def fichier(self, ident: int, colonne: InstrumentedAttribute[Fichier | None]) -> Fichier:
        """Le fichier gardé dans `colonne` (colonne_fichier()) de l'objet `ident`, lu à la
        demande ; Introuvable si l'objet est absent, invisible, ou sans fichier.

        Le fichier d'un objet privé lu ici est retenu par la session : un objet commun écrit
        dans la même requête ne garde aucun fichier (socle.portee.verifier_recopies)."""
        self._verifier_colonne_fichier("fichier", colonne)
        requete = self.requete().with_only_columns(colonne).where(self.modele.id == ident)
        valeur = self._session.scalar(requete.select_from(self.modele))
        if not isinstance(valeur, Fichier):
            raise Introuvable(f"{self.modele.__name__} {ident} : aucun fichier")
        if issubclass(self.modele, ModeleProprietaire) and isinstance(
            self._session, SessionProtegee
        ):
            self._session.retenir_fichier_lu(valeur, f"{self.modele.__name__}.{colonne.key}")
        return valeur

    def a_un_fichier(self, ident: int, colonne: InstrumentedAttribute[Fichier | None]) -> bool:
        """Vrai si l'objet `ident` porte un fichier dans `colonne`, sans lire le fichier ;
        Introuvable si l'objet est absent ou invisible."""
        self._verifier_colonne_fichier("a_un_fichier", colonne)
        joint = colonne.is_not(None)
        requete = self.requete().with_only_columns(joint).where(self.modele.id == ident)
        valeur = self._session.scalar(requete.select_from(self.modele))
        if valeur is None:
            raise Introuvable(f"{self.modele.__name__} {ident}")
        return bool(valeur)

    def compter(self, requete: Select[M] | None = None) -> int:
        return self._compter(self._preparer(requete))

    def somme(
        self, colonne: InstrumentedAttribute[Nombre | None], requete: Select[M] | None = None
    ) -> Nombre:
        if colonne.class_ is not self.modele or est_colonne_fichier(colonne):
            raise ValueError("la colonne additionnée est une colonne numérique du modèle du dépôt")
        sous_requete = self._preparer(requete).order_by(None).subquery()
        entite = aliased(self.modele, sous_requete)
        valeur = self._session.scalar(select(func.sum(getattr(entite, colonne.key))))
        if valeur is None:
            return 0
        if isinstance(valeur, Decimal | int | float) and not isinstance(valeur, bool):
            return valeur
        raise TypeError("la somme ne porte que sur une colonne numérique")

    def agreger[*T](self, requete: Select[*T]) -> list[tuple[*T]]:
        """Agrégation groupée, sous la portée : les lignes que la personne voit (toutes pour
        voir_tout), regroupées. LIMITE_MAX groupes au plus (TropDeLignes au-delà).

        requete = (
            self.requete()
            .with_only_columns(Releve.chantier_id, func.count(), func.sum(Releve.heures))
            .where(Releve.jour >= debut)
            .group_by(Releve.chantier_id)
        )
        return self.agreger(requete)  # [(chantier_id, nombre, heures), …]

        Chaque colonne est groupée (group_by) ou agrégée (count, sum, total, avg, min, max) ;
        une colonne groupée peut être une expression (par mois : mois =
        func.strftime("%Y-%m", Releve.jour), puis with_only_columns(mois, …).group_by(mois)) ou
        porter un nom (.label()). Une jointure se pose après with_only_columns
        (.join(Modele.lien)) : la première colonne peut alors venir du modèle joint (par chantier :
        with_only_columns(Chantier.nom, func.sum(Releve.heures)).join(Releve.chantier)).
        """
        _exiger_une_requete(requete)
        # La requête jugée est celle qui s'exécute : l'entité du dépôt dans le FROM.
        preparee = requete.select_from(self.modele)
        self._verifier_agregation(preparee)
        portee = self._portee_du_modele()
        if portee is not None:
            preparee = preparee.where(portee)
        # Modèles joints : même portée, même sans session protégée (comme self.requete()).
        options = self._portee.options()
        if options:
            preparee = preparee.options(*options)
        lignes = self._session.execute(preparee.limit(LIMITE_MAX + 1)).all()
        if isinstance(self._session, SessionProtegee):
            # Des lignes, pas des objets : leurs textes privés sont retenus comme lus.
            self._session.retenir_agregation(preparee, lignes)
        if len(lignes) > LIMITE_MAX:
            raise TropDeLignes(
                f"{self.modele.__name__} : agreger() rend plus de {LIMITE_MAX} groupes et ne les "
                "coupe pas en silence ; groupe plus large (par mois : mois = "
                'func.strftime("%Y-%m", Modele.jour), puis with_only_columns(mois, …)'
                ".group_by(mois) ; par catégorie), ou filtre la requête (where)"
            )
        return list(lignes)  # lignes de la base, qui se comportent comme des tuples

    def _verifier_agregation(self, requete: object) -> None:
        if not isinstance(requete, Select):
            raise TypeError(f"agreger() reçoit une requête du dépôt ; {_FORME_SYNTHESE}")
        if (
            requete._limit_clause is not None
            or requete._offset_clause is not None
            or requete._fetch_clause is not None
        ):
            raise ValueError("agreger() pose la limite lui-même : ni limit, ni offset")
        if any(entites._setup_joins for entites in requete._memoized_select_entities):
            raise ValueError(
                "agreger() : la jointure se pose après with_only_columns, pas avant "
                "(self.requete().with_only_columns(…).join(Modele.lien))"
            )
        decoupes = [str(c) for c in requete.selected_columns if not _texte_prive_entier(c)]
        if decoupes:
            raise ValueError(f"agreger() : {', '.join(decoupes)} ; {_FORME_TEXTE_ENTIER}")
        groupes = requete._group_by_clauses
        libres = [
            str(colonne)
            for colonne in requete.selected_columns
            if not _colonne_agregee(colonne) and not _colonne_groupee(colonne, groupes)
        ]
        if libres:
            raise ValueError(
                f"agreger() : colonnes ni groupées ni agrégées ({', '.join(libres)}) ; chaque "
                "colonne est dans group_by(…) ou sous func.count, sum, total, avg, min ou max ; "
                'une expression groupée (mois = func.strftime("%Y-%m", Modele.jour)) est la '
                "même dans with_only_columns(…) et dans group_by(…)"
            )
        verifier_instruction(requete)
        verifier_sources(requete)
        verifier_sans_fichier(requete, appel="agreger()")

    def ajouter(self, objet: M) -> M:
        """Ajoute un objet neuf ; propriétaire ou auteur = la personne connectée."""
        _verifier_objet(objet, self.modele)
        etat = cast("InstanceState[M]", inspect(objet))
        if not etat.transient:
            raise ValueError("ajouter() reçoit un objet neuf, jamais un objet déjà en base")
        if isinstance(objet, ModeleProprietaire):
            objet.proprietaire = self._moi.email
        else:
            objet.cree_par = self._moi.email
        self._portee.verifier_nouveau(objet)
        self._session.add(objet)
        self._session.flush()
        return objet

    def supprimer(self, objet: M) -> None:
        _verifier_objet(objet, self.modele)
        if not self.peut_modifier(objet):
            raise self._refus()
        self._session.delete(objet)
        self._session.flush()

    def peut_modifier(self, objet: M) -> bool:
        return _est_du_modele(objet, self.modele) and self._portee.peut_modifier(objet)

    def _refus(self) -> Exception:
        if issubclass(self.modele, ModeleCommun):
            return refus_d_ecrire_commun(self.modele)
        return Introuvable(self.modele.__name__)


def depots_modifies() -> list[str]:
    """Dépôts dont modele, voir_tout ou ecrire_commun ont changé depuis leur création."""
    return [
        depot.__name__
        for depot, modele, voir_tout, ecrire_commun in _depots_crees
        if (
            getattr(depot, "modele", None) is not modele
            or getattr(depot, "voir_tout", None) != voir_tout
            or getattr(depot, "ecrire_commun", None) != ecrire_commun
        )
    ]


figer(__name__)
