"""Rendu des gabarits Jinja : pages, fragments htmx, redirections, filtres français.

Les gabarits tournent dans le bac à sable de Jinja (ImmutableSandboxedEnvironment) : pas
d'attribut « _… » ni de méthode qui modifie un objet, pas de lipsum, cycler, joiner ni namespace.
Un appel n'y est admis que sur une liste fermée : fonctions et filtres posés par le socle
(statique, range, dict…), macros, caller(), super() et blocs, loop.cycle() et loop.changed(), et
quelques méthodes sans effet des textes, dictionnaires, dates et décimaux (_APPELS_DE_METHODE).
Tout autre appel (méthode d'un objet de l'app, d'un tableau, d'un fichier…) lève SecurityError.
Le filtre tojson échappe le JSON pour le HTML : sûr dans un attribut, entre guillemets simples
comme doubles.
"""

import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import BuiltinMethodType, MethodType
from typing import Annotated, override
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends
from jinja2 import ChoiceLoader, Environment, FileSystemLoader, PrefixLoader, StrictUndefined
from jinja2.exceptions import SecurityError
from jinja2.runtime import BlockReference, Context, LoopContext, Macro
from jinja2.sandbox import ImmutableSandboxedEnvironment
from markupsafe import Markup, escape
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from socle.fichiers import Fichier, disposition
from socle.figer import figer
from socle.identite import Moi, Personne

DOSSIER_SOCLE = Path(__file__).resolve().parent
RESERVES = frozenset({"moi", "chemin", "htmx", "statique", "app_titre", "app_nom"})
# Une page répond en 2xx, 4xx ou 5xx ; une redirection passe par rediriger().
STATUTS_PAGE = frozenset(range(200, 300)) | frozenset(range(400, 600))
ESPACE = "\u00a0"  # espace insécable
_CHEMIN_STATIQUE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_./-]{0,199}")
_CHEMIN_INTERNE = re.compile(r"/(?![/\\])[^\x00-\x20\x7f\\]{0,1999}")
# Globales de Jinja retirées : elles ouvrent l'accès à Python (lipsum.__globals__…) ou à l'état.
GLOBALES_RETIREES = ("lipsum", "cycler", "joiner", "namespace")
# Méthodes sans effet qu'un gabarit peut appeler, par type (implémentation de Python seulement).
_APPELS_DE_METHODE: tuple[tuple[type, frozenset[str]], ...] = (
    (
        str,
        frozenset(
            {"lower", "upper", "strip", "title", "capitalize", "startswith", "endswith"}
            | {"replace", "split", "join"}
        ),
    ),
    (dict, frozenset({"items", "keys", "values", "get"})),
    (date, frozenset({"strftime", "isoformat"})),
    (Decimal, frozenset({"quantize"})),
)
_METHODES_DE_BOUCLE = frozenset({"cycle", "changed"})
_APPELS_ADMIS = (
    "fonctions et filtres du socle, macros, caller(), super(), loop.cycle(), loop.changed(), et "
    "les méthodes "
    + "; ".join(f"{t.__name__} : {', '.join(sorted(n))}" for t, n in _APPELS_DE_METHODE)
)


def _fuseau_paris() -> ZoneInfo | None:
    try:
        return ZoneInfo("Europe/Paris")
    except ZoneInfoNotFoundError:
        return None


FUSEAU = _fuseau_paris()


def texte_multiligne(valeur: object) -> Markup:
    """Échappe le texte puis remplace chaque retour à la ligne par <br>."""
    texte = "" if valeur is None else str(valeur)
    return Markup("<br>\n").join(escape(ligne) for ligne in texte.splitlines())


def date_fr(valeur: date | None) -> str:
    """15/12/2026, ou 15/12/2026 à 14:05 (heure de Paris) pour une date et heure."""
    if valeur is None:
        return ""
    if isinstance(valeur, datetime):
        instant = valeur if valeur.tzinfo is not None else valeur.replace(tzinfo=UTC)
        local = instant.astimezone(FUSEAU or UTC)
        return local.strftime("%d/%m/%Y à %H:%M")
    return valeur.strftime("%d/%m/%Y")


