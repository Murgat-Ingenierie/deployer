"""Fichiers envoyés : taille bornée, jamais chargés par une liste, relus sous la portée.

- socle.fichiers : un Fichier de plus de TELECHARGEMENT_MAX octets n'existe pas, un fichier de
  plus de TAILLE_FICHIER_MAX ne se garde pas en base, et lire_envoi refuse un envoi trop gros,
  vide ou d'un type non admis (reconnu à ses premiers octets) ;
- un formulaire reçu avec un fichier (Form() et File() dans la même route) laisse le fichier au
  paramètre File() et refuse toujours un champ texte inconnu ;
- chaque colonne de fichier de l'app (colonne_fichier) est différée et lève à une lecture
  implicite : lister() ne la charge jamais, ni une option (undefer, selectinload(…).undefer),
  ni une agrégation (max, group_by) ; le filtre is_not(None), func.count et a_un_fichier
  restent admis ;
- les tests qui parcourent les pages d'autre cherchent dans chaque réponse le contenu de chaque
  fichier d'essai@exemple.fr (parcours.Marqueurs ; test_objets_autrui exige un contenu propre à
  chaque ligne) ;
- chaque fichier d'essai@exemple.fr se relit par son dépôt (Depot.fichier), et reste
  introuvable pour autre@exemple.fr (sans rôle), par le dépôt comme par la page qui le
  télécharge (Content-Disposition: attachment, contenu d'un fichier gardé d'essai). Un
  téléchargement calculé (export CSV des objets de chacun) n'est pas un fichier gardé : ses
  textes sont cherchés par test_objets_autrui comme ceux de toute page ;
- un objet commun ne garde jamais le fichier d'un objet privé (contrôle au flush, sur des
  modèles d'essai) : ni le fichier lu, ni un CSV qui reprend un texte privé, ni un fichier
  calculé (Excel, PDF) dans une requête qui lit des objets privés ; la requête qui lit le
  fichier d'un objet privé n'écrit aucun objet commun (contenu décodé, cellules, base64, nom) ;
  un fichier envoyé (lire_envoi), ou relu d'un objet commun, reste admis.
"""

import base64
import csv
import multiprocessing
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from multiprocessing.queues import Queue

from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import ColumnElement, Engine, Integer, String, create_engine, func
from sqlalchemy.orm import (
    InstrumentedAttribute,
    Mapped,
    Session,
    mapped_column,
    selectinload,
    undefer,
)
from starlette.datastructures import UploadFile

from socle.base import Modele, ModeleCommun, ModeleProprietaire
from socle.erreurs import Introuvable
from socle.fichiers import (
    TAILLE_FICHIER_MAX,
    TELECHARGEMENT_MAX,
    TYPE_CSV,
    TYPE_EXCEL,
    TYPE_PDF,
    Fichier,
    FichierRefuse,
    TypeFichier,
    colonne_fichier,
    envois_de_la_requete,
    lire_envoi,
)
from socle.formulaires import Formulaire
from socle.identite import Personne
from socle.objets import Depot
from socle.portee import RequeteRefusee, SessionProtegee
from tests.socle.parcours import (
    EMAIL_ADMIN,
    EMAIL_AUTRE,
    EMAIL_ESSAI,
    INTERDIT,
    INTROUVABLE,
    LIMITE_PAGES_COMPLETE,
    OK,
    Connecte,
    Remplir,
    chemins_de_depart,
    contexte_socle,
    demander,
    fichiers_gardes,
    parcourir,
    personne_d_essai,
)

PDF = b"%PDF-1.4\n% essai\n"


def _envoi(contenu: bytes, nom: str = "piece.pdf") -> UploadFile:
    return UploadFile(BytesIO(contenu), filename=nom)


def _refus_d_envoi(contenu: bytes, nom: str = "piece.pdf") -> str | None:
    try:
        lire_envoi(_envoi(contenu, nom), champ="piece")
    except FichierRefuse as refus:
        return refus.message
    return None


def _borne_en_base(fichier: Fichier) -> str | None:
    """Refus de l'écriture en base (colonne_fichier), ou None si le fichier y est gardé."""
    try:
        TypeFichier().process_bind_param(fichier, create_engine("sqlite://").dialect)
    except ValueError as refus:
        return str(refus)
    return None


