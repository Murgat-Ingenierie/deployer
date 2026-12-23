"""Volumes : au-delà de LIMITE_MAX lignes, aucune liste coupée en silence ; agrégations sous la
portée.

- donnees(LIMITE_MAX + 1) : plus de lignes qu'une lecture n'en rend. Chaque page de chaque
  profil se sert sans erreur serveur : une page qui lit tout sans pagination lève TropDeLignes
  (page 500 qui le nomme, avec la forme admise) au lieu de montrer une liste coupée et de faux
  totaux ;
- lister() de chaque dépôt de l'app lève TropDeLignes au-delà de LIMITE_MAX ;
- agreger() de chaque dépôt d'un ModeleProprietaire, groupé par propriétaire : essai@exemple.fr
  ne compte que ses lignes, un rôle voir_tout et l'admin comptent celles de tout le monde ; de
  même groupé par mois (expression ou label) et depuis une relation jointe (budget par budget) ;
- agreger() lève TropDeLignes au-delà de LIMITE_MAX groupes, jamais une synthèse coupée ;
- exporter() lit sous la portée, par lots, toutes les lignes (au-delà de LIMITE_MAX), sans
  charger les fichiers, et lève TropDeLignes au-delà de son maximum ;
- la pagination du socle garde les filtres d'une liste (parametres=) d'une page à l'autre.
"""

from collections import Counter
from collections.abc import Callable, Iterable
from typing import TypeGuard, cast

from fastapi import FastAPI
from sqlalchemy import Engine, Select, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session, class_mapper

from socle.base import ModeleCommun, ModeleProprietaire
from socle.fichiers import TypeFichier
from socle.identite import Personne
from socle.objets import LIMITE_MAX, PAR_PAGE_MAX, Depot, Page, TropDeLignes
from socle.portee import SessionProtegee, regles_de
from tests.socle.parcours import (
    EMAIL_ADMIN,
    EMAIL_ESSAI,
    LIMITE_PAGES,
    Connecte,
    Remplir,
    chemins_de_depart,
    contexte_socle,
    est_erreur_serveur,
    parcourir,
    profils,
)

_FORME = (
    "une liste à l'écran se pagine (self.paginer(numero, requete=…)) ; un total ou une synthèse "
    "se calcule dans le dépôt (self.compter, self.somme, self.agreger avec group_by)"
)


type _DepotApp = type[Depot[ModeleProprietaire | ModeleCommun]]


def _depots_de_l_app() -> list[_DepotApp]:
    pile: list[type] = list(Depot.__subclasses__())
    trouves: list[_DepotApp] = []
    while pile:
        classe = pile.pop()
        pile.extend(classe.__subclasses__())
        if getattr(classe, "modele", None) is not None and classe.__module__.startswith("app."):
            trouves.append(classe)
    return sorted(trouves, key=lambda c: c.__name__)


def _est_prive(depot: _DepotApp) -> TypeGuard[type[Depot[ModeleProprietaire]]]:
    return issubclass(depot.modele, ModeleProprietaire)


def _depots_prives() -> list[type[Depot[ModeleProprietaire]]]:
    return [depot for depot in _depots_de_l_app() if _est_prive(depot)]


def test_pages_au_dela_d_une_lecture(
    app_essai: FastAPI, connecte: Connecte, donnees: Remplir
) -> None:
    donnees(LIMITE_MAX + 1)
    depart = chemins_de_depart(app_essai)
    constats = [
        f"{profil.nom} GET {page.url} -> {page.reponse.statut} ({page.reponse.exception})"
        for profil in profils(app_essai, connecte)
        for page in parcourir(profil.client, limite=LIMITE_PAGES, depart=depart).pages
        if est_erreur_serveur(page.reponse.statut)
    ]
    assert not constats, (
        f"Pages en erreur avec {LIMITE_MAX + 1} lignes par table :\n"
        + "\n".join(constats)
        + f"\n{_FORME}"
    )


