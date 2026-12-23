---
paths:
  - "app/**"
  - "migrations/versions/**"
---

# Architecture de l'app

Des couches, chacune n'importe que celles du dessous (vérifié par import-linter en CI) :

1. `app/pages/<r>.py` : routes. Reçoit, appelle un service, rend une vue. Aucune règle métier.
2. `app/services/<r>.py` : règles métier et calculs. Ni FastAPI, ni Starlette, ni Jinja, ni SQLAlchemy.
3. `app/depots/<r>.py` : seule couche qui interroge la base, par `self.requete()` du `Depot`.
4. `app/formulaires/<r>.py` : champs saisis. Un formulaire importe la `StrEnum` d'un modèle
   (`from app.modeles.notes import Categorie` ; `categorie: Categorie`), jamais sqlalchemy.
5. `app/modeles/<r>.py` : tables. Un modèle n'importe jamais un formulaire.

- Une page n'importe jamais une autre page. Ce qui est partagé va dans un service.
- `app/acces.py` ne contient que `ROLES = roles(…)` : les rôles de l'app et, pour chacun, les
  personnes qui l'ont, par l'e-mail de leur compte ; `admins=` liste les admins de l'app, qui
  ont tous les rôles. Keycloak ne donne aucun rôle de l'app (les admins de la plateforme restent
  admins de chaque app). Forme : `ROLES = roles(admins=("marie.durand@entreprise.fr",),
  chefchantier=Role("Chef de chantier", personnes=("paul.martin@entreprise.fr",
  "lea.petit@entreprise.fr")))`. Nom de rôle : minuscules et chiffres, de 2 à 31 caractères, en
  commençant par une lettre, sans `_` ni `-` ni accent, et jamais `admin` (réservé à la
  plateforme) ; `exiger("chefchantier")` sur la route. `personnes=` et `admins=` : un tuple
  d'adresses entières, écrites en clair, une fois chacune (`("paul.martin@entreprise.fr",)`
  pour une seule : la virgule compte) ; jamais un domaine seul, ni une adresse d'essai
  (`@exemple.fr` reste dans `tests/`). Donner ou retirer un rôle, c'est changer cette liste, mise
  en ligne comme le reste. Un rôle sans personne (`Role("Chef de chantier")`) n'est tenu que par
  les admins.
- Le code passe par le socle pour tout ce qui touche le système : `Moi` (personne connectée),
  `exiger("role")`, `Vue`, `Depot`, `Formulaire`, `socle.reglages.variable()`, `socle.http`.
- Noms du socle : chacun s'importe de son module, et seulement dans le dossier indiqué (sinon
  S11) :
  - partout dans `app/` : `from socle.identite import Interdit, Moi, NonConnecte, Personne,
    exiger` ; `from socle.erreurs import Introuvable` ;
    `from socle.objets import Depot, Page, TropDeLignes` ; `from socle.vues import Rendu, Vue` ;
    `from socle.reglages import variable` ;
    `from socle.fichiers import Fichier, MIO, TAILLE_FICHIER_MAX, TELECHARGEMENT_MAX,
    TYPES_JUSTIFICATIF, TYPE_CSV, TYPE_EXCEL, TYPE_JPEG, TYPE_PDF, TYPE_PNG` ;
  - `app/pages/` : `from socle.app import Routeur` ; `from socle.fichiers import lire_envoi` ;
  - `app/modeles/` : `from socle.base import ModeleCommun, ModeleProprietaire` ;
    `from socle.fichiers import colonne_fichier` ;
  - `app/formulaires/` : `from socle.formulaires import Formulaire` ;
  - `app/services/` : `from socle.http import Reponse, envoyer, obtenir` ;
  - `app/acces.py` : `from socle.roles import Role, roles` ;
  - `app/principal.py` : `from socle.app import creer_app`.
  Un test les importe des mêmes modules (rules/tests.md).