def test_fichier_de_taille_bornee() -> None:
    """Un Fichier en mémoire tient en TELECHARGEMENT_MAX (export rendu par vue.telecharger) ;
    gardé en base (colonne_fichier), en TAILLE_FICHIER_MAX ; chaque refus donne la forme."""
    au_plus = PDF + b"0" * (TAILLE_FICHIER_MAX - len(PDF))
    trop = au_plus + b"0"
    ecarts: list[str] = []
    try:
        Fichier(nom="trop.pdf", type_mime=TYPE_PDF, contenu=PDF + b"0" * TELECHARGEMENT_MAX)
        ecarts.append("Fichier de plus de TELECHARGEMENT_MAX octets créé")
    except ValueError as borne:
        if "Mio" not in str(borne) or "self.exporter(" not in str(borne):
            ecarts.append(f"Fichier trop gros refusé sans sa borne ni sa forme : {borne}")
    juste = Fichier(nom="juste.pdf", type_mime=TYPE_PDF, contenu=au_plus)
    if juste.taille != len(au_plus) or _borne_en_base(juste) is not None:
        ecarts.append("un fichier de TAILLE_FICHIER_MAX octets exactement est refusé")
    export = Fichier(nom="export.pdf", type_mime=TYPE_PDF, contenu=trop)
    refus_en_base = _borne_en_base(export)
    if refus_en_base is None:
        ecarts.append("un fichier de plus de TAILLE_FICHIER_MAX octets est gardé en base")
    elif "vue.telecharger" not in refus_en_base:
        ecarts.append(f"fichier trop gros pour la base refusé sans la forme : {refus_en_base}")
    refus = {
        "trop gros": _refus_d_envoi(trop),
        "vide": _refus_d_envoi(b""),
        "texte annoncé PDF": _refus_d_envoi(b"pas un PDF", "faux.pdf"),
    }
    ecarts += [f"envoi {nom} admis" for nom, message in refus.items() if message is None]
    lu = lire_envoi(_envoi(PDF, "../../etc/facture.pdf"))
    if lu is None or lu.type_mime != TYPE_PDF or lu.nom != "facture.pdf":
        ecarts.append(f"PDF valide mal lu : {lu!r}")
    if lire_envoi(_envoi(b"", "")) is not None:
        ecarts.append("champ laissé vide : None attendu")
    csv = lire_envoi(_envoi(b"titre;montant\n", "export"), types=(TYPE_CSV,))
    if csv is None or csv.nom != "export.csv":
        ecarts.append(f"CSV admis par types=(TYPE_CSV,) mal lu : {csv!r}")
    assert not ecarts, "Fichiers envoyés, bornes non tenues :\n" + "\n".join(ecarts)


def _admis(formulaire: type[Formulaire], corps: dict[str, object]) -> bool:
    try:
        formulaire.model_validate(corps)
    except ValidationError:
        return False
    return True


def test_formulaire_laisse_le_fichier_a_son_parametre() -> None:
    class _Note(Formulaire):
        titre: str

    ecarts: list[str] = []
    if not _admis(_Note, {"titre": "Repas", "justificatif": _envoi(PDF)}):
        ecarts.append("un fichier envoyé à côté du formulaire le fait refuser")
    refuses: dict[str, dict[str, object]] = {
        "texte inconnu": {"titre": "Repas", "inconnu": "x"},
        "fichier dans un champ texte": {"titre": _envoi(PDF)},
    }
    ecarts += [f"{nom} admis" for nom, corps in refuses.items() if _admis(_Note, corps)]
    assert not ecarts, "Formulaire reçu avec un fichier (Form() et File()) :\n" + "\n".join(ecarts)


@dataclass(frozen=True, slots=True)
class _Colonne:
    """Colonne de fichier d'un modèle de l'app."""

    modele: type[ModeleProprietaire | ModeleCommun]
    attribut: InstrumentedAttribute[Fichier | None]

    @property
    def nom(self) -> str:
        return f"{self.modele.__name__}.{self.attribut.key}"