def nombre_fr(valeur: int | float | Decimal | None, decimales: int = 2) -> str:
    """1 234 pour un entier, 1 234,50 sinon."""
    if valeur is None:
        return ""
    if isinstance(valeur, bool):
        raise TypeError("nombre attendu, pas un booléen")
    gabarit = ",d" if isinstance(valeur, int) else f",.{decimales}f"
    return format(valeur, gabarit).replace(",", ESPACE).replace(".", ",")


def montant(valeur: int | float | Decimal | None) -> str:
    """1 234,50 € (deux décimales, format français)."""
    if valeur is None:
        return ""
    decimal = Decimal(str(valeur)) if isinstance(valeur, float) else Decimal(valeur)
    return f"{nombre_fr(decimal, 2)}{ESPACE}€"


def json_html(valeur: object) -> Markup:
    """tojson du socle : JSON dont « " ' < > & » sont échappés en entités HTML."""
    return escape(json.dumps(valeur, ensure_ascii=False, sort_keys=True))


def _fabriquer_statique(dossier_app: Path) -> Callable[[str], str]:
    racines = {"socle": DOSSIER_SOCLE / "static", "app": dossier_app}
    adresses: dict[str, str] = {}

    def statique(chemin: str) -> str:
        """statique("css/demandes.css") → /static/css/demandes.css?v=<empreinte>."""
        adresse = adresses.get(chemin)
        if adresse is not None:
            return adresse
        if not _CHEMIN_STATIQUE.fullmatch(chemin) or ".." in chemin.split("/"):
            raise ValueError(f"chemin statique refusé : {chemin!r}")
        racine = racines["socle" if chemin.startswith("socle/") else "app"].resolve()
        fichier = (racine / chemin).resolve()
        if not fichier.is_relative_to(racine) or not fichier.is_file():
            raise FileNotFoundError(f"fichier statique introuvable : {chemin}")
        empreinte = hashlib.sha256(fichier.read_bytes()).hexdigest()[:8]
        adresse = f"/static/{chemin}?v={empreinte}"
        adresses[chemin] = adresse
        return adresse

    return statique


def _methode_admise(objet: object) -> bool:
    """Méthode de Python (pas une redéfinition) d'un texte, dictionnaire, date ou décimal."""
    if isinstance(objet, MethodType):
        return isinstance(objet.__self__, LoopContext) and objet.__name__ in _METHODES_DE_BOUCLE
    if not isinstance(objet, BuiltinMethodType):
        return False
    porteur, nom = objet.__self__, objet.__name__
    return any(isinstance(porteur, genre) and nom in noms for genre, noms in _APPELS_DE_METHODE)


class _BacASable(ImmutableSandboxedEnvironment):
    """Bac à sable dont les appels sont limités à une liste fermée (voir le module)."""

    _appels_du_socle: tuple[object, ...] = ()

    def _relever_les_appels(self) -> None:
        """Fonctions, filtres et tests posés par le socle : les seuls appelables par leur nom."""
        self._appels_du_socle = (
            *self.globals.values(),
            *self.filters.values(),
            *self.tests.values(),
        )

    def _appel_admis(self, objet: object) -> bool:
        if isinstance(objet, Macro | BlockReference) or _methode_admise(objet):
            return True
        return any(objet is admis for admis in self._appels_du_socle)

    @staticmethod
    def _nom_de(objet: object) -> str:
        if isinstance(objet, MethodType | BuiltinMethodType):
            return f"{type(objet.__self__).__name__}.{objet.__name__}"
        return type(objet).__name__

    @override
    def call(self, contexte: Context, objet: object, /, *args: object, **kwargs: object) -> object:
        if not self._appel_admis(objet):
            raise SecurityError(
                f"appel refusé dans un gabarit : {objet!r} ; admis : {_APPELS_ADMIS}"
            )
        return super().call(contexte, objet, *args, **kwargs)