- Interdit dans `app/` : `os`, `sys`, `subprocess`, `logging`, `print`, réseau direct, `open`,
  `eval`, `pickle`, `getattr`, `.format(…)`, `f(**…)`, caches et états partagés (`lru_cache`,
  `global`, liste ou dict au niveau du module ou de la classe, valeur par défaut modifiable),
  noms de Python réaffectés (`id`, `type`, `filter`…), et dans les textes `exemple.fr`, `pytest`,
  `testserver`, du HTML (il va dans un gabarit). Les formes admises sont dans les règles de
  chaque dossier. Une erreur remonte : le socle la journalise (ni `logging`, ni `print`).
- État : une classe ne se passe pas comme une valeur (seulement `Classe(…)`,
  `isinstance(x, Classe)` ou `assert isinstance(x, Classe)`, `Depends(Classe)`, une annotation,
  `list(Classe)` pour un gabarit, `map(Classe, textes)`, `dict.fromkeys(Classe, 0)` ; jamais
  `cast` vers une classe de l'app). Un `Protocol` de l'app ne déclare que des méthodes ; une
  énumération n'a pas d'annotation sans valeur (la donnée va dans la valeur ou une `@property`) ;
  `modele = Classe` s'écrit seulement dans un dépôt. Une fonction imbriquée ne modifie pas une
  variable de la fonction qui l'englobe (passe l'objet en argument et renvoie le résultat). Un
  décorateur vient du socle ou d'une bibliothèque (`@dataclass(frozen=True)`,
  `@routeur.get("/x")`, `@property` puis `@<nom>.setter`). Un champ de `dataclass` se modifie
  sur l'objet (`resultat.total += montant`, `resultat.lignes.append(ligne)`).
- Imports : seulement ceux de la liste blanche du socle (`.squelette/outils/configs/imports.toml`,
  avec la raison de chacun ; contrôle S11). Un refus de socle_check dit quoi utiliser à la place ;
  un vrai besoin hors liste passe par un dev (`make demande-dev sujet="..."`, skill `hors-cadre`).
- Un fichier par ressource `<r>` (minuscules, `_` admis), dans chaque couche. Pas de dossier
  `utils`, `helpers`, `commun`, pas de suffixe `_v2`, `_bis`, pas de chiffre final.
- Tailles : 300 lignes de code par fichier Python, 50 par fonction, 30 par gestionnaire de route,
  5 paramètres, 4 niveaux d'imbrication, complexité 10 (5 pour un gestionnaire). À 80 %, découpe
  tout de suite (skill `ranger`) : on ne lève jamais un seuil.
- Un constat de socle_check ou un test imposé en échec donne la forme admise : écris-la, sans
  chercher une autre écriture du même code. Si elle te semble impossible, skill `hors-cadre`.

## Refus courants et forme admise

- S11 import hors liste : l'outil du socle que cite le message (`socle.http`, un dépôt,
  `BytesIO`…) ; un vrai besoin : `make demande-dev`.
- S11 « Annotation en texte » : un type ne s'écrit jamais en texte, même dans un alias
  (`Nom = Annotated[str, Field(…)]`, pas `Annotated["str", …]`) ; une référence en avant n'est
  qu'un nom (`list["Ligne"]`). Dans les métadonnées d'`Annotated[T, …]`, `description=`,
  `pattern=` et `examples=["…"]` sont admis (`Field`, `File`, `Form`, `Query`, `Path`).
- S11 import repris d'un module de l'app : un nom de sqlalchemy, d'une bibliothèque ou du socle
  s'importe de son module d'origine ; d'un module de l'app, seulement ce qu'il définit. Un nom
  du socle refusé (`from socle.erreurs import Interdit`) : son module est dans « Noms du socle »
  ci-dessus (`from socle.identite import Interdit`).
- S12 état partagé : `tuple`, `frozenset`, `MappingProxyType` au niveau du module ; une classe
  en valeur : `list(Statut)`, `map(Statut, textes)`.