def _colonnes_de_fichier() -> list[_Colonne]:
    colonnes: list[_Colonne] = []
    for mapper in Modele.registry.mappers:
        for propriete in mapper.column_attrs:
            if any(isinstance(c.type, TypeFichier) for c in propriete.columns):
                attribut = getattr(mapper.class_, propriete.key)
                colonnes.append(_Colonne(mapper.class_, attribut))
    return colonnes


def _depots_de(modele: type) -> list[type[Depot[ModeleProprietaire | ModeleCommun]]]:
    pile: list[type] = list(Depot.__subclasses__())
    trouves: list[type[Depot[ModeleProprietaire | ModeleCommun]]] = []
    while pile:
        classe = pile.pop()
        pile.extend(classe.__subclasses__())
        if getattr(classe, "modele", None) is modele and classe.__module__.startswith("app."):
            trouves.append(classe)
    return trouves


def _admin() -> Personne:
    return Personne(EMAIL_ADMIN, frozenset(), admin=True, _bruts=frozenset())


def test_fichiers_jamais_charges_par_une_liste(app_essai: FastAPI, donnees: Remplir) -> None:
    donnees(10)
    admin = _admin()
    lecture = contexte_socle(app_essai).moteurs.lecture
    charges: list[str] = []
    for colonne in _colonnes_de_fichier():
        propriete = colonne.attribut.property
        if not (getattr(propriete, "deferred", False) and getattr(propriete, "raiseload", False)):
            charges.append(f"{colonne.nom}, colonne non différée")
        for depot in _depots_de(colonne.modele):
            with SessionProtegee(lecture, admin) as session:
                try:
                    objets = depot(session, admin).lister(limite=20)
                except RequeteRefusee as refus:
                    charges.append(f"{depot.__name__}.lister() charge {colonne.nom} ({refus})")
                    continue
                if any(colonne.attribut.key in vars(o) for o in objets):
                    charges.append(f"{depot.__name__}.lister() charge {colonne.nom}")
    assert not charges, (
        "Fichiers chargés avec les objets :\n"
        + "\n".join(charges)
        + "\nUn fichier se garde dans colonne_fichier() (socle.fichiers) et se relit par "
        "self.fichier(ident, Modele.colonne)."
    )


def _liens_vers(modele: type) -> list[tuple[type, InstrumentedAttribute[object]]]:
    """(modèle, relation) des relations de l'app qui chargent des objets de `modele`."""
    liens: list[tuple[type, InstrumentedAttribute[object]]] = []
    for mapper in Modele.registry.mappers:
        for relation in mapper.relationships:
            if relation.mapper.class_ is modele:
                liens.append((mapper.class_, getattr(mapper.class_, relation.key)))
    return liens


type _Lecture = Callable[[Depot[ModeleProprietaire | ModeleCommun]], object]


def _lectures_par_option(colonne: _Colonne) -> dict[str, tuple[type, _Lecture]]:
    """Lectures qui chargeraient le fichier avec des objets, par dépôt de quel modèle."""
    modele, attribut = colonne.modele, colonne.attribut
    lectures: dict[str, tuple[type, _Lecture]] = {
        "undefer": (modele, lambda d: d.lister(d.requete().options(undefer(attribut)), limite=20)),
        "max(fichier)": (
            modele,
            lambda d: d.agreger(
                d.requete().with_only_columns(modele.id, func.max(attribut)).group_by(modele.id)
            ),
        ),
        "group_by(fichier)": (
            modele,
            lambda d: d.agreger(
                d.requete().with_only_columns(attribut, func.count()).group_by(attribut)
            ),
        ),
    }
    for source, lien in _liens_vers(modele):
        lectures[f"selectinload({lien}).undefer"] = (source, _avec_option(lien, attribut))
    return lectures


def _avec_option(
    lien: InstrumentedAttribute[object], attribut: InstrumentedAttribute[Fichier | None]
) -> _Lecture:
    """lister() qui charge les objets liés par `lien` avec leur fichier."""
    option = selectinload(lien).undefer(attribut)

    def lecture(depot: Depot[ModeleProprietaire | ModeleCommun]) -> object:
        return depot.lister(depot.requete().options(option), limite=20)

    return lecture


