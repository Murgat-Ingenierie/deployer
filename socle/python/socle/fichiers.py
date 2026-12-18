"""Fichiers : garder un fichier envoyé, et rendre un fichier à télécharger.

Garder un fichier envoyé (justificatif, devis), une seule forme :
- modèle : justificatif: Mapped[Fichier | None] = colonne_fichier() ; colonne différée, jamais
  chargée avec l'objet (ni par lister(), ni par obtenir(), ni par une liste) : la lire sans le
  dire lève une erreur ;
- page : justificatif: Annotated[UploadFile | None, File(examples=[EXEMPLE_PDF])] = None (même
  route qu'un formulaire Form() admis), puis lire_envoi(justificatif, champ="justificatif") :
  None si aucun fichier n'est choisi (le navigateur envoie un nom vide), sinon Fichier, taille
  bornée (TAILLE_FICHIER_MAX), type reconnu à ses premiers octets (PDF, PNG, JPEG par défaut) ;
  fichier refusé : FichierRefuse, 422 sur la page d'erreur du socle qui nomme le champ et la
  raison. Fichier obligatoire : la même forme, et le service rend Refus si lire_envoi rend None
  (sans fichier déjà joint) ;
- relecture, sur demande seulement : self.fichier(ident, Modele.justificatif) dans le dépôt
  (portée de la personne, Introuvable sinon), puis vue.telecharger(fichier) dans la page ;
  savoir si un fichier est joint : self.a_un_fichier(ident, Modele.justificatif), ou le filtre
  self.requete().where(Modele.justificatif.is_not(None)) ;
- un objet commun ne garde jamais le fichier d'un objet privé (refus au flush) : il désigne
  l'objet privé, et sa page met un lien vers la page qui télécharge sous la portée. Dans une
  requête qui a lu des objets privés, un objet commun ne garde que le fichier envoyé par le
  formulaire de cette requête (lire_envoi) ; dans une requête qui a lu le fichier d'un objet
  privé (self.fichier), aucun objet commun ne s'écrit.

Rendre un fichier calculé (export CSV, Excel, PDF) : Fichier(nom="demandes.csv",
type_mime=TYPE_CSV, contenu=octets) dans le service, puis vue.telecharger(fichier) dans la page ;
toutes les lignes d'un export se lisent par self.exporter(requete) dans le dépôt (par lots, sous
la portée, EXPORT_MAX lignes au plus). Un fichier calculé à partir d'objets privés se rend ainsi
en téléchargement, ou se garde dans un ModeleProprietaire (lu par voir_tout) : jamais dans un
objet commun. Un fichier rendu tient en TELECHARGEMENT_MAX ; un fichier gardé en base, en
TAILLE_FICHIER_MAX.
"""

import hashlib
import json
import re
import unicodedata
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import cast, override
from urllib.parse import quote

from sqlalchemy import Dialect, LargeBinary
from sqlalchemy.orm import MappedColumn, QueryableAttribute, mapped_column
from sqlalchemy.types import TypeDecorator
from starlette.datastructures import UploadFile

from socle.figer import figer

TYPE_PDF = "application/pdf"
TYPE_PNG = "image/png"
TYPE_JPEG = "image/jpeg"
TYPE_CSV = "text/csv; charset=utf-8"
TYPE_EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Type -> (extensions admises, la première par défaut ; libellé pour un message).
_TYPES: dict[str, tuple[tuple[str, ...], str]] = {
    TYPE_PDF: ((".pdf",), "PDF"),
    TYPE_PNG: ((".png",), "PNG"),
    TYPE_JPEG: ((".jpg", ".jpeg"), "JPEG"),
    TYPE_CSV: ((".csv",), "CSV"),
    TYPE_EXCEL: ((".xlsx",), "Excel"),
}
TYPES_ADMIS = frozenset(_TYPES)
TYPES_JUSTIFICATIF = (TYPE_PDF, TYPE_PNG, TYPE_JPEG)
# Premiers octets de chaque type (le CSV est un texte UTF-8 sans octet nul).
_SIGNATURES = {
    TYPE_PDF: b"%PDF-",
    TYPE_PNG: b"\x89PNG\r\n\x1a\n",
    TYPE_JPEG: b"\xff\xd8\xff",
    TYPE_EXCEL: b"PK\x03\x04",
}
MIO = 1024 * 1024
TAILLE_FICHIER_MAX = 5 * MIO  # sous socle.securite.CORPS_MAX (10 Mio) : un envoi tient en entier
# Fichier rendu par vue.telecharger (export de EXPORT_MAX lignes) : en mémoire, jamais gardé en
# base au-delà de TAILLE_FICHIER_MAX (colonne_fichier le refuse à l'écriture).
TELECHARGEMENT_MAX = 20 * MIO
_FORME_EXPORT_PLUS_PETIT = (
    "un export plus gros se filtre (période, statut) : self.exporter(self.requete().where(…)) "
    "dans le dépôt"
)
# Empreintes (sha256) des fichiers rendus par lire_envoi pendant la requête en cours : relevé
# ouvert par le socle à chaque requête HTTP (UniteDeTravail). Dans une requête qui lit un objet
# privé, un objet commun ne garde qu'un de ces fichiers (socle.portee.verifier_recopies).
_ENVOIS_DE_LA_REQUETE: ContextVar[set[str] | None] = ContextVar("socle_envois", default=None)
NOM_MAX = 120
_HORS_NOM = re.compile(r"[^\w .()\-]+")
_ENTETE = b"socle-fichier-1\n"
FORME_COLONNE_FICHIER = (
    "colonne_fichier() de socle.fichiers (justificatif: Mapped[Fichier | None] = "
    "colonne_fichier()), différée et jamais chargée avec l'objet ; relue par "
    "self.fichier(ident, Modele.justificatif) dans le dépôt"
)


