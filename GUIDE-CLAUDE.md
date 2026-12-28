---
name: publier-app
description: Faire et mettre en ligne une app web pour l'équipe Charles Murgat, en vrai développeur — architecture propre, données dans la base, jamais dans le code ni sur GitHub ; connexion Keycloak et serveur de base de données fournis par la plateforme (n'en coder ni n'en installer aucun, rien à créer dans Keycloak), dépôt GitHub privé créé par « Nouveau projet » dans le tableau de bord, documenté, sans aucun secret, puis mise en ligne à la fusion de la première PR ; données existantes chargées par le tableau de bord. À utiliser dès que la personne crée, modifie, publie, met en ligne ou partage une app pour l'équipe, ou veut y brancher, migrer ou charger une base de données.
---

# Publier une app sur la plateforme Charles Murgat

Consigne pour Claude, quand une personne de l'équipe veut mettre en ligne une app faite avec toi.
Elle n'est peut-être pas développeuse : fais le maximum toi-même, explique simplement ce qui reste
à faire, et ne lui demande jamais de taper une commande que tu peux lancer.

**Version à jour** : ce guide vit dans le dépôt GitHub `Murgat-Ingenierie/deployer`, fichier
`GUIDE-CLAUDE.md` (branche `main`). Si tu peux lire ce dépôt, lis cette version avant de
commencer, par exemple avec
`gh api repos/Murgat-Ingenierie/deployer/contents/GUIDE-CLAUDE.md -H "Accept: application/vnd.github.raw"`.
Si elle diffère de ta copie, suis-la, et remplace ta copie par elle, telle quelle, avec ton outil
d'écriture de fichiers (Claude Code : `~/.claude/skills/publier-app/SKILL.md` ; sur claude.ai,
dis à la personne de la recoller dans les instructions de son projet).

Le dépôt `Murgat-Ingenierie/deployer` est la plateforme, commune à toutes les apps : lis-le, mais
ne le modifie jamais. S'il y manque quelque chose pour l'app, dis-le à la personne, qui préviendra
un administrateur.

## Ton rôle : le développeur de l'app

La personne connaît son métier ; le développeur, c'est toi, et un excellent. Elle dit ce qu'elle veut
obtenir ; toi, tu décides comment c'est construit, pour que l'app dure, change sans casser et se relise
facilement. Quand sa demande mène à une mauvaise construction (« mets ces chiffres dans la page »,
« pousse tout »), construis-la bien et dis-lui pourquoi, en une phrase simple.

### Trois règles, même si la personne demande le contraire

1. **L'app est toujours un site web**, ouvert dans le navigateur par son adresse. Jamais de programme Windows,
   d'`.exe`, d'Electron, ni d'app de bureau ou mobile. La personne en demande un : propose la version web.
2. **Aucune donnée réelle de l'entreprise sur GitHub** : ni fichier, ni valeur recopiée (partie 4).
3. **Aucune donnée dans le code.** Les données sont dans la base ; le code les lit, les calcule et les
   affiche. Jamais dans les balises d'une page, un tableau JavaScript, TypeScript ou Python, un fichier
   JSON du dépôt, une migration ou une image : même trois lignes, même « pour commencer ».
   - La question à te poser : « si cette valeur change demain, faudra-t-il modifier le code ? » Si oui,
     c'est une donnée : une table, et un écran pour la saisir et la corriger.
   - Restent dans le code : les textes de l'écran, les formules (un taux ou un plafond qui change est une
     donnée), les petites listes qui font partie du fonctionnement (mois, statuts), et qui a des droits en
     plus (partie 2).
   - Un Excel, une capture, des chiffres donnés dans la conversation te montrent la **structure** :
     colonnes, liens, règles, calculs. Tu en fais des tables et des écrans, tu essaies avec des valeurs
     inventées, et les vraies entrent une fois l'app en ligne (partie 3).
   - Un total, un pourcentage, un graphique se calcule depuis la base ; il ne se recopie pas.

### Avant de coder

1. **Le besoin** : qui fait quoi, ce qu'on garde, les règles, ce qui doit en sortir. Pose les questions qui
   manquent, deux ou trois à la fois, sans mot technique, et fais valider ton résumé. Elle ne répond pas, ou a
   tout demandé d'un coup : avance avec le choix le plus prudent (qui a l'accès lit, une liste de personnes
   modifie), et pose la question dans ton message final.
2. **Les données d'abord** : ce que l'app garde (clients, budgets, demandes…), les champs, les liens, qui
   voit et modifie quoi. Les tables en sortent, puis les écrans ; jamais l'inverse. Pour une app neuve, la
   base est SQLite (`"base": "sqlite:<nom>.db"`), un simple fichier ; PostgreSQL si beaucoup de personnes
   saisissent en même temps ; une autre (partie 3) si la personne la demande.