- S12 `Routeur(…)` : seulement `prefix=` ; le rôle va sur chaque route
  (`@routeur.get("", dependencies=[exiger("valideur")])`). S12 `@routeur.put`, `patch` ou
  `delete` : `@routeur.post("/x/{ident}/modifier")` ou `@routeur.post("/x/{ident}/supprimer")`
  (rules/pages.md).
- S12 `voir_tout` ou `ecrire_commun` : en toutes lettres dans le corps d'un dépôt, un rôle
  (`voir_tout = "valideur"`) ou un tuple de rôles (`voir_tout = ("valideur", "compta")`). Un
  champ qui n'est pas une règle d'accès porte un autre nom (`toutes: bool`) ou s'annote `bool`
  (`voir_tout: bool = False`, dans un formulaire ou une `@dataclass`).
- S14 import de sqlalchemy dans un dépôt (`Select`, `select`, `ColumnElement`) : une requête part
  toujours de `self.requete()` ; une condition partagée passe par une méthode du dépôt qui la
  prend en paramètre (rules/services-et-depots.md). Dans un modèle, `import sqlalchemy as sa`
  est refusé : un modèle importe ses noms un par un (`from sqlalchemy import String`).
- S14 base hors dépôt : une méthode du dépôt, depuis `self.requete()`. S14 `LargeBinary` dans un
  modèle : la forme du fichier envoyé, `justificatif: Mapped[Fichier | None] = colonne_fichier()`
  (rules/services-et-depots.md).
- `TropDeLignes` (« lister() lit plus de 500 lignes ») : une liste à l'écran se pagine
  (`self.paginer`), un total se calcule dans le dépôt (`self.compter`, `self.somme`,
  `self.agreger`), un export complet se lit par `self.exporter(requete)` (20 000 lignes au
  plus) ; « agreger() rend plus de 500 groupes » : groupe plus large (par mois) ou filtre par
  `where` ; rules/services-et-depots.md.
- S11 « mis de côté sans être appelé » ou S12 « modifie … partagé » : une méthode qui modifie
  (`append`, `update`…) s'appelle directement, sur un objet créé pour la requête ; jamais
  rangée, passée ni rendue (`f = Formulaire.model_config.update`), ni dans un lambda écrit hors
  d'une fonction.
- S11 dans une migration (« refusé dans une migration ») : seulement `upgrade()` et
  `downgrade()`, valeurs par défaut écrites, aucun nom de la connexion, `sa.CheckConstraint`
  avec `name=` (section « Migrations » ci-dessous).
- Route en union de réponses : `-> Response`. Fichier ou méthode trop gros (S20, S26) : skill
  `ranger` ; ligne de gabarit de plus de 100 caractères (S20) : coupe la balise sur plusieurs
  lignes (rules/vues.md). Couverture (S25) : des tests qui passent par les lignes signalées.
