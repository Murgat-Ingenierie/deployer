"""Ajoute une page à l'app : make page nom=<ressource> (ARCHITECTURE.md §10).

Usage : python3 scripts/nouvelle_page.py <ressource> [--classe Nom | --modele Nom | --sans-table 1]
        (dans l'app : make page nom=<ressource> [classe=<Nom> | modele=<Nom> | sans_table=1])

Trois sortes de page, sur le modèle de l'app témoin du socle :
- page complète (par défaut, classe= pour nommer la table) : modèle, formulaire, dépôt, service,
  pages (liste paginée, ajout, fiche), gabarits, composant, CSS, tests de pages et de services ;
- page sur une table qui existe (modele=<Classe de app/modeles/>) : service, pages (liste paginée,
  fiche), gabarits et tests, sur le dépôt déjà écrit pour ce modèle, avec la feuille de style de
  la table (une feuille propre si elle n'en a pas) ; ni composant, ni modèle, ni migration, ni
  données fictives (celles du modèle servent aux tests) ;
- page sans table (sans_table=1 : synthèse, tableau de bord, export) : service, page, gabarit,
  CSS et tests ; les données viendront des dépôts des autres pages.
Le code produit reste à 70 % des seuils de .squelette/seuils.toml. Tous ces fichiers déjà là :
relance, aucun n'est réécrit. Une partie seulement : ceux qui ont exactement le texte que make
page écrirait comptent comme écrits et seuls les autres sont ajoutés ; un seul présent avec un
autre texte est un refus, qui les nomme.

Puis la page est inscrite dans l'app, sous la forme que ruff (isort, format) et socle_check (S19)
attendent :
- app/principal.py : la page dans « from app.pages import … » et son routeur dans routeurs= ;
- page complète seulement : app/modeles/__init__.py (import du modèle, et son nom dans __all__)
  et tests/donnees_fictives/generer.py (une fonction generer_<ressource>() qui insère des lignes
  fictives, titre propre à chaque ligne, appelée par generer()).
Une inscription déjà faite n'est pas refaite (relancer ne change rien). Un de ces fichiers dans une
forme que le script ne sait pas lire est un refus, avant toute écriture, qui dit quoi corriger. La
suite (migration, champs, lien) s'affiche à la fin.

Autres refus, eux aussi avant toute écriture :
- un nom déjà pris : chaque fichier produit ou complété est relu, et aucun nom n'y est lié deux
  fois au niveau du module (import, def, class, affectation), sauf s'il l'était déjà avant ; la
  classe du modèle ou la table d'une page complète ne doit pas non plus être définie par un autre
  module de app/modeles/ ; un nom de Python (list, Exception…) n'est admis ni pour la ressource ni
  pour la classe. Le message dit pourquoi et quoi changer (« make page nom=… classe=<…> », un
  autre nom de ressource, ou « modele=<Classe> » quand la classe prise est celle d'une table) ;
- modele= : une classe qui n'est pas une table de app/modeles/ (sous-classe de
  ModeleProprietaire ou ModeleCommun), ou sans dépôt dans app/depots/ ; classe=, modele= et
  sans_table=1 ne se combinent pas ;
- un lien symbolique sur le chemin d'un fichier lu ou écrit, comme pour la pose du socle : rien
  n'est lu ni écrit hors de l'app par ce biais.

Un seul make page à la fois dans une app : un verrou (flock) est pris avant de lire les fichiers
de l'app et tombe avec le processus, arrêt brutal compris ; un second make page est refusé tant
que le premier tourne. Sur un système de fichiers sans verrou, chaque make page écrit dans son
propre dossier de copies et ne pose que les siennes : un journal d'un autre make page apparu
entre-temps, un fichier apparu ou changé, ou ses copies retirées par un autre arrêtent celui qui
le constate (code 2, ce qu'il avait écrit est retiré) ; jamais deux pages mêlées.

Écriture transactionnelle (tout ou rien) : chaque fichier est d'abord écrit en entier dans le
dossier de travail .page-en-cours/ de l'app, puis le journal y est posé, puis chaque fichier est
renommé à sa place : jamais par-dessus un fichier (un fichier apparu entre-temps est un arrêt), et
un fichier complété seulement s'il est encore exactement celui qui a été lu (sinon arrêt aussi).
Une erreur (disque plein, droits, fichier changé pendant l'écriture) retire ce qui a été écrit et
remet les fichiers complétés dans leur état d'avant, droits compris. Après un arrêt brutal, la
relance de la même commande termine le travail (elle recalcule tout depuis l'app) : elle ajoute
les fichiers qui manquent sans toucher à ceux qui ont été retouchés depuis l'arrêt ; sans journal,
rien n'avait encore touché l'app : le dossier de travail est simplement retiré. Tant que le
journal d'une autre page est là, make page refuse et donne la commande qui la termine.

Codes de sortie : 0 page générée ; 1 refus (nom, options, fichier existant, forme inattendue,
autre page interrompue, autre make page en cours) ; 2 erreur d'usage, ou lecture ou écriture
impossible : le message dit ce qui est retiré et qu'une relance termine le travail ; 130 arrêt par
Ctrl-C. Un refus lève ValueError : rien n'est écrit.
"""

from __future__ import annotations

import argparse
import ast
import builtins
import contextlib
import errno
import fcntl
import io
import json
import keyword
import os
import re
import shutil
import stat
import sys
import tempfile
import textwrap
import tokenize
import tomllib
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from string import Template

APP = Path(__file__).resolve().parents[1]
LONGUEUR_MAX = 24
MOTIF_NOM = re.compile(r"[a-z](?:[a-z0-9]|_(?!_)){0,22}[a-z0-9]|[a-z]")
MOTIF_CLASSE = re.compile(r"[A-Z][A-Za-z0-9]{0,23}")
# Module de app/modeles/ ou app/depots/ lu pour une page sur une table qui existe (motif {r} de
# .squelette/structure.toml), et longueur d'un nom de dépôt qui tient dans les lignes produites.
MOTIF_MODULE = re.compile(r"[a-z][a-z0-9_]{0,39}")
LONGUEUR_MAX_DEPOT = 48
# Mots que les contrôles refusent dans le code de l'app (S13, S17) ou chemins déjà pris.
MOTIF_INTERDIT = re.compile(
    r"auth|login|logout|signin|signout|token|session|secret|password|passwd|pwd|hash|mdp"
    r"|mot_?de_?passe|pytest|testclient|testserver|invalid|webdriver|user_?agent|^essais$"
    r"|^socle|^github"
)
# Noms déjà liés dans app/principal.py (forme S19) ou chemins pris par le socle.
RESERVES = frozenset({"accueil", "app", "creer_app", "healthz", "static", "tests"})
# Noms de Python (list, id, Exception…) : les masquer dans un module est relevé par ruff (A001,
# A004). Ceux du module site sont ajoutés : la liste ne dépend pas de la façon de lancer Python.
NOMS_PYTHON = frozenset(dir(builtins)) | {"copyright", "credits", "exit", "help", "license", "quit"}
# Noms que le code d'une page complète importe (avec leur module) ou définit : la classe du modèle
# ne doit pas les masquer. Le refus dit lequel.
DEPENDANCE = "Service"
CLASSES_PRISES: Mapping[str, str] = {
    "Annotated": "typing",
    "Depends": "fastapi",
    "Depot": "socle.objets",
    "FastAPI": "fastapi",
    "Field": "pydantic",
    "Form": "fastapi",
    "Formulaire": "socle.formulaires",
    "HTMLResponse": "fastapi.responses",
    "Introuvable": "socle.erreurs",
    "Iterator": "collections.abc",
    "Mapped": "sqlalchemy.orm",
    "ModeleProprietaire": "socle.base",
    "Page": "socle.objets",
    "Personne": "socle.identite",
    "Query": "fastapi",
    "RedirectResponse": "fastapi.responses",
    "Remplir": "tests.socle.parcours",
    "Routeur": "socle.app",
    DEPENDANCE: "",  # défini par chaque page : Service = Annotated[…, Depends(fabriquer_service)]
    "Session": "sqlalchemy.orm",
    "String": "sqlalchemy",
    "TestClient": "fastapi.testclient",
    "Vue": "socle.vues",
}
# Noms de classe proposés quand le singulier deviné est un de ces noms (nom=services : Service).
AUTRES_CLASSES: Mapping[str, tuple[str, str]] = {
    "Depot": ("Entrepot", "Magasin"),
    "Formulaire": ("Questionnaire", "Bordereau"),
    "Page": ("Feuillet", "Document"),
    "Personne": ("Salarie", "Contact"),
    "Routeur": ("Equipement", "Borne"),
    DEPENDANCE: ("Pole", "Departement"),
}

MODELE = '''"""Modèle : ${libelle_min}. Chaque ligne appartient à la personne qui l'a saisie."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleProprietaire


class ${C}(ModeleProprietaire):
    __tablename__ = "${r}"

    titre: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(2000), default="")
'''

FORMULAIRE = '''"""Formulaire de saisie : ${libelle_min}."""

from typing import Annotated

from pydantic import Field

from socle.formulaires import Formulaire


class Form${C}(Formulaire):
    titre: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str, Field(max_length=2000)] = ""
'''

DEPOT = '''"""Accès à la base : ${libelle_min}.

Chaque requête part de self.requete(), limitée à ce que la personne voit. Pour que des rôles
voient toutes les lignes : voir_tout = "<rôle>", ou ("<rôle>", "<autre rôle>") (rôles déclarés
dans app/acces.py).
"""

from app.modeles.${r} import ${C}
from socle.objets import Depot, Page

PAR_PAGE = 20


class Depot${P}(Depot[${C}]):
    modele = ${C}

    def recents(self, numero: int) -> Page[${C}]:
        """Page `numero`, les plus récents d'abord."""
        requete = self.requete().order_by(${C}.id.desc())
        return self.paginer(numero, requete=requete, par_page=PAR_PAGE)
'''

SERVICE = '''"""Règles métier : ${libelle_min}."""

from app.depots.${r} import Depot${P}
from app.formulaires.${r} import Form${C}
from app.modeles.${r} import ${C}
from socle.objets import Page


class Service${P}:
    def __init__(self, depot: Depot${P}) -> None:
        self._depot = depot

    def page(self, numero: int) -> Page[${C}]:
        return self._depot.recents(numero)

    def fiche(self, ident: int) -> ${C}:
        """La ligne, ou Introuvable (404) si elle n'existe pas ou n'est pas visible."""
        return self._depot.obtenir(ident)

    def creer(self, donnees: Form${C}) -> ${C}:
        ligne = ${C}(
            titre=donnees.titre,
            description=donnees.description,
        )
        return self._depot.ajouter(ligne)
'''

PAGES = '''"""Pages : ${libelle_min}. Chaque route appelle le service puis rend la vue."""

from typing import Annotated

from fastapi import Depends, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse

from app.depots.${r} import Depot${P}
from app.formulaires.${r} import Form${C}
from app.services.${r} import Service${P}
from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur(prefix="${adresse}")


def fabriquer_service(
    depot: Annotated[Depot${P}, Depends()],
) -> Service${P}:
    return Service${P}(depot)


Service = Annotated[Service${P}, Depends(fabriquer_service)]


@routeur.get("")
def liste(vue: Vue, service: Service, page: Annotated[int, Query(ge=1)] = 1) -> HTMLResponse:
    return vue.page("pages/${r}/liste.html", lignes=service.page(page))


@routeur.get("/ajout")
def ajout(vue: Vue) -> HTMLResponse:
    return vue.page("pages/${r}/ajout.html")


@routeur.post("/ajout")
def ajouter(
    vue: Vue,
    service: Service,
    donnees: Annotated[Form${C}, Form()],
) -> RedirectResponse:
    ligne = service.creer(donnees)
    return vue.rediriger(f"${adresse}/{ligne.id}")


@routeur.get("/{ident:int}")
def fiche(ident: int, vue: Vue, service: Service) -> HTMLResponse:
    return vue.page("pages/${r}/fiche.html", ligne=service.fiche(ident))
'''

DEBUT_GABARIT = """{% extends "socle/base.html" %}
{% block titre %}${titre} - {{ app_titre }}{% endblock titre %}
{% block styles %}
  <link rel="stylesheet" href="{{ statique('css/${r}.css') }}">
{% endblock styles %}
"""

LISTE = (
    DEBUT_GABARIT.replace("${titre}", "${libelle}")
    + """{% block contenu %}
  {% from "composants/${r}.html" import ligne_tableau %}
  <div class="${classe}-entete">
    <h1>${libelle}</h1>
    <a href="${adresse}/ajout">Ajouter</a>
  </div>
  {% if lignes.elements %}
    <table class="${classe}-tableau">
      <thead>
        <tr>
          <th scope="col">Titre</th>
          <th scope="col">Date de saisie</th>
        </tr>
      </thead>
      <tbody>
        {% for ligne in lignes.elements %}{{ ligne_tableau(ligne) }}{% endfor %}
      </tbody>
    </table>
    {% with page=lignes, adresse="${adresse}" %}
      {% include "socle/composants/pagination.html" %}
    {% endwith %}
  {% else %}
    <p>Rien pour l'instant.</p>
  {% endif %}
{% endblock contenu %}
"""
)

AJOUT = (
    DEBUT_GABARIT.replace("${titre}", "Ajout")
    + """{% block contenu %}
  <p>
    <a href="${adresse}">Retour à la liste</a>
  </p>
  <h1>Ajout : ${libelle_min}</h1>
  <form class="${classe}-formulaire"
        method="post"
        action="${adresse}/ajout">
    {% with nom="titre", libelle="Titre", obligatoire=true %}
      {% include "socle/composants/champ.html" %}
    {% endwith %}
    {% with nom="description", libelle="Description", type_champ="zone" %}
      {% include "socle/composants/champ.html" %}
    {% endwith %}
    <button type="submit">Enregistrer</button>
  </form>
{% endblock contenu %}
"""
)