def creer_environnement(racine: Path) -> _BacASable:
    """Gabarits de app/templates puis du socle ; les noms « socle/… » viennent du socle seul."""
    socle = PrefixLoader({"socle": FileSystemLoader(DOSSIER_SOCLE / "templates" / "socle")})
    chargeur = ChoiceLoader([socle, FileSystemLoader(racine / "app" / "templates")])
    vues = _BacASable(
        loader=chargeur, autoescape=True, undefined=StrictUndefined, auto_reload=False
    )
    for nom in GLOBALES_RETIREES:
        vues.globals.pop(nom, None)
    vues.globals["statique"] = _fabriquer_statique(racine / "app" / "static")
    vues.filters["tojson"] = json_html
    vues.filters["texte_multiligne"] = texte_multiligne
    vues.filters["date_fr"] = date_fr
    vues.filters["nombre_fr"] = nombre_fr
    vues.filters["montant"] = montant
    vues._relever_les_appels()
    return vues


class Rendu:
    """Ce que reçoit une page (vue: Vue) pour répondre."""

    def __init__(self, vues: Environment, *, moi: Personne, chemin: str, htmx: bool) -> None:
        self._vues = vues
        self._moi = moi
        self._chemin = chemin
        self._htmx = htmx

    def _rendre(self, gabarit: str, contexte: dict[str, object]) -> str:
        interdits = RESERVES.intersection(contexte)
        if interdits:
            raise ValueError(f"noms réservés par le socle : {', '.join(sorted(interdits))}")
        modele = self._vues.get_template(gabarit)
        return modele.render(contexte, moi=self._moi, chemin=self._chemin, htmx=self._htmx)

    def page(self, gabarit: str, *, statut: int = 200, **contexte: object) -> HTMLResponse:
        if gabarit.startswith("fragments/"):
            raise ValueError("un gabarit de fragments/ se rend avec vue.fragment(...)")
        if statut not in STATUTS_PAGE:
            raise ValueError("statut de page invalide (redirection : vue.rediriger)")
        return HTMLResponse(self._rendre(gabarit, contexte), status_code=statut)

    def fragment(self, gabarit: str, **contexte: object) -> HTMLResponse:
        if not gabarit.startswith("fragments/"):
            raise ValueError("vue.fragment(...) rend seulement les gabarits de fragments/")
        return HTMLResponse(self._rendre(gabarit, contexte))

    def telecharger(self, fichier: Fichier) -> Response:
        """Fichier à télécharger (justificatif relu par self.fichier(), export CSV, Excel, PDF) :
        son type, et son nom dans Content-Disposition (attachment)."""
        if not isinstance(fichier, Fichier):
            raise TypeError("vue.telecharger(...) reçoit un Fichier (socle.fichiers)")
        return Response(
            fichier.contenu,
            media_type=fichier.type_mime,
            headers={"Content-Disposition": disposition(fichier)},
        )

    def rediriger(self, chemin: str) -> RedirectResponse:
        """Redirection 303 vers un chemin interne de l'app (« /… »)."""
        if not _CHEMIN_INTERNE.fullmatch(chemin):
            raise ValueError(f"redirection refusée (chemin interne « /… » seulement) : {chemin!r}")
        return RedirectResponse(chemin, status_code=303)


def _vues_de(requete: Request) -> Environment:
    vues = getattr(getattr(requete.app.state, "socle", None), "vues", None)
    if not isinstance(vues, Environment):
        raise RuntimeError("app.state.socle absent : l'app doit être créée par creer_app")
    return vues


async def rendu(requete: Request, moi: Moi) -> Rendu:
    htmx = requete.headers.get("hx-request") == "true"
    return Rendu(_vues_de(requete), moi=moi, chemin=requete.url.path, htmx=htmx)


Vue = Annotated[Rendu, Depends(rendu)]

figer(__name__)