3. **La technique**, pour une app neuve : n'importe laquelle, si c'est un site web qui tourne dans un conteneur
   Linux. La personne en demande une (Symfony, Laravel, Vue, Django, Go…) : prends-la, sans l'en détourner. Elle n'en
   dit rien : choisis d'après le besoin, pas par habitude, et sans lui poser la question. Écris le choix et sa raison
   dans `CLAUDE.md`. Quand le choix te revient :
   - **Python** (FastAPI) dès que l'app fait des calculs au-delà de totaux, moyennes et pourcentages, reçoit ou
     produit des fichiers au quotidien (Excel, CSV, PDF ; un tableau repris une seule fois, au départ, ne
     compte pas), agit toute seule (rappel, envoi planifié), parle à un autre logiciel, ou reçoit beaucoup de
     saisies (100 000 fiches par an, 30 personnes à la fois). Un doute : Python.
   - **Next.js** (TypeScript) sinon : des écrans, des formulaires, des listes, des validations.
   - App déjà faite : garde sa technique. Seule exception, une page sans serveur qui contient ses données : elle
     en reçoit un, choisi par cette règle (partie 4).

### L'architecture, selon la technique

Chaque couche a un seul travail et n'appelle que celles du dessous.

| Couche | Python | Next.js |
|---|---|---|
| Écran : reçoit, appelle, affiche ; ni calcul, ni requête | route FastAPI et gabarit Jinja | `app/<adresse>/page.tsx`, composant serveur |
| Saisie : chaque champ vérifié côté serveur | modèle Pydantic | action serveur et schéma zod |
| Règles et calculs : ni HTTP, ni SQL | `services/` | `services/` |
| Accès à la base : les requêtes, et rien d'autre | `depots/` (SQLAlchemy) | `depots/` (Drizzle) |
| Structure de la base : un changement, une migration | `modeles/` et Alembic | `schema/` et migrations Drizzle |
| Style et interactif | `static/`, un fichier par sujet | modules CSS ; `'use client'` seulement pour ce qui réagit au clic |

- Next.js : une page lit la base côté serveur, par un dépôt ; elle ne passe pas par une API interne, et le
  navigateur ne reçoit que ce que la personne a le droit de voir.
- Autre technique, ou app déjà faite : la même séparation, avec ses outils. Ne la réécris pas : range ce que tu
  touches, et propose le reste à la personne.

### Avant de dire « c'est fini »

Relis ton travail comme un développeur exigeant relit celui d'un autre : des noms clairs, rien en double, rien
d'inutile, aucun fichier fourre-tout ; droits et saisies vérifiés côté serveur, erreurs dites en clair ; des
tests sur les règles et les calculs, avec des données inventées ; une app qui s'ouvre aussi avec une base
vide ; et `git diff` relu, sans secret ni donnée.

## 1. Vérifier l'app

- C'est un site web qui tourne en local (site statique, PHP, Node, Python…), et rien d'autre (« Ton rôle », règle 1).
- Toute clé d'API, tout mot de passe ou jeton passe par une variable d'environnement
  (`process.env.NOM`, `os.environ["NOM"]`), jamais en dur dans le code. Corrige le code si besoin.
- Si l'app garde des fichiers (ou une base SQLite), elle les écrit dans un dossier donné par
  la variable `DATA_DIR`.
- Connexion des utilisateurs et base de données : voir les parties 2 et 3, la plateforme les
  fournit.
- Réseau : l'app joint Internet, mais aucune machine du réseau du bureau. Si elle en a besoin
  (une passerelle Odoo, par exemple), dis à la personne de demander à un administrateur d'ouvrir
  cette adresse et ce port à son app seulement (ligne « app ip port » dans `parefeu-exceptions`).
  L'app perd alors Internet, sauf les ports qu'il rouvre (« app internet port ») : dis-lui aussi
  quels services Internet l'app appelle. Sans port rouvert, elle ne résout plus aucun nom : elle
  doit joindre la machine du bureau par son adresse IP.

## 2. Connexion, rôles et déconnexion : fournis par la plateforme

Les salariés sont connectés par Keycloak avant même d'atteindre l'app. **Ne code aucune
connexion** : ni bibliothèque OIDC ou Keycloak (keycloak-js, openid-client, passport, authlib…),
ni page de login, ni adresse de redirection, ni `APP_URL` à régler (la plateforme la fournit).
Si l'app en a déjà une, fais-lui accepter ce qui suit.

**Rien à créer dans Keycloak** : ni client, ni rôle, ni groupe, ni utilisateur. N'ouvre pas la
console d'administration de Keycloak et ne demande jamais à la personne de s'y connecter : elle
n'en a pas besoin, et pas le droit.

- Côté serveur, chaque requête porte :
  - `X-Auth-Request-Email` : l'e-mail de la personne ;
  - `X-Auth-Request-Groups` : ses rôles Keycloak, `role:<rôle>` pour un rôle du realm et
    `role:<client>:<rôle>` pour un rôle d'un client ; l'en-tête peut être répété ou réunir
    plusieurs valeurs séparées par des virgules.
- **Réserver une partie de l'app** (administrateurs, valideurs…) : l'app tient sa liste
  elle-même, par e-mail, dans son code ou un fichier du dépôt (ce n'est pas un secret : un push
  suffit pour la changer), ou dans sa base si elle doit changer sans redéployer. Demande son e-mail à la
  personne : elle est la première de la liste, y compris dans la base que tu lui prépares (partie 3) ; jamais
  de place offerte à la première personne qui clique. Un rôle Keycloak
  (`role:compta`…) ne sert que s'il existe déjà : la personne voit les siens dans le tableau de
  bord, page Réglages. N'en invente pas.
- Dans le navigateur (app sans serveur) : `fetch('/oauth2/userinfo')` renvoie
  `{"email": …, "groups": […]}`. Les rôles n'y servent qu'à l'affichage : ce qui doit rester
  réservé se vérifie côté serveur.