FICHE = (
    DEBUT_GABARIT.replace("${titre}", "{{ ligne.titre }}")
    + """{% block contenu %}
  <p>
    <a href="${adresse}">Retour à la liste</a>
  </p>
  <article class="${classe}-fiche">
    <h1>{{ ligne.titre }}</h1>
    <p>Saisie par {{ ligne.proprietaire }}, le {{ ligne.cree_le | date_fr }}</p>
    {% if ligne.description %}<p>{{ ligne.description | texte_multiligne }}</p>{% endif %}
  </article>
{% endblock contenu %}
"""
)

COMPOSANT = """{#- Composants : ${libelle_min}. -#}
{% macro ligne_tableau(ligne) %}
  <tr>
    <td>
      <a href="${adresse}/{{ ligne.id }}">{{ ligne.titre }}</a>
    </td>
    <td>{{ ligne.cree_le | date_fr }}</td>
  </tr>
{% endmacro %}
"""

CSS = """/* ${libelle} : liste, fiche et formulaire. Couleurs du socle : var(--socle-...). */

.${classe}-entete {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 1rem;
}

.${classe}-tableau {
  width: 100%;
  border-collapse: collapse;
}

.${classe}-tableau th,
.${classe}-tableau td {
  padding: 0.5rem;
  border-bottom: 1px solid var(--socle-bord);
  text-align: left;
}

.${classe}-fiche,
.${classe}-formulaire {
  max-width: 40rem;
}

.${classe}-formulaire {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
"""

TEST_PAGES = '''"""Pages : ${libelle_min}, vues par des personnes connectées (tests/conftest.py)."""

import pytest
from fastapi.testclient import TestClient

from tests.socle.parcours import Remplir


@pytest.fixture(autouse=True)
def base_vide(donnees: Remplir) -> None:
    donnees(0)


def ajouter(client: TestClient, titre: str = "Premier essai") -> str:
    """Ajoute une ligne par le formulaire ; renvoie l'adresse de sa fiche."""
    champs = {"titre": titre}
    reponse = client.post("${adresse}/ajout", data=champs, follow_redirects=False)
    assert reponse.status_code == 303
    return str(reponse.headers["location"])


def test_liste_vide(essai: TestClient) -> None:
    reponse = essai.get("${adresse}")
    assert reponse.status_code == 200
    assert "Rien pour l'instant" in reponse.text


def test_formulaire(essai: TestClient) -> None:
    assert 'name="titre"' in essai.get("${adresse}/ajout").text


def test_ajout_puis_fiche_et_liste(essai: TestClient) -> None:
    fiche = ajouter(essai)
    assert "Premier essai" in essai.get(fiche).text
    assert "Premier essai" in essai.get("${adresse}").text


def test_titre_obligatoire(essai: TestClient) -> None:
    reponse = essai.post("${adresse}/ajout", data={"titre": ""})
    assert reponse.status_code == 422


def test_fiche_d_autrui_introuvable(essai: TestClient, autre: TestClient) -> None:
    fiche = ajouter(essai)
    assert autre.get(fiche).status_code == 404
'''

TEST_SERVICES = '''"""Règles métier : ${libelle_min}, essayées sur une base d'essai."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.depots.${r} import Depot${P}
from app.formulaires.${r} import Form${C}
from app.services.${r} import Service${P}
from socle.erreurs import Introuvable
from socle.identite import Personne
from tests.socle.parcours import Remplir, contexte_socle

ESSAI = "essai@exemple.fr"
AUTRE = "autre@exemple.fr"


@pytest.fixture
def session(app_essai: FastAPI, donnees: Remplir) -> Iterator[Session]:
    donnees(0)
    with Session(contexte_socle(app_essai).moteurs.ecriture) as ouverte:
        yield ouverte
        ouverte.rollback()


def service(session: Session, email: str) -> Service${P}:
    moi = Personne(email=email, roles_app=frozenset(), admin=False, _bruts=frozenset())
    return Service${P}(Depot${P}(session, moi))


def test_creer_pose_l_auteur(session: Session) -> None:
    ligne = service(session, ESSAI).creer(Form${C}(titre="Premier essai"))
    assert ligne.proprietaire == ESSAI
    assert service(session, ESSAI).fiche(ligne.id) is ligne


def test_chacun_voit_ses_lignes(session: Session) -> None:
    service(session, ESSAI).creer(Form${C}(titre="Premier essai"))
    assert service(session, ESSAI).page(1).total == 1
    assert service(session, AUTRE).page(1).total == 0


def test_fiche_d_autrui_introuvable(session: Session) -> None:
    ligne = service(session, ESSAI).creer(Form${C}(titre="Premier essai"))
    with pytest.raises(Introuvable):
        service(session, AUTRE).fiche(ligne.id)
'''

FICHIERS = {
    "app/modeles/${r}.py": MODELE,
    "app/formulaires/${r}.py": FORMULAIRE,
    "app/depots/${r}.py": DEPOT,
    "app/services/${r}.py": SERVICE,
    "app/pages/${r}.py": PAGES,
    "app/templates/pages/${r}/liste.html": LISTE,
    "app/templates/pages/${r}/ajout.html": AJOUT,
    "app/templates/pages/${r}/fiche.html": FICHE,
    "app/templates/composants/${r}.html": COMPOSANT,
    "app/static/css/${r}.css": CSS,
    "tests/pages/test_${r}.py": TEST_PAGES,
    "tests/services/test_${r}.py": TEST_SERVICES,
}
# Paquets créés vides s'ils manquent (jamais réécrits).
PAQUETS = ("tests/services/__init__.py",)

# --- Page sur une table qui existe (modele=) -----------------------------------------------------
# ${D} et ${import_depot}, ${import_modele} : dépôt du modèle trouvé dans app/depots/ (lignes
# d'import calculées comme isort de ruff, coupées si elles dépassent la largeur).
# ${feuille} et ${style} : la feuille de style de la page de la table (app/static/css/<module du
# modèle>.css) si elle existe, reprise telle quelle, sinon une feuille propre à la page. Jamais
# de composant : les lignes sont écrites dans la liste, car les macros du composant de la table
# mènent à ses propres fiches et changent de forme avec elle.

# ${perimetre} : vide, ou le paragraphe sur voir_tout (PERIMETRE).
SERVICE_SUR_MODELE = (
    '"""Règles métier : ${libelle_min}, sur la table ${C} qui existe.${perimetre}"""\n'
    '''
${import_depot}${import_modele}from socle.objets import Page

PAR_PAGE = 20


class Service${P}:
    def __init__(self, depot: ${D}) -> None:
        self._depot = depot

    def page(self, numero: int) -> Page[${C}]:
        return self._depot.paginer(numero, par_page=PAR_PAGE)

    def fiche(self, ident: int) -> ${C}:
        """La ligne, ou Introuvable (404) si elle n'existe pas ou n'est pas visible."""
        return self._depot.obtenir(ident)
'''
)

PAGES_SUR_MODELE = '''"""Pages : ${libelle_min}, sur la table ${C} qui existe.

Chaque route appelle le service puis rend la vue.
"""

from typing import Annotated

from fastapi import Depends, Query
from fastapi.responses import HTMLResponse

${import_depot}from app.services.${r} import Service${P}
from socle.app import Routeur
from socle.vues import Vue

routeur = Routeur(prefix="${adresse}")


def fabriquer_service(
    depot: Annotated[${D}, Depends()],
) -> Service${P}:
    return Service${P}(depot)


Service = Annotated[Service${P}, Depends(fabriquer_service)]


@routeur.get("")
def liste(vue: Vue, service: Service, page: Annotated[int, Query(ge=1)] = 1) -> HTMLResponse:
    return vue.page("pages/${r}/liste.html", lignes=service.page(page))


@routeur.get("/{ident:int}")
def fiche(ident: int, vue: Vue, service: Service) -> HTMLResponse:
    return vue.page("pages/${r}/fiche.html", ligne=service.fiche(ident))
'''

DEBUT_GABARIT_SUR_MODELE = DEBUT_GABARIT.replace("css/${r}.css", "css/${feuille}.css")

LISTE_SUR_MODELE = (
    DEBUT_GABARIT_SUR_MODELE.replace("${titre}", "${libelle}")
    + """{% block contenu %}
  <h1>${libelle}</h1>
  {% if lignes.elements %}
    <table class="${style}-tableau">
      <thead>
        <tr>
          <th scope="col">Fiche</th>
          <th scope="col">Date de saisie</th>
        </tr>
      </thead>
      <tbody>
        {% for ligne in lignes.elements %}
          <tr>
            <td>
              <a href="${adresse}/{{ ligne.id }}">n° {{ ligne.id }}</a>
            </td>
            <td>{{ ligne.cree_le | date_fr }}</td>
          </tr>
        {% endfor %}
      </tbody>
    </table>
    {% with page=lignes, adresse="${adresse}" %}
      {% include "socle/composants/pagination.html" %}
    {% endwith %}
  {% else %}
    <p>Rien pour l'instant.</p>
  {% endif %}
{% endblock contenu %}
"""
)

FICHE_SUR_MODELE = (
    DEBUT_GABARIT_SUR_MODELE.replace("${titre}", "${C} n° {{ ligne.id }}")
    + """{% block contenu %}
  <p>
    <a href="${adresse}">Retour à la liste</a>
  </p>
  <article class="${style}-fiche">
    <h1>${C} n° {{ ligne.id }}</h1>
    <p>${saisie}</p>
  </article>
{% endblock contenu %}
"""
)

# Ce que la fiche dit de la saisie : ModeleProprietaire (proprietaire) ou ModeleCommun (cree_par,
# que la page ne montre pas : un objet commun se lit par tous).
SAISIE = {
    "ModeleProprietaire": "Saisie par {{ ligne.proprietaire }}, le {{ ligne.cree_le | date_fr }}",
    "ModeleCommun": "Saisie le {{ ligne.cree_le | date_fr }}",
}

CSS_SUR_MODELE = """/* ${libelle} : liste et fiche. Couleurs du socle : var(--socle-...). */

.${style}-tableau {
  width: 100%;
  border-collapse: collapse;
}

.${style}-tableau th,
.${style}-tableau td {
  padding: 0.5rem;
  border-bottom: 1px solid var(--socle-bord);
  text-align: left;
}

.${style}-fiche {
  max-width: 40rem;
}
"""

TEST_PAGES_SUR_MODELE = '''"""Pages : ${libelle_min}, vues par des personnes connectées."""

import pytest
from fastapi.testclient import TestClient

from tests.socle.parcours import Remplir


@pytest.fixture(autouse=True)
def base_remplie(donnees: Remplir) -> None:
    donnees(4)


def test_liste(essai: TestClient) -> None:
    reponse = essai.get("${adresse}")
    assert reponse.status_code == 200
    assert "Rien pour l'instant" not in reponse.text, "aucune ligne fictive : voir generer.py"


def test_fiche_inexistante(essai: TestClient) -> None:
    assert essai.get("${adresse}/0").status_code == 404
'''

DEBUT_TEST_SERVICES_SUR_MODELE = '''"""Règles métier : ${libelle_min}, sur les données fictives."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

${import_depot}from app.services.${r} import Service${P}
from socle.erreurs import Introuvable
from socle.identite import Personne
from tests.socle.parcours import Remplir, contexte_socle

ESSAI = "essai@exemple.fr"
AUTRE = "autre@exemple.fr"


@pytest.fixture
def session(app_essai: FastAPI, donnees: Remplir) -> Iterator[Session]:
    donnees(4)
    with Session(contexte_socle(app_essai).moteurs.ecriture) as ouverte:
        yield ouverte
        ouverte.rollback()


def service(session: Session, email: str, *roles: str) -> Service${P}:
    moi = Personne(email=email, roles_app=frozenset(roles), admin=False, _bruts=frozenset())
    depot = ${D}(session, moi)
    return Service${P}(depot)


def test_fiche_inexistante(session: Session) -> None:
    with pytest.raises(Introuvable):
        service(session, ESSAI).fiche(0)
'''

# Portée selon la base du modèle : chacun ses lignes, ou les mêmes pour tous (objet commun).
FIN_TEST_SERVICES_SUR_MODELE = {
    "ModeleProprietaire": """

def test_chacun_voit_ses_lignes(session: Session) -> None:
    lignes = service(session, ESSAI).page(1).elements
    assert lignes, "aucune ligne fictive pour essai@exemple.fr : voir generer.py"
    assert all(ligne.proprietaire == ESSAI for ligne in lignes)
    assert service(session, ESSAI).fiche(lignes[0].id) is lignes[0]


def test_fiche_d_autrui_introuvable(session: Session) -> None:
    ligne = service(session, ESSAI).page(1).elements[0]
    with pytest.raises(Introuvable):
        service(session, AUTRE).fiche(ligne.id)
""",
    "ModeleCommun": """

def test_tout_le_monde_voit_les_memes_lignes(session: Session) -> None:
    lignes = service(session, ESSAI).page(1).elements
    assert lignes, "aucune ligne fictive : voir generer.py"
    assert service(session, AUTRE).page(1).total == service(session, ESSAI).page(1).total
    assert service(session, AUTRE).fiche(lignes[0].id) is lignes[0]
""",
}

# Dépôt d'un ModeleProprietaire avec voir_tout : chaque rôle cité voit toutes les lignes. Si l'un
# n'en voit qu'une partie (« le chef ne voit que son service »), la page générée, qui lit tout
# (paginer, obtenir), la lui montrerait entière : la docstring du service, « Reste à faire » et
# un test de périmètre par rôle (qui échoue tant que le rôle voit tout) obligent à trancher.
PERIMETRE = (
    "Le dépôt ${D} donne toutes les lignes ${roles} (voir_tout). Si l'un de ces rôles n'en voit "
    "qu'une partie (« le chef ne voit que son service »), ajoute sa condition dans page() et "
    "fiche() : le service reçoit Moi (fabriquer_service) et passe moi.email à une méthode du "
    "dépôt qui pose la condition (rules/services-et-depots.md, rôle qui ne voit qu'une partie "
    "des lignes) ; le test de périmètre de tests/services/test_${r}.py le vérifie."
)