def _coupes(lecture: Engine, depot: _DepotApp, admin: Personne, total: int) -> list[str]:
    """lister() sans limite lève TropDeLignes ; limite= au-delà de PAR_PAGE_MAX est refusée."""
    coupes: list[str] = []
    for limite in (None, LIMITE_MAX, PAR_PAGE_MAX + 1):
        with SessionProtegee(lecture, admin) as session:
            try:
                lus = len(depot(session, admin).lister(limite=limite))
            except (TropDeLignes, ValueError):
                continue
        coupes.append(f"{depot.__name__}.lister(limite={limite}) rend {lus} lignes sur {total}")
    return coupes


def test_lister_ne_coupe_jamais_en_silence(app_essai: FastAPI, donnees: Remplir) -> None:
    donnees(LIMITE_MAX + 1)
    admin = Personne(EMAIL_ADMIN, frozenset(), admin=True, _bruts=frozenset())
    lecture = contexte_socle(app_essai).moteurs.lecture
    essayes: list[str] = []
    coupes: list[str] = []
    for depot in _depots_de_l_app():
        with Session(lecture) as brute:
            total = brute.scalar(select(func.count()).select_from(depot.modele)) or 0
        if total <= LIMITE_MAX:
            continue
        essayes.append(depot.__name__)
        coupes += _coupes(lecture, depot, admin, total)
    assert essayes or not _depots_prives(), (
        f"Aucun dépôt de l'app n'a plus de {LIMITE_MAX} lignes après donnees({LIMITE_MAX + 1}) : "
        "tests/donnees_fictives/generer.py crée `taille` lignes dans la table principale (un "
        "ModeleProprietaire), réparties entre les e-mails."
    )
    assert not coupes, "Listes coupées en silence :\n" + "\n".join(coupes)


def _par_proprietaire(
    lecture: Engine, depot: type[Depot[ModeleProprietaire]], personne: Personne
) -> set[tuple[tuple[str, int], ...]]:
    """Comptes par propriétaire, par agreger() : requête du dépôt en session protégée, puis
    select() nu en session simple (agreger pose alors la portée lui-même). Un seul résultat
    attendu."""
    modele = depot.modele
    resultats: set[tuple[tuple[str, int], ...]] = set()
    for protegee in (True, False):
        with SessionProtegee(lecture, personne) if protegee else Session(lecture) as session:
            lu = depot(session, personne)
            depart = lu.requete() if protegee else select(modele)
            requete = depart.with_only_columns(modele.proprietaire, func.count()).group_by(
                modele.proprietaire
            )
            resultats.add(tuple(sorted((e, int(n)) for e, n in lu.agreger(requete))))
    return resultats


def _personnes(modele: type) -> dict[str, Personne]:
    voir_tout = sorted(regles_de(modele).voir_tout)
    personnes = {
        "essai": Personne(EMAIL_ESSAI, frozenset(), admin=False, _bruts=frozenset()),
        "admin": Personne(EMAIL_ADMIN, frozenset(), admin=True, _bruts=frozenset()),
    }
    personnes.update(
        {
            f"rôle {role}": Personne(EMAIL_ESSAI, frozenset({role}), False, frozenset())
            for role in voir_tout
        }
    )
    return personnes


def test_agregation_sous_la_portee(app_essai: FastAPI, donnees: Remplir) -> None:
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    ecarts: list[str] = []
    privees = _depots_prives()
    for depot in privees:
        modele = depot.modele
        with Session(lecture) as brute:
            requete = select(modele.proprietaire, func.count()).group_by(modele.proprietaire)
            toutes = Counter({email: int(nombre) for email, nombre in brute.execute(requete)})
        for nom, personne in _personnes(modele).items():
            attendu = toutes if nom != "essai" else Counter({EMAIL_ESSAI: toutes[EMAIL_ESSAI]})
            voulu = {tuple(sorted((+attendu).items()))}
            if (obtenu := _par_proprietaire(lecture, depot, personne)) != voulu:
                ecarts.append(f"{depot.__name__}, {nom} : {obtenu}, attendu {voulu}")
    assert not ecarts, "Agrégations hors de la portée :\n" + "\n".join(ecarts)


