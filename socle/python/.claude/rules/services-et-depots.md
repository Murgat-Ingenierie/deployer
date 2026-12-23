---
paths:
  - "app/services/**"
  - "app/depots/**"
  - "app/modeles/**"
  - "app/formulaires/**"
---

# Services, dépôts, modèles, formulaires

Les blocs de code ci-dessous sont des formes admises : un test du socle les pose dans l'app
témoin (première ligne : le fichier) et vérifie que socle_check, mypy et les tests les acceptent.

## Services (`app/services/<r>.py`)

- Une classe `Service<R>` qui reçoit le dépôt et la personne (`Personne`). Toutes les règles
  métier sont ici, testées dans `tests/services/test_<r>.py`.
- Une règle non respectée renvoie un objet `Refus(message)` lisible par la personne, plutôt qu'une
  exception. `Refus` n'est pas un nom du socle : l'app le définit une fois, dans le service de sa
  ressource principale (`app/services/demandes.py`), et les autres services et les pages
  l'importent de là (`from app.services.demandes import Refus`) :

```python
# app/services/demandes.py
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Refus:
    """Action refusée par une règle métier ; le message s'adresse à la personne."""

    message: str
```

- `Interdit(role)` seulement pour un rôle manquant
  (`from socle.identite import Interdit`, comme `Moi`, `Personne` et `exiger`) ; un objet absent
  ou invisible : `Introuvable` (`from socle.erreurs import Introuvable`). Chaque nom du socle
  vient de son module (rules/architecture.md, « Noms du socle »).
- Ni FastAPI, ni SQLAlchemy, ni Jinja : des objets Python simples (`dataclass`), `Decimal` pour
  les montants. Pas de `logging` ni de `print` : une erreur remonte, le socle la journalise.
- Noms : le service garde ses objets en attributs d'instance posés dans `__init__`
  (`self._depot = depot`, `self._moi = moi`) ; ses méthodes peuvent être « _x »
  (`def _verifier_saisie(self)`), sauf les noms de l'intérieur du socle pour une méthode ou un
  attribut de classe (`_voit_tout`, `_session`, `_portee…`, `_personne`, `_refus`, `_preparer`,
  `_compter`…) : choisis `_verifier_saisie`, `_total`. Aucun nom de Python (`id`, `type`,
  `filter`, `sum`, `max`, `format`, `input`…) en variable, en boucle ou en paramètre : `ident`,
  `genre`, `nature`, `total`.
- Valeurs partagées : au niveau du module ou de la classe, seulement des constantes immuables
  (`tuple`, `frozenset`, `MappingProxyType`, `Decimal`) ; jamais de liste ou de dictionnaire, ni
  de valeur par défaut modifiable (`def f(x: list[str] | None = None)`, puis `x or []`).
- Écriture : une f-string (`f"{total} €"`), jamais `"{}".format(…)` ni `format_map` ; chaque
  argument s'écrit (pas de `f(**options)`, `f(*valeurs)` seulement pour `zip`, `max`, `min`,
  `chain`, `product`, `and_`, `or_`, `.where`, `.order_by`, `.group_by`, `.having`) ; un attribut
  se lit par son nom (`objet.champ`, pas `getattr(objet, "champ")`).
- Un résultat à plusieurs valeurs : une `dataclass`, dont les champs se modifient sur l'objet.

```python
# app/services/demandes.py
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class Releve:
    lignes: list[str] = field(default_factory=list)
    total: Decimal = Decimal(0)


def releve_de(montants: list[Decimal]) -> Releve:
    resultat = Releve()
    for montant in montants:
        resultat.lignes.append(f"{montant} €")
        resultat.total += montant
    return resultat
```

- Une classe ne se passe pas comme une valeur ; admis : `Statut(texte)`, `list(Statut)` (pour un
  gabarit : `vue.page(…, statuts=list(Statut))`), `for statut in Statut`,
  `map(Statut, textes)`, `dict.fromkeys(Statut, 0)`, `isinstance(x, Statut)`, une annotation.
- Un fichier envoyé (CSV) se lit depuis ses octets, dans un tampon `StringIO`, et se valide par
  le formulaire, ligne par ligne :

