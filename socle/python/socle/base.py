"""Base SQLite : modèles, moteurs d'écriture et de lecture, unité de travail par requête.

GET et HEAD n'ont accès qu'au moteur de lecture (PRAGMA query_only) : une écriture
pendant un GET lève une erreur. Les autres méthodes écrivent dans une transaction
BEGIN IMMEDIATE validée par UniteDeTravail si la réponse est un succès. La session de la
requête est fabriquée par socle.portee (SessionProtegee) : elle porte la personne connectée.
"""

import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated, override

import anyio
import anyio.to_thread
from fastapi import Depends
from sqlalchemy import Connection, DateTime, Dialect, Engine, MetaData, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.orm.decl_api import DeclarativeAttributeIntercept
from sqlalchemy.pool import NullPool
from sqlalchemy.types import TypeDecorator
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from socle.erreurs import Introuvable, reponse_erreur, vues_de
from socle.fichiers import envois_de_la_requete
from socle.figer import figer, refuser_si_gelee
from socle.identite import Interdit, Moi, Personne
from socle.mesures import brancher
from socle.reglages import Reglages

journal = logging.getLogger("socle.base")

CONVENTION_DE_NOMMAGE = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
PRAGMAS = (
    "PRAGMA busy_timeout=5000",
    "PRAGMA journal_mode=WAL",
    "PRAGMA synchronous=FULL",
    "PRAGMA journal_size_limit=67108864",
    "PRAGMA cache_size=-8000",
)
TAILLE_POOL = 8
# Validations simultanées : leur propre réserve de fils, pour qu'un commit ne puisse jamais
# attendre un fil occupé par une requête qui attend elle-même le verrou d'écriture de SQLite.
FILS_DE_VALIDATION = 2
_CLE_UNITE = "socle.unite"

type FabriqueDeSession = Callable[[Engine, Personne], Session]


def maintenant() -> datetime:
    return datetime.now(UTC)