def _formes_admises(colonne: _Colonne) -> dict[str, _Lecture]:
    """Formes admises autour d'un fichier : filtre de présence, compte, a_un_fichier."""
    attribut = colonne.attribut
    return {
        "where(is_not(None))": lambda d: d.compter(d.requete().where(attribut.is_not(None))),
        "func.count(fichier)": lambda d: d.agreger(
            d.requete().with_only_columns(func.count(attribut))
        ),
        "a_un_fichier": lambda d: [
            d.a_un_fichier(o.id, attribut)
            for o in d.lister(d.requete().where(attribut.is_not(None)), limite=3)
        ],
        "a_un_fichier (sans)": lambda d: [
            d.a_un_fichier(o.id, attribut)
            for o in d.lister(d.requete().where(attribut.is_(None)), limite=3)
        ],
    }


def _essayer(lecture: Engine, depot: type, essai: _Lecture) -> str | None:
    """None si la lecture passe, sinon le refus."""
    admin = _admin()
    with SessionProtegee(lecture, admin) as session:
        try:
            essai(depot(session, admin))
        except (RequeteRefusee, ValueError) as refus:
            return f"{type(refus).__name__}: {refus}"
    return None


def test_fichiers_jamais_charges_par_une_option(app_essai: FastAPI, donnees: Remplir) -> None:
    """undefer, selectinload(…).undefer(…), agreger(max ou group_by d'un fichier) : refusés.
    Le filtre is_not(None), func.count(fichier) et a_un_fichier restent admis."""
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    charges: list[str] = []
    en_trop: list[str] = []
    for colonne in _colonnes_de_fichier():
        for nom, (modele, essai) in _lectures_par_option(colonne).items():
            for depot in _depots_de(modele):
                if _essayer(lecture, depot, essai) is None:
                    charges.append(f"{depot.__name__} : {nom} de {colonne.nom} admis")
        for nom, essai in _formes_admises(colonne).items():
            for depot in _depots_de(colonne.modele):
                if (refus := _essayer(lecture, depot, essai)) is not None:
                    en_trop.append(f"{depot.__name__} : {nom} de {colonne.nom} refusé ({refus})")
    assert not charges, (
        "Fichiers chargés par une option ou une agrégation (un fichier se relit par "
        "self.fichier(ident, Modele.colonne), un à la fois) :\n" + "\n".join(charges)
    )
    assert not en_trop, "Formes admises d'un fichier refusées :\n" + "\n".join(en_trop)


@dataclass(frozen=True, slots=True)
class _FichierGarde:
    """Fichier gardé d'un objet d'essai@exemple.fr, lu hors portée."""

    colonne: _Colonne
    ident: int
    contenu: bytes


def _fichiers_d_essai(app: FastAPI) -> list[_FichierGarde]:
    """Chaque fichier gardé d'un objet d'essai@exemple.fr, lu hors portée."""
    return [
        _FichierGarde(
            _Colonne(f.modele, getattr(f.modele, f.colonne)),
            f.ident,
            f.contenu,
        )
        for f in fichiers_gardes(app)
        if f.proprietaire == EMAIL_ESSAI
    ]


def _relectures(app: FastAPI, colonne: _Colonne, ident: int) -> list[str]:
    lecture = contexte_socle(app).moteurs.lecture
    ecarts: list[str] = []
    for email in (EMAIL_ESSAI, EMAIL_AUTRE):
        personne = Personne(email, frozenset(), admin=False, _bruts=frozenset())
        for depot in _depots_de(colonne.modele):
            with SessionProtegee(lecture, personne) as session:
                try:
                    lu: Fichier | None = depot(session, personne).fichier(ident, colonne.attribut)
                except Introuvable:
                    lu = None
            if (lu is not None) != (email == EMAIL_ESSAI):
                ecarts.append(f"{depot.__name__}.fichier({ident}) pour {email} : {lu!r}")
    return ecarts


