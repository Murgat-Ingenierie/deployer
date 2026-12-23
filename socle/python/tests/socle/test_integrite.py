"""Intégrité du socle à l'exécution : l'app ne le modifie pas, il se vérifie au démarrage.

- chaque module du socle est figé : aucun de ses noms ne se réaffecte, ne s'ajoute ni ne se
  supprime (une constante de sécurité ne se change pas depuis l'app) ;
- le cadre posé par creer_app est intact une fois l'app démarrée : chemins inconnus servis par le
  socle, gabarits sous bac à sable, démarrage vérifié ;
- une app dont le cadre change après creer_app ne sert aucune page (refus au démarrage, ou à
  chaque requête si le démarrage est contourné) : attribut de l'app ou du routeur ajouté ou
  remplacé, pile des middlewares posée à la main, réglage d'un middleware changé sur place,
  crochet de démarrage, méthode de la pile remplacée dans sa classe (FastAPI, Starlette,
  APIRouter, Router, APIRoute, Route, Mount), méthode d'une classe du socle remplacée, bac à
  sable des gabarits changé (échappement, chargeur, politiques, finalize), fichiers statiques
  élargis (dossiers, liens symboliques, chemin du montage) ;
- chaque classe du socle et du cadre (modules de routage, d'application, de middlewares et de
  requêtes de Starlette et FastAPI) est relevée : une méthode remplacée, même par une copie, ou
  dont le code change sur place, est signalée ; une fonction de ces modules remplacée aussi ;
- les gabarits n'atteignent ni Python ni le système, et |tojson échappe chaque guillemet ;
- un envoi de plus de 10 Mo est refusé (413), sans être lu au-delà, annoncé ou non.
"""

import functools
import html
import importlib
import json
import pkgutil
import types
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import FunctionType, ModuleType
from typing import cast, override

import anyio
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from jinja2 import BaseLoader, ChoiceLoader, DictLoader, TemplateError
from jinja2.sandbox import ImmutableSandboxedEnvironment
from pydantic import ConfigDict, PydanticUserError, TypeAdapter, ValidationError
from sqlalchemy.orm import Session
from starlette.responses import HTMLResponse
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

import socle
from socle.app import (
    METHODES_DE_LA_PILE,
    Routeur,
    chemin_inconnu,
    creer_app,
    methodes_remplacees,
)
from socle.base import UniteDeTravail
from socle.figer import MODULES_DU_CADRE, cadre_modifie, classes_modifiees, modules_non_figes
from socle.formulaires import Formulaire
from socle.portee import Portee
from socle.securite import CORPS_MAX, MemeOrigine
from socle.vues import creer_environnement
from tests.socle.parcours import (
    EMAIL_ADMIN,
    TROP_VOLUMINEUX,
    contexte_socle,
    inventorier,
)

MORCEAU = 256 * 1024
GABARITS_DANGEREUX = (
    "{{ lipsum.__globals__ }}",
    "{{ cycler.__init__.__globals__.os }}",
    "{{ joiner.__init__.__globals__ }}",
    "{{ ''.__class__.__mro__[1].__subclasses__() }}",
    "{{ self.__init__.__globals__ }}",
    "{{ [].append(1) }}",
)
DELAI = 30


def _modules_du_socle() -> list[ModuleType]:
    noms = [f"socle.{info.name}" for info in pkgutil.iter_modules(socle.__path__)]
    return [socle, *(importlib.import_module(nom) for nom in noms)]


def _modifiable(module: ModuleType) -> list[str]:
    """Modifications que le module accepte : réaffecter, ajouter, supprimer, changer sa classe."""
    existant = next(n for n in vars(module) if not n.startswith("__"))
    affectations = ((existant, None), ("nom_ajoute_par_l_app", None), ("__class__", ModuleType))
    acceptees: list[str] = []
    for nom, valeur in affectations:
        try:
            setattr(module, nom, valeur)
        except AttributeError:
            continue
        acceptees.append(f"{module.__name__}.{nom} = {valeur!r} accepté")
    try:
        delattr(module, existant)
    except AttributeError:
        return acceptees
    return [*acceptees, f"del {module.__name__}.{existant} accepté"]