class InstantUTC(TypeDecorator[datetime]):
    """Date et heure stockées en UTC sans fuseau, relues avec le fuseau UTC."""

    impl = DateTime
    cache_ok = True

    @override
    def process_bind_param(self, value: object, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if not isinstance(value, datetime):
            # Une date seule (date(2026, 1, 15), paramètre « depuis: date ») n'a ni heure ni fuseau.
            raise TypeError(
                f"InstantUTC reçoit un datetime avec fuseau, pas un {type(value).__name__} ; une "
                "date se compare par datetime.combine(jour, time(), UTC)"
            )
        if value.tzinfo is None:
            raise ValueError("date et heure sans fuseau : utilise datetime.now(UTC)")
        return value.astimezone(UTC).replace(tzinfo=None)

    @override
    def process_result_value(self, value: object, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if not isinstance(value, datetime):
            raise TypeError(f"date et heure attendue, reçu {type(value).__name__}")
        return value.replace(tzinfo=UTC)


class _ClasseDeModele(DeclarativeAttributeIntercept):
    """Métaclasse des modèles : une fois l'app créée (creer_app), un modèle ne change plus.

    Une colonne réaffectée sur la classe (Demande.titre = …) ou un attribut ajouté serait un état
    partagé entre les requêtes et les personnes, et changerait l'ORM sous l'app.
    """

    @override
    def __setattr__(self, nom: str, valeur: object) -> None:
        refuser_si_gelee(self, nom)
        super().__setattr__(nom, valeur)

    @override
    def __delattr__(self, nom: str) -> None:
        refuser_si_gelee(self, nom)
        super().__delattr__(nom)


class Modele(DeclarativeBase, metaclass=_ClasseDeModele):
    metadata = MetaData(naming_convention=CONVENTION_DE_NOMMAGE)


class ModeleProprietaire(Modele):
    """Objet qui appartient à une personne : seuls elle et les rôles prévus le voient."""

    __abstract__ = True

    id: Mapped[int] = mapped_column(primary_key=True)
    proprietaire: Mapped[str] = mapped_column(String(254), index=True)
    cree_le: Mapped[datetime] = mapped_column(InstantUTC(), default=maintenant)
    modifie_le: Mapped[datetime] = mapped_column(
        InstantUTC(), default=maintenant, onupdate=maintenant
    )


class ModeleCommun(Modele):
    """Objet visible par toutes les personnes de l'app ; écriture réservée à un rôle."""

    __abstract__ = True

    id: Mapped[int] = mapped_column(primary_key=True)
    cree_par: Mapped[str] = mapped_column(String(254))
    cree_le: Mapped[datetime] = mapped_column(InstantUTC(), default=maintenant)
    modifie_le: Mapped[datetime] = mapped_column(
        InstantUTC(), default=maintenant, onupdate=maintenant
    )


@dataclass(frozen=True)
class Moteurs:
    ecriture: Engine
    lecture: Engine


def _preparer_connexion(connexion: object, *, lecture: bool, cles_etrangeres: bool) -> None:
    if not isinstance(connexion, sqlite3.Connection):
        raise RuntimeError("pilote SQLite (sqlite3) attendu")
    # Le pilote n'ouvre plus de transaction tout seul : l'événement « begin » s'en charge.
    connexion.isolation_level = None
    for pragma in PRAGMAS:
        connexion.execute(pragma)
    if cles_etrangeres:
        connexion.execute("PRAGMA foreign_keys=ON")
    if lecture:
        connexion.execute("PRAGMA query_only=ON")


def _brancher_sqlite(moteur: Engine, *, lecture: bool, cles_etrangeres: bool = True) -> None:
    debut = "BEGIN" if lecture else "BEGIN IMMEDIATE"

    def connexion_ouverte(connexion: object, _entree: object) -> None:
        _preparer_connexion(connexion, lecture=lecture, cles_etrangeres=cles_etrangeres)

    def transaction_ouverte(connexion: Connection) -> None:
        connexion.exec_driver_sql(debut)

    event.listen(moteur, "connect", connexion_ouverte)
    event.listen(moteur, "begin", transaction_ouverte)


def _verifier_url(url: str) -> None:
    if not url.startswith("sqlite:///"):
        raise RuntimeError("seule une base SQLite est admise")


def _creer_moteur(reglages: Reglages, *, lecture: bool) -> Engine:
    _verifier_url(reglages.url_base)
    moteur = create_engine(reglages.url_base, pool_size=TAILLE_POOL, max_overflow=2, pool_timeout=5)
    _brancher_sqlite(moteur, lecture=lecture)
    if reglages.essais:
        brancher(moteur)
    return moteur


def creer_moteurs(reglages: Reglages) -> Moteurs:
    ecriture = _creer_moteur(reglages, lecture=False)
    return Moteurs(ecriture=ecriture, lecture=_creer_moteur(reglages, lecture=True))


def creer_moteur_migrations(reglages: Reglages) -> Engine:
    """Moteur des migrations : clés étrangères vérifiées à la fin (mode batch), pas pendant."""
    _verifier_url(reglages.url_base)
    moteur = create_engine(reglages.url_base, poolclass=NullPool)
    _brancher_sqlite(moteur, lecture=False, cles_etrangeres=False)
    return moteur


class _Unite:
    """Session de la requête, créée au premier besoin pour la personne connectée."""

    __slots__ = ("_fabrique", "_moteur", "_personne", "_session")

    def __init__(self, moteur: Engine, fabrique: FabriqueDeSession) -> None:
        self._moteur = moteur
        self._fabrique = fabrique
        self._session: Session | None = None
        self._personne: Personne | None = None

    @property
    def a_servi(self) -> bool:
        return self._session is not None

    def session(self, personne: Personne) -> Session:
        if self._session is None:
            self._session = self._fabrique(self._moteur, personne)
            self._personne = personne
        elif personne != self._personne:
            raise RuntimeError("une requête n'a qu'une personne : sa session ne change pas")
        return self._session

    @property
    def a_des_changements(self) -> bool:
        """Objets ajoutés, modifiés ou supprimés dans la session, pas encore écrits."""
        session = self._session
        if session is None:
            return False
        modifies = any(session.is_modified(objet) for objet in session.dirty)
        return bool(session.new or session.deleted or modifies)

    def valider(self) -> None:
        if self._session is not None:
            self._session.commit()

    def annuler(self) -> None:
        if self._session is None:
            return
        try:
            self._session.rollback()
        except Exception:
            journal.exception("échec de l'annulation de la transaction")

    def fermer(self) -> None:
        if self._session is None:
            return
        try:
            self._session.close()
        except Exception:
            journal.exception("échec de la fermeture de la session")
        self._session = None


def _moteurs_de(scope: Scope) -> Moteurs:
    contexte = getattr(getattr(scope.get("app"), "state", None), "socle", None)
    moteurs = getattr(contexte, "moteurs", None)
    if not isinstance(moteurs, Moteurs):
        raise RuntimeError("app.state.socle absent : l'app doit être créée par creer_app")
    return moteurs


def _statut_du_refus(erreur: Exception) -> int:
    """Refus levé pendant la validation (contrôle des écritures) : 403, 404, sinon 500."""
    if isinstance(erreur, Interdit):
        return int(HTTPStatus.FORBIDDEN)
    if isinstance(erreur, Introuvable):
        return int(HTTPStatus.NOT_FOUND)
    return int(HTTPStatus.INTERNAL_SERVER_ERROR)


class UniteDeTravail:
    """Middleware ASGI : une session par requête, validée ou annulée selon la réponse.

    fabrique : fabrique de la session de requête (socle.portee.SessionProtegee), passée par
    creer_app. Les validations ont leur propre réserve de fils (FILS_DE_VALIDATION).
    """

    def __init__(self, app: ASGIApp, *, fabrique: FabriqueDeSession) -> None:
        self.app = app
        self.fabrique = fabrique
        self._fils_de_validation: anyio.CapacityLimiter | None = None

    def _limiteur(self) -> anyio.CapacityLimiter:
        if self._fils_de_validation is None:
            self._fils_de_validation = anyio.CapacityLimiter(FILS_DE_VALIDATION)
        return self._fils_de_validation

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        moteurs = _moteurs_de(scope)
        # Littéral : aucune valeur du code métier ne change la méthode qui écrit.
        ecrit = scope["method"] not in ("GET", "HEAD")
        unite = _Unite(moteurs.ecriture if ecrit else moteurs.lecture, self.fabrique)
        scope[_CLE_UNITE] = unite
        etat = {"commencee": False, "remplacee": False}

        async def envoyer(message: Message) -> None:
            if message["type"] == "http.response.start" and not etat["commencee"]:
                etat["commencee"] = True
                statut = await self._conclure(unite, ecrit=ecrit, statut=int(message["status"]))
                if statut is not None:
                    etat["remplacee"] = True
                    reponse = reponse_erreur(vues_de(scope), statut, scope)
                    await reponse(scope, receive, send)
            if not etat["remplacee"]:
                await send(message)

        try:
            with envois_de_la_requete():  # fichiers envoyés (lire_envoi) de cette requête
                await self.app(scope, receive, envoyer)
        except BaseException:
            unite.annuler()
            raise
        finally:
            unite.fermer()

    async def _conclure(self, unite: _Unite, *, ecrit: bool, statut: int) -> int | None:
        """Valide ou annule ; statut de la page qui remplace la réponse si la validation échoue."""
        if not unite.a_servi:
            return None
        if not ecrit and statut < HTTPStatus.BAD_REQUEST and unite.a_des_changements:
            # GET n'écrit jamais : la modification serait perdue en silence ; on la montre.
            journal.error("un GET a modifié des objets : une écriture passe par un POST")
            unite.annuler()
            return int(HTTPStatus.INTERNAL_SERVER_ERROR)
        if not ecrit or statut >= HTTPStatus.BAD_REQUEST:
            unite.annuler()
            return None
        try:
            await anyio.to_thread.run_sync(unite.valider, limiter=self._limiteur())
        except Exception as erreur:
            statut = _statut_du_refus(erreur)
            if statut == HTTPStatus.INTERNAL_SERVER_ERROR:
                journal.exception("échec de la validation de la transaction")
            else:
                journal.warning("écriture refusée à la validation : %s", erreur)
            unite.annuler()
            return statut
        return None


def session(conn: HTTPConnection, moi: Moi) -> Session:
    """Session de la requête, à la portée de la personne connectée (dépendance du socle)."""
    unite = conn.scope.get(_CLE_UNITE)
    if not isinstance(unite, _Unite):
        raise RuntimeError("UniteDeTravail absente : la session de requête n'existe pas")
    return unite.session(moi)


SessionDep = Annotated[Session, Depends(session)]

figer(__name__)