- S29 données écrites dans le code (longue liste, longs textes, cellules ou montants d'un gabarit,
  tableau d'un script) : une table et son écran (`make page`), des valeurs inventées dans
  `tests/donnees_fictives/`, les vraies saisies ou importées une fois l'app en ligne. Jamais la
  liste coupée en deux, ni la même en texte. Une petite liste fixe (mois, statuts) : une `StrEnum`
  ou un tuple, affiché par une boucle.
- S19 nom de rôle refusé : minuscules et chiffres seulement (`chefchantier`) ; adresse refusée
  dans `personnes=` ou `admins=` : voir `app/acces.py` ci-dessus.
- 403 à l'écriture d'un objet commun (`ModeleCommun`), dans un test ou dans `test_saisies`
  (« statuts [403] ») : sans autre déclaration, seul l'admin de l'app l'écrit. Le dépôt du
  modèle nomme le rôle qui l'écrit : `ecrire_commun = "valideur"`, ou plusieurs rôles dont l'un
  suffit, `ecrire_commun = ("valideur", "compta")` (rules/services-et-depots.md). La raison
  est au journal de pytest (« 403 sur <chemin> : écrire un … demande ecrire_commun de son
  dépôt »).
- S01 `.page-en-cours/` ou « écriture interrompue » : relance la même commande `make page`.
- Migration refusée (`text()`, `SELECT`, `proprietaire`, ou « Migration refusée par la barrière
  du socle : … » à `make migration`, `make verifier` ou au démarrage) : section « Migrations »
  ci-dessous.
- Test imposé `test_saisies` « aucune saisie acceptée » : un exemple valide dans le champ à
  motif (`examples=["75001"]`) ou dans `File(examples=[EXEMPLE_CSV])` (`EXEMPLE_CSV` : une
  constante du module de la page). Un formulaire et un fichier vont ensemble dans la même route
  (rules/pages.md). Recopie vers un objet commun : l'identifiant de l'objet privé, une `StrEnum`
  pour une valeur fixe ; un choix fixé (`Literal`, `StrEnum`, constante de `app/`) n'est jamais
  pris pour un nom de personne.

## Migrations (`migrations/versions/`)

- Une migration naît de `make migration message="..."`, jamais d'une page blanche. Tu n'y
  retouches que ce que la base exige :
  - colonne obligatoire ajoutée à une table qui a déjà des lignes :
    `server_default=sa.text("'valeur'")` dans la colonne générée (sinon la migration échoue sur
    les lignes existantes) ;
  - lignes existantes à remplir par une valeur fixe :
    `op.execute(sa.text("UPDATE <table> SET <colonne> = <constante> WHERE …"))`, une instruction
    par appel ;
  - contrainte CHECK : à la création d'une table,
    `sa.CheckConstraint(sa.text("plafond > 0"), name="plafond_positif")` dans
    `op.create_table(…)` ; la contrainte s'appelle `ck_<table>_plafond_positif` (sans `name=`,
    la convention de nommage du socle arrête alembic). Sur une table existante, en lot
    seulement : `with op.batch_alter_table("demandes", schema=None) as batch_op:`, puis
    `batch_op.create_check_constraint("montant_positif", "montant >= 0")`, retirée au
    `downgrade()` par `batch_op.drop_constraint(batch_op.f("ck_demandes_montant_positif"),
    type_="check")` (exemple ci-dessous) ; jamais `op.create_check_constraint` seul (SQLite ne
    change pas une table en place).
- `text()` n'a pas d'autre place dans une migration. Jamais de `SELECT` (ni `INSERT … SELECT`, ni
  `sa.select`, ni `from_select`), jamais de renommage d'une table qui porte `proprietaire`.
- Une opération (`op.execute`, `op.bulk_insert`, `op.create_index`…) s'écrit seule sur sa ligne,
  jamais en argument ou en valeur d'une autre ; seule forme liée : `t = op.create_table(…)`.
- Une migration ne définit que `upgrade()` et `downgrade()`, au niveau du module, sans paramètre
  ni décorateur : ni autre fonction, ni lambda, ni classe (SQLAlchemy et alembic appelleraient
  ce code avec la connexion de la base). `default=` ou `onupdate=` d'une colonne : une valeur
  écrite seulement (`default=0`, `default="x"`), jamais une fonction ni une valeur calculée ;
  une valeur par défaut de la base s'écrit `server_default=sa.text("'valeur'")`, une valeur de
  départ dans chaque ligne de `op.bulk_insert(t, [{…}])`. Ni `listeners=`, ni `callable_=`, ni
  `values_callable=`. Aucun nom qui mène à la connexion (`get_bind`, `connection`,
  `driver_connection`, `bind`, `engine`, `impl`, `context`, `cursor`, `set_authorizer`,
  `executescript`, `create_function`, `commit`…) : la connexion reste à alembic.
- Jamais `proprietaire` ni `cree_par` hors d'`op.create_table(…)` et des index ou contraintes
  d'unicité qui les nomment (`op.create_index`, `create_unique_constraint`), sauf `cree_par` dans
  les données de départ d'une table commune (ci-dessous). Ni l'une ni l'autre n'a de
  `server_default` ni de clé étrangère. Une table existante ne reçoit pas ces colonnes par
  migration : un modèle commun devenu modèle à propriétaire, comme recopier des lignes ou
  changer leur propriétaire, est une reprise de données, qui passe par un dev
  (`make demande-dev`).