def _agregations_hors_forme(lu: Depot[ModeleProprietaire]) -> list[str]:
    """agreger() de requêtes hors forme : chacune est refusée (ValueError, avec la forme). Un
    texte d'un objet privé sort entier (la session retient alors l'identité qu'il porte)."""
    modele = lu.modele
    groupee = lu.requete().with_only_columns(modele.proprietaire, modele.id)
    comptes = lu.requete().with_only_columns(modele.proprietaire, func.count())
    personne = func.substr(modele.proprietaire, 1, func.instr(modele.proprietaire, "@") - 1)
    decoupe = lu.requete().with_only_columns(personne, func.count())
    assemble = lu.requete().with_only_columns(modele.proprietaire + " (total)", func.count())
    essais = (
        ("une colonne ni groupée ni agrégée", "ni groupées ni agrégées", groupee),
        ("une limite", "ni limit, ni offset", comptes.limit(3)),
        ("l'e-mail du propriétaire découpé (substr, instr)", "se sélectionne entier", decoupe),
        ("un texte assemblé autour du propriétaire (||)", "se sélectionne entier", assemble),
    )
    ecarts: list[str] = []
    for defaut, forme, requete in essais:
        try:
            lu.agreger(requete.group_by(modele.proprietaire))
        except ValueError as refus:
            if forme in str(refus):
                continue
        ecarts.append(f"agreger() admet {defaut} (refus attendu : « {forme} »)")
    return ecarts


def test_agregation_refuse_une_colonne_ni_groupee_ni_agregee(
    app_essai: FastAPI, donnees: Remplir
) -> None:
    donnees(1)
    essai = Personne(EMAIL_ESSAI, frozenset(), admin=False, _bruts=frozenset())
    ecarts: list[str] = []
    for depot in _depots_prives()[:1]:
        with SessionProtegee(contexte_socle(app_essai).moteurs.lecture, essai) as session:
            ecarts += _agregations_hors_forme(depot(session, essai))
    assert not ecarts, "Agrégations hors forme admises :\n" + "\n".join(ecarts)


def test_agreger_ne_coupe_jamais_en_silence(app_essai: FastAPI, donnees: Remplir) -> None:
    """Plus de LIMITE_MAX groupes : TropDeLignes, jamais une synthèse coupée à LIMITE_MAX."""
    donnees(LIMITE_MAX + 1)
    admin = Personne(EMAIL_ADMIN, frozenset(), admin=True, _bruts=frozenset())
    lecture = contexte_socle(app_essai).moteurs.lecture
    essayes: list[str] = []
    coupes: list[str] = []
    for depot in _depots_de_l_app():
        modele = depot.modele
        with Session(lecture) as brute:
            total = brute.scalar(select(func.count()).select_from(modele)) or 0
        if total <= LIMITE_MAX:
            continue
        essayes.append(depot.__name__)
        with SessionProtegee(lecture, admin) as session:
            lu = depot(session, admin)
            requete = lu.requete().with_only_columns(modele.id, func.count()).group_by(modele.id)
            try:
                groupes = len(lu.agreger(requete))
            except TropDeLignes:
                continue
        coupes.append(f"{depot.__name__}.agreger() rend {groupes} groupes sur {total}")
    assert essayes or not _depots_prives(), (
        f"Aucun dépôt de l'app n'a plus de {LIMITE_MAX} lignes après donnees({LIMITE_MAX + 1})."
    )
    assert not coupes, "Agrégations coupées en silence :\n" + "\n".join(coupes)


type _Synthese = Callable[[Select[tuple[object, ...]]], Select[tuple[object, ...]]]