def test_modules_du_socle_figes() -> None:
    modules = _modules_du_socle()
    assert not modules_non_figes(), f"Modules du socle non figés : {modules_non_figes()}"
    acceptees = [m for module in modules for m in _modifiable(module)]
    assert not acceptees, "Le socle se laisse modifier :\n" + "\n".join(acceptees)


def test_cadre_intact_apres_le_demarrage(app_essai: FastAPI) -> None:
    contexte = contexte_socle(app_essai)
    assert contexte.demarrage.verifie, "Le démarrage (lifespan) n'a pas vérifié l'app."
    assert app_essai.router.default is chemin_inconnu, "Les chemins inconnus échappent au socle."
    assert isinstance(contexte.vues, ImmutableSandboxedEnvironment), "Gabarits hors bac à sable."
    assert type(contexte.vues) is type(creer_environnement(Path())), "Bac à sable remplacé."


def _faux_demarrage(suivante: ASGIApp) -> ASGIApp:
    """Répond lui-même au démarrage (le socle ne le voit pas) et passe le reste à `suivante`."""

    async def pile(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "lifespan":
            await suivante(scope, receive, send)
            return
        while (await receive())["type"] != "lifespan.shutdown":
            await send({"type": "lifespan.startup.complete"})
        await send({"type": "lifespan.shutdown.complete"})

    return pile


def _sans_rien() -> None:
    return None


def _sans_middlewares(app: FastAPI) -> None:
    """Pile de FastAPI sans les middlewares du socle ; le démarrage ne passe pas par le socle."""
    app.user_middleware.clear()
    vars(app).update(middleware_stack=_faux_demarrage(FastAPI.build_middleware_stack(app)))


def _regler(classe: type, nom: str, valeur: object) -> Callable[[FastAPI], None]:
    """Change sur place un réglage d'un middleware déclaré (avant que la pile soit construite)."""

    def regler(app: FastAPI) -> None:
        for middleware in app.user_middleware:
            declaree: object = middleware.cls
            if declaree is classe:
                middleware.kwargs[nom] = valeur

    return regler


# Chaque altération, faite après creer_app, sur une app neuve.
ALTERATIONS: dict[str, Callable[[FastAPI], None]] = {
    "build_middleware_stack de l'instance": lambda app: vars(app).update(
        build_middleware_stack=lambda: app.router
    ),
    "pile posée avant le démarrage": lambda app: vars(app).update(middleware_stack=app.router),
    "pile posée, démarrage contourné": lambda app: vars(app).update(
        middleware_stack=_faux_demarrage(app.router)
    ),
    "middlewares du socle retirés, démarrage contourné": _sans_middlewares,
    "pile du routeur remplacée": lambda app: vars(app.router).update(
        middleware_stack=_faux_demarrage(app.router.app)
    ),
    "attribut ajouté à l'app": lambda app: vars(app).update(debug_socle=True),
    "routeur remplacé": lambda app: vars(app).update(router=APIRouter()),
    "crochet de démarrage": lambda app: app.router.on_startup.append(_sans_rien),
    "dépendance globale du routeur": lambda app: vars(app.router).update(dependencies=[]),
    "origine de MemeOrigine changée sur place": _regler(
        MemeOrigine, "origine", "https://autre.exemple.invalid"
    ),
    "fabrique de UniteDeTravail changée sur place": _regler(UniteDeTravail, "fabrique", Session),
    "filtre ajouté aux gabarits": lambda app: contexte_socle(app).vues.filters.update(appel=print),
    "appels admis des gabarits élargis": lambda app: vars(contexte_socle(app).vues).update(
        _appels_du_socle=(print,)
    ),
    "échappement des gabarits coupé": lambda app: vars(contexte_socle(app).vues).update(
        autoescape=False
    ),
    "chargeur des gabarits remplacé": lambda app: vars(contexte_socle(app).vues).update(
        loader=DictLoader({})
    ),
    "chargeur des gabarits complété": lambda app: _chargeurs(app).append(DictLoader({})),
    "politique des gabarits changée": lambda app: contexte_socle(app).vues.policies.update(
        {"json.dumps_function": json.dumps}
    ),
    "finalize des gabarits posé": lambda app: vars(contexte_socle(app).vues).update(finalize=str),
    "fichiers statiques élargis": lambda app: _statiques(app).all_directories.append("/"),
    "liens symboliques des statiques suivis": lambda app: vars(_statiques(app)).update(
        follow_symlink=True
    ),
    "montage des statiques déplacé": lambda app: vars(_montage(app)).update(path="/"),
}


def _chargeurs(app: FastAPI) -> list[BaseLoader]:
    chargeur = contexte_socle(app).vues.loader
    assert isinstance(chargeur, ChoiceLoader)
    return cast("list[BaseLoader]", chargeur.loaders)


def _montage(app: FastAPI) -> Mount:
    return next(route for route in app.router.routes if isinstance(route, Mount))


def _statiques(app: FastAPI) -> StaticFiles:
    montage = _montage(app).app
    assert isinstance(montage, StaticFiles)
    return montage


async def _page_du_cadre() -> HTMLResponse:
    return HTMLResponse("cadre servi")


def _app_neuve(app_essai: FastAPI) -> FastAPI:
    """Une app créée par creer_app, avec une page qui exige une personne."""
    routeur = Routeur(prefix="/cadre")
    routeur.add_api_route("", _page_du_cadre, methods=["GET"])
    roles = contexte_socle(app_essai).roles
    return creer_app(titre="essai du cadre", routeurs=[routeur], roles=roles)


def _page_servie(app: FastAPI, origine: str) -> bool:
    """L'app démarre et sert la page ; un refus au démarrage ou à la requête n'en sert aucune.

    AssertionError : FastAPI refuse lui-même une requête dont la pile n'est pas la sienne.
    """
    entetes = {"X-Auth-Request-Email": EMAIL_ADMIN, "Sec-Fetch-Site": "same-origin"}
    try:
        with TestClient(app, base_url=origine, headers=entetes) as navigateur:
            return "cadre servi" in navigateur.get("/cadre").text
    except (RuntimeError, AssertionError):
        return False


def test_cadre_change_apres_creer_app_ne_sert_rien(app_essai: FastAPI) -> None:
    origine = contexte_socle(app_essai).reglages.origine
    assert _page_servie(_app_neuve(app_essai), origine), "L'app intacte ne sert pas sa page."
    servies: list[str] = []
    for nom, alterer in ALTERATIONS.items():
        app = _app_neuve(app_essai)
        alterer(app)
        if _page_servie(app, origine):
            servies.append(nom)
    assert not servies, "Cadre modifié après creer_app, page servie :\n" + "\n".join(servies)


def _copie(fonction: FunctionType) -> FunctionType:
    """Même code, même module, autre objet : une méthode remplacée qui se fait passer pour elle."""
    copie = FunctionType(
        fonction.__code__,
        fonction.__globals__,
        fonction.__name__,
        fonction.__defaults__,
        fonction.__closure__,
    )
    copie.__kwdefaults__ = fonction.__kwdefaults__
    copie.__qualname__ = fonction.__qualname__
    copie.__module__ = fonction.__module__
    return copie


def test_methodes_de_la_pile_d_origine(app_essai: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    origine = contexte_socle(app_essai).reglages.origine
    assert not methodes_remplacees(), "Méthodes de la pile déjà remplacées au démarrage."
    acceptees: list[str] = []
    for classe, nom in METHODES_DE_LA_PILE:
        app = _app_neuve(app_essai)
        methode = vars(classe)[nom]
        if not isinstance(methode, FunctionType):
            acceptees.append(f"{classe.__name__}.{nom} n'est pas une fonction")
            continue
        with monkeypatch.context() as remplace:
            remplace.setattr(classe, nom, _copie(methode))
            if not methodes_remplacees() or _page_servie(app, origine):
                acceptees.append(f"{classe.__name__}.{nom}")
    assert not acceptees, "Méthode de la pile remplacée sans refus :\n" + "\n".join(acceptees)


def _premiere_fonction(classe: type) -> tuple[str, FunctionType] | None:
    return next(
        ((nom, valeur) for nom, valeur in vars(classe).items() if isinstance(valeur, FunctionType)),
        None,
    )


def _classes_du_cadre() -> list[type]:
    modules = [importlib.import_module(nom) for nom in MODULES_DU_CADRE]
    return [
        valeur
        for module in modules
        for valeur in vars(module).values()
        if isinstance(valeur, type) and valeur.__module__ == module.__name__
    ]


def _classes_du_socle() -> list[type]:
    return [
        valeur
        for module in _modules_du_socle()
        for valeur in vars(module).values()
        if isinstance(valeur, type) and valeur.__module__ == module.__name__
    ]


@contextmanager
def _remplacee_dans_la_classe(classe: type, nom: str, valeur: object) -> Iterator[None]:
    """Remplace par type.__setattr__ : passe outre le gel des modèles et des formulaires.

    Le relevé des classes (empreintes) est la seconde barrière : il doit voir le changement même
    quand la métaclasse n'a pas été consultée.
    """
    origine = vars(classe)[nom]
    type.__setattr__(classe, nom, valeur)
    try:
        yield
    finally:
        type.__setattr__(classe, nom, origine)


def _non_signalees(
    classes: list[type], signaler: Callable[[], list[str]], monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """Méthode remplacée par une copie, ou son code changé sur place : ce que `signaler` manque."""
    manquees: list[str] = []
    for classe in classes:
        trouvee = _premiere_fonction(classe)
        if trouvee is None:
            continue
        nom, fonction = trouvee
        with _remplacee_dans_la_classe(classe, nom, _copie(fonction)):
            if not signaler():
                manquees.append(f"{classe.__qualname__}.{nom} remplacée par une copie")
        with monkeypatch.context() as remplace:
            remplace.setattr(fonction, "__code__", fonction.__code__.replace())
            if not signaler():
                manquees.append(f"{classe.__qualname__}.{nom} : code changé sur place")
    return manquees


def test_classes_du_socle_et_du_cadre_relevees(monkeypatch: pytest.MonkeyPatch) -> None:
    assert not classes_modifiees(), f"Classes du socle déjà modifiées : {classes_modifiees()}"
    assert not cadre_modifie(), f"Cadre déjà modifié : {cadre_modifie()}"
    socle_ = _classes_du_socle()
    cadre = _classes_du_cadre()
    assert len(socle_) > 10 and len(cadre) > 10, "Classes relevées introuvables."
    manquees = _non_signalees(socle_, classes_modifiees, monkeypatch)
    manquees += _non_signalees(cadre, cadre_modifie, monkeypatch)
    for nom in MODULES_DU_CADRE:
        module = importlib.import_module(nom)
        fonction = next((v for v in vars(module).values() if isinstance(v, FunctionType)), None)
        if fonction is None:
            continue
        with monkeypatch.context() as remplace:
            remplace.setattr(module, fonction.__name__, _copie(fonction))
            if not cadre_modifie():
                manquees.append(f"{nom}.{fonction.__name__} remplacée par une copie")
    assert not manquees, "Changements du socle ou du cadre non signalés :\n" + "\n".join(manquees)


# Méthodes du socle dont dépend la sécurité : remplacées, l'app ne sert aucune page.
METHODES_DU_SOCLE = ((MemeOrigine, "__call__"), (UniteDeTravail, "__call__"), (Portee, "options"))


def test_methode_du_socle_remplacee_ne_sert_rien(
    app_essai: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    origine = contexte_socle(app_essai).reglages.origine
    servies: list[str] = []
    for classe, nom in METHODES_DU_SOCLE:
        app = _app_neuve(app_essai)
        methode = vars(classe)[nom]
        with monkeypatch.context() as remplace:
            remplace.setattr(classe, nom, _copie(methode))
            if _page_servie(app, origine):
                servies.append(f"{classe.__name__}.{nom}")
    assert not servies, "Méthode du socle remplacée, page servie :\n" + "\n".join(servies)


class _Objet:
    """Objet dont un formulaire lirait l'attribut par le nom de son champ."""

    titre = "lu par son nom"


class _Resume(Formulaire):
    titre: str


def _par_la_classe_de_base(objet: object) -> object:
    """super(Formulaire, cls).model_validate : la méthode de pydantic, sans celle du socle."""
    return super(Formulaire, _Resume).model_validate(objet, from_attributes=True)


def _lectures_d_objet() -> dict[str, Callable[[], object]]:
    options = cast("dict[str, None]", {"from_" + "attributes": True})
    validateur = _Resume.__pydantic_validator__
    return {
        "model_validate(from_attributes=True)": lambda: _Resume.model_validate(
            _Objet(), from_attributes=True
        ),
        "model_validate(**options)": lambda: _Resume.model_validate(_Objet(), **options),
        "model_validate(objet)": lambda: _Resume.model_validate(_Objet()),
        "super(Formulaire, cls).model_validate": lambda: _par_la_classe_de_base(_Objet()),
        "__pydantic_validator__.validate_python": lambda: validateur.validate_python(
            _Objet(), from_attributes=True
        ),
        "TypeAdapter(...).validate_python": lambda: TypeAdapter(_Resume).validate_python(
            _Objet(), from_attributes=True
        ),
    }


def _sous_classe(nom: str, corps: dict[str, object]) -> Callable[[], object]:
    def creer() -> object:
        return types.new_class(nom, (Formulaire,), exec_body=lambda ns: ns.update(corps))

    return creer


def test_formulaire_ne_lit_pas_les_attributs_d_un_objet() -> None:
    """Un formulaire se lit d'un dictionnaire ; lire un objet par ses champs est refusé."""
    lectures = _lectures_d_objet()
    lectures |= {
        "configuration from_attributes": _sous_classe(
            "Lecteur", {"model_config": ConfigDict(from_attributes=True)}
        ),
        "model_validate redéfini": _sous_classe(
            "Redefini", {"model_validate": classmethod(lambda _cls, obj: obj)}
        ),
        "model_construct redéfini": _sous_classe(
            "Construit", {"model_construct": classmethod(lambda _cls: _cls)}
        ),
    }
    acceptees: list[str] = []
    for nom, lecture in lectures.items():
        try:
            lecture()
        except (TypeError, ValidationError, PydanticUserError):
            continue
        acceptees.append(nom)
    assert not acceptees, "Formulaire lu depuis les attributs d'un objet : " + ", ".join(acceptees)
    lu = _Resume.model_validate({"titre": " Mon titre "})
    assert lu.titre == "Mon titre"
    assert _Resume.model_validate_json('{"titre": "Mon titre"}') == lu
    assert _Resume.model_validate(lu) == lu


def test_gabarits_sans_acces_a_python(app_essai: FastAPI) -> None:
    vues = contexte_socle(app_essai).vues
    rendus: list[str] = []
    for source in GABARITS_DANGEREUX:
        try:
            rendus.append(f"{source} -> {vues.from_string(source).render()[:80]}")
        except TemplateError:
            continue
    assert not rendus, "Gabarits qui atteignent Python :\n" + "\n".join(rendus)


class _Tableau:
    """Objet de l'app dont une méthode écrit un fichier (DataFrame.to_csv, par exemple)."""

    def __init__(self, dossier: Path) -> None:
        self.dossier = dossier

    def to_csv(self, nom: str) -> str:
        (self.dossier / nom).write_text("copie", encoding="utf-8")
        return "écrit"


class _Texte(str):
    """Texte dont une méthode admise est redéfinie : ce n'est plus la méthode de Python."""

    __slots__ = ()

    @override
    def lower(self) -> str:
        return "redéfinie"


APPELS_REFUSES = (
    "{{ tableau.to_csv('copie.csv') }}",
    "{{ texte.lower() }}",
    "{{ 'x'.encode() }}",
    "{{ '{0}'.format(1) }}",
    "{{ jour.replace(year=2000) }}",
    "{{ fonction('x') }}",
)
APPELS_ADMIS = (
    "{{ ' Ab '.strip().lower() }}{{ ', '.join(['a', 'b']) }}{{ 'a b'.split(' ')|length }}",
    "{% for k, v in {'a': 1}.items() %}{{ k }}{{ v }}{% endfor %}{{ {'a': 1}.get('a') }}",
    "{{ jour.strftime('%d/%m') }}{{ jour.isoformat() }}{{ dict(a=1)|length }}{{ range(2)|list }}",
    "{% macro m(x) %}[{{ x }}{{ caller() }}]{% endmacro %}{% call m(1) %}c{% endcall %}",
    "{% for i in range(2) %}{{ loop.cycle('a', 'b') }}{{ loop.changed(i) }}{% endfor %}",
)


def test_gabarits_n_appellent_qu_une_liste_fermee(app_essai: FastAPI, tmp_path: Path) -> None:
    vues = contexte_socle(app_essai).vues
    contexte = {
        "tableau": _Tableau(tmp_path),
        "texte": _Texte("x"),
        "jour": date(2026, 1, 15),
        "fonction": print,
    }
    rendus: list[str] = []
    for source in APPELS_REFUSES:
        try:
            rendus.append(f"{source} -> {vues.from_string(source).render(contexte)[:80]}")
        except TemplateError:
            continue
    assert not rendus, "Appels acceptés dans un gabarit :\n" + "\n".join(rendus)
    assert not (tmp_path / "copie.csv").exists()
    for source in APPELS_ADMIS:
        assert vues.from_string(source).render(contexte), f"Gabarit admis vide : {source}"


def test_tojson_echappe_les_guillemets(app_essai: FastAPI) -> None:
    valeur = {"q": "\" hx-post=/x hx-trigger=load x=' <b>&"}
    rendu = contexte_socle(app_essai).vues.from_string("{{ v|tojson }}").render(v=valeur)
    assert not set(rendu) & set("\"'<>"), f"|tojson laisse un caractère actif : {rendu}"
    assert json.loads(html.unescape(rendu)) == valeur


def _portee(app: FastAPI, chemin: str, *, annoncee: bool) -> dict[str, object]:
    origine = contexte_socle(app).reglages.origine
    entetes = [
        (b"host", origine.split("://", 1)[1].encode()),
        (b"sec-fetch-site", b"same-origin"),
        (b"x-auth-request-email", EMAIL_ADMIN.encode()),
        (b"content-type", b"application/x-www-form-urlencoded"),
    ]
    if annoncee:
        entetes.append((b"content-length", str(CORPS_MAX + 1).encode()))
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": origine.split("://", 1)[0],
        "server": ("127.0.0.1", 443),
        "client": ("127.0.0.1", 50000),
        "path": chemin,
        "raw_path": chemin.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": entetes,
    }


class _Envoi:
    """Formulaire de CORPS_MAX + 2 morceaux, un champ par morceau (sous les bornes de Starlette).

    Compte ce que l'app en lit et note le statut de sa réponse.
    """

    def __init__(self) -> None:
        self.lus = 0
        self.statut = 0

    async def recevoir(self) -> Message:
        self.lus += MORCEAU
        champ = b"&champ=" + b"x" * (MORCEAU - len(b"&champ="))
        encore = self.lus <= CORPS_MAX + MORCEAU
        return {"type": "http.request", "body": champ, "more_body": encore}

    async def emettre(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.statut = int(message["status"])


async def _envoyer(app: FastAPI, chemin: str, *, annoncee: bool) -> _Envoi:
    envoi = _Envoi()
    with anyio.fail_after(DELAI):
        await app(_portee(app, chemin, annoncee=annoncee), envoi.recevoir, envoi.emettre)
    return envoi


def _defaut(chemin: str, envoi: _Envoi, *, annoncee: bool) -> str | None:
    """Annoncé : refus sans rien lire. Sinon : refus dès 10 Mo lus, ou corps laissé de côté."""
    if annoncee and (envoi.lus, envoi.statut) != (0, TROP_VOLUMINEUX):
        return f"POST {chemin} (Content-Length > 10 Mo) : {envoi.lus} octets lus, {envoi.statut}"
    if envoi.lus > CORPS_MAX + MORCEAU or (
        envoi.lus > CORPS_MAX and envoi.statut != TROP_VOLUMINEUX
    ):
        return f"POST {chemin} (sans longueur) : {envoi.lus} octets lus, statut {envoi.statut}"
    return None


@pytest.mark.parametrize("longueur", ["annoncee", "absente"])
def test_envoi_de_plus_de_10_mo_refuse(app_essai: FastAPI, longueur: str) -> None:
    annoncee = longueur == "annoncee"
    chemins = ["/", *(c for m, c in inventorier(app_essai).appels() if m == "POST")]
    envois = {
        c: anyio.run(functools.partial(_envoyer, app_essai, c, annoncee=annoncee)) for c in chemins
    }
    defauts = [d for c, e in envois.items() if (d := _defaut(c, e, annoncee=annoncee))]
    assert not defauts, "Envois de plus de 10 Mo mal refusés :\n" + "\n".join(defauts)