```python
# app/services/demandes.py
import csv
from io import StringIO

from pydantic import ValidationError

from app.formulaires.demandes import FormDemande


class ServiceDemandes:
    def importer(self, contenu: bytes) -> int | Refus:
        """Une demande par ligne « titre;montant » d'un CSV en UTF-8 (colonnes en 1re ligne)."""
        try:
            lignes = csv.DictReader(StringIO(contenu.decode("utf-8-sig")), delimiter=";")
            saisies = [
                FormDemande.model_validate({"titre": ligne["titre"], "montant": ligne["montant"]})
                for ligne in lignes
            ]
        except (UnicodeDecodeError, KeyError, ValidationError):
            return Refus("Fichier attendu : un CSV UTF-8 « titre;montant », une demande par ligne.")
        if not saisies or any(saisie.montant > SEUIL_JUSTIFICATION for saisie in saisies):
            return Refus("Au-delà de 1 000 €, une demande se saisit seule, avec son explication.")
        for saisie in saisies:
            self.creer(saisie)
        return len(saisies)
```

- Un fichier Excel envoyé se lit de même, dans un tampon `BytesIO` ; ses lignes se valident ensuite
  par le formulaire. Une cellule a son type (nombre, date, `None` si elle est vide) :

```python
# app/services/demandes.py
from io import BytesIO
from zipfile import BadZipFile

from openpyxl import load_workbook


def lignes_du_classeur(contenu: bytes) -> list[tuple[object, ...]] | Refus:
    """Lignes de la première feuille d'un fichier Excel, sans la ligne des titres."""
    tampon = BytesIO(contenu)
    try:
        feuille = load_workbook(tampon, data_only=True).worksheets[0]
    except (BadZipFile, KeyError, ValueError):
        return Refus("Fichier illisible : enregistre-le au format Excel (.xlsx), puis réessaie.")
    return list(feuille.iter_rows(min_row=2, values_only=True))
```

- pandas : une réduction s'écrit en texte sans autre argument que des options constantes
  (`tableau.agg("sum")`, `.agg("sum", numeric_only=True)`, réductions `sum`, `mean`, `min`,
  `max`, `count`, `median`, `std`, `first`, `last`, `nunique`), sinon une lambda ; un export va
  dans un tampon affecté à une variable, dont le service rend le contenu (`tampon = BytesIO()`,
  `tableau.to_excel(tampon)` ou, avec openpyxl, `classeur.save(tampon)`, puis
  `return tampon.getvalue()` ; `to_csv(tampon)` avec `StringIO()`). Conversions admises :
  `to_dict`, `to_list`, `to_numpy`, `.dt.to_period("M")`, `to_timestamp`, `to_pydatetime`,
  `to_datetime64`, `to_pytimedelta`, `to_frame`, `to_series`, `to_flat_index` ; un mois en
  texte : `serie.dt.strftime("%Y-%m")` ; jamais `to_html`, `to_json`, `to_string` (un tableau
  se rend dans un gabarit, depuis `to_dict("records")`).