- Données de départ d'une table commune (`ModeleCommun`) : seulement une liste de référence sans rien
  de l'entreprise (départements, taux de TVA), le reste se saisit ou s'importe dans l'app. Valeurs
  écrites dans la migration, chaque colonne obligatoire avec sa valeur :
  - table créée par la migration : `t = op.create_table(…)`, puis `op.bulk_insert(t, [{…}])`
    (exemple ci-dessous). Ses colonnes sont typées : une date s'écrit
    `datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)` (`import datetime`) dans chaque ligne,
    jamais en texte (alembic s'arrête : « SQLite DateTime type only accepts Python datetime »)
    ni dans une constante du module (refusée) ;
  - table qui existe : `t = sa.table("t", sa.column("libelle"), sa.column("cree_par"),
    sa.column("cree_le"), sa.column("modifie_le"))`, colonnes sans type, puis
    `op.bulk_insert(t, [{"libelle": "Transport", "cree_par": "migration", "cree_le":
    "2026-01-01 00:00:00", "modifie_le": "2026-01-01 00:00:00"}])`, ou
    `op.execute("INSERT INTO t (libelle, cree_par, cree_le, modifie_le) VALUES ('Transport',
    'migration', '2026-01-01 00:00:00', '2026-01-01 00:00:00')")`.
  Le `downgrade()` les retire par leurs valeurs (`DELETE FROM t WHERE libelle IN
  ('Transport')`), jamais par `cree_par`, ou retire la table qu'il a créée
  (`op.drop_table("t")`). Jamais dans une table qui porte `proprietaire` : ses lignes se créent
  par une page de l'app.
- Une barrière du socle juge chaque instruction de la migration quand elle tourne
  (`make migration`, `make verifier`, et au démarrage de l'app) : une lecture d'une table privée
  qui recopie ou rend des lignes, l'écriture de `proprietaire`, un ajout de lignes à une table
  privée, `cree_par` écrit autrement que par des valeurs, un renommage de table privée, une vue,
  un déclencheur ou une table temporaire, une colonne à valeur par défaut calculée en Python
  (`default=` ou `onupdate=` appelable), un changement fait par la connexion sqlite3 hors de
  SQLAlchemy (autorisation retirée, schéma, transaction, fonction SQL écrite en Python) sont
  refusés (« Migration refusée par la barrière du socle : … »), et la base reste intacte. Elle ne se contourne pas : la forme admise est dans
  son message.

```python
# migrations/versions/0002_urgence_des_demandes.py
"""urgence des demandes

Révision : 0002
Précédente : 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("demandes", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "urgence",
                sa.String(length=20),
                nullable=False,
                server_default=sa.text("'normale'"),
            )
        )
    op.execute(sa.text("UPDATE demandes SET urgence = 'haute' WHERE montant > 1000"))


def downgrade() -> None:
    with op.batch_alter_table("demandes", schema=None) as batch_op:
        batch_op.drop_column("urgence")
```

```python
# migrations/versions/0003_categories.py
"""categories : table commune et ses données de départ, montant positif des demandes

Révision : 0003
Précédente : 0002
"""

import datetime
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    t = op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cree_par", sa.String(length=254), nullable=False),
        sa.Column("cree_le", sa.DateTime(), nullable=False),
        sa.Column("modifie_le", sa.DateTime(), nullable=False),
        sa.Column("libelle", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
    )
    op.bulk_insert(
        t,
        [
            {
                "libelle": "Transport",
                "cree_par": "migration",
                "cree_le": datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
                "modifie_le": datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
            },
        ],
    )
    with op.batch_alter_table("demandes", schema=None) as batch_op:
        batch_op.create_check_constraint("montant_positif", "montant >= 0")


def downgrade() -> None:
    with op.batch_alter_table("demandes", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_demandes_montant_positif"), type_="check")
    op.drop_table("categories")
```