def _syntheses(modele: type[ModeleProprietaire]) -> dict[str, _Synthese]:
    """Synthèses admises, depuis une requête du modèle : par mois de cree_le (même expression,
    deux expressions égales, label), et depuis chaque relation vers un autre modèle (première
    colonne du modèle joint ; fonction du modèle joint et mois du modèle, groupés ensemble)."""
    jour = modele.cree_le
    mois = func.strftime("%Y-%m", jour)
    etiquette = func.strftime("%Y-%m", jour).label("mois")
    syntheses: dict[str, _Synthese] = {
        "par mois": lambda r: r.with_only_columns(mois, func.count()).group_by(mois),
        "par mois, deux expressions égales": lambda r: r.with_only_columns(
            func.strftime("%Y-%m", jour), func.count(modele.id)
        ).group_by(func.strftime("%Y-%m", jour)),
        "par mois, label": lambda r: r.with_only_columns(etiquette, func.count()).group_by(
            etiquette
        ),
    }
    for relation in class_mapper(modele).relationships:
        if not relation.uselist:
            cible = relation.mapper.class_
            lien = getattr(modele, relation.key)
            syntheses[f"jointe par {relation.key}"] = _jointe(modele, cible.id, lien)
            syntheses[f"jointe par {relation.key} et par mois"] = _jointe_par_mois(
                modele, cible.id, lien
            )
    return syntheses


def _jointe(
    modele: type[ModeleProprietaire],
    cle: InstrumentedAttribute[int],
    lien: InstrumentedAttribute[object],
) -> _Synthese:
    """Par objet lié : la première colonne vient du modèle joint (Budget.id)."""

    def synthese(requete: Select[tuple[object, ...]]) -> Select[tuple[object, ...]]:
        jointe = requete.with_only_columns(cle, func.count(modele.id)).join(lien).group_by(cle)
        return cast("Select[tuple[object, ...]]", jointe)

    return synthese


def _jointe_par_mois(
    modele: type[ModeleProprietaire],
    cle: InstrumentedAttribute[int],
    lien: InstrumentedAttribute[object],
) -> _Synthese:
    """Par objet lié et par mois, en jointure externe : deux fonctions sur deux modèles
    (func.coalesce(Budget.id, 0) et func.strftime(…, Demande.cree_le)), groupées ensemble."""

    def synthese(requete: Select[tuple[object, ...]]) -> Select[tuple[object, ...]]:
        groupe = func.coalesce(cle, 0)
        mois = func.strftime("%Y-%m", modele.cree_le)
        colonnes = requete.with_only_columns(groupe, mois, func.count(modele.id))
        return cast("Select[tuple[object, ...]]", colonnes.outerjoin(lien).group_by(groupe, mois))

    return synthese


def _total(lignes: object) -> int:
    """Somme de la dernière colonne (le compte) des lignes d'une synthèse."""
    return sum(int(str(ligne[-1])) for ligne in lignes) if isinstance(lignes, Iterable) else -1


def _ecarts_de_synthese(
    lecture: Engine, depot: type[Depot[ModeleProprietaire]], nom: str, synthese: _Synthese
) -> list[str]:
    """Total compté pour essai par agreger(), depuis self.requete() en session protégée et
    depuis un select() nu en session simple, comparé à celui de ses seules lignes."""
    modele = depot.modele
    essai = Personne(EMAIL_ESSAI, frozenset(), admin=False, _bruts=frozenset())
    nu: Select[tuple[object, ...]] = select(modele)
    with Session(lecture) as brute:
        voulu = _total(brute.execute(synthese(nu).where(modele.proprietaire == EMAIL_ESSAI)))
    obtenus: list[int] = []
    for protegee in (True, False):
        with SessionProtegee(lecture, essai) if protegee else Session(lecture) as session:
            lu = depot(session, essai)
            try:
                depart = cast("Select[tuple[object, ...]]", lu.requete()) if protegee else nu
                obtenus.append(_total(lu.agreger(synthese(depart))))
            except (ValueError, AttributeError) as refus:  # AttributeError : comparaison en 500
                return [f"{depot.__name__}, {nom} : refusée ({type(refus).__name__}: {refus})"]
    if any(obtenu != voulu for obtenu in obtenus):
        return [f"{depot.__name__}, {nom} : essai compte {obtenus}, attendu {voulu}"]
    return []