- Un texte saisi qui va dans un fichier Excel passe par `_cellule(…)` (export CSV ci-dessous)
  avant le `DataFrame` ou `feuille.append(…)` : sinon le tableur lit « =HYPERLINK(…) » comme une
  formule (openpyxl l'écrit en formule).

```python
# app/services/demandes.py
from decimal import Decimal
from io import BytesIO

import pandas as pd


def tableur_des_montants(titres: list[str], montants: list[Decimal]) -> bytes:
    """Fichier Excel « titre », « montant » : le contenu du fichier à télécharger."""
    tableau = pd.DataFrame(
        {
            "titre": [_cellule(titre) for titre in titres],
            "montant": [float(montant) for montant in montants],
        }
    )
    tampon = BytesIO()
    tableau.to_excel(tampon, index=False)
    return tampon.getvalue()
```

- Fichier à télécharger calculé par le service (export CSV, Excel, PDF) : un `Fichier` avec son
  nom et son type, `Fichier(nom="demandes.csv", type_mime=TYPE_CSV, contenu=contenu)`
  (`from socle.fichiers import TYPE_CSV, Fichier` ; types `TYPE_CSV`, `TYPE_EXCEL`, `TYPE_PDF`,
  `TYPE_PNG`, `TYPE_JPEG` ; 5 Mo au plus), que la page rend par `vue.telecharger(fichier)`
  (rules/pages.md). Un export Excel : `contenu=tableur_des_montants(titres, montants)`,
  `type_mime=TYPE_EXCEL`, chaque texte saisi passé par `_cellule(…)`. Export de toutes les lignes visibles : le dépôt les lit par lots
  (`self.exporter(…)`, ci-dessous), le service écrit le CSV ; une cellule qui commence comme une
  formule de tableur reçoit une apostrophe :

```python
# app/services/demandes.py
import csv
import io

from socle.fichiers import TYPE_CSV, Fichier

ENTETES_EXPORT = ("numero", "saisie_le", "demandeur", "titre", "montant", "statut")
# Début de cellule qu'un tableur lirait comme une formule : la cellule commence alors par '.
DEBUTS_DE_FORMULE = ("=", "+", "-", "@", "\t", "\r")


def _cellule(texte: str) -> str:
    """Texte saisi, sans formule pour le tableur qui ouvre l'export."""
    return f"'{texte}" if texte.startswith(DEBUTS_DE_FORMULE) else texte


class ServiceDemandes:
    def export(self) -> Fichier:
        """Les demandes visibles, en CSV (point-virgule, UTF-8) ; toutes, lues par lots."""
        tampon = io.StringIO()
        ecrivain = csv.writer(tampon, delimiter=";")
        ecrivain.writerow(ENTETES_EXPORT)
        for demande in self._depot.pour_export():
            ecrivain.writerow(
                (
                    demande.id,
                    demande.cree_le.date().isoformat(),
                    demande.proprietaire,
                    _cellule(demande.titre),
                    demande.montant,
                    demande.libelle_statut,
                )
            )
        contenu = tampon.getvalue().encode("utf-8")
        return Fichier(nom="demandes.csv", type_mime=TYPE_CSV, contenu=contenu)
```

- Objet commun (`ModeleCommun`, visible par tous) : il ne recopie jamais le texte ni l'identité
  d'une personne tirés d'un objet privé (titre, description, e-mail, nom, partie de l'e-mail
  avant « @ »), ni le fichier d'un objet privé (refus à l'écriture, même pour un fichier écrit
  dans la même requête) ; il désigne l'objet par son identifiant (`demande_id`), et sa page met
  un lien vers la page qui télécharge le fichier sous la portée. Valeur fixe : déclare-la
  dans une `StrEnum` (ou une constante de module de `app/`) et écris-la depuis cette
  déclaration. Publication : la page renvoie le texte par son formulaire (champ prérempli), la
  requête qui crée l'objet commun ne lit pas l'objet privé, et le brouillon se supprime dans une
  autre requête.

## Dépôts (`app/depots/<r>.py`)

- `class Depot<R>(Depot[<Modele>])` avec `modele = <Modele>`. Règles d'accès, en toutes lettres
  dans le corps du dépôt (nulle part ailleurs) : un rôle de `app/acces.py`
  (`voir_tout = "valideur"`) ou un tuple de rôles, dont l'un suffit
  (`voir_tout = ("valideur", "compta")`) ; jamais une liste, un ensemble, un nom ni un calcul :
  - `voir_tout` : ces rôles voient et modifient tous les objets du modèle ; sans cette ligne,
    chacun ne voit que les siens ;
  - modèle commun (`ModeleCommun`) : tout le monde le lit ; `ecrire_commun = "valideur"` (ou
    `ecrire_commun = ("valideur", "compta")`) nomme les rôles qui le créent, le modifient et le
    suppriment. Sans cette ligne, seul l'admin de l'app l'écrit : un 403 à l'écriture d'un objet
    commun vient de là, pas de `app/acces.py`. Sa raison est au journal (sortie de pytest) :
    « écrire un X (objet commun) demande ecrire_commun de son dépôt, … ; sans ecrire_commun, seul
    l'admin écrit : déclare ecrire_commun = "<rôle>" dans le dépôt, et liste ses personnes dans
    app/acces.py ».
  Chaque dépôt d'un même modèle déclare la même règle (`voir_tout` et `ecrire_commun`) : un
  modèle n'a qu'une règle d'accès.