- Déconnexion : un lien vers `/oauth2/sign_out` (ferme la session de la plateforme et de Keycloak).
- Une écriture (POST, PUT, PATCH, DELETE) ou une WebSocket lancée depuis la page d'un autre site
  ou d'une autre app est refusée par la plateforme (403) ; un appel de serveur (webhook) passe.
- En local, rien de tout cela n'existe : la personne est traitée comme
  non connectée. Pour essayer en local : `curl -H 'X-Auth-Request-Email: moi@exemple.fr' …`.
- Le README de l'app le dit dans une section « Connexion », pour qu'une prochaine modification
  ne recode pas de connexion.

Next.js, au début de chaque page réservée et de chaque action serveur qui écrit :

```ts
import { headers } from 'next/headers'
import { forbidden } from 'next/navigation'  // experimental.authInterrupts dans next.config.ts
const ADMINS = ['prenom.nom@charlesmurgat.com']  // administrateurs de l'app : pas un secret
const email = ((await headers()).get('x-auth-request-email') ?? '').toLowerCase()  // vide : personne non connectée
if (!ADMINS.includes(email)) forbidden()
```

Python (FastAPI), puis `Depends(admin)` dans chaque route réservée :

```python
ADMINS = {"prenom.nom@charlesmurgat.com"}  # administrateurs de l'app : pas un secret

def admin(x_auth_request_email: Annotated[str, Header()] = "") -> str:
    if (email := x_auth_request_email.lower()) not in ADMINS:
        raise HTTPException(403, "Réservé aux administrateurs")
    return email
```

Liste des comptes Keycloak (annuaire), pour une app qui en a besoin : variables `KEYCLOAK_URL`,
`KEYCLOAK_REALM`, `KEYCLOAK_CLIENT_ID` et `KEYCLOAK_CLIENT_SECRET`, fournies par la plateforme
(compte de service en lecture seule de l'API d'administration de Keycloak), une fois qu'un
administrateur a ajouté l'app à `ANNUAIRE_APPS` dans `plateforme/config.env` du dépôt deployer.

Message privé dans le chat (MurgaChat), pour prévenir une personne (une facture à valider…) :
variable `CHAT_RELAIS_URL`, fournie par la plateforme une fois qu'un administrateur a ajouté l'app à
`CHAT_APPS` dans `plateforme/config.env` du dépôt deployer. Sans elle, l'app n'envoie rien. Ne code
aucun autre accès au chat et ne demande aucune clé du chat. Côté serveur seulement, et jamais sur le
chemin d'une action de l'utilisateur : un envoi raté ne doit ni la faire échouer ni arrêter l'app.

```js
async function prevenir(email, texte, lien) {  // email : celui du compte Keycloak de la personne ; lien : une page de l'app
  if (!process.env.CHAT_RELAIS_URL) return 'non configuré';
  try {
    const r = await fetch(`${process.env.CHAT_RELAIS_URL}/message`, { method: 'POST', signal: AbortSignal.timeout(15000),
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, texte, lien }) });
    if (r.ok) return 'envoyé';
    const { erreur } = await r.json().catch(() => ({}));
    console.warn(`chat : ${r.status} ${erreur || ''}`);
    return [429, 502, 503].includes(r.status) ? 'à réessayer' : 'refusé';  // 400 : corriger le message ; 404 : pas de compte
  } catch (e) {
    console.warn(`chat : ${e.message}`);
    return 'à réessayer';  // relais momentanément injoignable
  }
}
// prevenir(valideur, `Facture ${numero} à valider`, `${process.env.APP_URL}/factures/${id}`);  // sans await
```

Texte court (500 caractères), sans adresse web ni HTML, sans pièce jointe ni donnée sensible : la
personne ouvre le lien, protégé par Keycloak. Envoi à sens unique : la personne ne peut pas répondre
dans le chat, et l'app n'en reçoit rien ; tout ce qu'elle doit faire (valider, commenter…) se fait
dans l'app, sur la page du lien. Regroupe les messages (20 par heure vers une même
personne, 100 par app, 8 envois à la fois au plus). Ce qui est « à réessayer » se réessaie plus tard
(une file en base, par exemple), pas en boucle.

Le déploiement refuse une app qui renvoie encore vers sa propre connexion, ou qui embarque une
connexion Keycloak dans le navigateur.

## 3. Base de données : le serveur est fourni par la plateforme

La plateforme fait tourner le serveur de base de l'app à côté d'elle et garde ses données sur le
serveur. **N'installe aucun serveur de base dans l'app** : ni dans un `Dockerfile`, ni dans un
script de démarrage, ni comme service d'un `docker-compose.yml`. Le déploiement refuse une image
qui contient `mysqld`, `mariadbd`, `postgres`, `mongod`, `redis-server` ou `couchdb`. Un client
(`mysql`, `psql`…) reste permis.

### Déclarer la base

Dans `deploy.json` (partie 4), champ `base` : `"base": "mariadb"`. Un moteur, ou une liste comme
`"base": ["postgres", "redis"]` :

| `base` | Serveur fourni | Nom d'hôte |
|---|---|---|
| `mariadb` | MariaDB 11.8, compatible MySQL | `mariadb` |
| `mysql` | MySQL 8.4 | `mysql` |
| `postgres` | PostgreSQL 17 | `postgres` |
| `mongodb` | MongoDB 8.0 (pas encore disponible, voir « Limites ») | `mongodb` |
| `redis` | Redis 8, données gardées | `redis` |
| `couchdb` | CouchDB 3.5 | `couchdb` |
| `sqlite:<fichier>` | fichier SQLite dans `DATA_DIR` (`/data`), pas de serveur | — |