def test_fichiers_d_essai_introuvables_pour_autre(
    app_essai: FastAPI, connecte: Connecte, donnees: Remplir
) -> None:
    donnees(10)
    fichiers = _fichiers_d_essai(app_essai)
    ecarts = [e for f in fichiers for e in _relectures(app_essai, f.colonne, f.ident)]
    contenus = {f.contenu for f in fichiers}
    profil = personne_d_essai(app_essai, connecte, "essai", EMAIL_ESSAI)
    visite = parcourir(
        profil.client, limite=LIMITE_PAGES_COMPLETE, depart=chemins_de_depart(app_essai)
    )
    telecharges = [
        page.url
        for page in visite.pages
        if page.reponse.statut == OK
        and any("attachment" in v for v in page.reponse.entete("content-disposition"))
        and page.reponse.corps in contenus
    ]
    if fichiers and not telecharges:
        ecarts.append(
            "aucune page ne télécharge un fichier d'essai@exemple.fr : une route GET le rend par "
            "vue.telecharger(self.fichier(ident, Modele.colonne)), et "
            "tests/donnees_fictives/generer.py en donne à chaque personne"
        )
    autre = personne_d_essai(app_essai, connecte, "autre", EMAIL_AUTRE).client
    ecarts += [
        f"GET {url} téléchargé par autre@exemple.fr ({statut})"
        for url in telecharges
        if (statut := demander(autre, "GET", url).statut) not in {INTROUVABLE, INTERDIT}
    ]
    assert not ecarts, "Fichiers d'essai@exemple.fr relus par autrui :\n" + "\n".join(ecarts)


# --- Fichier d'un objet privé gardé par un objet commun (modèles d'essai, processus à part) ----

_REDACTEUR = "redacteur"
_JEAN = "jean.dupont@exemple.fr"
_PDF_DE_JEAN = b"%PDF-1.4\n% arret maladie de jean\n"
_PDF_DU_DOSSIER = b"%PDF-1.4\n% reglement interieur\n"
_PDF_ENVOYE = b"%PDF-1.4\n% fichier envoye par le formulaire\n"
_CSV_DE_JEAN = b"nom;iban\nJean Dupont;FR76 3000 6000 0112 3456 7890 189\n"
type _Garde = Callable[[Session, Personne], None]


def _classeur(textes: list[str]) -> bytes:
    """Classeur Excel minimal (zip compressé) : les textes ne se lisent pas dans ses octets."""
    tampon = BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as classeur:
        classeur.writestr("[Content_Types].xml", "<Types/>")
        cellules = "".join(f"<si><t>{texte}</t></si>" for texte in textes)
        classeur.writestr("xl/sharedStrings.xml", f"<sst>{cellules}</sst>")
    return tampon.getvalue()


def _classeur_de(textes: list[str]) -> Fichier:
    return Fichier(nom="archive.xlsx", type_mime=TYPE_EXCEL, contenu=_classeur(textes))


def _pdf_de(textes: list[str]) -> Fichier:
    lignes = "\n".join(f"({texte}) Tj" for texte in textes)
    return Fichier(nom="archive.pdf", type_mime=TYPE_PDF, contenu=f"%PDF-1.4\n{lignes}\n".encode())


@dataclass(frozen=True, slots=True)
class _Acces:
    """Ce que les cas d'essai font sur les modèles du processus à part : titres des pièces
    privées lues (objets, ou lignes d'agreger), fichier d'une pièce (Depot.fichier), dossier
    commun créé ou renommé, synthèse par jour sans texte privé."""

    titres: Callable[[Session, Personne], list[str]]
    fichier_prive: Callable[[Session, Personne, int], Fichier]
    commun: Callable[[Session, Personne, str, Fichier | None], None]
    renommer: Callable[[Session, Personne, str], None]
    synthese: Callable[[Session, Personne], list[str]]  # titres privés lus par agreger
    par_jour: Callable[[Session, Personne], list[str]]  # nombre de pièces par jour (agreger)


def _titres_puis_envoi(acces: _Acces, session: Session, moi: Personne) -> None:
    """Titres privés lus, puis un fichier envoyé (lire_envoi) gardé par le commun : admis."""
    acces.titres(session, moi)
    envoi = lire_envoi(UploadFile(BytesIO(_PDF_ENVOYE), filename="envoi.pdf"))
    acces.commun(session, moi, "Archives", envoi)