- Rôle qui ne voit qu'une partie des lignes (« le chef valide les demandes de son service ») :
  le socle ne connaît que `voir_tout` (toutes les lignes) ou rien (les siennes). Forme admise :
  le rôle va dans `voir_tout`, et chaque méthode du dépôt qui sert ce rôle ajoute la condition
  (`self.requete().join(Demande.service).where(Service.email_chef == email)`), liste, fiche et
  fichier compris : le service relit l'objet par cette méthode et lève `Introuvable` hors du
  périmètre avant de rendre la fiche ou `self.fichier(…)`. Limite : le socle ne vérifie pas ce
  filtre (une lecture par `self.requete()` seul montre tout au rôle) ; le test métier le
  vérifie (rules/tests.md, « périmètre d'un rôle »). Une page `make page modele=<Classe>` lit
  tout (`paginer`, `obtenir`) : son test de périmètre, posé pour chaque rôle de `voir_tout`,
  échoue tant que la condition manque (rôle partiel) ou que le test reste (rôle qui voit tout).
- Toute requête part de `self.requete()` (limitée à ce que la personne a le droit de voir), puis
  `self.lister`, `self.paginer`, `self.compter`, `self.somme`, `self.agreger`, `self.obtenir`,
  `self.obtenir_pour_modifier`, `self.fichier`, `self.ajouter`, `self.supprimer`.
  `self.requete_a_moi()` : les objets de la personne seulement (« mes demandes »), même pour un
  rôle `voir_tout`.
- Une lecture rend 500 lignes au plus, jamais coupées en silence : au-delà, `self.lister()` lève
  `TropDeLignes` (« lister() lit plus de 500 lignes et ne les coupe pas en silence » ;
  `from socle.objets import TropDeLignes`). Une liste
  à l'écran se pagine (`self.paginer(numero, requete=…)`, 200 par page au plus) ; un total ou une
  synthèse se calcule dans le dépôt, jamais par `len(self.lister())` : `self.compter(requete)`,
  `self.somme(Modele.champ, requete)`, ou une agrégation groupée par `self.agreger(…)` ; les N
  premières seulement (« les 10 plus récentes ») : `self.lister(requete, limite=N)`, N entre 1
  et 200. Export complet (CSV, Excel) : `self.exporter(self.requete())` rend un itérateur lu
  par lots, sous la portée, 20 000 lignes au plus ; au-delà, `TropDeLignes` : filtre la requête
  (une période, un statut) ou exporte en plusieurs fois.
- Agrégation groupée :
  `self.agreger(self.requete().with_only_columns(…).group_by(…))`. Chaque colonne est dans
  `group_by(…)` ou sous `func.count`, `func.sum`, `func.total`, `func.avg`, `func.min` ou
  `func.max` ; une jointure se pose après `with_only_columns` (`.join(Modele.lien)`) ; ni `limit`
  ni `offset` ; 500 groupes au plus (au-delà, `TropDeLignes` : groupe plus large, ou filtre
  par `where`). Elle rend des tuples, calculés sous la portée : les lignes que la personne voit,
  toutes pour un rôle `voir_tout`. Par mois : `mois = func.strftime("%Y-%m", Demande.cree_le)`,
  la même expression dans `with_only_columns(mois, …)`, `group_by(mois)` et `order_by(mois)`
  (`.label("mois")` admis aussi). Par objet lié (par budget) : la colonne de l'autre modèle se
  lit par la relation jointe, `.join(Demande.budget)`, puis `group_by(Budget.id, Budget.libelle)`.

```python
# app/depots/demandes.py
from collections.abc import Iterator
from decimal import Decimal

from sqlalchemy import func

from app.modeles.budgets import Budget
from app.modeles.demandes import Demande
from socle.objets import Depot


class DepotDemandes(Depot[Demande]):
    def par_mois(self) -> list[tuple[str, int, Decimal | None]]:
        """Par mois de saisie (« 2026-01 ») : nombre et montant des demandes visibles."""
        mois = func.strftime("%Y-%m", Demande.cree_le)
        requete = (
            self.requete()
            .with_only_columns(mois, func.count(Demande.id), func.sum(Demande.montant))
            .group_by(mois)
            .order_by(mois)
        )
        return self.agreger(requete)

    def par_budget(self) -> list[tuple[str, int, Decimal | None]]:
        """Par budget : nombre et montant des demandes visibles qui y sont rattachées."""
        requete = (
            self.requete()
            .with_only_columns(Budget.libelle, func.count(Demande.id), func.sum(Demande.montant))
            .join(Demande.budget)
            .group_by(Budget.id, Budget.libelle)
            .order_by(Budget.libelle)
        )
        return self.agreger(requete)

    def pour_export(self) -> Iterator[Demande]:
        """Toutes les demandes visibles, lues par lots (TropDeLignes au-delà de EXPORT_MAX)."""
        return self.exporter(self.requete())
```

- Une même condition dans plusieurs méthodes (une période, un statut) : une méthode du dépôt
  qui la prend en paramètre et rend le résultat (`def recentes(self, numero: int, statut:
  Statut | None = None) -> Page[Demande]`, qui ajoute `.where(Demande.statut == statut.value)`
  si `statut` est donné, puis `self.paginer`), appelée par chaque service ou page ; sinon,
  répète la condition. `Select`, `select` et `ColumnElement` ne s'importent pas dans un dépôt
  (une requête construite à part échapperait à la portée).
- Fiche qui affiche une relation (`demande.budget.libelle`) :
  `self.obtenir(ident, charger=(Demande.budget,))`, de même `obtenir_pour_modifier` ; une liste :
  `self.requete().options(selectinload(Demande.budget))`. Sans cela, lire la relation dans le
  gabarit lève une erreur dans les tests.
- Une condition compare une colonne à une valeur simple, un nom ou un texte
  (`Demande.statut == statut.value`, `Demande.titre.contains(texte)`, texte de 1 000 caractères
  au plus : borne la saisie, `Field(max_length=200)` ou `Query(max_length=200)`), jamais à un
  calcul SQL. Un instant (`cree_le`, `modifie_le`) se compare à un jour par
  `datetime.combine(jour, time(), UTC)`, jamais à une `date`. Une colonne JSON se lit par des
  clés fixes : `Budget.details["ville"].as_string() == ville` (clé sans guillemet ni barre
  oblique inverse, ou indice entier positif).
- Fonctions SQL (`func.…`) : seulement `avg`, `coalesce`, `concat`, `count`, `current_date`,
  `current_time`, `current_timestamp`, `date`, `datetime`, `ifnull`, `instr`, `julianday`,
  `length`, `lower`, `ltrim`, `max`, `min`, `now`, `nullif`, `random`, `round`, `rtrim`,
  `strftime`, `substr`, `sum`, `time`, `total`, `trim`, `upper` (les autres sont refusées).

```python
# app/depots/demandes.py
from datetime import UTC, date, datetime, time
from decimal import Decimal

from sqlalchemy import func

from app.modeles.demandes import Demande
from socle.objets import Depot


class DepotDemandes(Depot[Demande]):
    def cherchees(self, texte: str) -> list[Demande]:
        """Demandes visibles dont le titre contient `texte`, les plus récentes d'abord."""
        requete = self.requete().where(Demande.titre.contains(texte))
        return self.lister(requete.order_by(Demande.id.desc()))

    def depuis(self, jour: date) -> list[Demande]:
        """Demandes visibles créées depuis le début de `jour` (instant en UTC)."""
        debut = datetime.combine(jour, time(), UTC)
        return self.lister(self.requete().where(Demande.cree_le >= debut))

    def dernieres(self, nombre: int) -> list[Demande]:
        """Les `nombre` demandes visibles les plus récentes (200 au plus)."""
        return self.lister(self.requete().order_by(Demande.id.desc()), limite=nombre)

    def avec_budget(self, ident: int) -> Demande:
        """La demande et son budget, chargés ensemble ; Introuvable si elle est invisible."""
        return self.obtenir(ident, charger=(Demande.budget,))

    def par_statut(self) -> list[tuple[str, int, Decimal | None]]:
        """Par statut : nombre et montant des demandes visibles (toutes pour un valideur)."""
        requete = (
            self.requete()
            .with_only_columns(Demande.statut, func.count(Demande.id), func.sum(Demande.montant))
            .group_by(Demande.statut)
        )
        return self.agreger(requete)
```

- Interdit : `select(` construit à côté, `.execute(`, `text(`, `.params(` (une valeur s'écrit
  dans la condition), `.match(`, `.regexp_match(`, `type_coerce`, `Session`, requête dans une
  boucle (charge les liens d'un coup avec `selectinload`).
- D'un module de l'app, importe seulement ce qu'il définit (classe, fonction, constante,
  `StrEnum`) ; un nom de sqlalchemy, d'une bibliothèque ou du socle s'importe de son module
  d'origine (S11).
- Une classe qui hérite du socle (`Depot`, `ModeleProprietaire`, `ModeleCommun`, `Formulaire`)
  n'a aucun membre « _x » et ne lit aucun `self._x` : nomme ses méthodes sans « _ »
  (`def recentes(self)`), et passe par `self.requete()`, `self.lister(…)`.

## Modèles (`app/modeles/<r>.py`)

- Une table par chose que l'app garde, un lien plutôt qu'une valeur recopiée, une ligne par mois
  plutôt que douze colonnes (même si l'Excel est fait ainsi). Ce qui se calcule ne se garde pas.
- `ModeleProprietaire` (chaque objet appartient à une personne) ou `ModeleCommun` (visible par
  tous, écrit par le rôle `ecrire_commun` de son dépôt). Ajoute le modèle dans
  `app/modeles/__init__.py`, puis `make migration message="..."`.
- Clé étrangère : `mapped_column(ForeignKey(...), index=True)`.
- Valeurs fixes (statut, catégorie) : une `StrEnum` à côté du modèle ; la colonne garde le texte.
- Pas de colonne `password`, `hash`, `token`, `secret` : la plateforme gère la connexion.
- Fichier envoyé gardé en base (justificatif, devis) : une seule forme,
  `from socle.fichiers import Fichier, colonne_fichier`, puis dans le modèle
  `justificatif: Mapped[Fichier | None] = colonne_fichier()` : colonne différée, jamais chargée
  avec l'objet (ni par `lister()`, ni par une liste) ; sa migration (`make migration`) écrit
  `sa.Column("justificatif", sa.LargeBinary(), nullable=True)`. Le dépôt le relit sur demande,
  sous la portée : `self.fichier(ident, Demande.justificatif)` (`Introuvable` si l'objet est
  invisible ou sans fichier) ; le service l'écrit (`demande.justificatif = fichier`). Savoir si
  un fichier est joint sans le lire : `self.a_un_fichier(ident, Demande.justificatif)` ; dans
  une requête, `Demande.justificatif.is_not(None)` (ou `.is_(None)`) et
  `func.count(Demande.justificatif)` ; pour afficher un nom, une colonne texte compagne
  (`justificatif_libelle`). Jamais `undefer`, `load_only`, `max()` ni `group_by` sur une
  colonne de fichier (refusé). Jamais
  `LargeBinary`, `BLOB` ni `PickleType` dans un modèle (S14 ; l'app refuserait de démarrer). La
  page le reçoit et le rend : rules/pages.md.

```python
# app/modeles/demandes.py
from enum import StrEnum

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from socle.base import ModeleProprietaire


class Urgence(StrEnum):
    NORMALE = "normale"
    HAUTE = "haute"


class Demande(ModeleProprietaire):
    # colonnes déjà là, puis la nouvelle ; sa migration : voir rules/architecture.md
    urgence: Mapped[str] = mapped_column(String(20), default=Urgence.NORMALE.value)
```

## Formulaires (`app/formulaires/<r>.py`)

- `class Form<R>(Formulaire)` avec des champs typés et bornés
  (`Field(min_length=..., max_length=...)`, `Decimal` avec `gt=` et `le=`, ou `max_digits=` et
  `decimal_places=`, `Literal[...]` pour un choix).
- Un validateur qui refuse des valeurs se pose dans le champ :
  `Annotated[str, Field(…), AfterValidator(fonction)]` (ou `BeforeValidator`), ou dans un alias
  de module (`Ville = Annotated[str, Field(…, examples=["Lyon"]), AfterValidator(sans_chiffre)]`,
  puis `ville: Ville`), la fonction au niveau du module. Les tests du socle envoient un texte
  distinctif (avec chiffres et espaces) ; si le validateur le refuse, ils envoient l'exemple
  déclaré du champ : un exemple valide au moins, `Field(…, examples=["Lyon"])`.
  `@field_validator("montant", mode="before")` sert à convertir une saisie (« 1 234,50 » en
  `Decimal`), pas à refuser.
- Dans `Annotated[T, …]`, seul `T` est un type : un type ne s'écrit jamais en texte, même dans un
  alias de module (`Nom = Annotated[str, Field(max_length=100)]`, pas `Annotated["str", …]`),
  sinon S11 « Annotation en texte » ; une référence en avant n'est qu'un nom (`list["Ligne"]`).
  Les métadonnées (`Field`, `File`, `Form`, `Query`, `Path`) prennent des textes :
  `description=`, `pattern=`, `examples=["75001"]`. Champ à motif : un exemple valide au moins,
  que les tests du socle envoient
  (`code_postal: str = Field(pattern=r"^[0-9]{5}$", examples=["75001"])`).
- Un choix déjà déclaré par le modèle : le formulaire importe sa `StrEnum`
  (`from app.modeles.demandes import Statut`, puis `statut: Statut`), sans en recopier les
  valeurs dans un `Literal`. Un formulaire n'importe du modèle que ses énumérations (ni
  sqlalchemy, ni session, ni dépôt).

```python
# app/formulaires/demandes.py
from app.modeles.demandes import Statut
from socle.formulaires import Formulaire


class FormFiltre(Formulaire):
    statut: Statut
```

```python
# app/formulaires/demandes.py
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from socle.formulaires import Formulaire

PLAFOND_MAX = Decimal("100000")


def sans_chiffre(texte: str) -> str:
    if any(caractere.isdigit() for caractere in texte):
        raise ValueError("Un nom de ville n'a pas de chiffre.")
    return texte


Ville = Annotated[
    str, Field(min_length=1, max_length=100, examples=["Lyon"]), AfterValidator(sans_chiffre)
]


class FormFournisseur(Formulaire):
    nom: Annotated[str, Field(min_length=1, max_length=100)]
    code_postal: str = Field(pattern=r"^[0-9]{5}$", examples=["75001"])
    contact: str = Field(default="", max_length=100, description="Personne à joindre")
    plafond: Annotated[Decimal, Field(gt=0, le=PLAFOND_MAX, decimal_places=2)]
    remise: Annotated[Decimal, Field(ge=0, max_digits=4, decimal_places=2)]
    ville: Ville
    canal: Literal["courrier", "telephone"]
```

- `Formulaire` retire les espaces autour de chaque texte avant de le valider
  (`str_strip_whitespace`) : `Field(min_length=1)` refuse donc un texte vide ou fait d'espaces,
  et le service ne refait ni `strip()` ni ce contrôle (sa branche ne serait jamais couverte). Ce
  refus se vérifie sur le formulaire : `FormMotif(motif="   ")` lève `ValidationError` avant
  d'atteindre le service (la requête reçoit un 422 qui nomme le champ).

```python
# app/formulaires/demandes.py
from pydantic import Field

from socle.formulaires import Formulaire


class FormMotif(Formulaire):
    motif: str = Field(min_length=1, max_length=500)
```

```python
# tests/services/test_demandes.py
import pytest
from pydantic import ValidationError

from app.formulaires.demandes import FormMotif


def test_motif_sans_les_espaces_autour() -> None:
    assert FormMotif(motif="  Train de 8 h  ").motif == "Train de 8 h"


def test_motif_fait_d_espaces_refuse_par_le_formulaire() -> None:
    with pytest.raises(ValidationError):
        FormMotif(motif="   ")
```

- Fichier joint au contenu imposé : un exemple de contenu dans une constante de la page,
  `File(examples=[EXEMPLE_CSV])` (voir rules/pages.md).
- Un formulaire se remplit depuis un dictionnaire écrit champ par champ
  (`FormDemande.model_validate({"titre": …})`) ou `FormDemande(titre=…)` ; jamais
  `from_attributes`, `model_construct`, ni un alias autre qu'un nom en minuscules.