def test_syntheses_par_mois_et_jointes_sous_la_portee(app_essai: FastAPI, donnees: Remplir) -> None:
    """Par mois (expression ou label) et depuis une relation jointe : admis, sous la portée,
    depuis self.requete() comme depuis un select() nu (agreger pose alors la portée)."""
    donnees(10)
    lecture = contexte_socle(app_essai).moteurs.lecture
    ecarts = [
        ecart
        for depot in _depots_prives()
        for nom, synthese in _syntheses(depot.modele).items()
        for ecart in _ecarts_de_synthese(lecture, depot, nom, synthese)
    ]
    assert not ecarts, "Synthèses refusées ou hors de la portée :\n" + "\n".join(ecarts)


def _fichiers_charges(objets: list[object]) -> list[str]:
    return sorted(
        {
            f"{type(o).__name__}.{a.key}"
            for o in objets
            for a in class_mapper(type(o)).column_attrs
            if any(isinstance(c.type, TypeFichier) for c in a.columns) and a.key in vars(o)
        }
    )


def _ecarts_d_export(
    lecture: Engine, depot: type[Depot[ModeleProprietaire]], nom: str, personne: Personne
) -> tuple[int, list[str]]:
    """Lignes exportées pour `personne`, et ce qui cloche : fichier chargé, maximum dépassé
    sans TropDeLignes."""
    ecarts: list[str] = []
    with SessionProtegee(lecture, personne) as session:
        lu = depot(session, personne)
        objets: list[object] = list(lu.exporter())
        if charges := _fichiers_charges(objets):
            ecarts.append(f"{depot.__name__}.exporter() charge {charges}")
        if len(objets) > LIMITE_MAX:
            try:
                coupe = len(list(lu.exporter(maximum=LIMITE_MAX)))
            except TropDeLignes:
                return len({id(o) for o in objets}), ecarts
            ecarts.append(f"{depot.__name__}, {nom} : exporter(maximum={LIMITE_MAX}) rend {coupe}")
    return len({id(o) for o in objets}), ecarts


def test_exporter_lit_tout_sous_la_portee(app_essai: FastAPI, donnees: Remplir) -> None:
    """exporter() : toutes les lignes de la portée (au-delà de LIMITE_MAX, par lots), sans
    fichier chargé ; au-delà de maximum, TropDeLignes."""
    donnees(LIMITE_MAX + 1)
    lecture = contexte_socle(app_essai).moteurs.lecture
    ecarts: list[str] = []
    for depot in _depots_prives():
        modele = depot.modele
        with Session(lecture) as brute:
            requete = select(modele.proprietaire, func.count()).group_by(modele.proprietaire)
            toutes = Counter({email: int(nombre) for email, nombre in brute.execute(requete)})
        for nom, personne in _personnes(modele).items():
            attendu = toutes.total() if nom != "essai" else toutes[EMAIL_ESSAI]
            lues, defauts = _ecarts_d_export(lecture, depot, nom, personne)
            ecarts += defauts
            if lues != attendu:
                ecarts.append(f"{depot.__name__}, {nom} : {lues} lignes sur {attendu}")
    assert not ecarts, "Exports incomplets ou hors de la portée :\n" + "\n".join(ecarts)


def test_pagination_garde_les_filtres(app_essai: FastAPI) -> None:
    """parametres= : chaque lien de page reprend les filtres non vides, encodés ; sans lui,
    seulement le numéro."""
    gabarit = contexte_socle(app_essai).vues.get_template("socle/composants/pagination.html")
    page: Page[ModeleProprietaire] = Page(elements=[], numero=2, par_page=10, total=35)
    sans = gabarit.render(page=page, adresse="/demandes")
    filtres = {"statut": None, "mois": "2026-01", "q": "a&b", "vide": ""}
    avec = gabarit.render(page=page, adresse="/demandes", parametres=filtres)
    attendus = {
        sans: ['href="/demandes?page=1"', 'href="/demandes?page=3"'],
        avec: [
            'href="/demandes?mois=2026-01&amp;q=a%26b&amp;page=1"',
            'href="/demandes?mois=2026-01&amp;q=a%26b&amp;page=3"',
        ],
    }
    manquants = [lien for rendu, liens in attendus.items() for lien in liens if lien not in rendu]
    assert not manquants, f"Pagination qui perd les filtres : {manquants}\n{avec}"