VOIT = '''

def _voit(lecteur: Service${P}, ident: int) -> bool:
    """La ligne `ident` est dans la liste (page 1) ou la fiche de `lecteur`."""
    if any(ligne.id == ident for ligne in lecteur.page(1).elements):
        return True
    try:
        lecteur.fiche(ident)
    except Introuvable:
        return False
    return True
'''

TEST_PERIMETRE = '''

def test_perimetre_du_role_${ident_role}(session: Session) -> None:
    """Le rôle ci-dessous voit-il toutes les lignes ? Oui : retire ce test. Non (un chef et son
    service) : sa condition va dans page() et fiche() du service, et ce test passe."""
    role = "${role}"
    ligne = service(session, ESSAI).page(1).elements[0]
    porteur = service(session, f"{role}2@exemple.fr", role)
    assert not _voit(porteur, ligne.id), (
        f"{role} voit une ligne d'essai@exemple.fr (liste ou fiche). Voit-il toutes les lignes ? "
        "Oui : retire ce test. Non : ajoute sa condition dans page() et fiche() "
        "(rules/services-et-depots.md, rôle qui ne voit qu'une partie des lignes)"
    )
'''

# voir_tout que make page ne sait pas lire (expression, import d'ailleurs) : un test qui échoue
# toujours, pour que le périmètre de chaque rôle soit tranché quand même.
TEST_PERIMETRE_ILLISIBLE = '''

def test_perimetre_des_roles_de_voir_tout() -> None:
    """make page n'a pas lu les rôles de voir_tout de ${D}. Pour chacun : condition dans page()
    et fiche() s'il ne voit qu'une partie des lignes ; puis retire ce test."""
    pytest.fail(
        "voir_tout de ${D} illisible pour make page : tranche le périmètre de chaque rôle "
        "(rules/services-et-depots.md, rôle qui ne voit qu'une partie des lignes), puis retire "
        "ce test ; des rôles écrits en clair dans voir_tout reçoivent chacun leur test"
    )
'''

# Sans la feuille propre (app/static/css/${r}.css) quand celle de la table est reprise.
FEUILLE = "app/static/css/${r}.css"
FICHIERS_SUR_MODELE = {
    "app/services/${r}.py": SERVICE_SUR_MODELE,
    "app/pages/${r}.py": PAGES_SUR_MODELE,
    "app/templates/pages/${r}/liste.html": LISTE_SUR_MODELE,
    "app/templates/pages/${r}/fiche.html": FICHE_SUR_MODELE,
    FEUILLE: CSS_SUR_MODELE,
    "tests/pages/test_${r}.py": TEST_PAGES_SUR_MODELE,
    "tests/services/test_${r}.py": (
        DEBUT_TEST_SERVICES_SUR_MODELE + "${fin_test_services}${tests_perimetre}"
    ),
}

# --- Page sans table (sans_table=1) -------------------------------------------------------------

SERVICE_SANS_TABLE = '''"""Règles métier : ${libelle_min}, page sans table.

Les données viennent des dépôts des autres pages. Pour lire une table : son dépôt en paramètre
de fabriquer_service, dans app/pages/${r}.py, puis passé au service.
Un total ou un décompte se calcule dans le dépôt, jamais en relisant toutes les lignes ici.
"""

from dataclasses import dataclass

from socle.identite import Personne


@dataclass(frozen=True)
class Resume:
    """Ce que la page montre ; à remplacer par les vrais chiffres."""

    lignes: tuple[str, ...] = ()


class Service${P}:
    def __init__(self, moi: Personne) -> None:
        self._moi = moi

    def resume(self) -> Resume:
        return Resume()
'''

PAGES_SANS_TABLE = '''"""Pages : ${libelle_min}, page sans table.

La route appelle le service puis rend la vue.
"""

from typing import Annotated

from fastapi import Depends
from fastapi.responses import HTMLResponse

from app.services.${r} import Service${P}
from socle.app import Routeur
from socle.identite import Moi
from socle.vues import Vue

routeur = Routeur(prefix="${adresse}")


def fabriquer_service(moi: Moi) -> Service${P}:
    return Service${P}(moi)


Service = Annotated[Service${P}, Depends(fabriquer_service)]


@routeur.get("")
def tableau(vue: Vue, service: Service) -> HTMLResponse:
    return vue.page("pages/${r}/index.html", resume=service.resume())
'''

INDEX_SANS_TABLE = (
    DEBUT_GABARIT.replace("${titre}", "${libelle}")
    + """{% block contenu %}
  <h1>${libelle}</h1>
  {% if resume.lignes %}
    <ul class="${classe}-lignes">
      {% for ligne in resume.lignes %}<li>{{ ligne }}</li>{% endfor %}
    </ul>
  {% else %}
    <p>Rien pour l'instant.</p>
  {% endif %}
{% endblock contenu %}
"""
)

CSS_SANS_TABLE = """/* ${libelle} : page sans table. Couleurs du socle : var(--socle-...). */

.${classe}-lignes {
  max-width: 40rem;
  padding-left: 1.5rem;
}
"""

TEST_PAGES_SANS_TABLE = '''"""Pages : ${libelle_min}, vue par une personne connectée."""

from fastapi.testclient import TestClient


def test_page(essai: TestClient) -> None:
    reponse = essai.get("${adresse}")
    assert reponse.status_code == 200
    assert "Rien pour l'instant" in reponse.text
'''

TEST_SERVICES_SANS_TABLE = '''"""Règles métier : ${libelle_min}."""

from app.services.${r} import Service${P}
from socle.identite import Personne

ESSAI = "essai@exemple.fr"


def test_resume_vide() -> None:
    moi = Personne(email=ESSAI, roles_app=frozenset(), admin=False, _bruts=frozenset())
    assert Service${P}(moi).resume().lignes == ()
'''

FICHIERS_SANS_TABLE = {
    "app/services/${r}.py": SERVICE_SANS_TABLE,
    "app/pages/${r}.py": PAGES_SANS_TABLE,
    "app/templates/pages/${r}/index.html": INDEX_SANS_TABLE,
    "app/static/css/${r}.css": CSS_SANS_TABLE,
    "tests/pages/test_${r}.py": TEST_PAGES_SANS_TABLE,
    "tests/services/test_${r}.py": TEST_SERVICES_SANS_TABLE,
}

# Sortes de page : fichiers produits et fichiers où la page s'inscrit.
COMPLETE, SUR_MODELE, SANS_TABLE = "complete", "modele", "sans_table"
FICHIERS_PAR_SORTE = {
    COMPLETE: FICHIERS,
    SUR_MODELE: FICHIERS_SUR_MODELE,
    SANS_TABLE: FICHIERS_SANS_TABLE,
}


def noms_refuses(app: Path) -> tuple[frozenset[str], tuple[str, ...], tuple[str, ...]]:
    """Noms, suffixes et expressions refusés par .squelette/structure.toml (règle S02)."""
    with _sans_lien(app, ".squelette/structure.toml").open("rb") as fichier:
        noms = tomllib.load(fichier).get("noms", {})
    return (
        frozenset(noms.get("refuses", ())),
        tuple(noms.get("suffixes_refuses", ())),
        tuple(noms.get("regex_refusees", ())),
    )


def verifier_nom(app: Path, nom: str) -> None:
    if not MOTIF_NOM.fullmatch(nom):
        raise ValueError(
            f"« {nom} » : minuscules sans accent, chiffres et _ (pas en fin, pas doublé), "
            f"{LONGUEUR_MAX} caractères au plus, une lettre au début"
        )
    refuses, suffixes, expressions = noms_refuses(app)
    if (
        nom in refuses
        or nom.endswith(suffixes)
        or any(re.search(expression, nom) for expression in expressions)
    ):
        raise ValueError(f"« {nom} » est un nom refusé : nomme la ressource, en français")
    if nom in RESERVES or keyword.iskeyword(nom) or MOTIF_INTERDIT.search(nom):
        raise ValueError(f"« {nom} » est réservé par le socle ou refusé par ses contrôles")
    if nom in NOMS_PYTHON:
        raise ValueError(f"« {nom} » est un nom de Python : nomme la ressource, en français")


def nom_de_classe(nom: str) -> str:
    """notes_de_frais -> NoteDeFrais : mots en majuscule, « s » final du premier mot retiré."""
    mots = nom.split("_")
    premier = mots[0]
    if premier.endswith("s") and not premier.endswith("ss") and len(premier) > len("ss"):
        mots[0] = premier[:-1]
    return "".join(mot.capitalize() for mot in mots)


def _raison_du_refus(classe: str, *, prises: bool) -> str | None:
    """Pourquoi `classe` ne peut pas nommer le modèle, None si elle le peut : sa forme, un nom de
    Python, et si `prises` un nom que le code d'une page complète importe ou définit déjà."""
    if MOTIF_CLASSE.fullmatch(classe) is None:
        return (
            "il faut une majuscule au début, puis des lettres sans accent et des chiffres, "
            f"{LONGUEUR_MAX} caractères au plus"
        )
    if keyword.iskeyword(classe) or classe in NOMS_PYTHON:
        return "c'est un nom de Python"
    if not prises or classe not in CLASSES_PRISES:
        return None
    if classe == DEPENDANCE:
        return (
            "il est réservé, c'est le nom de la dépendance que déclare chaque page "
            f"({classe} = Annotated[…, Depends(fabriquer_service)])"
        )
    return (
        "il est réservé, le code que make page produit importe déjà ce nom "
        f"(de {CLASSES_PRISES[classe]})"
    )


def valeurs(nom: str, classe: str | None, sorte: str = "complete") -> dict[str, str]:
    """Valeurs des gabarits d'une page (`classe` : celle du modèle créé, ou du modèle existant
    pour une page sur une table qui existe ; aucune pour une page sans table).

    Une page sur une table qui existe n'importe aucun des noms de CLASSES_PRISES là où elle
    importe la classe du modèle : seuls sa forme et les noms de Python sont refusés ici, le reste
    par verifier_doublons() sur le texte produit."""
    choisie = "" if sorte == SANS_TABLE else classe or nom_de_classe(nom)
    if sorte == SUR_MODELE and (raison := _raison_du_refus(choisie, prises=False)):
        raise ValueError(
            f"modele={choisie} : nom de classe refusé ({raison}) ; modele= prend le nom d'une "
            "classe de app/modeles/"
        )
    if sorte == COMPLETE and (raison := _raison_du_refus(choisie, prises=True)):
        # Deux classes proposées pour un singulier deviné (nom=services) ; sinon la forme.
        devinee = choisie == nom_de_classe(nom) and choisie in AUTRES_CLASSES
        autres = AUTRES_CLASSES[choisie] if devinee else ("<NomAuSingulier>",)
        relances = " ou ".join(f"« make page nom={nom} classe={autre} »" for autre in autres)
        raise ValueError(
            f"nom de classe « {choisie} » refusé : {raison}. Relance avec {relances}"
            + (" (ou un autre nom au singulier)" if devinee else "")
        )
    libelle = nom.replace("_", " ")
    return {
        "r": nom,
        "C": choisie,
        "P": "".join(mot.capitalize() for mot in nom.split("_")),
        "adresse": "/" + nom.replace("_", "-"),
        "classe": nom.replace("_", "-"),
        "libelle": libelle.capitalize(),
        "libelle_min": libelle,
        "sorte": sorte,
        # Feuille de style de la page et préfixe de ses classes : les siens ; page_de() les
        # remplace par ceux de la table pour une page sur une table qui a sa feuille.
        "feuille": nom,
        "style": nom.replace("_", "-"),
    }


@dataclass(frozen=True)
class Choix:
    """Ce que demande make page : la ressource, puis classe= (nom de la table créée), modele=
    (page sur une table qui existe) ou sans_table=1. Normalisé : une page complète porte sa
    classe, devinée si elle n'est pas donnée."""

    nom: str
    classe: str | None = None
    modele: str | None = None
    sans_table: bool = False

    @property
    def sorte(self) -> str:
        if self.sans_table:
            return SANS_TABLE
        return SUR_MODELE if self.modele is not None else COMPLETE

    def commande(self) -> str:
        """La commande make page, telle qu'il faut la relancer."""
        if self.sans_table:
            return f"make page nom={self.nom} sans_table=1"
        if self.modele is not None:
            return f"make page nom={self.nom} modele={self.modele}"
        return commande(self.nom, self.classe or nom_de_classe(self.nom))


def choisir(nom: str, classe: str | None, modele: str | None, sans_table: bool) -> Choix:
    """Le choix normalisé ; refus si les options ne vont pas ensemble."""
    if sans_table and (classe is not None or modele is not None):
        raise ValueError(
            "sans_table=1 ne prend ni classe= ni modele= : une page sans table n'a pas de modèle"
        )
    if classe is not None and modele is not None:
        raise ValueError(
            "classe= et modele= ne vont pas ensemble : classe=<Nom> nomme la table que make page "
            "crée, modele=<Classe> fait une page sur une table qui existe déjà"
        )
    if sans_table:
        return Choix(nom, sans_table=True)
    if modele is not None:
        return Choix(nom, modele=modele)
    return Choix(nom, classe=classe or nom_de_classe(nom))


def _nom_de_base(base: ast.expr) -> str | None:
    """« ModeleCommun » de « ModeleCommun » ou « base.ModeleCommun »."""
    if isinstance(base, ast.Name):
        return base.id
    return base.attr if isinstance(base, ast.Attribute) else None


def _modules(app: Path, dossier: str) -> Iterator[tuple[str, ast.Module]]:
    """(nom du module, arbre) de chaque module de `dossier` (app/modeles…), sauf __init__.py."""
    chemin_dossier = _sans_lien(app, dossier)
    if not chemin_dossier.is_dir():
        return
    for chemin in sorted(chemin_dossier.glob("*.py")):
        if chemin.name == "__init__.py" or not MOTIF_MODULE.fullmatch(chemin.stem):
            continue
        relatif = f"{dossier}/{chemin.name}"
        yield (
            chemin.stem,
            _analyser(_lire(app, relatif), relatif, "un module Python", commentaires=True),
        )