def _refusees_apres_lecture(acces: _Acces) -> dict[str, _Garde]:
    """Fichier calculé (Excel, PDF) des titres privés gardé par un commun ; objet commun écrit
    dans la requête qui lit un fichier privé (pièce 1 : PDF, pièce 2 : CSV de Jean)."""

    def rib(session: Session, moi: Personne) -> str:
        return acces.fichier_prive(session, moi, 2).contenu.decode()

    def cellules(session: Session, moi: Personne) -> str:
        return " ".join(list(csv.reader(rib(session, moi).splitlines(), delimiter=";"))[1])

    def nomme(texte: Callable[[Session, Personne], str]) -> _Garde:
        return lambda s, m: acces.commun(s, m, texte(s, m), None)

    def pdf_prive(session: Session, moi: Personne) -> Fichier:
        return acces.fichier_prive(session, moi, 1)

    def renomme_apres_lecture(session: Session, moi: Personne) -> None:
        pdf_prive(session, moi)
        acces.renommer(session, moi, "Règlement de 2027")

    return {
        "classeur Excel (zip) des titres privés": lambda s, m: acces.commun(
            s, m, "Archives", _classeur_de(acces.titres(s, m))
        ),
        "PDF des titres privés": lambda s, m: acces.commun(
            s, m, "Archives", _pdf_de(acces.titres(s, m))
        ),
        "CSV privé décodé dans un texte du commun": nomme(rib),
        "cellules du CSV privé dans un texte du commun": nomme(cellules),
        "base64 du PDF privé dans un texte du commun": nomme(
            lambda s, m: base64.b64encode(pdf_prive(s, m).contenu).decode()
        ),
        "nom du fichier privé dans un texte du commun": nomme(
            lambda s, m: f"Pièce : {pdf_prive(s, m).nom}"
        ),
        "objet commun modifié dans la requête qui lit un fichier privé": renomme_apres_lecture,
    }


def _lignes_agregees[M: ModeleProprietaire](
    depot: Depot[M], *colonnes: ColumnElement[str] | InstrumentedAttribute[str]
) -> list[str]:
    """Synthèse groupée par les colonnes, avec le nombre de lignes (agreger), en texte : des
    lignes, pas des objets."""
    requete = depot.requete().with_only_columns(*colonnes, func.count()).group_by(*colonnes)
    return [";".join(str(valeur) for valeur in ligne) for ligne in depot.agreger(requete)]


def _refusees_par_agreger(acces: _Acces) -> dict[str, _Garde]:
    """Titres privés d'autrui lus par agreger, repris par un commun : texte, CSV, Excel, PDF."""

    def csv_de(textes: list[str]) -> Fichier:
        return Fichier(nom="synthese.csv", type_mime=TYPE_CSV, contenu="\n".join(textes).encode())

    return {
        "titres privés lus par agreger, dans un texte du commun": lambda s, m: acces.commun(
            s, m, " | ".join(acces.synthese(s, m)), None
        ),
        "CSV des titres privés lus par agreger": lambda s, m: acces.commun(
            s, m, "Archives", csv_de(acces.synthese(s, m))
        ),
        "classeur Excel (zip) des titres privés lus par agreger": lambda s, m: acces.commun(
            s, m, "Archives", _classeur_de(acces.synthese(s, m))
        ),
        "PDF des titres privés lus par agreger": lambda s, m: acces.commun(
            s, m, "Archives", _pdf_de(acces.synthese(s, m))
        ),
    }


def _garder(moteur: Engine, personne: Personne, action: _Garde) -> str | None:
    """Message du refus (au flush, ou d'agreger), ou None si l'objet commun garde son fichier.
    Le relevé des fichiers envoyés (lire_envoi) est ouvert comme pour une requête."""
    with envois_de_la_requete(), SessionProtegee(moteur, personne) as session:
        try:
            action(session, personne)
            session.flush()
        except (RuntimeError, ValueError) as refus:
            return str(refus)
        finally:
            session.rollback()
    return None