class FichierRefuse(ValueError):
    """Fichier envoyé refusé (trop gros, vide, type non admis) : 422, message au champ."""

    def __init__(self, champ: str, message: str) -> None:
        super().__init__(f"{champ} : {message}")
        self.champ = champ
        self.message = message


def _nom_propre(nom: str, type_mime: str) -> str:
    """Nom sans chemin ni caractère spécial, borné, avec l'extension de son type."""
    base = unicodedata.normalize("NFC", nom.replace("\\", "/").rsplit("/", 1)[-1])
    base = _HORS_NOM.sub("_", base).strip(" ._")[:NOM_MAX].strip(" ._")
    extensions = _TYPES[type_mime][0]
    if not base:
        base = "fichier"
    if not base.casefold().endswith(extensions):
        base = base[: NOM_MAX - len(extensions[0])] + extensions[0]
    return base


@dataclass(frozen=True, slots=True)
class Fichier:
    """Fichier en mémoire : nom (nettoyé), type (TYPES_ADMIS), contenu (TELECHARGEMENT_MAX au
    plus ; TAILLE_FICHIER_MAX pour un fichier gardé en base). Ni chemin, ni fichier du disque."""

    nom: str
    type_mime: str
    contenu: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if self.type_mime not in TYPES_ADMIS:
            raise ValueError(
                f"Fichier : type {self.type_mime!r} non admis ; types admis : TYPE_PDF, "
                "TYPE_PNG, TYPE_JPEG, TYPE_CSV, TYPE_EXCEL (socle.fichiers)"
            )
        if not isinstance(self.contenu, bytes):
            raise TypeError("Fichier : le contenu est en octets (texte.encode(), classeur.read())")
        if len(self.contenu) > TELECHARGEMENT_MAX:
            raise ValueError(
                f"Fichier : plus de {TELECHARGEMENT_MAX // MIO} Mio ; {_FORME_EXPORT_PLUS_PETIT}"
            )
        if not isinstance(self.nom, str):
            raise TypeError("Fichier : le nom est un texte")
        object.__setattr__(self, "nom", _nom_propre(self.nom, self.type_mime))

    @property
    def taille(self) -> int:
        return len(self.contenu)


def disposition(fichier: Fichier) -> str:
    """En-tête Content-Disposition d'un téléchargement : nom ASCII, et nom exact (RFC 6266)."""
    ascii_seul = unicodedata.normalize("NFKD", fichier.nom).encode("ascii", "ignore").decode()
    ascii_seul = ascii_seul.replace('"', "").replace("\\", "") or "fichier"
    return f"attachment; filename=\"{ascii_seul}\"; filename*=UTF-8''{quote(fichier.nom)}"


class TypeFichier(TypeDecorator[Fichier]):
    """Fichier gardé en base (BLOB) : nom et type en tête, puis le contenu. Taille bornée à
    TAILLE_FICHIER_MAX ; une autre valeur est refusée à l'écriture."""

    impl = LargeBinary
    cache_ok = True

    @property
    @override
    def python_type(self) -> type[Fichier]:
        return Fichier

    @override
    def process_bind_param(self, value: Fichier | None, dialect: Dialect) -> bytes | None:
        if value is None:
            return None
        if not isinstance(value, Fichier):
            raise TypeError(
                f"colonne_fichier() reçoit un Fichier (lire_envoi(...)), pas {type(value).__name__}"
            )
        if value.taille > TAILLE_FICHIER_MAX:
            raise ValueError(
                f"colonne_fichier() : fichier de plus de {TAILLE_FICHIER_MAX // MIO} Mio, non "
                "gardé en base ; un fichier calculé plus gros se rend par vue.telecharger(fichier) "
                f"; {_FORME_EXPORT_PLUS_PETIT}"
            )
        entete = json.dumps({"nom": value.nom, "type": value.type_mime}).encode()
        return _ENTETE + entete + b"\n" + value.contenu

    @override
    def process_result_value(self, value: object, dialect: Dialect) -> Fichier | None:
        if value is None:
            return None
        brut = bytes(cast("bytes", value))
        if not brut.startswith(_ENTETE):
            raise ValueError("colonne_fichier() : valeur en base illisible (écrite hors du socle)")
        entete, _, contenu = brut[len(_ENTETE) :].partition(b"\n")
        lu = json.loads(entete)
        return Fichier(nom=str(lu["nom"]), type_mime=str(lu["type"]), contenu=contenu)