def trouver_modele(app: Path, classe: str) -> tuple[str, str]:
    """(module de app/modeles/, base : ModeleProprietaire ou ModeleCommun) de la table `classe`."""
    trouves = [
        (module, noeud)
        for module, arbre in _modules(app, "app/modeles")
        for noeud in arbre.body
        if isinstance(noeud, ast.ClassDef) and noeud.name == classe
    ]
    if not trouves:
        raise ValueError(
            f"modele={classe} : aucune classe « {classe} » dans app/modeles/, rien n'est écrit. "
            "modele= prend le nom d'une table qui existe (la classe de son modèle) ; pour une "
            "nouvelle table, relance sans modele="
        )
    if len(trouves) > 1:
        modules = ", ".join(f"app/modeles/{module}.py" for module, _ in trouves)
        raise ValueError(f"modele={classe} : classe définie plusieurs fois ({modules})")
    module, noeud = trouves[0]
    bases = [nom for nom in map(_nom_de_base, noeud.bases) if nom in SAISIE]
    if len(bases) != 1:
        raise ValueError(
            f"modele={classe} : « {classe} » (app/modeles/{module}.py) n'est pas une table, rien "
            "n'est écrit ; modele= prend une classe qui hérite de ModeleProprietaire ou de "
            "ModeleCommun"
        )
    return module, bases[0]


def table_definie(app: Path, relatif: str) -> str | None:
    """La table (classe qui hérite de ModeleProprietaire ou de ModeleCommun) que définit le
    module `relatif`, s'il en définit une seule ; None sinon, ou s'il ne se lit pas."""
    try:
        arbre = _analyser(_lire(app, relatif), relatif, "un module Python", commentaires=True)
    except ValueError:
        return None
    tables = [
        noeud.name
        for noeud in arbre.body
        if isinstance(noeud, ast.ClassDef) and any(_nom_de_base(b) in SAISIE for b in noeud.bases)
    ]
    return tables[0] if len(tables) == 1 else None


def refaire_la_table(module: str, classe: str) -> str:
    """Remède d'une table écrite à la main, sans make page : make page ne complète pas un modèle
    qu'il n'a pas écrit ; il le réécrit avec le reste de la page, puis Claude y reporte ses
    champs. Jamais « écris à la main ce qui manque » (onze fichiers, contraire à la skill)."""
    return (
        f"Une table écrite à la main (app/modeles/{module}.py, sans make page) ne se complète "
        f"pas à la main : retire app/modeles/{module}.py (sa ligne dans app/modeles/__init__.py "
        f"peut rester), relance « make page nom={module} classe={classe} », qui recrée la table "
        f"avec son dépôt, son service, ses pages et ses tests, puis reporte tes champs dans "
        f"app/modeles/{module}.py et app/formulaires/{module}.py, et fais « make migration »"
    )


def _est_depot_de(base: ast.expr, classe: str) -> bool:
    """« Depot[classe] »."""
    return (
        isinstance(base, ast.Subscript)
        and isinstance(base.value, ast.Name)
        and base.value.id == "Depot"
        and isinstance(base.slice, ast.Name)
        and base.slice.id == classe
    )


def trouver_depot(app: Path, classe: str, module_modele: str) -> tuple[str, str]:
    """(module de app/depots/, classe) du dépôt de la table `classe` : « class …(Depot[classe]) »
    au niveau d'un module. Plusieurs : celui du module de même nom que le modèle, sinon le
    premier (deux dépôts d'un modèle ont la même règle d'accès, le socle y veille)."""
    trouves = [
        (module, noeud.name)
        for module, arbre in _modules(app, "app/depots")
        for noeud in arbre.body
        if isinstance(noeud, ast.ClassDef) and any(_est_depot_de(b, classe) for b in noeud.bases)
    ]
    if not trouves:
        raise ValueError(
            f"modele={classe} : aucun dépôt de {classe} dans app/depots/ (« class Depot…"
            f"(Depot[{classe}]): » avec « modele = {classe} »), rien n'est écrit. "
            + refaire_la_table(module_modele, classe)
        )
    trouves.sort(key=lambda trouve: trouve[0] != module_modele)
    module, depot = trouves[0]
    if len(depot) > LONGUEUR_MAX_DEPOT:
        raise ValueError(
            f"modele={classe} : nom de dépôt trop long ({depot}, {LONGUEUR_MAX_DEPOT} caractères "
            "au plus), rien n'est écrit"
        )
    return module, depot


