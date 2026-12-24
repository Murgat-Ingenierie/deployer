# Socle des apps

Le socle est le cadre imposé aux apps que Claude écrit pour des personnes qui ne codent pas :
modèle de départ, squelettes Python et Next.js, contrôles et seuils. Une app posée ne choisit ni
son cadre web, ni ses outils, ni ses configurations : elle écrit son code métier dans une liste
fermée de fichiers, et le socle fait le reste (identité, portée des données, en-têtes, base).

Les consignes et les hooks de Claude guident. Ce qui garantit : les contrôles que lance le
deployer, avec le socle de son propre dépôt (dossier `socle/`), sur chaque branche déclarée prête
puis sur le commit fusionné (configurations prises dans le socle, jamais dans l'app), et le
pare-feu. Aucune organisation GitHub, aucun réglage de poste : les dépôts d'app restent sur le
compte qui les héberge, les personnes travaillent depuis le navigateur, l'application de bureau
ou un terminal. Les contrôles sont des listes blanches : ce qui n'est pas une forme
admise est refusé, avec la forme à employer. Ils résolvent les noms plutôt que de les comparer,
et ce qui peut se garantir à l'exécution l'est (modules figés, classes et routeurs gelés,
valeurs SQL vérifiées après compilation, instructions des migrations jugées par une barrière
sur la connexion SQLite). Les contrats (noms, chemins, formats, codes) et les
décisions sont dans [ARCHITECTURE.md](ARCHITECTURE.md) : toute dérogation s'y discute d'abord.

## Ce que contient le dépôt

| Dossier | Rôle |
|---|---|
| `amorce/` | premier commit d'un projet : de quoi recueillir le besoin dans `docs/`, sans code ni technique |
| `commun/` | posé dans toute app : hooks de la session de Claude, noms de variables réservés |
| `python/`, `nextjs/` | squelette d'une app de cette technique (zone socle figée + fichiers métier initiaux) |
| `outillage/` | `socle_check`, configurations des outils, porte (`cadrage.py --porte`) et séquence des contrôles (`controler.sh`), lancées par le deployer |
| `.github/` | CI du socle, gardée pour référence (les apps n'ont aucun workflow) |
| `temoins/python/` | app témoin (demandes de dépense avec justificatif, budgets communs, synthèse, bilans par mois et par budget, export CSV, rôles `valideur` et `compta`) : doit passer tous les contrôles |
| `temoins/nextjs/` | app témoin Next.js (demandes et leurs lignes, budgets communs, synthèse, rôles `valideur`, `compta` et `acheteur`) |
| `pieges/python/` | surcouches piégées : chacune doit échouer pour la raison de son `ATTENDU` |
| `pieges/nextjs/` | écritures, migrations et défauts que les contrôles d'une app Next.js doivent refuser |
| `scripts/` | choisir la technique d'après le besoin, poser le socle, produire le référentiel, assembler, essayer les pièges, publier |
| `docs/` | ce que le deployer lance sur chaque branche prête d'une app ; ce qu'une session de Claude a, et n'a pas |
| `tests/` | tests du dépôt (`unittest`, bibliothèque standard) |

Les scripts de `scripts/` et socle_check n'utilisent que la bibliothèque standard de Python 3.13.

## Essayer le socle en local

Il faut Python 3.13 et git. Docker sert au mode complet et aux étapes `tests` et `execution`.
uv et le réseau servent aux verrous et à l'installation des outils de CI.

```sh
python3 -B -m unittest discover -s tests              # tests du dépôt
python3 -B scripts/essayer_pieges.py --statique       # témoin propre, chaque piège relevé par socle_check
python3 -B scripts/essayer_pieges.py --local --python PY   # + tests imposés et mutants, sans docker
python3 -B scripts/essayer_pieges.py                  # complet : docker (image, boîte noire, mutants)
```

`--local` lance sur l'hôte les deux processus pytest de la CI avec l'interpréteur `PY`, qui doit
avoir les dépendances du témoin et du groupe `tests` (par exemple l'environnement d'un témoin
assemblé, `uv sync --locked --group tests`). Pour le témoin et les pièges qui attendent `S25`,
ils tournent sous coverage avec la configuration de la CI (lue dans `controler.sh`), puis la
couverture combinée passe par `socle_check couverture`. Les codes `B..` (boîte noire) ne sont
pas essayés. Le code du témoin et des pièges s'exécute sur l'hôte : ce mode est réservé au
socle, jamais à une app. `--option-pytest=…` passe une option à pytest ; `--piege NOM`,
`--mutants` et `--mutant NOM` restreignent l'essai ; `--tranche I/N` n'en fait que la I-ème de N
parts, comme chaque tranche du job `pieges` de la CI du socle.

Des essais optionnels des tests du dépôt se lancent avec des variables :
`SOCLE_PYTHON_ESSAIS=<interpréteur qui a les dépendances de l'app>` (pièges en `--local`, flux
complet de `make page`, mypy strict et pytest sur les blocs de code des règles de Claude),
`SOCLE_RUFF=<ruff 0.17.7>` (vrai ruff sur le code produit et sur ces blocs) et
`SOCLE_OPTION_PYTEST=<option>` (par exemple un filtre `-W` dans un environnement d'essai qui n'a
pas httpx2). La CI du socle pose les deux premières dans le job `unitaires` (paquets épinglés du
témoin, ruff des outils de CI) et y relance les tests qui les lisent ; seuls les pièges en
`--local` n'y tournent pas, le job `pieges` les faisant en mode complet.

Assembler une app d'essai, puis lui passer les contrôles comme le deployer :

```sh
python3 -B scripts/assembler.py --sortie /tmp/temoin --nom temoin --surcouche temoins/python
python3 -B scripts/assembler.py --sortie /tmp/piege --nom temoin \
    --surcouche temoins/python --surcouche pieges/python/104-routeur-nu
python3 -I -B outillage/cadrage.py --socle . --app /tmp/temoin --porte --deploy   # porte
bash outillage/controler.sh cadrage   . /tmp/temoin
bash outillage/controler.sh statique  . /tmp/temoin   # gitleaks et outils : réseau la première fois
bash outillage/controler.sh tests     . /tmp/temoin   # docker ; uv.lock requis
bash outillage/controler.sh execution . /tmp/temoin   # docker : image lancée comme la plateforme
```

Pour Next.js (Node 26 et npm, sans docker) :

```sh
python3 -B scripts/assembler.py --stack nextjs --sortie /tmp/temoin-next --nom temoin \
    --surcouche temoins/nextjs --surcouche pieges/nextjs
cd /tmp/temoin-next && npm ci && npx next build
node ecritures.mjs && node --conditions=react-server migrations.mjs && node defauts.mjs   # environ 1 min 30
```

`npm run verifier` se lance sur le témoin assemblé sans `pieges/nextjs`. Un nouveau test imposé
demande son défaut dans `defauts.mjs`, qui le réclame.

`SOCLE_TRAVAIL=<dossier>` garde gitleaks et les outils d'un lancement à l'autre ;
`SOCLE_RESUME=<fichier>` y écrit, en Markdown, le résumé des contrôles en échec que le deployer
met dans son rapport (branche `controles/<sujet>` de l'app). `assembler.py
--exiger-verrou` refuse tout de suite une app sans `uv.lock` à jour, avant une étape uv ou docker.
socle_check seul :

```sh
python3 -B scripts/referentiel.py --stack python --sortie /tmp/referentiel
python3 -I -B outillage/socle_check verifier --referentiel /tmp/referentiel --app /tmp/temoin
```

Un piège s'ajoute dans `pieges/python/<nnn-nom>/` : les fichiers qui remplacent ou complètent le
témoin, un fichier `A_SUPPRIMER` facultatif (chemins à retirer) et un fichier `ATTENDU`, une
attente par ligne (`#` pour un commentaire) :

| Ligne | Attente |
|---|---|
| `S10` | socle_check relève ce code en bloquant |
| `S25` | la couverture combinée des deux processus pytest est insuffisante (`socle_check couverture`) |
| `tests <chemin>::<test> <motif>` | ce test (imposé ou métier) échoue **par un assert** pendant qu'il tourne, et son message contient `<motif>` |
| `tests-erreur <chemin>::<test> <motif>` | ce test finit en erreur avant de tourner (démarrage refusé), avec `<motif>` dans le message |
| `migrations <motif>` | le contrôle des migrations de l'étape `tests` (`alembic upgrade head` sous la barrière) échoue, avec `<motif>` dans sa sortie |
| `B07` | la boîte noire relève ce code |

Le motif est obligatoire et désigne un assert : il reprend au moins 10 caractères du texte fixe
du message d'un seul assert du test nommé, lu dans sa source (pour `tests-erreur`, d'un message
levé par le socle, sans le type d'exception). « … » entouré d'espaces vaut n'importe quel texte
(morceaux dans l'ordre). Pour un assert qui recense toute erreur d'une page (« Pages GET en
erreur ou qui écrivent », « Saisies impossibles ou en erreur »), le motif va jusqu'au refus du
socle et en cite au moins 20 caractères. Un motif générique (`AssertionError`, `GET`, un nom de
modèle) est refusé, et le piège compte alors comme non détecté. Une exception qui
traverse le test, une erreur d'un autre type ou un assert qui dit autre chose ne comptent pas :
un test imposé vidé de ses assert laisserait sinon passer le piège. Si le message du test
imposé change, l'`ATTENDU` est à réaligner. Un piège avec un code `S..` et une ligne
d'exécution est un piège en profondeur : les deux couches doivent le voir.

108 pièges en v0.1 : 88 statiques (`0nn`) et 20 d'exécution (`1nn`), dont 8 en profondeur.
Chaque mutant (161 en v0.1, liste `MUTANTS` de `scripts/essayer_pieges.py`) retire une garde
dans le socle, ou prive une aide des tests imposés de son objet ; il doit être tué par un assert
des tests imposés qu'il nomme, avec son motif. Un mutant posé sur des surcouches est d'abord
essayé sans la mutation : la garde du socle réel doit tenir sur cette app, sinon il compte comme
non tué. `pieges/python/INVENTAIRE.toml` le dit à trois grains : pour chaque test imposé, les
mutants et les pièges qui le font échouer, ou pourquoi il en est exempté (103 tests imposés,
dont 4 exemptés) ; pour chaque garde du socle (fonction qui lève un refus) et chaque décideur
(fonction qu'une garde appelle et qui rend la décision), ses mutants, ses pièges ou son
exemption (184, dont 72 avec une exemption seule) ; pour chaque assert des tests imposés sans
motif, sa catégorie et sa raison (75 sur 186). Un test, une garde, un décideur ou un assert ajouté sans entrée fait
échouer les tests du dépôt (pour voir les écarts :
`python3 -B -c "import sys; sys.path.insert(0, 'scripts'); import essayer_pieges as e; print('\n'.join(e.defauts_de_l_inventaire()))"`).

## Poser le socle dans une app

```sh
# Nouveau projet, besoin recueilli : choisit la technique d'après docs/cadrage.toml et la pose
# (la commande que donne amorce/CLAUDE.md)
python3 -B scripts/choisir.py --app ../mon-app --nom mon-app
# Poser une technique précise
python3 -B scripts/poser_socle.py --stack python --app ../mon-app --nom mon-app
# Mettre une app posée au socle courant (remplace la zone socle) ; le deployer le fait avant ses contrôles
python3 -B scripts/poser_socle.py --stack python --app ../mon-app --nom mon-app --mise-a-jour
```

La pose copie la zone socle, `.squelette/outils/` (socle_check et configurations), le manifeste et
la version ; les fichiers métier initiaux ne sont posés qu'à la première pose, s'ils manquent, jamais écrasés. Une
app déjà posée dont la zone socle diffère n'est remplacée qu'avec `--mise-a-jour`. La pose refuse
un dossier qui n'a pas l'air d'une app (fichiers hors de la liste fermée, racine, dossier
personnel, dépôt socle) et un `deploy.json` dont le nom diffère de `--nom`.

- `--mise-a-jour` réécrit aussi, dans `pyproject.toml`, les seules épingles du socle
  (`requires-python`, paquets de `[socle]` et groupe `tests` de
  `outillage/configs/dependances.toml`). Un paquet que l'ancien socle imposait et que le nouveau
  n'admet plus dans `dependencies` est retiré (« retiré : X (le socle ne l'admet plus) ») ;
  passé dans `[tests]`, il rejoint le groupe `tests` (« … (le socle le met désormais dans le
  groupe « tests ») »). Un paquet métier n'est jamais retiré. Commentaires et mise en forme
  restent. Un `pyproject.toml` que le script ne sait pas relire arrête la pose avant toute
  écriture, avec la liste des épingles à écrire à la main.
- La pose est reprenable : `pyproject.toml` est écrit en premier, chaque fichier d'un coup
  (temporaire puis renommage), et chaque chemin est vérifié (lien symbolique, dossier) avant la
  première écriture. Relancée après une interruption (disque plein, arrêt), elle termine le
  travail.
- Fichiers vus : ceux que git verrait (`git ls-files`, comme socle_check), sans qu'aucune
  configuration git de l'app ne lance de programme. Un fichier local ignoré, comme
  `.claude/settings.local.json`, n'est ni comparé, ni retiré, ni compté : il est signalé
  « laissé en place ».

La pose fournit aussi `uv.lock`. S'il ne suit plus `pyproject.toml` (paquet ajouté, épingle
changée), elle le dit : `make verrou` (uv, réseau) le refait, à versionner.

## Verrous `uv.lock`

Le socle fournit celui du squelette, `python/uv.lock` : la pose y met le nom de l'app, comme dans
`pyproject.toml`, et n'écrase jamais celui que l'app a déjà. Le verrou est exigé par la CI
(`uv lock --check --no-build --no-config`) et par l'image Docker
(`uv sync --locked --no-build`). socle_check (S24) n'y admet que l'index public, des fichiers
avec empreinte sha256 et les dépendances indirectes listées dans `[transitifs]` de
`outillage/configs/dependances.toml`. Il ne se produit qu'avec uv et le réseau, donc par un dev :

| Où | Commande | Quand |
|---|---|---|
| dans le dépôt de l'app | `make verrou` (S05 et S24 sur `pyproject.toml`, puis `uv lock --no-config --no-build`), puis versionner `uv.lock` | après chaque `--mise-a-jour` qui change une épingle, après tout changement de `pyproject.toml` |
| à la racine du socle | `uv lock --no-config --no-build` dans `python/`, puis dans `temoins/python/` ; versionner les deux `uv.lock` | à chaque version qui change une épingle (`tests/test_scripts.py`, `TestVerrou`, relève un oubli) |

Les scripts qui en ont besoin le disent tout de suite, avec la commande : `poser_socle.py`
(« uv.lock à produire »), `assembler.py --exiger-verrou`, `publier.py`, `make verifier`. Leur
contrôle porte sur le nom du projet et les versions épinglées ; seul `uv lock --check` (CI) fait
foi.

## Migrations

`make migration message="…"` passe par `alembic revision --autogenerate` sur une base jetable,
lancé par `scripts/migrer.py` : les variables obligatoires de `deploy.json` y reçoivent une
valeur fictive le temps de charger les réglages, dans le processus d'alembic, sans jamais être
exportées. Le gabarit `migrations/script.py.mako` et les crochets `[post_write_hooks]`
d'`alembic.ini` (`ruff format` puis `ruff check --fix`, ruff et configuration du socle) rendent
une migration qui passe ruff sans retouche.

Une migration tourne au démarrage avec tous les droits, hors de la portée des personnes. Elle
ne touche donc que le schéma et des valeurs écrites : aucune lecture de lignes (ni `SELECT`, ni
`INSERT … SELECT`, ni `from_select`), `proprietaire` et `cree_par` nommés seulement à la création
de leur table (sans valeur par défaut ni clé étrangère), aucune table privée renommée, chaque
opération d'alembic seule sur sa ligne. Des données de départ d'une table commune s'écrivent
dans la migration, valeurs écrites (`op.bulk_insert(t, [{"libelle": "Transport", "cree_par":
"migration", …}])` ou `INSERT … VALUES`) ; une table privée ne reçoit aucune ligne par
migration ; une reprise de données (recopie, changement de propriétaire) passe par un dev.

Deux couches : socle_check lit le code (S11) et donne tôt un message précis ; une barrière
d'exécution (`socle/barriere_migrations.py`, posée par `migrations/env.py`) juge chaque
instruction SQL envoyée à SQLite, en CI, sous pytest, pour `make migration` et au démarrage en
production. Une instruction refusée arrête la migration (« Migration refusée par la barrière du
socle : … ») et rien n'est écrit.

Une migration n'a pas de code Python que SQLAlchemy ou alembic appelleraient avec la connexion :
seulement `upgrade()` et `downgrade()`, des `default=` écrits, une contrainte CHECK nommée, aucun
nom qui mène à la connexion (S11). À l'exécution, `env.py` refuse une valeur par défaut calculée
en Python avant qu'elle tourne, et la barrière vérifie avant chaque instruction que personne n'a
touché à la connexion hors de SQLAlchemy (autorisation, schéma, transaction, fonctions SQL). Ce
qu'un code tenant la connexion brute écrirait avant d'être vu n'est fermé que par la lecture
(§13.3 d'[ARCHITECTURE.md](ARCHITECTURE.md)) : la revue relit en entier toute migration retouchée
à la main.

## Publier une version

0. Prérequis : `python/uv.lock` et `temoins/python/uv.lock` suivent leur `pyproject.toml` ; pour
   le second, le script refuse sinon, avec la commande à lancer.
1. Décrire les changements sous « Non publié » dans `CHANGELOG.md`.
2. `python3 -B scripts/publier.py --version X.Y.Z` : écrit `VERSION`, la constante de socle_check,
   et date la section du CHANGELOG. La version suit le motif du cadrage : X.Y.Z sans zéro de
   tête ni espace (`00.3.0` est refusée). Le script est rejouable : relancé avec la même version
   après une publication complète ou interrompue, il termine ce qui manque. Une version déjà
   datée n'accepte plus de changement : il faut une version postérieure.
3. PR verte, fusion. Dans le dépôt deployer, le socle de `socle/` est celui qui contrôle les
   apps dès la fusion : le cadrage n'admet que sa version.
4. Les apps posées montent de version par `poser_socle.py --mise-a-jour`, puis `make verrou` ;
   d'ici là, leurs contrôles sont rouges (C02). `VERSION_MINIMALE` dans `outillage/cadrage.py` dit les
   versions retirées (correctif de sécurité).

## Conditions du pilote

Une première app pilote, écrite par Claude pour des personnes qui ne codent pas, peut partir
aux conditions ci-dessous : quand la personne dit que c'est prêt, la plateforme contrôle la
branche et la fusionne si tout est vert, sans revue humaine. Le détail de ce qui reste ouvert
est au §13 d'[ARCHITECTURE.md](ARCHITECTURE.md).

**Rempli par v0.1.**

- Migrations : une migration ne lit aucune ligne et ne touche pas aux colonnes de portée
  (socle_check), et une barrière d'exécution juge chaque instruction réellement envoyée à
  SQLite, quelle que soit la forme du code : pas de code Python appelé avec la connexion (S11),
  valeur par défaut calculée refusée avant de tourner, connexion touchée hors de SQLAlchemy vue
  par la barrière, fonction SQL écrite en Python refusée à l'appel. Les données de départ d'une
  table commune (dates en `datetime`) et la contrainte CHECK ajoutée en lot ont une forme admise.
- Fichiers : dans une requête qui a lu des données privées (en objets, ou en lignes d'une
  synthèse `agreger`), un objet commun ne garde que le fichier envoyé par le formulaire de cette requête (`lire_envoi`) ; un fichier calculé (Excel,
  PDF, CSV) se rend en téléchargement sous la portée, ou se garde dans un objet privé lu par
  `voir_tout`. Une requête qui lit le fichier d'un objet privé n'écrit aucun objet commun. Un
  fichier rendu (export) tient en 20 Mio, un fichier gardé en base en 5 Mio. Les fichiers
  d'essai ont un contenu propre à chaque ligne, cherché par les tests imposés. Un fichier facultatif a sa forme (`UploadFile | None … = None`,
  `lire_envoi` rend `None`), un refus nomme le champ, et `a_un_fichier` dit si un fichier est
  joint sans le lire.
- Aucune lecture ne coupe en silence : au-delà de 500 lignes, `lister()` lève `TropDeLignes`
  (importable par l'app) avec la forme admise (pagination, `compter`, `somme`, `agreger`,
  `exporter`, `limite=N`), et un test imposé le vérifie sur 501 lignes par table.
- Les impasses relevées par les simulations ont une forme admise : export complet par lots
  (`self.exporter`, 20 000 lignes au plus) ; synthèse par mois (`agreger` groupé par une
  expression, un `.label()` ou `extract`) et par relation jointe, les deux ensemble ;
  validateur de champ avec un exemple déclaré (`Field(…, examples=["Lyon"])`) ; seconde route
  de création avec un choix ; fiche réservée à une étape, atteinte par le lien de la liste ;
  liste d'objets privés réservée à un rôle (`exiger`) ; champ `voir_tout` booléen hors d'un
  dépôt ; fixture employée pour son seul effet (`usefixtures`) ; cellules Excel neutralisées ;
  `make page` après un modèle écrit à la main ; route ouverte à plusieurs rôles
  (`exiger("valideur", "compta")`) ; pagination qui garde les filtres (`parametres=`) ;
  condition partagée (méthode du dépôt à paramètres) ; `Refus` défini dans l'app ; texte,
  date ou mois en paramètre de requête plutôt que dans le chemin ; choix d'une ligne d'une
  autre table (`Annotated[int, Field(ge=1)]`, identifiants existants essayés d'abord) ; deux
  rôles qui voient tout ou écrivent un objet commun ; fichier envoyé gardé en base et relu sous
  la portée ; formulaire et fichier dans la même route ; page sur une table qui existe ou sans
  table (`make page modele=` ou `sans_table=1`) ; rôle de `voir_tout` qui ne voit qu'une partie
  des lignes (une page `make page modele=` le signale et pose un test de périmètre par rôle).
- Les messages donnent la forme admise : méthodes HTTP refusées dès la lecture (S12), `Routeur`,
  noms de rôle et adresses de `personnes=` et `admins=` (S19), lignes de gabarit trop longues
  (S20), colonne binaire et `import sqlalchemy as sa` dans un modèle (S14), nom du socle
  importé du mauvais module (S11),
  403 d'une écriture commune (raison dans le journal, `ecrire_commun`), raison du refus d'une
  saisie lue dans la page (`test_saisies`), avertissement d'un fichier sensible.
- Session : `uv run pytest` admet les options de lecture de pytest (`-x`, `-k`, `-rA`,
  `--tb=long`, `--log-level=DEBUG`…) ; `make verrou` ne construit aucun paquet et contrôle
  `pyproject.toml` d'abord.
- Les refus de `socle.http` (hôte non déclaré, schéma autre que https, port, identifiants,
  délai) tombent avant toute connexion, vérifiés par un test imposé (`test_sorties_reseau`).
- Couverture jugée par fichier (S25) : un fichier jamais exécuté par les tests est un constat,
  quel que soit le taux global.
- CI du socle : les essais optionnels (blocs des règles passés à mypy strict, pytest et `ruff
  format`, flux complet de `make page`, alembic et pytest réels contre la barrière) tournent
  avec les paquets épinglés du témoin ; le verdict du banc des pièges (code de sortie) est
  essayé ; le job `pieges` est découpé en 8 tranches parallèles de 60 minutes, réparties par
  budget de durée.

**À faire par un dev dans ce dépôt, avant le pilote.**

1. **Job `pieges`** : mesurer les 8 tranches au premier passage sur GitHub ; avec 161 mutants
   et 108 pièges, chaque tranche est estimée à près de 54 minutes sur 60 (passer à 10 tranches
   au-delà).
2. **`make verrou` depuis un vrai poste** : vérifier que `uv lock --no-config --no-build` aboutit
   depuis une session du navigateur ou de l'application de bureau (accès à `pypi.org`). Une app
   neuve n'en a pas besoin (`uv.lock` fourni) ; un paquet ajouté, si.
3. **Hachages des outils de CI** : `outillage/requirements-outils.txt` n'a pas encore les
   `--hash` (`uv pip compile --generate-hashes`).
4. **GNU make** : `make verifier`, `verrou`, `page`, `migration`, `essayer` et `remettre` ont
   tourné sous GNU make 4.4.1 (Linux). Les lancer une fois sous make 3.81 si des sessions tournent
   sur macOS.
5. **Premier passage complet** : faire tourner une fois la CI du socle en vert sur GitHub, mode
   complet compris (docker : image, boîte noire, pièges et mutants avec leur contrôle). Ici,
   seul l'équivalent local a tourné.

**À faire par la plateforme, bloquant.**

- **Contrôles du deployer** ([docs/prerequis-plateforme.md](docs/prerequis-plateforme.md)) : sur
  chaque branche `pret/<sujet>` d'une app du socle, la porte (`cadrage.py --porte --deploy`) puis
  les quatre étapes de `controler.sh`, avec le socle du dépôt deployer ; fusion si tout est vert,
  sinon un rapport (résumé `SOCLE_RESUME`) sur la branche `controles/<sujet>` ; puis les mêmes
  contrôles sur le commit fusionné avant toute mise en ligne. Rien dans le dépôt de l'app ne peut
  les remplacer.

**Pendant le pilote.** Un dev peut relire après coup ce qui a été fusionné : le §13.8
d'[ARCHITECTURE.md](ARCHITECTURE.md) dit ce que les contrôles ne voient pas (toute migration retouchée à la main,
en entier ; colonnes de fichier des objets communs, jamais nourries par un `UploadFile`
fabriqué ; recopies d'un objet privé vers celui d'une autre personne par un rôle qui voit tout ;
écritures d'un objet commun ; contournements des limites d'`agreger`, de `lister` et
d'`exporter` ; objets openpyxl modifiés ; détours pris pour passer `test_saisies` ou le
parcours ; `exiger()` sur une liste d'objets privés et filtre d'un rôle qui ne voit qu'une partie
des lignes ; choix notés dans `docs/demandes-dev.md`…). Les impasses qui restent (§13.6) n'ont
pas encore de forme admise ou vérifiée :
Claude les note avec `make demande-dev`, et un dev tranche. Décision prise : pandas reste dans
les paquets métier ; ses méthodes seront mises en liste blanche, sur les versions épinglées,
avant une app qui en a besoin. La personne ne lance qu'un `make page` à la fois.

## Ce qui manque en v0.1

- Les sorties réseau, les bases autres que SQLite et les tâches sans clic : refusées, elles
  passent par un dev (`make demande-dev`).
- Ce qui viendra après est listé au §12 d'[ARCHITECTURE.md](ARCHITECTURE.md). Les limites
  connues de v0.1 sont au §13, couche par couche (portée à l'exécution, gel et démarrage,
  migrations et socle_check, garde de session, contrôles et pièges, bonne foi, hors dépôt) : pour
  chacune, s'il faut du code écrit exprès ou si une maladresse suffit, et ce qui la rattrape.
  Aucune n'est critique à ce jour.