def colonne_fichier() -> MappedColumn[Fichier | None]:
    """Colonne d'un fichier envoyé : différée, et sa lecture implicite lève une erreur (jamais
    chargée par une liste) ; facultative."""
    colonne: MappedColumn[Fichier | None] = mapped_column(
        TypeFichier(), nullable=True, deferred=True, deferred_raiseload=True
    )
    return colonne


def est_colonne_fichier(attribut: object) -> bool:
    """Attribut de modèle déclaré par colonne_fichier()."""
    if not isinstance(attribut, QueryableAttribute):
        return False
    colonnes = getattr(attribut.property, "columns", ())
    return any(isinstance(getattr(c, "type", None), TypeFichier) for c in colonnes)


def empreinte_de_contenu(contenu: bytes) -> str:
    """Empreinte (sha256) d'un contenu : le même fichier, quel que soit son nom."""
    return hashlib.sha256(contenu).hexdigest()


@contextmanager
def envois_de_la_requete() -> Iterator[None]:
    """Relevé des fichiers envoyés (lire_envoi) pendant une requête : ouvert par le socle
    (UniteDeTravail), fermé à la fin de la requête."""
    jeton = _ENVOIS_DE_LA_REQUETE.set(set())
    try:
        yield
    finally:
        _ENVOIS_DE_LA_REQUETE.reset(jeton)


def envoye_dans_la_requete(fichier: Fichier) -> bool:
    """Vrai si lire_envoi a rendu ce contenu pendant la requête en cours."""
    envois = _ENVOIS_DE_LA_REQUETE.get()
    return envois is not None and empreinte_de_contenu(fichier.contenu) in envois


def _type_reconnu(contenu: bytes, types: Collection[str]) -> str | None:
    for type_mime in types:
        signature = _SIGNATURES.get(type_mime)
        if signature is not None and contenu.startswith(signature):
            return type_mime
    if TYPE_CSV in types and b"\x00" not in contenu:
        try:
            contenu.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None
        return TYPE_CSV
    return None


def lire_envoi(
    envoi: UploadFile | None,
    *,
    champ: str = "fichier",
    types: Collection[str] = TYPES_JUSTIFICATIF,
    taille_max: int = TAILLE_FICHIER_MAX,
) -> Fichier | None:
    """Fichier envoyé par un formulaire (UploadFile), lu en entier mais borné : None si le champ
    est resté vide ; FichierRefuse (422) s'il est trop gros, vide ou d'un type non admis (type
    reconnu à ses premiers octets, jamais au nom ni au type annoncé)."""
    if not 1 <= taille_max <= TAILLE_FICHIER_MAX:
        raise ValueError(f"taille_max entre 1 et TAILLE_FICHIER_MAX ({TAILLE_FICHIER_MAX})")
    if inconnus := set(types) - TYPES_ADMIS:
        raise ValueError(f"types non admis : {sorted(inconnus)} ; voir TYPES_ADMIS")
    if envoi is None:
        return None
    envoi.file.seek(0)
    contenu = envoi.file.read(taille_max + 1)
    nom = envoi.filename or ""
    if not contenu and not nom:
        return None  # aucun fichier choisi
    if len(contenu) > taille_max:
        raise FichierRefuse(champ, f"Le fichier dépasse {_taille_lisible(taille_max)}.")
    if not contenu:
        raise FichierRefuse(champ, "Le fichier est vide.")
    type_mime = _type_reconnu(contenu, types)
    if type_mime is None:
        libelles = [_TYPES[t][1] for t in _TYPES if t in types]
        raise FichierRefuse(champ, f"Type de fichier non admis : {', '.join(libelles)} seulement.")
    if (envois := _ENVOIS_DE_LA_REQUETE.get()) is not None:
        envois.add(empreinte_de_contenu(contenu))
    return Fichier(nom=nom, type_mime=type_mime, contenu=contenu)


def _taille_lisible(octets: int) -> str:
    if octets >= MIO:
        return f"{octets / MIO:g} Mo"
    return f"{max(octets // 1024, 1)} Ko"


figer(__name__)