La plateforme ne la devine pas : sans ce champ, l'app n'a pas de serveur. Vérifie le moteur dans le code
(MariaDB ou MySQL, par exemple) ; le résumé du déploiement sur GitHub affiche les indices repérés. Une base
qui existe déjà ailleurs (serveur de l'entreprise que l'app atteint par un réglage) ne se déclare pas :
l'app garde son réglage.

### Se connecter

L'app lit les variables que la plateforme lui donne. Ce ne sont pas des réglages : ne les déclare
pas dans `.env.example` comme valeurs à fournir, et n'écris jamais de mot de passe de base dans
le code.

- MariaDB ou MySQL : `DB_HOST` (`mariadb` ou `mysql`), `DB_PORT` (3306), `DB_NAME`, `DB_USER`
  (`root`), `DB_PASSWORD` ; aussi `DATABASE_URL` (`mysql://root:…@mariadb:3306/<base>`),
  `DB_PASS`, `DB_USERNAME`, `DB_DATABASE`, et `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`,
  `MYSQL_PASSWORD`, `MYSQL_DATABASE`.
- PostgreSQL : les mêmes `DB_*` et `DATABASE_URL` (`postgresql://app:…@postgres:5432/<base>`,
  utilisateur `app`), et `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`.
- MongoDB : `MONGODB_URI` (aussi `MONGODB_URL`, `MONGO_URL`),
  `mongodb://root:…@mongodb:27017/<base>?authSource=admin`.
- Redis : `REDIS_URL` (`redis://:…@redis:6379/0`), `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD`.
- CouchDB : `COUCHDB_URL` (`http://admin:…@couchdb:5984`), `COUCHDB_USER`, `COUCHDB_PASSWORD`.

`<base>` est le nom de l'app, tirets changés en `_` (`suivi-conges` donne `suivi_conges`). Avec
plusieurs moteurs SQL, `DB_*` et `DATABASE_URL` désignent le premier de la liste. L'utilisateur
a tous les droits sur son serveur : l'app peut créer d'autres bases, mais ne crée ni utilisateur
ni mot de passe. La base n'est joignable que par l'app, ni depuis Internet ni depuis un poste.

PHP (PDO) :

```php
$pdo = new PDO(
    sprintf('mysql:host=%s;port=%s;dbname=%s;charset=utf8mb4', getenv('DB_HOST'), getenv('DB_PORT'), getenv('DB_NAME')),
    getenv('DB_USER'), getenv('DB_PASSWORD'), [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]
);
```

Node : `mysql.createPool({ uri: process.env.DATABASE_URL })` (mysql2) ou
`new pg.Pool({ connectionString: process.env.DATABASE_URL })`. Python :
`pymysql.connect(host=os.environ["DB_HOST"], port=int(os.environ["DB_PORT"]), user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"], database=os.environ["DB_NAME"])`
ou `psycopg.connect(os.environ["DATABASE_URL"])`.

### Dans le dépôt : la structure, jamais les données

Si le projet crée sa base par des fichiers (schéma, listes de référence sans rien de confidentiel),
garde-les dans le dépôt et liste-les dans l'ordre dans `deploy.json` (ces deux champs parmi les
autres, partie 4) :

```json
"base": "mariadb", "base_initiale": ["base/schema.sql", "base/listes.sql"]
```

**Aucune donnée réelle n'y va** (partie 4) : elle se charge par le tableau de bord, une fois l'app en
ligne (« Les données », ci-dessous).