def _textes_de(valeur: ast.expr) -> tuple[str, ...] | None:
    """Un texte, ou un tuple de textes, écrit en clair ; None sinon."""
    elements = valeur.elts if isinstance(valeur, ast.Tuple) else [valeur]
    roles = [e.value for e in elements if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return tuple(roles) if len(roles) == len(elements) else None


def _derniere_valeur(corps: list[ast.stmt], nom: str) -> ast.expr | None:
    """Valeur de la dernière affectation de `nom` dans `corps` (cibles multiples comprises)."""
    trouvee: ast.expr | None = None
    for noeud in corps:
        if isinstance(noeud, ast.Assign):
            cibles, valeur = noeud.targets, noeud.value
        elif isinstance(noeud, ast.AnnAssign) and noeud.value is not None:
            cibles, valeur = [noeud.target], noeud.value
        else:
            continue
        if any(isinstance(cible, ast.Name) and cible.id == nom for cible in cibles):
            trouvee = valeur
    return trouvee


def _constante(app: Path, arbre: ast.Module, nom: str) -> ast.expr | None:
    """Valeur d'une constante de module : affectée dans ce module, ou importée d'un module de
    app/ (from app.acces import VALIDEURS)."""
    if (valeur := _derniere_valeur(arbre.body, nom)) is not None:
        return valeur
    for noeud in arbre.body:
        if not isinstance(noeud, ast.ImportFrom) or not (noeud.module or "").startswith("app."):
            continue
        for alias in noeud.names:
            if (alias.asname or alias.name) == nom:
                relatif = noeud.module.replace(".", "/") + ".py"
                if _sans_lien(app, relatif).is_file():
                    source = _analyser(
                        _lire(app, relatif), relatif, "un module Python", commentaires=True
                    )
                    return _derniere_valeur(source.body, alias.name)
    return None


def roles_voir_tout(app: Path, module: str, depot: str) -> tuple[str, ...] | None:
    """Rôles du voir_tout du dépôt (vide : aucun) : écrits en clair, ou par une constante de
    module (ou importée de app/) ; None si make page ne sait pas les lire."""
    arbre = dict(_modules(app, "app/depots"))[module]
    classe = next(n for n in arbre.body if isinstance(n, ast.ClassDef) and n.name == depot)
    valeur = _derniere_valeur(classe.body, "voir_tout")
    if isinstance(valeur, ast.Name):
        valeur = _constante(app, arbre, valeur.id) or valeur
    if valeur is None or (isinstance(valeur, ast.Constant) and valeur.value is None):
        return ()
    return _textes_de(valeur)


def _perimetre(
    page: Mapping[str, str], roles: tuple[str, ...] | None, largeur: int
) -> dict[str, str]:
    """Docstring du service et tests de périmètre d'une page sur un dépôt qui a un voir_tout."""
    if roles == ():
        return {"perimetre": "", "tests_perimetre": "", "voir_tout": ""}
    cites = f"à {', '.join(roles)}" if roles else "aux rôles de son voir_tout"
    texte = Template(PERIMETRE).substitute(page, roles=cites)
    tests = "".join(
        Template(TEST_PERIMETRE).substitute(page, role=role, ident_role=role.replace("-", "_"))
        for role in roles or ()
    )
    return {
        "perimetre": "\n\n" + textwrap.fill(texte, width=largeur) + "\n",
        "tests_perimetre": (
            Template(VOIT).substitute(page) + tests
            if tests
            else Template(TEST_PERIMETRE_ILLISIBLE).substitute(page)
        ),
        "voir_tout": cites,
    }


def page_de(app: Path, choix: Choix, largeur: int) -> dict[str, str]:
    """Valeurs des gabarits de la page choisie ; pour une page sur une table qui existe, son
    module et son dépôt sont lus dans l'app (refus s'ils manquent), et la feuille de style de la
    table (app/static/css/<module>.css) est reprise si elle existe."""
    page = valeurs(choix.nom, choix.modele or choix.classe, choix.sorte)
    if choix.sorte == SUR_MODELE:
        module, base = trouver_modele(app, page["C"])
        module_depot, depot = trouver_depot(app, page["C"], module)
        page |= {
            "D": depot,
            "import_depot": _import_depuis(f"app.depots.{module_depot}", [depot], largeur),
            "import_modele": _import_depuis(f"app.modeles.{module}", [page["C"]], largeur),
            "saisie": SAISIE[base],
            "fin_test_services": FIN_TEST_SERVICES_SUR_MODELE[base],
        }
        roles = roles_voir_tout(app, module_depot, depot) if base == "ModeleProprietaire" else ()
        page |= _perimetre(page, roles, largeur)
        if module != choix.nom and _sans_lien(app, f"app/static/css/{module}.css").is_file():
            page |= {"feuille": module, "style": module.replace("_", "-")}
    return page


# --- Noms déjà pris ----------------------------------------------------------------------------
# Plutôt qu'une liste de noms à éviter, le texte produit est relu : un nom lié deux fois au niveau
# d'un module (F811 de ruff, masquage d'un import, erreur de mypy ou à l'import) est un refus.

# Portées propres : un nom lié dedans ne l'est pas au niveau du module.
_PORTEES = (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _lies_par(noeud: ast.AST) -> list[str]:
    """Noms que `noeud` lie lui-même dans la portée où il se trouve."""
    if isinstance(noeud, ast.Import | ast.ImportFrom):
        return [(a.asname or a.name).split(".")[0] for a in noeud.names if a.name != "*"]
    if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [noeud.name]
    if isinstance(noeud, ast.Name) and isinstance(noeud.ctx, ast.Store):
        return [noeud.id]
    if isinstance(noeud, ast.ExceptHandler | ast.MatchAs | ast.MatchStar):
        return [noeud.name] if noeud.name else []
    if isinstance(noeud, ast.MatchMapping):
        return [noeud.rest] if noeud.rest else []
    return []


def liaisons(arbre: ast.Module) -> Counter[str]:
    """Nombre de liaisons de chaque nom au niveau du module : imports, def, class, affectations,
    blocs if, try, with, for et match compris ; sans entrer dans les fonctions ni les classes."""
    noms: Counter[str] = Counter()
    a_voir: list[ast.AST] = list(arbre.body)
    while a_voir:
        noeud = a_voir.pop()
        noms.update(_lies_par(noeud))
        if isinstance(noeud, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            a_voir.extend(noeud.decorator_list)
        elif not isinstance(noeud, _PORTEES):
            a_voir.extend(ast.iter_child_nodes(noeud))
    return noms


def _deja_pris(
    relatif: str, nom: str, page: Mapping[str, str], *, table: bool = False
) -> ValueError:
    """Refus d'un nom lié deux fois, avec la commande à relancer. `table` : `nom` est la classe
    d'une table de app/modeles/ (comme trouver_modele()) ; une page sur cette table est alors
    proposée avant une nouvelle table."""
    sorte = page.get("sorte", COMPLETE)
    autre_nom = (
        f"« make page nom={page['r']} classe=<AutreNom> » (un singulier qui n'est pas déjà pris)"
    )
    if nom == page["C"] and sorte == COMPLETE and table:
        conseil = (
            f"pour une page sur cette table, relance avec « make page nom={page['r']} "
            f"modele={nom} » ; pour une nouvelle table, avec {autre_nom}"
        )
    elif nom == page["C"] and sorte == COMPLETE:
        conseil = f"relance avec {autre_nom}"
    elif nom == page["C"] and sorte == SUR_MODELE:
        conseil = (
            f"make page ne fait pas de page sur une table dont la classe s'appelle {nom} ; "
            "renomme la classe du modèle (le nom de sa table ne change pas), puis relance"
        )
    else:
        conseil = "choisis un autre nom de ressource"
    return ValueError(f"« {nom} » est déjà pris dans {relatif}, rien n'est écrit : {conseil}")


def est_une_table(noeud: ast.ClassDef) -> bool:
    """La classe hérite d'exactement une base de table (ModeleProprietaire, ModeleCommun)."""
    return len([nom for nom in map(_nom_de_base, noeud.bases) if nom in SAISIE]) == 1


def verifier_doublons(relatif: str, avant: str, apres: str, page: Mapping[str, str]) -> None:
    """`apres` ne lie aucun nom plus d'une fois au niveau du module, sauf s'il l'était déjà."""
    try:
        nouvelles = liaisons(ast.parse(apres))
        anciennes = liaisons(ast.parse(avant))
    except SyntaxError as erreur:
        raise ValueError(f"{relatif} : texte illisible ({erreur}), rien n'est écrit") from erreur
    for nom, nombre in sorted(nouvelles.items()):
        if nombre > 1 and nombre > anciennes[nom]:
            raise _deja_pris(relatif, nom, page)


def _table_declaree(noeud: ast.AST) -> str | None:
    """Valeur de « __tablename__ = "…" » (affectation simple ou annotée), None sinon."""
    if isinstance(noeud, ast.Assign) and len(noeud.targets) == 1:
        cible, valeur = noeud.targets[0], noeud.value
    elif isinstance(noeud, ast.AnnAssign) and noeud.value is not None:
        cible, valeur = noeud.target, noeud.value
    else:
        return None
    if not (isinstance(cible, ast.Name) and cible.id == "__tablename__"):
        return None
    if isinstance(valeur, ast.Constant) and isinstance(valeur.value, str):
        return valeur.value
    return None


def verifier_modeles(app: Path, page: Mapping[str, str]) -> None:
    """Aucun autre module de app/modeles/ ne définit déjà la classe ni la table de la page."""
    dossier = _sans_lien(app, "app/modeles")
    if not dossier.is_dir():
        return
    propre = f"{page['r']}.py"
    for chemin in sorted(dossier.glob("*.py")):
        if chemin.name in ("__init__.py", propre):
            continue
        relatif = f"app/modeles/{chemin.name}"
        texte = _lire(app, relatif)
        arbre = _analyser(texte, relatif, "un module Python", commentaires=True)
        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.ClassDef) and noeud.name == page["C"]:
                table = noeud in arbre.body and est_une_table(noeud)
                raise _deja_pris(relatif, page["C"], page, table=table)
            if _table_declaree(noeud) == page["r"]:
                raise ValueError(
                    f"{relatif} déclare déjà la table « {page['r']} », rien n'est écrit : choisis "
                    "un autre nom de ressource"
                )


# --- Inscription de la page dans l'app ------------------------------------------------------
# Trois fichiers métier sont complétés, jamais réécrits si la page y est déjà. Le texte produit
# suit ruff avec la configuration du socle : imports rangés comme isort (sections, ordre naturel,
# constantes puis classes puis le reste), lignes coupées à la largeur de ruff.toml comme le fait
# ruff format. Une forme que le script ne sait pas lire est refusée avant toute écriture.

MODELES = "app/modeles/__init__.py"
PRINCIPAL = "app/principal.py"
DONNEES = "tests/donnees_fictives/generer.py"
INSCRITS = (MODELES, PRINCIPAL, DONNEES)
RUFF = ".squelette/outils/configs/ruff.toml"
LARGEUR_DEFAUT = 100
# Paquets de l'app (section « first-party » d'isort) : leurs imports viennent en dernier.
PREMIERE_PARTIE = frozenset({"app", "socle", "tests"})
PARAMETRES_GENERER = ("session", "taille", "emails")
_JETON = re.compile(r"[0-9]+|.", re.DOTALL)
Cle = tuple[tuple[int, int, str], ...]

FORME_MODELES = (
    "la docstring, des lignes « from app.modeles.<ressource> import <Classe> » et "
    '« __all__ = ["<Classe>", …] », sans commentaire'
)
FORME_PRINCIPAL = (
    "la docstring, « from app.acces import ROLES », « from app.pages import accueil, … », "
    '« from socle.app import creer_app » et « app = creer_app(titre="…", '
    "routeurs=[accueil.routeur, …], roles=ROLES) », sans commentaire (règle S19)"
)
FORME_DONNEES = (
    "les imports en tête du fichier, puis « def generer(session: Session, taille: int, "
    "emails: Sequence[str]) -> None: » au niveau du module, qui ne finit pas par return ni raise"
)

DONNEES_FICTIVES = '''\
    """Lignes fictives : ${libelle_min} ; chaque titre est propre à sa ligne."""
    for numero in range(taille):
        session.add(
            ${C}(
                titre=f"${libelle}, ligne fictive n°{numero + 1:03d}",
                description="Donnée fictive des essais.",
                proprietaire=emails[numero % len(emails)],
            )
        )
'''


def _inattendu(chemin: str, raison: str, forme: str) -> ValueError:
    return ValueError(
        f"{chemin} : forme inattendue ({raison}), rien n'est écrit. Forme attendue : {forme}. "
        "Remets le fichier dans cette forme, puis relance make page."
    )


def _naturel(texte: str) -> Cle:
    """Clé de l'ordre « naturel » de ruff : une suite de chiffres compte comme un nombre.

    Mêmes résultats que ruff (natord) sur les noms Python sans zéro en tête d'un nombre.
    """
    return tuple(
        (ord("0"), int(jeton), jeton) if jeton[0] in "0123456789" else (ord(jeton), 0, "")
        for jeton in _JETON.findall(texte)
    )


def _cle_module(module: str) -> tuple[Cle, Cle]:
    """Ordre des lignes « from module import … » d'une même section (isort de ruff)."""
    return (_naturel(module.lower()), _naturel(module))


def _genre(nom: str) -> int:
    """0 : CONSTANTE, 1 : Classe, 2 : le reste (order-by-type d'isort, RUF022)."""
    if len(nom) > 1 and nom.isupper():
        return 0
    return 1 if nom[:1].isupper() else 2


def _cle_membre(nom: str) -> tuple[int, Cle, Cle]:
    """Ordre des noms dans « from module import a, B, C » (isort de ruff)."""
    return (_genre(nom), _naturel(nom.lower()), _naturel(nom))


def _cle_export(nom: str) -> tuple[int, Cle]:
    """Ordre des noms de __all__ (RUF022)."""
    return (_genre(nom), _naturel(nom))


def _liste(debut: str, elements: Sequence[str], fin: str, largeur: int, retrait: str = "") -> str:
    """« debut[a, b]fin » sur une ligne si elle tient, sinon un élément par ligne (ruff format)."""
    ligne = f"{retrait}{debut}[{', '.join(elements)}]{fin}"
    if len(ligne) <= largeur:
        return ligne + "\n"
    corps = "".join(f"{retrait}    {element},\n" for element in elements)
    return f"{retrait}{debut}[\n{corps}{retrait}]{fin}\n"


def _import_depuis(module: str, noms: Sequence[str], largeur: int) -> str:
    """« from module import … » rangé et coupé comme isort de ruff."""
    ranges = sorted(set(noms), key=_cle_membre)
    ligne = f"from {module} import {', '.join(ranges)}"
    if len(ligne) <= largeur:
        return ligne + "\n"
    return f"from {module} import (\n" + "".join(f"    {nom},\n" for nom in ranges) + ")\n"


def _analyser(texte: str, chemin: str, forme: str, *, commentaires: bool) -> ast.Module:
    try:
        arbre = ast.parse(texte)
        jetons = list(tokenize.generate_tokens(io.StringIO(texte).readline))
    except (SyntaxError, tokenize.TokenError) as erreur:
        raise _inattendu(chemin, f"Python illisible : {erreur}", forme) from erreur
    if not commentaires and any(jeton.type == tokenize.COMMENT for jeton in jetons):
        raise _inattendu(chemin, "commentaire", forme)
    return arbre


def _docstring(texte: str, arbre: ast.Module) -> tuple[str | None, list[ast.stmt]]:
    """(docstring du module telle qu'écrite, instructions qui la suivent)."""
    corps = list(arbre.body)
    premier = corps[0] if corps else None
    if (
        isinstance(premier, ast.Expr)
        and isinstance(premier.value, ast.Constant)
        and isinstance(premier.value.value, str)
    ):
        return ast.get_source_segment(texte, premier), corps[1:]
    return None, corps


def _noms_importes(noeud: ast.stmt, module: str | None = None) -> list[str] | None:
    """Noms de « from <module> import a, b » (sans alias ni « * »), None pour autre chose."""
    if (
        not isinstance(noeud, ast.ImportFrom)
        or noeud.level != 0
        or (module is not None and noeud.module != module)
        or any(alias.asname is not None or alias.name == "*" for alias in noeud.names)
    ):
        return None
    return [alias.name for alias in noeud.names]


def _textes(noeud: ast.expr) -> list[str] | None:
    """Éléments d'une liste ou d'un tuple de textes littéraux, None pour autre chose."""
    if not isinstance(noeud, ast.List | ast.Tuple):
        return None
    textes = [e.value for e in noeud.elts if isinstance(e, ast.Constant)]
    if len(textes) != len(noeud.elts) or not all(isinstance(t, str) for t in textes):
        return None
    return [str(texte) for texte in textes]


def _exportes(noeud: ast.stmt) -> list[str] | None:
    """Contenu de « __all__ = [...] », None pour une autre instruction."""
    if (
        isinstance(noeud, ast.Assign)
        and len(noeud.targets) == 1
        and isinstance(noeud.targets[0], ast.Name)
        and noeud.targets[0].id == "__all__"
    ):
        return _textes(noeud.value)
    return None


def inscrire_modele(texte: str, nom: str, classe: str, largeur: int) -> str:
    """app/modeles/__init__.py avec le modèle importé et dans __all__ (inchangé s'il y est)."""
    docstring, corps = _docstring(
        texte, _analyser(texte, MODELES, FORME_MODELES, commentaires=False)
    )
    imports: dict[str, list[str]] = {}
    exportes: list[str] | None = None
    for noeud in corps:
        noms = _noms_importes(noeud)
        module = noeud.module if isinstance(noeud, ast.ImportFrom) else None
        if noms is not None and module is not None and re.fullmatch(r"app\.modeles\.\w+", module):
            imports.setdefault(module, []).extend(noms)
        elif exportes is None and (exportes := _exportes(noeud)) is not None:
            continue
        else:
            raise _inattendu(MODELES, f"ligne {noeud.lineno}", FORME_MODELES)
    module = f"app.modeles.{nom}"
    if classe in imports.get(module, ()) and classe in (exportes or ()):
        return texte
    imports.setdefault(module, []).append(classe)
    if exportes is None:
        exportes = [nom_importe for noms in imports.values() for nom_importe in noms]
    exportes = sorted({*exportes, classe}, key=_cle_export)
    lignes = [f"{docstring}\n\n"] if docstring else []
    lignes += [
        _import_depuis(module_modele, noms, largeur)
        for module_modele, noms in sorted(imports.items(), key=lambda paire: _cle_module(paire[0]))
    ]
    lignes += ["\n", _liste("__all__ = ", [f'"{nom}"' for nom in exportes], "", largeur)]
    return "".join(lignes)


def _import_principal(noeud: ast.stmt) -> str | None:
    """Module d'un import admis par S19 dans app/principal.py, None sinon."""
    noms = _noms_importes(noeud)
    module = noeud.module if isinstance(noeud, ast.ImportFrom) else None
    attendus = {"app.acces": ["ROLES"], "socle.app": ["creer_app"]}
    if noms is None or module not in (*attendus, "app.pages"):
        return None
    return module if module == "app.pages" or attendus.get(str(module)) == noms else None


def _est_appel(noeud: ast.AST | None, fonction: str, objet: str | None = None) -> bool:
    """« fonction(…) », ou « objet.fonction(…) » si `objet` est donné."""
    if not isinstance(noeud, ast.Call):
        return False
    appele = noeud.func
    if objet is None:
        return isinstance(appele, ast.Name) and appele.id == fonction
    return (
        isinstance(appele, ast.Attribute)
        and appele.attr == fonction
        and isinstance(appele.value, ast.Name)
        and appele.value.id == objet
    )


def _creation(texte: str, noeud: ast.stmt) -> tuple[str, list[str]] | None:
    """(titre tel qu'écrit, pages de routeurs=) de « app = creer_app(…) », None sinon."""
    if not (
        isinstance(noeud, ast.Assign)
        and len(noeud.targets) == 1
        and isinstance(noeud.targets[0], ast.Name)
        and noeud.targets[0].id == "app"
        and isinstance(noeud.value, ast.Call)
        and _est_appel(noeud.value, "creer_app")
        and not noeud.value.args
    ):
        return None
    mots = noeud.value.keywords
    arguments = {mot.arg: mot.value for mot in mots}
    titre, roles = arguments.get("titre"), arguments.get("roles")
    segment = ast.get_source_segment(texte, titre) if titre is not None else None
    if (
        len(mots) != len(arguments)
        or set(arguments) != {"titre", "routeurs", "roles"}
        or not (isinstance(titre, ast.Constant) and isinstance(titre.value, str))
        or segment is None
        or "\n" in segment
        or not (isinstance(roles, ast.Name) and roles.id == "ROLES")
    ):
        return None
    pages = _routeurs(arguments["routeurs"])
    return None if pages is None else (segment, pages)


def _routeurs(noeud: ast.expr) -> list[str] | None:
    """Pages de « [accueil.routeur, …] », None pour une autre forme."""
    if not isinstance(noeud, ast.List | ast.Tuple):
        return None
    pages = [
        element.value.id
        for element in noeud.elts
        if isinstance(element, ast.Attribute)
        and element.attr == "routeur"
        and isinstance(element.value, ast.Name)
    ]
    return pages if len(pages) == len(noeud.elts) else None


def inscrire_routeur(texte: str, nom: str, largeur: int) -> str:
    """app/principal.py avec la page importée et son routeur dans routeurs= (inchangé s'il y est).

    Réécrit dans la forme exacte de S19 : docstring, trois imports, puis la création de l'app.
    """
    arbre = _analyser(texte, PRINCIPAL, FORME_PRINCIPAL, commentaires=False)
    docstring, corps = _docstring(texte, arbre)
    pages: list[str] = []
    modules: set[str] = set()
    creation: tuple[str, list[str]] | None = None
    for noeud in corps:
        if (module := _import_principal(noeud)) is not None:
            modules.add(module)
            if module == "app.pages":
                pages += _noms_importes(noeud) or []
        elif creation is None and (creation := _creation(texte, noeud)) is not None:
            continue
        else:
            raise _inattendu(PRINCIPAL, f"ligne {noeud.lineno}", FORME_PRINCIPAL)
    if creation is None or modules != {"app.acces", "app.pages", "socle.app"}:
        raise _inattendu(PRINCIPAL, "import ou création de l'app manquant", FORME_PRINCIPAL)
    titre, routeurs = creation
    if nom in pages and nom in routeurs:
        return texte
    routeurs = routeurs if nom in routeurs else [*routeurs, nom]
    return "".join(
        [
            f"{docstring}\n\n" if docstring else "",
            "from app.acces import ROLES\n",
            _import_depuis("app.pages", [*pages, nom], largeur),
            "from socle.app import creer_app\n\n",
            "app = creer_app(\n",
            f"    titre={titre},\n",
            _liste("routeurs=", [f"{page}.routeur" for page in routeurs], ",", largeur, "    "),
            "    roles=ROLES,\n)\n",
        ]
    )


def _imports_de_tete(arbre: ast.Module) -> list[ast.Import | ast.ImportFrom]:
    """Imports qui ouvrent le module (après sa docstring), jusqu'à la première autre instruction."""
    bloc: list[ast.Import | ast.ImportFrom] = []
    for rang, noeud in enumerate(arbre.body):
        if isinstance(noeud, ast.Import | ast.ImportFrom):
            bloc.append(noeud)
        elif bloc or rang > 0 or not isinstance(noeud, ast.Expr):
            break
    return bloc


def _racine(noeud: ast.Import | ast.ImportFrom) -> str:
    module = noeud.names[0].name if isinstance(noeud, ast.Import) else noeud.module or ""
    return module.split(".")[0]


def _place_import(arbre: ast.Module, module: str, classe: str) -> tuple[int, str]:
    """(rang de ligne où insérer, texte) de « from module import classe », rangé comme isort."""
    ligne = f"from {module} import {classe}\n"
    bloc = _imports_de_tete(arbre)
    if not bloc or any(isinstance(n, ast.ImportFrom) and n.level for n in bloc):
        raise _inattendu(DONNEES, "imports en tête absents ou relatifs", FORME_DONNEES)
    premiers = [noeud for noeud in bloc if _racine(noeud) in PREMIERE_PARTIE]
    if not premiers:  # nouvelle section, après les autres
        return bloc[-1].end_lineno or bloc[-1].lineno, "\n" + ligne
    for noeud in premiers:
        if isinstance(noeud, ast.ImportFrom) and _cle_module(noeud.module or "") > _cle_module(
            module
        ):
            return noeud.lineno - 1, ligne
    return premiers[-1].end_lineno or premiers[-1].lineno, ligne


def _fonction_generer(arbre: ast.Module, lignes: Sequence[str]) -> ast.FunctionDef:
    """def generer(session, taille, emails) du module, à compléter par un appel ; refus sinon."""
    trouvees = [n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == "generer"]
    fonction = trouvees[0] if len(trouvees) == 1 else None
    parametres = fonction.args if fonction else None
    dernier = fonction.body[-1] if fonction else None
    if (
        fonction is None
        or parametres is None
        or dernier is None
        or tuple(a.arg for a in parametres.args) != PARAMETRES_GENERER
        or any(a.annotation is None for a in parametres.args)
        or parametres.posonlyargs
        or parametres.kwonlyargs
        or parametres.vararg
        or parametres.kwarg
        or isinstance(dernier, ast.Return | ast.Raise)
        or lignes[dernier.lineno - 1][: dernier.col_offset] != " " * dernier.col_offset
    ):
        raise _inattendu(DONNEES, "fonction generer introuvable ou inattendue", FORME_DONNEES)
    return fonction


def _est_flush(noeud: ast.stmt) -> bool:
    """« session.flush() » : l'appel des lignes fictives se place avant."""
    return (
        isinstance(noeud, ast.Expr)
        and _est_appel(noeud.value, "flush", "session")
        and isinstance(noeud.value, ast.Call)
        and not noeud.value.args
        and not noeud.value.keywords
    )


def _fonction_donnees(
    texte: str, fonction: ast.FunctionDef, page: Mapping[str, str], largeur: int
) -> str:
    """def generer_<ressource>(…) : mêmes paramètres et annotations que generer()."""
    parametres = []
    for argument in fonction.args.args:
        annotation = argument.annotation
        segment = ast.get_source_segment(texte, annotation) if annotation is not None else None
        if segment is None or "\n" in segment:
            raise _inattendu(DONNEES, "annotation de generer() sur plusieurs lignes", FORME_DONNEES)
        parametres.append(f"{argument.arg}: {segment}")
    signature = f"def generer_{page['r']}({', '.join(parametres)}) -> None:\n"
    if len(signature) - 1 > largeur:
        lignes = "".join(f"    {parametre},\n" for parametre in parametres)
        signature = f"def generer_{page['r']}(\n{lignes}) -> None:\n"
    return signature + Template(DONNEES_FICTIVES).substitute(page)


def inscrire_donnees(texte: str, page: Mapping[str, str], largeur: int) -> str:
    """generer.py avec generer_<ressource>() et son appel (inchangé si le modèle y est importé)."""
    arbre = _analyser(texte, DONNEES, FORME_DONNEES, commentaires=True)
    module, classe, fonction_page = f"app.modeles.{page['r']}", page["C"], f"generer_{page['r']}"
    if any(classe in (_noms_importes(noeud, module) or ()) for noeud in arbre.body):
        return texte
    texte = texte if texte.endswith("\n") else texte + "\n"
    lignes = texte.splitlines(keepends=True)
    fonction = _fonction_generer(arbre, lignes)
    if any(
        (isinstance(n, ast.Name) and n.id == fonction_page)
        or (isinstance(n, ast.FunctionDef) and n.name == fonction_page)
        for n in ast.walk(arbre)
    ):
        raise _inattendu(
            DONNEES, f"{fonction_page} existe déjà sans l'import du modèle", FORME_DONNEES
        )
    ajouts: dict[int, str] = {}
    rang, ligne = _place_import(arbre, module, classe)
    ajouts[rang] = ligne
    dernier = fonction.body[-1]
    rang = dernier.lineno - 1 if _est_flush(dernier) else dernier.end_lineno or dernier.lineno
    appel = f"{' ' * dernier.col_offset}{fonction_page}(session, taille, emails)\n"
    ajouts[rang] = ajouts.get(rang, "") + appel
    for rang in sorted(ajouts, reverse=True):
        lignes.insert(rang, ajouts[rang])
    debut = "".join(lignes).rstrip()
    return f"{debut}\n\n\n{_fonction_donnees(texte, fonction, page, largeur)}"


def largeur_ruff(app: Path) -> int:
    """line-length de la configuration ruff du socle posée dans l'app."""
    try:
        with _sans_lien(app, RUFF).open("rb") as fichier:
            largeur = tomllib.load(fichier).get("line-length", LARGEUR_DEFAUT)
    except (OSError, tomllib.TOMLDecodeError):
        return LARGEUR_DEFAUT
    return largeur if isinstance(largeur, int) else LARGEUR_DEFAUT


def _sans_lien(app: Path, relatif: str) -> Path:
    """Chemin de `relatif` sous l'app ; refus si l'un de ses éléments est un lien symbolique.

    Comme poser_socle.sans_lien : un dossier en lien ferait lire ou écrire hors de l'app.
    """
    chemin = app
    for segment in relatif.split("/"):
        if segment in ("", ".", ".."):
            raise ValueError(f"{relatif} : chemin invalide, rien n'est écrit")
        chemin = chemin / segment
        if chemin.is_symlink():
            lien = chemin.relative_to(app).as_posix()
            raise ValueError(
                f"{relatif} : lien symbolique ({lien}) sur le chemin, rien n'est écrit"
            )
    return chemin


def _lu(app: Path, relatif: str) -> bytes | None:
    """Octets de `relatif` dans l'app, None s'il n'existe pas (seul app/modeles/__init__.py peut
    manquer) ; refus pour un dossier à sa place ou un autre fichier absent."""
    chemin = _sans_lien(app, relatif)
    if chemin.exists() and not chemin.is_file():
        raise ValueError(f"{relatif} : dossier à la place du fichier, rien n'est écrit")
    if not chemin.exists():
        if relatif == MODELES:
            return None
        raise ValueError(f"{relatif} manque : remets-le (il fait partie de l'app), puis relance")
    return chemin.read_bytes()


def _texte(octets: bytes | None) -> str:
    """Texte UTF-8 de `octets`, fins de ligne comme Path.read_text ; "" pour un fichier absent."""
    if octets is None:
        return ""
    return io.TextIOWrapper(io.BytesIO(octets), encoding="utf-8").read()


def _lire(app: Path, relatif: str) -> str:
    return _texte(_lu(app, relatif))


@dataclass(frozen=True)
class Inscription:
    texte: str  # nouveau texte du fichier, la page inscrite
    lu: bytes | None  # octets d'où il est calculé (None : le fichier n'existait pas)


def inscrire(app: Path, page: Mapping[str, str]) -> dict[str, Inscription]:
    """Nouveaux textes des fichiers où la page n'est pas encore inscrite ; ValueError sinon.

    Chaque inscription garde les octets lus : le fichier n'est remplacé que s'il les a encore.
    """
    largeur = largeur_ruff(app)
    etapes: dict[str, Callable[[str], str]] = {
        MODELES: lambda texte: inscrire_modele(texte, page["r"], page["C"], largeur),
        PRINCIPAL: lambda texte: inscrire_routeur(texte, page["r"], largeur),
        DONNEES: lambda texte: inscrire_donnees(texte, page, largeur),
    }
    nouveaux: dict[str, Inscription] = {}
    for relatif in inscrits_de(page.get("sorte", COMPLETE)):
        etape = etapes[relatif]
        lu = _lu(app, relatif)
        texte = _texte(lu)
        if (nouveau := etape(texte)) != texte:
            verifier_doublons(relatif, texte, nouveau, page)
            nouveaux[relatif] = Inscription(nouveau, lu)
    return nouveaux


def verifier_relance(app: Path, page: Mapping[str, str], *, reprise: bool = False) -> None:
    """La page déjà générée définit bien le modèle que l'inscription va importer."""
    modele = f"app/modeles/{page['r']}.py"
    arbre = _analyser(_lire(app, modele), modele, "la classe du modèle", commentaires=True)
    if any(isinstance(n, ast.ClassDef) and n.name == page["C"] for n in arbre.body):
        return
    if reprise:  # la classe est celle du journal : une autre serait refusée par lui
        raise ValueError(
            f"{modele} ne définit plus la classe {page['C']}, que make page a commencé "
            f"d'inscrire : redonne ce nom à la classe du modèle, puis relance la même commande"
        )
    raise ValueError(
        f"{modele} ne définit pas la classe {page['C']} : relance avec « make page "
        f"nom={page['r']} classe=<nom de la classe du modèle> »"
    )


def _identique(chemin: Path, octets: bytes) -> bool:
    """`chemin` est un fichier (pas un lien) dont le contenu est exactement `octets`."""
    return (
        chemin.is_file()
        and not chemin.is_symlink()
        and chemin.stat().st_size == len(octets)
        and chemin.read_bytes() == octets
    )


@dataclass(frozen=True)
class Tranche:
    ecrire: dict[str, str]  # fichiers à écrire : chemin dans l'app, texte
    gardes: list[str]  # reprise : fichiers retouchés depuis l'arrêt, laissés tels quels


def a_ecrire(
    app: Path, contenus: Mapping[str, str], page: Mapping[str, str], *, reprise: bool = False
) -> Tranche:
    """Fichiers de la tranche à écrire : tous, ceux qui manquent, ou aucun (relance).

    Tous présents : relance, rien n'est réécrit. Un fichier présent avec exactement le texte que
    make page écrirait compte comme écrit : une page arrêtée en cours d'écriture se termine. Un
    fichier présent avec un autre texte, alors que d'autres manquent : refus qui les nomme, sauf
    en reprise (`reprise`, journal de cette page) : make page l'a posé, puis il a été retouché ;
    il est gardé tel quel et seuls les manquants sont écrits.
    """
    complete = page.get("sorte", COMPLETE) == COMPLETE
    presents = [chemin for chemin in contenus if os.path.lexists(app / chemin)]
    if len(presents) == len(contenus):
        if complete:
            verifier_relance(app, page, reprise=reprise)
        return Tranche({}, [])
    differents = sorted(c for c in presents if not _identique(app / c, contenus[c].encode("utf-8")))
    if differents and not reprise:
        manquants = sorted(set(contenus) - set(presents))
        modele = f"app/modeles/{page['r']}.py"
        classe = table_definie(app, modele) if complete and presents == [modele] else None
        if classe is not None:
            raise ValueError(
                f"la page « {page['r']} » est en partie présente : seul {modele} existe, avec "
                f"la table {classe}, et il manque {len(manquants)} fichiers. Rien n'est écrit. "
                + refaire_la_table(page["r"], classe)
            )
        raise ValueError(
            f"la page « {page['r']} » est en partie présente, avec des fichiers qui ne sont plus "
            f"ceux de make page : {', '.join(differents)} ; il manque : {', '.join(manquants)}. "
            "Rien n'est écrit : choisis un autre nom de ressource, ou ajoute à la main ce qui "
            "manque"
        )
    if complete and f"app/modeles/{page['r']}.py" in differents:
        verifier_relance(app, page, reprise=True)
    ecrire = {chemin: texte for chemin, texte in contenus.items() if chemin not in presents}
    return Tranche(ecrire, differents)


# --- Écriture transactionnelle -----------------------------------------------------------------
# Un verrou sur le dossier de l'app tient un second make page à l'écart. Tout est d'abord écrit en
# entier dans un dossier de copies propre à ce lancement (.page-en-cours/copies-…/), puis le
# journal est posé : l'app ne change qu'ensuite, par renommages de ces copies seulement, chacun
# seulement si sa place est encore dans l'état lu. Une erreur retire ce qui a été fait. Un arrêt
# brutal laisse le journal ; la relance de la même commande termine le travail, car tout est
# recalculé depuis l'app (fichiers déjà à leur place, inscriptions déjà faites). Sans journal,
# l'app n'a pas été touchée : le dossier de travail est retiré.

EN_COURS = ".page-en-cours"
JOURNAL = "journal.json"
COPIES = "copies"
RETOUR = "retour"
TAILLE_JOURNAL = 4096
VERSION_JOURNAL = 2


class InterruptionError(Exception):
    """Lecture ou écriture impossible (disque plein, droits) : le message dit quoi faire."""


class ConflitError(OSError):
    """Un autre programme a écrit dans l'app pendant make page : fichier changé entre sa lecture
    et son remplacement, journal d'un autre make page, dossier de copies retiré."""


@contextlib.contextmanager
def verrou(app: Path) -> Iterator[None]:
    """Un seul make page à la fois dans l'app : verrou exclusif (flock) sur son dossier, rendu à
    la sortie, et par le système si le processus est tué. Un autre make page le tient : refus.

    Un système de fichiers qui n'a pas de verrou (ou une sandbox qui le refuse) n'empêche pas make
    page : chaque lancement n'écrit et ne pose que ses propres copies, et la comparaison avant
    échange (appliquer()), le journal posé sans jamais en remplacer un autre (preparer()) et la
    relecture du journal avant tout nettoyage (_preparer_tout()) arrêtent celui qui constate une
    écriture concurrente : jamais deux pages mêlées.
    """
    descripteur = os.open(app, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(descripteur, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                "un autre make page tourne dans cette app : rien n'est écrit. Attends qu'il ait "
                "fini, puis relance la même commande"
            ) from None
        except OSError:
            pass
        yield
    finally:
        os.close(descripteur)


def _consigne(erreur: BaseException) -> str:
    """Ce qu'il faut faire avant de relancer, selon la cause de l'interruption."""
    if isinstance(erreur, ConflitError):
        return (
            "Un autre programme écrivait dans l'app en même temps (un autre make page, un "
            "éditeur) : attends qu'il ait fini, puis relance la même commande"
        )
    return "Corrige la cause (place sur le disque, droits), puis relance la même commande"


def _cause(app: Path, erreur: BaseException) -> str:
    """« raison : chemin dans l'app » d'une erreur système, plutôt que les chemins absolus."""
    if not isinstance(erreur, OSError):
        return str(erreur) or type(erreur).__name__
    chemin = erreur.filename2 if erreur.filename2 is not None else erreur.filename
    chemin = os.fspath(chemin) if isinstance(chemin, os.PathLike) else chemin
    if not erreur.strerror or not isinstance(chemin, str | bytes):
        return str(erreur)
    lu = Path(os.fsdecode(chemin))
    return f"{erreur.strerror} : {lu.relative_to(app) if lu.is_relative_to(app) else lu}"


def _conflit_si_retire(erreur: BaseException) -> BaseException:
    """FileNotFoundError pendant l'écriture : make page crée lui-même tout ce qu'il écrit et pose,
    donc un autre programme (un autre make page) a retiré son dossier de travail ; ConflitError
    qui nomme ce qui manque (la copie, pas sa cible)."""
    if not isinstance(erreur, FileNotFoundError):
        return erreur
    conflit = ConflitError(
        errno.ENOENT, "dossier de travail retiré pendant l'écriture", erreur.filename
    )
    conflit.__cause__ = erreur
    return conflit


@dataclass(frozen=True)
class Bilan:
    ecrits: list[str]
    inscrits: list[str]
    repris: bool  # un make page de cette même page, arrêté en cours d'écriture, est terminé
    gardes: list[str]  # reprise : fichiers retouchés depuis l'arrêt, laissés tels quels
    voir_tout: str = ""  # page sur modèle : rôles du voir_tout de son dépôt (à trancher)


def commande(nom: str, classe: str) -> str:
    """La commande make page qui produit la page complète `nom` avec la classe `classe`."""
    return f"make page nom={nom}" + ("" if classe == nom_de_classe(nom) else f" classe={classe}")


def contenus_de(page: Mapping[str, str]) -> dict[str, str]:
    """Fichiers de la tranche de `page` (valeurs(), page_de()) : chemin dans l'app, texte. Sans
    feuille de style propre quand la page reprend celle de sa table."""
    reprise = page.get("feuille", page["r"]) != page["r"]
    return {
        Template(chemin).substitute(page): Template(texte).substitute(page)
        for chemin, texte in FICHIERS_PAR_SORTE[page.get("sorte", COMPLETE)].items()
        if not (reprise and chemin == FEUILLE)
    }


def chemins_de(sorte: str, nom: str) -> list[str]:
    """Chemins des fichiers que make page pose pour une page de cette sorte."""
    return [Template(chemin).substitute(r=nom) for chemin in FICHIERS_PAR_SORTE[sorte]]


def inscrits_de(sorte: str) -> tuple[str, ...]:
    """Fichiers de l'app où la page s'inscrit : app/principal.py, et pour une page complète son
    modèle et ses données fictives."""
    return INSCRITS if sorte == COMPLETE else (PRINCIPAL,)


def abandon(app: Path, choix: Choix) -> str:
    """Ce qu'il faut retirer pour abandonner la page `choix` arrêtée en cours d'écriture : dossier
    de travail, fichiers déjà posés, inscriptions."""
    chemins = chemins_de(choix.sorte, choix.nom)
    poses = sorted(chemin for chemin in chemins if os.path.lexists(app / chemin))
    fichiers = f", ses fichiers déjà posés ({', '.join(poses)})" if poses else ""
    inscrits = ", ".join(inscrits_de(choix.sorte))
    return f"supprime le dossier {EN_COURS}/{fichiers} et ce qui la nomme dans {inscrits}"


def _journal(app: Path) -> dict[str, object] | None:
    """Contenu du journal de .page-en-cours/, lu borné ; None s'il manque ou est illisible."""
    journal = app / EN_COURS / JOURNAL
    if journal.is_symlink() or not journal.is_file():
        return None
    try:
        with journal.open("rb") as fichier:
            donnees = json.loads(fichier.read(TAILLE_JOURNAL))
    except (OSError, ValueError):
        return None
    return donnees if isinstance(donnees, dict) else None


def page_interrompue(app: Path) -> Choix | None:
    """La page du journal d'un make page arrêté en cours d'écriture, None sinon.

    Journal : nom, puis exactement un de classe (page complète), modele (page sur une table qui
    existe) ou sans_table (true) ; chaque nom suit son motif.
    """
    donnees = _journal(app)
    if donnees is None:
        return None
    nom, classe = donnees.get("nom"), donnees.get("classe")
    modele, sans_table = donnees.get("modele"), donnees.get("sans_table", False)
    if not (isinstance(nom, str) and MOTIF_NOM.fullmatch(nom)) or not isinstance(sans_table, bool):
        return None
    if isinstance(classe, str) and modele is None and not sans_table:
        return Choix(nom, classe=classe) if MOTIF_CLASSE.fullmatch(classe) else None
    if isinstance(modele, str) and classe is None and not sans_table:
        return Choix(nom, modele=modele) if MOTIF_CLASSE.fullmatch(modele) else None
    if sans_table is True and classe is None and modele is None:
        return Choix(nom, sans_table=True)
    return None


def verifier_interruption(app: Path, choix: Choix) -> bool:
    """True si cette page a été arrêtée en cours d'écriture (à terminer) ; refus si c'est une
    autre page : elle doit être terminée d'abord."""
    interrompue = page_interrompue(app)
    if interrompue is None:
        return False
    if interrompue != choix:
        raise ValueError(
            f"« {interrompue.commande()} » a été arrêté en cours d'écriture ({EN_COURS}/"
            f"{JOURNAL}) : relance-le d'abord, il termine le travail ou dit ce qui l'en empêche ; "
            f"puis relance celle-ci. Pour abandonner cette page-là, {abandon(app, interrompue)}"
        )
    return True


def choix_de(page: Mapping[str, str]) -> Choix:
    """Le choix normalisé d'où viennent les valeurs `page` (valeurs(), page_de())."""
    sorte = page.get("sorte", COMPLETE)
    if sorte == SANS_TABLE:
        return Choix(page["r"], sans_table=True)
    if sorte == SUR_MODELE:
        return Choix(page["r"], modele=page["C"])
    return Choix(page["r"], classe=page["C"])


def journal_de(page: Mapping[str, str], copies: str) -> dict[str, object]:
    """Contenu du journal de `page` : la page (lue par page_interrompue() et par socle_check,
    S01) et le dossier de copies du lancement qui l'a posé."""
    choix = choix_de(page)
    return {
        "version": VERSION_JOURNAL,
        "nom": choix.nom,
        "classe": choix.classe,
        "modele": choix.modele,
        "sans_table": choix.sans_table,
        "copies": copies,
    }


def _retirer(chemin: Path) -> None:
    """Retire un fichier, un lien (jamais suivi) ou un dossier entier ; rien s'il manque."""
    if chemin.is_dir() and not chemin.is_symlink():
        shutil.rmtree(chemin)
    elif os.path.lexists(chemin):
        chemin.unlink()


def _nettoyer_restes(app: Path, *, reprise: bool) -> None:
    """Avant d'écrire : retire ce qu'un make page arrêté a laissé dans le dossier de travail, sauf
    en reprise le journal de la page à terminer. Hors reprise, le journal est relu juste avant :
    apparu depuis verifier_interruption(), il est celui d'un autre make page qui écrit en ce
    moment (système de fichiers sans verrou) : ConflitError, et rien n'est retiré."""
    en_cours = app / EN_COURS
    if not reprise and page_interrompue(app) is not None:
        raise ConflitError(
            errno.EEXIST,
            "journal d'un autre make page apparu pendant l'écriture",
            f"{EN_COURS}/{JOURNAL}",
        )
    if not en_cours.is_dir() or en_cours.is_symlink():
        _retirer(en_cours)
        return
    for element in en_cours.iterdir():
        if not (reprise and element.name == JOURNAL):
            _retirer(element)


def _est_le_sien(app: Path, travail: Path | None) -> bool:
    """Le journal de l'app a été posé par le lancement dont `travail` est le dossier de copies."""
    journal = _journal(app)
    return travail is not None and journal is not None and journal.get("copies") == travail.name


def _retirer_le_sien(en_cours: Path, travail: Path | None, *, journal: bool) -> None:
    """Retire ce que ce lancement a mis dans le dossier de travail : son dossier de copies, et le
    journal si `journal` (posé par lui, ou celui de la page qu'il a terminée) ; puis le dossier de
    travail s'il est vide. Ce qu'un autre make page y a mis reste."""
    if travail is not None:
        _retirer(travail)
    if journal:
        _retirer(en_cours / JOURNAL)
    try:
        en_cours.rmdir()
    except FileNotFoundError:
        pass
    except OSError as erreur:
        if erreur.errno not in (errno.ENOTEMPTY, errno.EEXIST):
            raise


def _ecrire_sur_disque(chemin: Path, texte: str) -> None:
    """Crée `chemin` (jamais par-dessus un fichier) avec `texte`, écrit jusqu'au disque."""
    with chemin.open("x", encoding="utf-8", newline="") as fichier:
        fichier.write(texte)
        fichier.flush()
        os.fsync(fichier.fileno())


def _durable(dossier: Path) -> None:
    """Écrit jusqu'au disque les entrées de `dossier` (créations, renommages), pour qu'une
    coupure de courant ne les sépare pas de ce qui suit. Au mieux : un système qui ne le permet
    pas reste dans l'état d'avant (entrées écrites quand le système le décide)."""
    with contextlib.suppress(OSError):
        descripteur = os.open(dossier, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descripteur)
        finally:
            os.close(descripteur)


def preparer(
    en_cours: Path,
    travail: Path,
    page: Mapping[str, str],
    textes: Sequence[str],
    *,
    reprise: bool,
) -> list[Path]:
    """Copie complète de chaque texte dans `travail` (dossier de copies de ce lancement), puis,
    hors reprise, le journal ; le tout écrit jusqu'au disque avec ses dossiers : l'app ne change
    qu'après. Le journal est créé, jamais écrit par-dessus un autre (ConflitError) ; en reprise,
    celui de la page à terminer reste tel quel."""
    copies = []
    for rang, texte in enumerate(textes):
        copie = travail / f"{rang:02d}"
        _ecrire_sur_disque(copie, texte)
        copies.append(copie)
    if not reprise:
        contenu = json.dumps(journal_de(page, travail.name), ensure_ascii=False) + "\n"
        try:
            _ecrire_sur_disque(en_cours / JOURNAL, contenu)
        except FileExistsError as erreur:
            raise ConflitError(
                errno.EEXIST,
                "journal d'un autre make page apparu pendant l'écriture",
                f"{EN_COURS}/{JOURNAL}",
            ) from erreur
    for parent in (travail, en_cours, en_cours.parent):
        _durable(parent)
    return copies


def _creer_dossiers(app: Path, relatif: str, crees: list[Path]) -> None:
    """Crée les dossiers manquants du chemin de `relatif`, du haut vers le bas ; chacun est noté
    dans `crees` dès sa création (une erreur au suivant ne le fait pas oublier)."""
    dossier = app
    for segment in relatif.split("/")[:-1]:
        dossier = dossier / segment
        if not dossier.is_dir():
            dossier.mkdir()
            crees.append(dossier)


# (chemin dans l'app, copie, contenu attendu à cette place : les octets lus pour un fichier à
# compléter ; None pour un nouveau fichier, qui ne doit pas exister)
Placement = tuple[str, Path, bytes | None]
Fait = tuple[Path, bytes | None]  # (fichier de l'app, contenu d'avant ; None : il n'existait pas)


def appliquer(
    app: Path, placements: Sequence[Placement], faits: list[Fait], dossiers: list[Path]
) -> None:
    """Renomme chaque copie à sa place ; `faits` et `dossiers` disent ce qu'il faut défaire.

    Comparaison avant échange : un nouveau fichier n'est jamais posé par-dessus un fichier
    existant, et un fichier complété n'est remplacé que s'il a encore exactement les octets lus
    (sinon ConflitError : un autre programme écrit en même temps). Un fichier complété garde ses
    droits. Seules les copies de ce lancement sont posées : une copie retirée par un autre make
    page (FileNotFoundError) arrête tout (_conflit_si_retire).
    """
    for relatif, copie, attendu in placements:
        cible = app / relatif
        _creer_dossiers(app, relatif, dossiers)
        if attendu is None:
            if os.path.lexists(cible):
                raise ConflitError(errno.EEXIST, "fichier apparu pendant l'écriture", relatif)
        else:
            if not _identique(cible, attendu):
                raise ConflitError(errno.EEXIST, "fichier changé pendant l'écriture", relatif)
            os.chmod(copie, stat.S_IMODE(cible.stat().st_mode))
        os.replace(copie, cible)
        faits.append((cible, attendu))


def annuler(travail: Path, faits: Sequence[Fait], dossiers: Sequence[Path]) -> None:
    """Remet l'app dans son état d'avant : fichiers créés retirés, fichiers complétés rétablis
    (chacun d'un coup, droits compris, depuis le dossier de copies de ce lancement, recréé s'il a
    été retiré), dossiers créés retirés. Un dossier créé où un autre programme a écrit entre-temps
    reste, avec ce qu'il y a mis."""
    for cible, ancien in reversed(faits):
        if ancien is None:
            cible.unlink(missing_ok=True)
            continue
        travail.mkdir(parents=True, exist_ok=True)
        retour = travail / RETOUR
        _retirer(retour)
        with retour.open("xb") as fichier:
            fichier.write(ancien)
        os.chmod(retour, stat.S_IMODE(cible.stat().st_mode))
        os.replace(retour, cible)
    for dossier in reversed(dossiers):
        try:
            dossier.rmdir()
        except OSError as erreur:
            if erreur.errno not in (errno.ENOTEMPTY, errno.EEXIST) or not any(dossier.iterdir()):
                raise


REPRISE = "la page commencée avant l'arrêt reste où elle en était"


def _preparer_tout(
    app: Path, page: Mapping[str, str], textes: Sequence[str], reprise: bool
) -> tuple[Path, list[Path]]:
    """(dossier de copies de ce lancement, copies), prêts avec le journal ; ou InterruptionError :
    rien de plus n'est écrit dans l'app (en reprise, la page commencée avant l'arrêt y reste,
    avec son journal). Ce qu'un autre make page a mis dans le dossier de travail reste."""
    en_cours = app / EN_COURS
    travail: Path | None = None
    try:
        _nettoyer_restes(app, reprise=reprise)
        en_cours.mkdir(exist_ok=True)
        travail = Path(tempfile.mkdtemp(prefix=f"{COPIES}-", dir=en_cours))
        return travail, preparer(en_cours, travail, page, textes, reprise=reprise)
    except OSError as erreur:
        with contextlib.suppress(OSError):
            le_sien = not reprise and _est_le_sien(app, travail)
            _retirer_le_sien(en_cours, travail, journal=le_sien)
        cause = _conflit_si_retire(erreur)
        etat = f"rien de plus n'est écrit, {REPRISE}" if reprise else "l'app n'a pas été touchée"
        raise InterruptionError(
            f"écriture impossible ({_cause(app, cause)}) : {etat}. {_consigne(cause)}"
        ) from erreur
    except BaseException:
        with contextlib.suppress(OSError):
            le_sien = not reprise and _est_le_sien(app, travail)
            _retirer_le_sien(en_cours, travail, journal=le_sien)
        raise


def _appliquer_tout(
    app: Path,
    page: Mapping[str, str],
    travail: Path,
    placements: Sequence[Placement],
    reprise: bool,
) -> None:
    """Renommages ; une erreur les défait tous, ou dit de relancer si l'annulation échoue aussi."""
    en_cours = app / EN_COURS
    faits: list[Fait] = []
    dossiers: list[Path] = []
    try:
        appliquer(app, placements, faits, dossiers)
    except BaseException as erreur:
        cause = _conflit_si_retire(erreur)
        try:
            annuler(travail, faits, dossiers)
            le_sien = not reprise and _est_le_sien(app, travail)
            _retirer_le_sien(en_cours, travail, journal=le_sien)
        except OSError as autre:
            raise InterruptionError(
                f"écriture interrompue ({_cause(app, cause)}), et son annulation aussi "
                f"({_cause(app, autre)}) : corrige la cause, puis relance "
                f"« {choix_de(page).commande()} », qui termine le travail"
            ) from erreur
        if isinstance(cause, OSError):
            etat = f" ; {REPRISE}" if reprise else ""
            raise InterruptionError(
                f"écriture interrompue ({_cause(app, cause)}) : ce qu'elle avait écrit est "
                f"retiré{etat}. {_consigne(cause)}"
            ) from erreur
        raise


def _dossiers_touches(app: Path, relatifs: Sequence[str]) -> list[Path]:
    """Dossiers dont les entrées ont changé : celui de chaque fichier posé et ses parents jusqu'à
    l'app (un dossier créé est une entrée de son parent), du plus profond au plus haut."""
    touches: set[Path] = set()
    for relatif in relatifs:
        dossier = (app / relatif).parent
        while dossier != app and dossier.is_relative_to(app):
            touches.add(dossier)
            dossier = dossier.parent
    return [*sorted(touches, key=lambda d: len(d.parts), reverse=True), app]


def ecrire_tout(
    app: Path,
    page: Mapping[str, str],
    nouveaux: Mapping[str, str],
    inscriptions: Mapping[str, Inscription],
    reprise: bool,
) -> None:
    """Écrit les nouveaux fichiers et les inscriptions, tout ou rien (InterruptionError sinon).

    `reprise` : le journal d'un make page de cette page, arrêté en cours d'écriture, est là ; il
    reste jusqu'à la fin du travail, et n'est retiré qu'une fois les renommages sur le disque.
    """
    en_cours = app / EN_COURS
    if not nouveaux and not inscriptions:
        try:
            _nettoyer_restes(app, reprise=reprise)
            _retirer_le_sien(en_cours, None, journal=reprise)
        except OSError as erreur:
            raise InterruptionError(
                f"{EN_COURS}/ n'a pas pu être retiré ({_cause(app, erreur)}) : rien n'est écrit. "
                f"{_consigne(erreur)}"
            ) from erreur
        return
    # (chemin dans l'app, texte, contenu attendu à sa place) : voir Placement
    a_poser: list[tuple[str, str, bytes | None]] = [
        *((relatif, texte, None) for relatif, texte in nouveaux.items()),
        *((relatif, ins.texte, ins.lu) for relatif, ins in inscriptions.items()),
    ]
    travail, copies = _preparer_tout(app, page, [texte for _, texte, _ in a_poser], reprise)
    placements = [
        (relatif, copie, attendu)
        for (relatif, _, attendu), copie in zip(a_poser, copies, strict=True)
    ]
    _appliquer_tout(app, page, travail, placements, reprise)
    for dossier in _dossiers_touches(app, [relatif for relatif, _, _ in a_poser]):
        _durable(dossier)
    try:
        _retirer_le_sien(en_cours, travail, journal=reprise or _est_le_sien(app, travail))
    except OSError as erreur:
        raise InterruptionError(
            f"page écrite, mais {EN_COURS}/ n'a pas pu être retiré ({_cause(app, erreur)}) : "
            f"relance « {choix_de(page).commande()} » pour le retirer"
        ) from erreur


def _en_reprise(app: Path, choix: Choix, refus: ValueError) -> ValueError:
    """Refus survenu pendant la reprise d'une page arrêtée en cours d'écriture : il dit aussi
    comment la finir ou l'abandonner (son journal refuse toute autre page, ou une autre classe)."""
    return ValueError(
        f"{str(refus).rstrip('.')}. « {choix.commande()} » avait été arrêté en cours "
        "d'écriture : une fois ce refus corrigé, la même commande termine la page. Pour "
        f"l'abandonner (ou prendre un autre nom, une autre classe), {abandon(app, choix)}"
    )


def generer(
    app: Path,
    nom: str,
    classe: str | None = None,
    *,
    modele: str | None = None,
    sans_table: bool = False,
) -> Bilan:
    """Écrit la tranche puis l'inscrit, tout ou rien ; renvoie le bilan.

    Un seul make page à la fois (verrou) : un second est refusé. Tranche déjà complète (relance) :
    seule l'inscription manquante est faite. Tranche en partie présente : seuls les fichiers
    absents sont écrits si les présents sont ceux de make page (ou en reprise, retouchés depuis
    l'arrêt), sinon refus. Lien symbolique sur un chemin, nom déjà pris, options qui ne vont pas
    ensemble, modèle ou dépôt introuvable (modele=), autre page arrêtée en cours d'écriture :
    refus. Dans tous les cas, un refus survient avant toute écriture.
    """
    if not _sans_lien(app, ".squelette/version").is_file():
        raise ValueError(f"{app} n'est pas une app posée : lance make page depuis l'app")
    choix = choisir(nom, classe, modele, sans_table)
    verifier_nom(app, nom)
    valeurs(nom, choix.modele or choix.classe, choix.sorte)  # forme des noms, sans rien lire
    with verrou(app):
        inscrits = inscrits_de(choix.sorte)
        for chemin in (*chemins_de(choix.sorte, nom), *PAQUETS, *inscrits, f"{EN_COURS}/{JOURNAL}"):
            _sans_lien(app, chemin)
        reprise = verifier_interruption(app, choix)
        try:
            page = page_de(app, choix, largeur_ruff(app))
            contenus = contenus_de(page)
            for chemin, texte in contenus.items():
                if chemin.endswith(".py"):
                    verifier_doublons(chemin, "", texte, page)
            if choix.sorte == COMPLETE:
                verifier_modeles(app, page)
            tranche = a_ecrire(app, contenus, page, reprise=reprise)
            inscriptions = inscrire(app, page)
        except ValueError as refus:
            if reprise:
                raise _en_reprise(app, choix, refus) from refus
            raise
        nouveaux = dict(tranche.ecrire)
        nouveaux.update({paquet: "" for paquet in PAQUETS if not os.path.lexists(app / paquet)})
        ecrire_tout(app, page, nouveaux, inscriptions, reprise)
    return Bilan(
        sorted(nouveaux), sorted(inscriptions), reprise, tranche.gardes, page.get("voir_tout", "")
    )


def suite(choix: Choix, voir_tout: str = "") -> str:
    """Ce qui reste à faire après make page, selon la sorte de page ; pour une page sur un dépôt
    qui a un voir_tout, trancher le périmètre de chaque rôle."""
    nom = choix.nom
    lien = (
        f"un lien vers /{nom.replace('_', '-')} depuis une page existante (l'accueil par exemple)"
    )
    if choix.sorte == SANS_TABLE:
        etapes = [
            f"écrire ce que la page montre : Resume et resume() dans app/services/{nom}.py "
            "(données lues par les dépôts des autres pages), gabarit et tests",
            lien,
        ]
    elif choix.sorte == SUR_MODELE:
        etapes = [
            f"montrer les champs utiles de {choix.modele} (gabarits liste et fiche), puis "
            "compléter le service et les tests ; pas de migration : la table existe",
            lien,
        ]
        if voir_tout:
            etapes.insert(
                0,
                f"le dépôt de {choix.modele} donne toutes les lignes {voir_tout} (voir_tout) : "
                "pour chaque rôle qui n'en voit qu'une partie (« le chef ne voit que son "
                "service »), ajoute sa condition dans page() et fiche() de "
                f"app/services/{nom}.py ; le test de périmètre de chaque rôle "
                f"(tests/services/test_{nom}.py) échoue tant que le rôle voit tout : retire-le "
                "pour un rôle qui voit vraiment tout",
            )
    else:
        etapes = [
            f"adapter les champs si besoin : modèle {choix.classe}, formulaire, gabarits, tests, "
            f"et generer_{nom}() dans {DONNEES} (données fictives)",
            f'make migration message="ajout {nom}"',
            lien,
        ]
    etapes.append("make verifier : tout doit passer")
    return "\n".join(
        ["Reste à faire :", *(f"{rang}. {etape}" for rang, etape in enumerate(etapes, 1))]
    )


def afficher(bilan: Bilan, choix: Choix) -> None:
    if bilan.repris:
        print(f"Reprise de « {choix.commande()} », arrêté en cours d'écriture : terminé.")
    if bilan.ecrits:
        print(f"Page « {choix.nom} » générée :")
        print("\n".join(f"  {chemin}" for chemin in bilan.ecrits))
    else:
        print(f"Page « {choix.nom} » déjà générée : aucun fichier créé.")
    if bilan.gardes:
        print("Gardés tels quels (retouchés après l'arrêt) :")
        print("\n".join(f"  {chemin}" for chemin in bilan.gardes))
    if bilan.inscrits:
        print("Inscrite dans :")
        print("\n".join(f"  {chemin}" for chemin in bilan.inscrits))
    else:
        print(f"Déjà inscrite dans {', '.join(inscrits_de(choix.sorte))}.")
    print(suite(choix, bilan.voir_tout))


def principal(arguments: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(description="Ajoute une page à l'app.")
    analyseur.add_argument("nom", help="ressource, au pluriel : factures, notes_de_frais")
    analyseur.add_argument("--classe", help="nom du modèle créé, si le singulier deviné est faux")
    analyseur.add_argument("--modele", help="page sur une table qui existe : classe de son modèle")
    analyseur.add_argument(
        "--sans-table", dest="sans_table", metavar="1", help="1 : page sans table (synthèse)"
    )
    options = analyseur.parse_args(arguments)
    if options.sans_table not in (None, "1"):
        print(
            f"make page : sans_table={options.sans_table} : seule la valeur 1 est admise (page "
            "sans table) ; sans cette option, make page crée aussi la table",
            file=sys.stderr,
        )
        return 2
    sans_table = options.sans_table == "1"
    try:
        bilan = generer(
            APP, options.nom, options.classe, modele=options.modele, sans_table=sans_table
        )
    except ValueError as refus:
        print(f"make page : refus : {refus}", file=sys.stderr)
        return 1
    except InterruptionError as interruption:
        print(f"make page : {interruption}", file=sys.stderr)
        return 2
    except OSError as erreur:
        print(
            f"make page : lecture impossible ({_cause(APP, erreur)}) : rien n'est écrit. "
            "Corrige la cause (droits), puis relance",
            file=sys.stderr,
        )
        return 2
    except KeyboardInterrupt:
        print(
            "make page : arrêté (Ctrl-C). Relance la même commande : elle termine ou nettoie le "
            "travail",
            file=sys.stderr,
        )
        return 130
    afficher(bilan, choisir(options.nom, options.classe, options.modele, sans_table))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