def _fichiers_gardes_essayes(sortie: Queue[list[str]]) -> None:
    """Dans un processus à part : ses modèles d'essai ne restent pas dans le registre des tests.

    Chaque fichier d'un objet privé gardé par un objet commun est refusé au flush, avec la forme
    admise, comme tout fichier calculé (Excel, PDF) dans une requête qui lit des objets privés,
    et tout objet commun écrit dans une requête qui lit un fichier privé (contenu décodé,
    cellules, base64, nom). Les titres privés lus en lignes (agreger) comptent comme lus. Un
    fichier envoyé (lire_envoi), un CSV sans texte privé, le fichier d'un commun, un classeur
    calculé sans objet privé lu ou d'une synthèse par jour restent admis.
    """

    class EssaiPiece(ModeleProprietaire):
        __tablename__ = "socle_essai_pieces"
        titre: Mapped[str] = mapped_column(String(200))
        dossier: Mapped[str] = mapped_column(Integer, default="")  # texte sous un type nombre
        fichier: Mapped[Fichier | None] = colonne_fichier()

    class EssaiDossier(ModeleCommun):
        __tablename__ = "socle_essai_dossiers"
        nom: Mapped[str] = mapped_column(String(200))
        piece: Mapped[Fichier | None] = colonne_fichier()

    class DepotPieces(Depot[EssaiPiece]):
        modele = EssaiPiece

    class DepotDossiers(Depot[EssaiDossier]):
        modele = EssaiDossier
        ecrire_commun = _REDACTEUR

    moteur = create_engine("sqlite://")
    Modele.metadata.create_all(moteur)  # base en mémoire, propre à ce processus
    with Session(moteur) as brute:
        brute.add_all(
            [
                EssaiPiece(
                    titre="Arrêt maladie de Jean",
                    dossier="Dossier MDPH de Jean",
                    proprietaire=_JEAN,
                    fichier=Fichier(nom="arret.pdf", type_mime=TYPE_PDF, contenu=_PDF_DE_JEAN),
                ),
                EssaiPiece(
                    titre="Relevé d'identité bancaire",
                    proprietaire=_JEAN,
                    fichier=Fichier(nom="rib-jean.csv", type_mime=TYPE_CSV, contenu=_CSV_DE_JEAN),
                ),
                EssaiDossier(
                    nom="Règlement",
                    cree_par=EMAIL_AUTRE,
                    piece=Fichier(nom="reglement.pdf", type_mime=TYPE_PDF, contenu=_PDF_DU_DOSSIER),
                ),
            ]
        )
        brute.commit()

    def envoye(nom: str = "envoi.pdf", contenu: bytes = _PDF_ENVOYE) -> Fichier:
        return Fichier(nom=nom, type_mime=TYPE_PDF, contenu=contenu)

    def de_jean(session: Session, moi: Personne) -> Fichier:
        return DepotPieces(session, moi).fichier(1, EssaiPiece.fichier)

    def dossier(session: Session, moi: Personne, piece: Fichier) -> None:
        DepotDossiers(session, moi).ajouter(EssaiDossier(nom="Archives", piece=piece))

    def csv_du_titre(session: Session, moi: Personne) -> None:
        titre = DepotPieces(session, moi).obtenir(1).titre
        contenu = f"titre;montant\n{titre};12.50\n".encode()
        dossier(session, moi, Fichier(nom="export.csv", type_mime=TYPE_CSV, contenu=contenu))

    def commun(session: Session, moi: Personne, nom: str, piece: Fichier | None) -> None:
        DepotDossiers(session, moi).ajouter(EssaiDossier(nom=nom[:200], piece=piece))

    def renommer(session: Session, moi: Personne, nom: str) -> None:
        DepotDossiers(session, moi).obtenir_pour_modifier(1).nom = nom

    acces = _Acces(
        titres=lambda s, m: [f"{p.proprietaire};{p.titre}" for p in DepotPieces(s, m).lister()],
        fichier_prive=lambda s, m, ident: DepotPieces(s, m).fichier(ident, EssaiPiece.fichier),
        commun=commun,
        renommer=renommer,
        synthese=lambda s, m: _lignes_agregees(
            DepotPieces(s, m), EssaiPiece.proprietaire, EssaiPiece.titre
        ),
        par_jour=lambda s, m: _lignes_agregees(
            DepotPieces(s, m), func.strftime("%Y-%m-%d", EssaiPiece.cree_le)
        ),
    )

    def lu_puis_envoye(session: Session, moi: Personne) -> None:
        de_jean(session, moi)
        dossier(session, moi, envoye())

    def piece_et_dossier(session: Session, moi: Personne) -> None:
        DepotPieces(session, moi).ajouter(EssaiPiece(titre="Facture", fichier=envoye()))
        dossier(session, moi, envoye("copie.pdf"))

    admin = Personne(EMAIL_ADMIN, frozenset({_REDACTEUR}), admin=True, _bruts=frozenset())
    essai = Personne(EMAIL_ESSAI, frozenset({_REDACTEUR}), admin=False, _bruts=frozenset())
    refusees: dict[str, tuple[Personne, _Garde]] = {
        "fichier lu d'un objet privé": (admin, lambda s, m: dossier(s, m, de_jean(s, m))),
        "même fichier sous un autre nom": (
            admin,
            lambda s, m: dossier(s, m, envoye("copie.pdf", de_jean(s, m).contenu)),
        ),
        "autre fichier, dans la requête qui lit un fichier privé": (admin, lu_puis_envoye),
        "CSV qui reprend le titre d'un objet privé": (admin, csv_du_titre),
        "fichier d'un objet privé neuf, gardé aussi par un commun": (essai, piece_et_dossier),
        **{nom: (admin, garde) for nom, garde in _refusees_apres_lecture(acces).items()},
        **{nom: (admin, garde) for nom, garde in _refusees_par_agreger(acces).items()},
        "texte privé sous un type nombre (Integer), lu par agreger": (
            admin,
            lambda s, m: commun(
                s, m, " | ".join(_lignes_agregees(DepotPieces(s, m), EssaiPiece.dossier)), None
            ),
        ),
    }
    admises: dict[str, tuple[Personne, _Garde]] = {
        "fichier envoyé": (essai, lambda s, m: dossier(s, m, envoye())),
        "CSV de chiffres et d'en-têtes": (
            essai,
            lambda s, m: dossier(
                s, m, Fichier(nom="t.csv", type_mime=TYPE_CSV, contenu=b"mois;total\n1;12.50\n")
            ),
        ),
        "fichier d'un objet commun relu": (
            essai,
            lambda s, m: dossier(s, m, DepotDossiers(s, m).fichier(1, EssaiDossier.piece)),
        ),
        "fichier envoyé (lire_envoi) dans la requête qui lit des objets privés": (
            admin,
            lambda s, m: _titres_puis_envoi(acces, s, m),
        ),
        "classeur calculé sans objet privé lu": (
            essai,
            lambda s, m: commun(s, m, "Archives", _classeur_de(["Janvier"])),
        ),
        "classeur d'une synthèse par jour (agreger), sans texte privé": (
            admin,
            lambda s, m: commun(s, m, "Archives", _classeur_de(acces.par_jour(s, m))),
        ),
    }
    constats = [
        f"admis : {nom}"
        for nom, (qui, action) in refusees.items()
        if (refus := _garder(moteur, qui, action)) is None
        or not ("vue.telecharger" in refus or "recopie" in refus)
    ]
    constats += [
        f"refusé : {nom} ({refus})"
        for nom, (qui, action) in admises.items()
        if (refus := _garder(moteur, qui, action)) is not None
    ]
    sortie.put(constats)


def test_fichier_prive_jamais_garde_par_un_commun() -> None:
    """Contrôle au flush (socle.portee.verifier_recopies) : un objet commun ne garde ni le
    fichier lu d'un objet privé (même renommé), ni un CSV qui reprend un texte privé, ni un
    fichier calculé (Excel, PDF) dans une requête qui lit des objets privés ; la requête qui lit
    le fichier d'un objet privé n'écrit aucun objet commun. Il désigne l'objet privé par un lien
    vers la page qui télécharge sous la portée."""
    contexte = multiprocessing.get_context("spawn")
    sortie: Queue[list[str]] = contexte.Queue()
    processus = contexte.Process(target=_fichiers_gardes_essayes, args=(sortie,))
    processus.start()
    processus.join(timeout=120)
    constats = sortie.get(timeout=5) if processus.exitcode == 0 else [f"code {processus.exitcode}"]
    admis = [c for c in constats if not c.startswith("refusé")]
    assert not admis, "Fichiers d'objets privés gardés par un objet commun :\n" + "\n".join(admis)
    en_trop = [c for c in constats if c.startswith("refusé")]
    assert not en_trop, "Fichiers gardés par un commun : refus en trop :\n" + "\n".join(en_trop)