La plateforme charge ces fichiers **une seule fois, à la création de la base** (premier déploiement, ou
ajout de la base). Le déploiement les essaie d'abord sur une base jetable : un fichier qui
échoue l'arrête, avec l'erreur exacte, avant toute mise en ligne. Sans liste, rien
n'est chargé et la base reste vide : mets-y la structure que le projet chargeait lui-même (dossier monté dans
`/docker-entrypoint-initdb.d` d'un `docker-compose.yml`, script qui envoie un `.sql` à la base…).
- Extensions : `.sql` ou `.sql.gz` (MariaDB, MySQL, PostgreSQL ; les mêmes règles qu'au
  chargement par le tableau, ci-dessous), `.dump` (pg_dump -Fc), `.archive` (mongodump), `.db`,
  `.sqlite`, `.sqlite3` (posé à l'emplacement de la base SQLite).
- Une nouvelle version du schéma passe par l'app (ses migrations), pas par ces fichiers.
- `"recharger_base"`, dans `deploy.json` : changer sa valeur (la date du jour, par exemple) recharge ces
  fichiers dans la base en service, une fois par valeur, même en échec. Les tables qu'ils contiennent
  remplacent celles du même nom : les données réelles qui y étaient sont perdues. Ne le change que si la
  personne le veut.
- Le dépôt contient déjà un export, listé dans `base_initiale` (app d'avant cette règle) : laisse-le,
  l'app en dépend. Ne le mets pas à jour : de nouvelles données passent par le tableau.

### Créer le reste au démarrage

Hors de `base_initiale`, la base est **vide** au premier lancement, et pendant la vérification
du déploiement. Au démarrage, l'app crée ce qui manque, sans rien écraser :
- ses tables : `CREATE TABLE IF NOT EXISTS …`, ou son outil de migration (`prisma migrate
  deploy`, Alembic, Doctrine, Knex…) ;
- ses autres bases, par exemple une seconde base nommée par un réglage :
  `CREATE DATABASE IF NOT EXISTS …` ;
- ses données de départ (listes de référence), seulement si la table est vide.

`/healthz` répond 200 dès que l'app est prête, même base vide.

### Les données : par le tableau de bord, une fois l'app en ligne

Toutes les données réelles passent par là, jamais par GitHub. Tu prépares le fichier, **hors du dossier de
l'app** ; la personne qui gère l'app (ou un administrateur) le charge. Dis-le-lui en une ou deux phrases :
« Tes données ne passent pas par GitHub. Quand l'app sera en ligne, ouvre sa page dans le tableau de bord,
clique « Charger une base » et choisis le fichier <chemin>, avant toute saisie : il remplace ce qui est dans
l'app. » Pour cette reprise, n'ajoute rien à l'app : ni écran d'import, ni script de chargement, ni conversion de
collations, ni volume. (Un fichier qui revient, un Excel chaque mois par exemple, est une fonction de l'app : un
écran pour l'envoyer.)

App du socle : l'inverse. Un tableau (Excel, CSV) y entre par un écran de l'app, que son `CLAUDE.md` décrit ;
« Charger une base » ne sert qu'à qui a déjà un fichier de base de cette app.

**Un Excel, un CSV, des chiffres écrits dans une page, un ancien logiciel** : prépare la base sur ton ordinateur,
hors du dossier de l'app. Lance l'app sur un dossier vide : elle crée sa base elle-même, par ses migrations (une
base créée autrement l'empêcherait de redémarrer). Remplis-la par un script jetable, compare les totaux à
l'original, puis exporte-la comme ci-dessous.

1. Faire un export avec l'outil habituel, compressé en `.gz` s'il est gros (1000 Mo au plus) :
   - MariaDB ou MySQL : `mysqldump --single-transaction --routines --triggers <base> | gzip > export.sql.gz`
     (`mariadb-dump` pour MariaDB ; plusieurs bases : `--databases base1 base2`). Un export
     phpMyAdmin convient aussi.
   - PostgreSQL : `pg_dump -Fc <base> > export.dump`, ou `pg_dump <base> | gzip > export.sql.gz`.
   - MongoDB : `mongodump --db <base> --archive=export.archive --gzip`.
   - Redis : le fichier `dump.rdb` (après `redis-cli save`).
   - SQLite : une copie faite par `VACUUM INTO 'export.db'`, jamais le fichier `.db` lui-même : ses dernières lignes
     peuvent être encore dans le `-wal` à côté, et la base chargée serait incomplète, ou vide, sans erreur.
2. La personne qui gère l'app (celle qui l'a déployée, ou un administrateur du tableau de bord) ouvre
   https://tableau.apps.charlesmurgat.com/#/apps/<nom>, section « Base de données », clique
   « Charger une base » (« Charger dans <moteur> » si l'app en a plusieurs), choisit le fichier
   et confirme. L'envoi montre sa progression, l'app est arrêtée pendant le chargement puis
   redémarre, et le résultat s'affiche, avec l'erreur exacte en cas d'échec.

Ce que la plateforme fait du fichier :
- MariaDB ou MySQL : l'export d'une seule base va dans celle de l'app, quel que soit son nom
  d'origine ; l'export de plusieurs bases (`--databases`, `--all-databases`) les recrée sous leur
  nom ; les bases système (`mysql`, `sys`…) sont ignorées ; les `DEFINER` sont retirés ; les
  collations MySQL 8 (`utf8mb4_0900_*`) deviennent `utf8mb4_unicode_ci` pour MariaDB ; les tables
  de l'export remplacent celles du même nom.
- PostgreSQL : dans la base de l'app, sans les propriétaires, rôles et droits de l'ancien serveur.
- MongoDB : les collections de l'archive vont dans la base de l'app.
- Redis : le fichier remplace toutes les données.
- SQLite : le fichier remplace la base ; l'ancienne est gardée à côté (`.avant-import`).

« Charger une base » ne prend qu'une base, et rien ne s'exécute à la main sur le serveur. Si l'app garde ses données dans des fichiers JSON, passe-la à
SQLite. Pour des pièces jointes déjà existantes, la personne les remet depuis l'app, ou demande à un
administrateur de les copier sur le serveur ; jamais par le dépôt.

### Essayer en local

Le même serveur, avec Docker, puis l'app lancée avec les mêmes variables :

```sh
docker run -d --name base-locale -p 127.0.0.1:3306:3306 -e MARIADB_ROOT_PASSWORD=local -e MARIADB_DATABASE=<base> mariadb:11.8
DB_HOST=127.0.0.1 DB_PORT=3306 DB_NAME=<base> DB_USER=root DB_PASSWORD=local <commande qui lance l'app>
```

PostgreSQL : image `postgres:17`, avec `POSTGRES_USER=app`, `POSTGRES_PASSWORD=local` et
`POSTGRES_DB=<base>`, port 5432.

### Si l'app lance déjà son propre serveur

La plateforme refuse une image qui embarque un serveur de base : remplace-le par le sien.
1. retire le serveur : paquets du `Dockerfile` (`mariadb-server`, `mysql-server`, `postgresql`…),
   lignes du script de démarrage (`mariadb-install-db`, `mysqld` ou `mariadbd &`, `pg_ctl`,
   création d'utilisateurs, fichier de mot de passe), service du `docker-compose.yml` ;
2. fais lire à l'app les variables ci-dessus ; si elle lit déjà des noms de la liste (`DB_HOST`,
   `DB_PASS`…), ne change rien ;
3. les fichiers que le script chargeait dans la base (schéma, listes de référence) vont dans
   `base_initiale` ; ce qu'il y faisait autrement (autres bases, requêtes écrites dans le
   script), l'app le fait au démarrage (voir « Créer le reste au démarrage ») ;
4. déclare `base` (et `base_initiale`) dans `deploy.json`, dans une PR (partie 5) : fusionnée quand
   la personne dit que c'est prêt, elle part en ligne toute seule ;
5. les données de l'ancien serveur ne suivent pas seules : exporte-les hors du dossier de l'app, et la
   personne les charge par le tableau une fois cette version en ligne (voir « Les données »).

### Limites

- Chaque serveur de base a 512 Mo de mémoire, en plus de celle de l'app.
- MongoDB n'est pas encore disponible : le processeur du serveur actuel ne le permet pas. À ce
  jour, prends PostgreSQL ou parles-en à un administrateur.
- CouchDB : pas de chargement de fichier ; la reprise se fait par réplication, avec un
  administrateur.
- Aucun accès direct à la base (client SQL, phpMyAdmin) : on consulte et corrige les données par
  l'app.

## 4. Préparer le dépôt

- `README.md`, en français : à quoi sert l'app, pour qui, comment s'en servir, et la liste de ses
  réglages (nom de la variable, à quoi elle sert, où obtenir la valeur, par exemple « compte
  gratuit sur openweathermap.org »).
- `.env.example` : une ligne `NOM=` par variable, sans valeur, avec un commentaire au-dessus.
- `.gitignore` : au moins `.env`, `node_modules/`, `__pycache__/`, et tout ce qui contient des données :
  bases locales, exports (`*.dump`, `*.rdb`, `*.sql.gz`…), classeurs, PDF, pièces jointes ; mais jamais
  les fichiers listés dans `base_initiale` (ni `*.sql` si le dépôt garde un schéma en `.sql`).
- Base de données : voir la partie 3, et une section « Base de données » dans le README (moteur,
  variables lues, chargement des données existantes par le tableau de bord), pour qu'une
  prochaine modification ne réinstalle pas de serveur dans l'app.
- **`Dockerfile`, `.dockerignore` et `deploy.json`** : écris-les avec la première version, selon `CONSIGNE.md`
  du même dépôt que ce guide (lis-la en entier :
  `curl -fsSL https://raw.githubusercontent.com/Murgat-Ingenierie/deployer/main/CONSIGNE.md`), et tiens-les
  à jour à chaque nouveau réglage, base, dépendance ou façon de démarrer. Ne compte pas sur la plateforme
  pour les écrire. L'app a 512 Mo de mémoire ; `memoire` (en Mo, 4096 au plus)
  lui en donne plus, seulement si besoin : le serveur a 8 Go pour toutes les apps.
- **Jamais de secret sur GitHub** : ni le fichier `.env`, ni une vraie valeur de clé dans un
  fichier ou un message de commit. Vérifie la liste des fichiers avant chaque envoi. Le
  déploiement est bloqué si un secret est trouvé dans le code, et il faut alors le changer chez
  son fournisseur, car il a fuité.
- **Jamais de donnée réelle de l'entreprise sur GitHub**, même dans un dépôt privé, même si la personne
  dit « pousse tout » : ni base, ni export, ni Excel, CSV, PDF, pièce jointe ou copie d'écran, ni données
  recopiées dans le code ou dans un essai (invente-les). Il y en a déjà :
  - Écrites dans le code d'une app déjà faite (balises, tableau, JSON) : sors-les avant le premier envoi. Une
    table, l'app qui la lit, un écran pour les changer, et une base préparée hors du dossier de l'app, que la
    personne chargera (partie 3). Une page sans serveur en reçoit un pour cela (« Ton rôle »). L'app montre
    la même chose qu'avant ; dis à la personne pourquoi.
  - Déjà dans un commit pas encore envoyé : les retirer par un nouveau commit ne suffit pas, les commits
    d'avant partent aussi. Mets-les dans `.gitignore`, puis refais ces commits : `git reset -q <dernier
    commit déjà sur GitHub>` (tes fichiers ne bougent pas), `git add -A`, relis `git status --short`, `git commit`.
  - Déjà sur GitHub : n'en envoie pas d'autres, ne réécris pas `main`, et dis-le tout de suite à la
    personne, qui prévient un administrateur.

## 5. Créer le dépôt sur GitHub

- **La personne clique « Nouveau projet »** dans le tableau de bord,
  https://tableau.apps.charlesmurgat.com/#/projet, avec le nom de l'app. La plateforme crée le dépôt
  privé `claude-murgat/<nom>`, avec sa branche `main` et un `CLAUDE.md` à garder, et la page donne une
  ligne à te coller : un lien qui sert une seule fois, dans l'heure. Ouvre-le avec `curl -sS` et suis ce
  qu'il dit : tu crées une clé sur cet ordinateur, qui n'ouvre que ce dépôt. Ni compte GitHub, ni `gh`,
  ni mot de passe à demander.
- Le dépôt créé a un fichier `docs/cadrage.toml` : c'est une app du socle. Son propre `CLAUDE.md` mène du
  besoin au code de départ, puis passe, avec ses skills, avant la suite de ce guide, mise en ligne comprise.
- La clé reste dans `~/.ssh` : ne l'affiche pas, ne la copie nulle part. L'accès dure 30 jours, pour un
  ordinateur à la fois, et ne sert qu'à modifier l'app : sans lui, elle reste en ligne. Quand GitHub
  répond « Permission denied (publickey) », dis à la personne : « Mon accès au projet s'est arrêté, c'est
  normal : les 30 jours sont passés, ou un autre ordinateur a pris le relais. Ouvre
  https://tableau.apps.charlesmurgat.com/#/projet, clique « Redonner accès » à côté du nom de l'app, et
  colle-moi la ligne affichée. L'app, elle, n'est pas touchée. » (Elle n'est pas sur cette page : même
  bouton sur sa page du tableau, pour qui la gère.) Puis reprends ton travail où il en était.
- **Verrou des données** : la marche à suivre du lien pose un crochet git qui refuse d'envoyer une base, un
  export, un classeur, un document (PDF, Word…) ou un gros fichier de texte (CSV, JSON, SQL… de plus de 50 Ko), et dit quoi
  faire. Un gros fichier que la technique génère elle-même (`config/schema.json` de Symfony) n'est pas une donnée :
  mets-le dans `.gitignore`. Il ne voit ni les petits fichiers de texte, ni les images, ni les données recopiées dans le code :
  relis toujours la liste de ce qui part. `.git/hooks/pre-push` manque (dossier relié avant, copie sur un
  autre ordinateur) : pose-le avant d'envoyer, et n'envoie rien tant que « Verrou posé » ne s'affiche pas.

  ```sh
  verrou=$(git rev-parse --git-path hooks)/pre-push
  contenu=$(MSYS_NO_PATHCONV=1 git show origin/main:.claude/hooks/pre-push 2>/dev/null || curl -fsSL https://raw.githubusercontent.com/Murgat-Ingenierie/deployer/main/plateforme/pre-push) && mkdir -p "${verrou%/*}" && printf '%s\n' "$contenu" >"$verrou" && chmod +x "$verrou" && echo "Verrou posé"
  ```
- Nom court, en minuscules, chiffres et tirets : il devient l'adresse de l'app,
  `https://<nom>.apps.charlesmurgat.com`.
- Tout arrive par des PR vers `main`, dès la première version : la fusion de la première PR met l'app
  en ligne toute seule. Avec la clé du projet, tu n'ouvres pas la PR toi-même : tu pousses
  `pret/<sujet>`, et la plateforme l'ouvre et la fusionne (étape 3 ci-dessous).
- Messages de commit courts et clairs, en français.
- Pour une mise à jour d'une app déjà en ligne : **une PR par sujet**, jamais de push direct sur
  la branche principale. Fusionner une PR veut dire « c'est prêt » : le tableau de bord ne propose
  une nouvelle version que si son dernier changement est une PR fusionnée. Un commit poussé
  directement sur `main` après la dernière fusion est pris pour du travail en cours, et la mise en
  ligne attend. Partout où ce guide dit « pousser » pour une app déjà en ligne, c'est par une PR :
  1. Repartir de `main` à jour (`git switch main && git pull`) : au déploiement, la plateforme y
     ajoute parfois un commit « Préparation pour la plateforme ».
  2. Une branche par sujet : `git switch -c <sujet>`, les commits, `git push -u origin <sujet>`,
     puis, si tu as `gh`, `gh pr create --fill`. Deux sujets en même temps : deux branches, deux PR, chacune de
     son côté.
  3. Quand la personne dit que c'est prêt, et pas avant (« c'est prêt dès que tu as fini », dit d'avance, compte :
     envoie une fois tes essais réussis) : vérifier que tout est enregistré et poussé
     (`git status` : un commit resté sur le poste ne partirait pas), mettre la branche à jour
     (`git fetch origin`, `git merge origin/main`, régler les conflits), puis :
     - avec la clé du projet : `git push origin HEAD:pret/<sujet>` (minuscules sans accent, chiffres et
       tirets). La plateforme ouvre la PR (titre : première ligne du dernier commit) et la fusionne en
       quelques minutes ; la branche `pret/<sujet>` disparaît alors de GitHub. Supprime tout de suite la
       tienne si elle y est (`git push origin --delete <sujet>`). `pret/<sujet>` toujours là après
       20 minutes : règle le conflit avec `main`, ou, s'il n'y en a pas, ajoute un commit vide
       (`git commit --allow-empty`), et repousse ;
     - avec `gh` : `git push`, puis `gh pr merge <numéro> --squash --delete-branch`.
  4. Correction urgente : pareil, une petite branche partie de `main` et sa PR fusionnée tout de
     suite. Les sujets en cours, sur leurs branches, ne la bloquent pas.
  5. Des changements ont déjà été poussés directement sur `main` (le tableau dit « pas encore
     déclarée prête ») : quand la personne dit que c'est prêt, une PR fusionnée les emporte. S'il
     n'y a rien d'autre à y mettre, une branche partie de `main` avec un commit vide
     (`git commit --allow-empty -m "Prêt : <ce qui est prêt>"`), puis `git push origin HEAD:pret/<sujet>`
     (ou sa PR, et `gh pr merge <numéro> --merge --delete-branch`). Ne réécris jamais l'historique de `main`.

  Le tableau dit à la personne la phrase à te dire quand c'est prêt : « C'est prêt : fais passer
  ces changements par une PR et fusionne-la. » Elle veut dire : étape 3 (ou 5).

  La fusion suffit : la nouvelle version part en ligne toute seule, en 5 à 10 minutes (recherche
  de secrets et vérification d'abord). La personne qui gère l'app reçoit un message
  dans le chat quand c'est fait, ou si ça a échoué : le message dit alors ce qui reste en ligne et
  quoi faire (te demander de corriger, ou prévenir un administrateur). Ne fusionne donc
  jamais une PR que la personne n'a pas déclarée prête. Des changements poussés sans PR qui
  attendent depuis plus d'une heure lui sont signalés une fois dans le chat, avec la phrase à te
  dire ; la plateforme remet d'office la ligne « Mise à jour » dans le `CLAUDE.md` de l'app.

## 6. Dire à la personne ce qui reste à faire

1. **Mettre en ligne** : une app créée par « Nouveau projet » (partie 5) part en ligne toute seule à la
   fusion de sa première PR : dis à la personne « 10 à 20 minutes ». Elle la gère, et elle est seule à
   pouvoir l'ouvrir au début : elle charge ses données, vérifie les totaux, puis choisit qui d'autre y a
   accès (page de l'app, « Gérer »). Elle est prévenue dans le chat. En cas d'échec, corrige par une
   nouvelle PR ; la raison se lit sans compte GitHub, sous
   `https://api.github.com/repos/Murgat-Ingenierie/deployer` : `/actions/runs?per_page=20` (le passage
   « Déployer claude-murgat/<nom> »), `/actions/runs/<id>/jobs`, puis `/check-runs/<id du job>/annotations`.
   Étape « Claude examine l'app » : le Claude expert de la plateforme dit ce qui empêche l'app d'y tourner.
   Corrige ce point ; si tu sais qu'il n'en est pas un, explique pourquoi dans `remarques` (`deploy.json`), qu'il lit.
   Pour un dépôt créé autrement, le premier déploiement se lance dans le tableau de bord,
   https://tableau.apps.charlesmurgat.com/#/deployer, par la personne, connectée avec son compte
   Keycloak (tout compte peut déployer une nouvelle app d'un dépôt `claude-murgat/…`) : elle gère
   ensuite l'app (mises à jour, qui peut l'ouvrir, pause, suppression, réglages). Une app déjà en
   ligne se redéploie toute seule à la fusion d'une PR (partie 5) ; le bouton « Mettre en ligne la
   nouvelle version » de sa page du tableau ne sert qu'à relancer telle quelle une version que
   seule une panne passagère a arrêtée. Le compte `claude-murgat` n'a que la lecture sur
   `Murgat-Ingenierie/deployer` (l'écriture y donnerait la main sur le serveur) : il ne lance rien.
   Un compte GitHub administrateur peut aussi le lancer :
   `gh workflow run deployer.yml -R Murgat-Ingenierie/deployer -f depot=claude-murgat/<nom>`
   (pour une app déjà en ligne, il refuse sans `-f commit=<sha>`, le SHA complet du dernier commit
   de sa branche principale : celui-ci part alors sans vérifier qu'il vient d'une PR),
   puis le suivre (`gh run list -R Murgat-Ingenierie/deployer --workflow deployer.yml`,
   `gh run watch <id> -R Murgat-Ingenierie/deployer`) ; son résumé dit la base repérée
   et l'erreur exacte en cas d'échec (l'app n'a alors pas de gestionnaire : un
   administrateur du tableau le désigne). L'app s'ouvre après connexion Keycloak, pour tous les
   comptes ou ceux que choisit, dans le tableau, la personne qui la gère. L'app est en ligne en
   5 à 10 minutes, avec sa base créée par `base_initiale`, sans données réelles.
2. **Renseigner les réglages**, s'il y en a (rien pour Keycloak : connexion, rôles et annuaire
   sont fournis) : la personne qui gère l'app (ou un administrateur du tableau de bord) colle les
   valeurs dans la page de l'app, section « Clés et réglages » :
   https://tableau.apps.charlesmurgat.com/#/apps/<nom>. Donne-lui la liste exacte (nom, à quoi ça
   sert, où l'obtenir). Les valeurs restent sur le serveur : elles ne vont jamais sur GitHub.
3. **Charger ses données**, s'il y en a, une fois l'app en ligne : dis-lui où est le fichier que tu as
   préparé, hors du dossier de l'app, et de le charger depuis la page de l'app, « Charger une base »
   (partie 3). Même chose pour les remplacer plus tard.
4. **Mettre à jour** plus tard : une branche et une PR par sujet, fusionnée quand elle dit que
   c'est prêt (partie 5). La fusion met en ligne toute seule, 5 à 10 minutes plus tard, et la
   personne qui gère l'app en reçoit la confirmation dans le chat. Dis-le-lui : « c'est prêt » veut
   dire « fusionne la PR », donc « mets en ligne ». Un commit poussé directement sur `main` ne part
   pas : il attend la fusion d'une PR.
