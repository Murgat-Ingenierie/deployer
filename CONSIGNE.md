# Consigne : préparer une app pour la plateforme

Tu es le Claude de la personne qui fait l'app. Avec la première version, écris dans son dépôt ce qu'il faut pour qu'elle s'installe et démarre sur notre plateforme ; ensuite, tiens-le à jour dans la PR de chaque changement (nouveau réglage, base, dépendance, façon de démarrer). Ne compte pas sur la plateforme pour l'écrire : elle vérifie, puis met en ligne. Son Claude n'examine que les nouvelles apps et celles qui ne passent pas la vérification ; s'il corrige, ses changements arrivent sur `main` (commit « Préparation pour la plateforme »). Rien de tout cela ne change ce que fait l'app.

## Ce que la plateforme impose

Chaque app est lancée exactement ainsi :

- un conteneur construit depuis le `Dockerfile` à la racine du dépôt ;
- un utilisateur non root : l'image déclare `USER` avec un UID numérique non nul ;
- un système de fichiers en lecture seule : seuls `/tmp` (temporaire, 64 Mo) et `/data` (persistant, s'il est déclaré) sont inscriptibles ;
- aucune capacité Linux, 1 CPU, et 512 Mo de mémoire sauf si `deploy.json` en demande plus (`memoire`) ;
- l'app écoute en HTTP sur le port 8080, et la variable `PORT` vaut 8080 ; les WebSockets passent par ce même port ;
- la variable `APP_URL` vaut l'adresse publique de l'app (https) ; comme `PORT`, la plateforme la fournit : ne la déclare pas ;
- `GET /healthz` répond 200 quand l'app est prête ;
- l'app joint Internet, mais aucune machine du réseau du bureau (ni le serveur lui-même) : une machine du bureau dont elle a besoin (une passerelle, par exemple) n'est ouverte qu'à cette app, par un administrateur, et l'app perd alors Internet sauf les ports qu'il rouvre ; signale-la à la personne, avec les services Internet que l'app appelle ;
- aucun serveur de base de données dans l'image : la plateforme les fait tourner à côté de l'app (champ `base`), et le vérificateur refuse une image qui en embarque un.

HTTPS, nom de domaine, connexion des utilisateurs et routage sont gérés par la plateforme. N'ajoute ni certificat, ni écran de connexion, ni étiquette `traefik`.

La personne est déjà connectée par Keycloak quand elle atteint l'app. Chaque requête porte ces en-têtes, posés par la plateforme et impossibles à imiter :

- `X-Auth-Request-Email` : son e-mail ;
- `X-Auth-Request-Groups` : ses rôles Keycloak, `role:<rôle>` pour un rôle du realm et `role:<client>:<rôle>` pour un rôle de client (ex. `role:compta`). L'en-tête peut être répété ou réunir plusieurs valeurs séparées par des virgules : lis toutes ses valeurs et découpe-les sur les virgules. Ces rôles servent à une app qui en vérifie déjà ; sinon, une partie réservée l'est par une liste d'e-mails dans l'app.

Dans le navigateur, `fetch('/oauth2/userinfo')` renvoie `{"email": …, "groups": […]}` pour la même personne. Un lien vers `/oauth2/sign_out` la déconnecte de la plateforme et de Keycloak.

Une app qui lit les comptes Keycloak (API d'administration) utilise exactement les variables `KEYCLOAK_URL`, `KEYCLOAK_REALM`, `KEYCLOAK_CLIENT_ID` et `KEYCLOAK_CLIENT_SECRET`, déclarées avec la description « fourni par la plateforme » : la plateforme les remplit avec un compte de service en lecture seule, une fois qu'un administrateur a ajouté l'app à `ANNUAIRE_APPS` (`plateforme/config.env`) : dis-le à la personne.

## Ce que tu produis

1. **`Dockerfile`** : image officielle avec une version précise (jamais `latest`), plusieurs étapes si utile, aucune dépendance de développement dans l'image finale, aucun secret. Toute technique web convient (PHP, Python, Node, Ruby, Go, Java…), lancée par un serveur de production, jamais par celui de développement (`php -S`, `flask run`, `npm run dev`…). Bibliothèques aux versions fixées (fichier de verrou, ou versions exactes dans `requirements.txt`). Pour une petite app Python sans dépendance :

   ```dockerfile
   FROM python:3.13.1-slim
   WORKDIR /app
   COPY main.py .
   ENV PYTHONUNBUFFERED=1 DATA_DIR=/data
   RUN mkdir /data && chown 1000:1000 /data
   USER 1000
   EXPOSE 8080
   CMD ["python3", "main.py"]
   ```

   Next.js : `output: 'standalone'` dans `next.config.ts`, `ENV HOSTNAME=0.0.0.0`, et l'image finale reçoit `.next/standalone`, `.next/static`, `public` et les migrations.

   PHP (Symfony, Laravel…) : image `dunglas/frankenphp`, extensions par `install-php-extensions`, `RUN setcap -r /usr/local/bin/frankenphp` (sinon il ne démarre pas ici), `ENV SERVER_NAME=:8080 XDG_CONFIG_HOME=/tmp XDG_DATA_HOME=/tmp`. Le cache va dans `/tmp`, refait à chaque démarrage, avant les migrations. Symfony veut un fichier `.env` dans l'image, même vide.

2. **`.dockerignore`** : exclut au moins `.git`, les dépendances installées localement, les bases de données et les fichiers de données.
3. **`deploy.json`**, exactement de cette forme (JSON valide, sans commentaire). S'il existe déjà, complète-le en gardant ses valeurs, notamment `memoire` :

   ```json
   {
     "nom": "suivi-conges",
     "donnees": true,
     "memoire": 512,
     "base": "sqlite:conges.db",
     "base_initiale": [],
     "variables": [
       {"nom": "SMTP_PASSWORD", "secret": true, "obligatoire": true, "description": "envoi des e-mails de confirmation"}
     ],
     "donnees_personnelles": true,
     "justification": "stocke le nom des salariés et leurs dates de congés",
     "sorties_reseau": ["smtp.exemple.fr"],
     "remarques": "ce qu'un relecteur doit savoir"
   }
   ```

   - `nom` : le nom du dépôt, ramené aux minuscules, chiffres et tirets (il donne l'adresse de l'app).
   - `donnees` : `true` si l'app écrit des données à garder ; elles vont alors dans `/data`.
   - `variables` : toutes les variables d'environnement que l'app lit, `[]` s'il n'y en a pas ; sauf celles que la plateforme fournit (`PORT`, `APP_URL`, connexion à la base) et celles que ton `Dockerfile` fixe (`DATA_DIR`…). Une variable non déclarée ne peut pas être renseignée. Une clé que la technique veut seulement aléatoire (`APP_SECRET` de Symfony, `APP_KEY` de Laravel, `SECRET_KEY_BASE` de Rails, `SECRET_KEY` de Django…) ne se demande à personne : ne la déclare pas, sauf si l'app est déjà en ligne avec ; au premier démarrage, l'app la crée dans `/data` (`donnees` : `true`), puis elle la relit à chaque lancement. `obligatoire` : l'app ne sert à rien sans elle ; la vérification lui donne une valeur d'essai, l'app doit donc démarrer avec une valeur fausse. La `description` dit à quoi sert la valeur et où l'obtenir (« clé de l'API OpenWeatherMap, compte gratuit sur openweathermap.org ») : la personne qui gère l'app la colle elle-même dans le tableau de bord, jamais dans une conversation.
   - `donnees_personnelles` : `true` si l'app stocke ou affiche des informations sur des personnes (noms, e-mails, RH, clients…), `justification` dit lesquelles (vide sinon). Dans le doute, `true`.
   - `sorties_reseau` : les services externes que l'app appelle, `[]` sinon.
   - `base` : les bases de données de l'app, ou `null` : un moteur (`"postgres"`) ou une liste (`["mysql", "redis"]`) parmi `mariadb`, `mysql`, `postgres`, `mongodb`, `redis`, `couchdb`, et `"sqlite:<chemin dans /data>"` pour un fichier SQLite (`donnees` à `true`). Repère-les dans le code (une mention isolée, dans une documentation par exemple, ne suffit pas) : pilote ou ORM (mysql2, PDO MySQL, pymysql, SQLAlchemy `mysql+` → `mysql`, ou `mariadb` si l'app vise MariaDB ; pg, psycopg, Prisma `postgresql` → `postgres` ; mongoose, pymongo → `mongodb` ; redis, ioredis → `redis` ; nano → `couchdb` ; sqlite3, better-sqlite3 → `sqlite:`), `docker-compose.yml`, `.env.example`. La plateforme fait tourner chaque serveur à côté de l'app (nom d'hôte : le moteur ; la base porte le nom de l'app, tirets changés en `_`) et donne à l'app les variables de connexion usuelles, à ne pas déclarer dans `variables` : pour la base SQL `DATABASE_URL`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` (aussi `DB_PASS`, `DB_USERNAME`, `DB_DATABASE`, et `MYSQL_*` ou `PGHOST`, `PGUSER`…), puis `MONGODB_URI`, `REDIS_URL`, `COUCHDB_URL`. L'utilisateur a tous les droits sur son serveur : l'app peut créer d'autres bases.
     - **L'app lance elle-même un serveur de base** (installé dans son image, démarré par son script, ou service d'un `docker-compose.yml`) : remplace-le par celui de la plateforme, sans attendre qu'on te le demande. Déclare-le dans `base`, retire le serveur de l'image et du démarrage, et fais lire à l'app les variables ci-dessus (souvent l'app lit déjà `DB_HOST`… : vérifie seulement leurs noms). Les fichiers qu'il chargeait dans la base (schéma, listes de référence) vont dans `base_initiale`, jamais de données réelles ; ce qu'il y faisait autrement (requêtes écrites dans le script, autre base nommée par un réglage…), l'app le fait elle-même au démarrage, seulement si c'est absent (`CREATE DATABASE IF NOT EXISTS`…), avec l'utilisateur fourni ; les utilisateurs et mots de passe qu'il créait disparaissent.
     - **L'app se connecte à une base qui existe déjà ailleurs** (adresse donnée par un réglage pointant vers un serveur de l'entreprise, comme `AQ_DB_HOST` ou `COUCHDB_URL` vers une machine existante) : ne déclare rien pour elle, ses données sont là-bas.
     - Au premier lancement la base est vide, sauf ce que charge `base_initiale` : l'app crée ce qui manque encore (tables, collections) si besoin. Les données réelles ne vont jamais dans le dépôt : la personne qui gère l'app les charge une fois l'app en ligne, depuis le tableau (bouton « Charger une base »).
   - `base_initiale` : la structure de la base et ses listes de référence, sans aucune donnée réelle de l'entreprise, `[]` sinon : la liste ordonnée des fichiers du dépôt qui les créent, chargés une seule fois, quand la base est créée sur la plateforme (et d'abord dans les serveurs jetables de la vérification, qui s'arrête sur l'erreur exacte). Ce sont les fichiers que le projet chargeait lui-même : contenu d'un dossier monté dans `/docker-entrypoint-initdb.d` par un `docker-compose.yml` (dans l'ordre alphabétique, comme l'image officielle), fichiers qu'un script envoie à la base (`mysql … < schema.sql`, `psql -f …`). Extensions : `.sql` ou `.sql.gz` (MariaDB, MySQL ou PostgreSQL), `.dump` (pg_dump -Fc), `.archive` (mongodump), `.db`, `.sqlite`, `.sqlite3` (posé à l'emplacement de la base SQLite s'il n'y en a pas encore). Un export déjà listé (app d'avant cette règle ; en morceaux `.00`, `.01`…, sous son nom entier) : laisse-le tel quel, l'app en dépend. Pas les migrations que l'app applique elle-même, pas un script `.sh`, et n'ajoute aucun fichier de données au dépôt. `recharger_base` (valeur qui, changée, fait recharger `base_initiale` dans la base en service) appartient à la personne : ne le crée pas, ne le change pas, garde-le s'il existe.
   - `memoire` : la mémoire maximale de l'app, en Mo. 512 sauf besoin réel (Java, traitement d'images ou de gros fichiers, modèle chargé en mémoire…), 4096 au plus ; dis pourquoi dans `remarques`. Le serveur a 8 Go pour toutes les apps.
4. **Les modifications minimales du code** : écouter sur `PORT` (8080 par défaut), ajouter `/healthz`, écrire les données dans `DATA_DIR` (défaut `/data`), lire les secrets dans des variables d'environnement, désactiver tout mode debug. Une clé ou un mot de passe écrit en dur dans le code passe dans une variable d'environnement, déclarée dans `variables`. Si l'app a sa propre connexion (OIDC, Keycloak, page de login…), garde-la mais fais-lui accepter l'en-tête : quand `X-Auth-Request-Email` est présent, la personne est connectée avec cet e-mail et les rôles de `X-Auth-Request-Groups` (une vérification de rôle porte sur eux), sans redirection ni appel à Keycloak, et son bouton de déconnexion mène à `/oauth2/sign_out` ; sans l'en-tête, rien ne change. Une connexion faite dans le navigateur (keycloak-js, oidc-client…) se retire : l'identité vient de `/oauth2/userinfo`. Les variables propres à cette connexion (client OIDC, adresse de redirection…) deviennent facultatives, avec la description « inutile derrière la plateforme ».
5. **La documentation du dépôt**, en français et courte, sans rien inventer :
   - `README.md` : s'il manque ou ne dit pas à quoi sert l'app, écris-le (à quoi elle sert, pour qui, comment s'en servir, réglages à renseigner) ; s'il existe, ajoute seulement ce qui manque. Si l'app se sert de l'identité de la personne, une section « Connexion » dit que la plateforme s'en charge (en-têtes `X-Auth-Request-Email` et `X-Auth-Request-Groups`, `/oauth2/userinfo`, déconnexion par `/oauth2/sign_out`) et qu'il ne faut pas ajouter de connexion Keycloak dans l'app. Si l'app a une base (`base`), une section « Base de données » le dit pour son moteur, en quelques lignes, par exemple :

     ```markdown
     ## Base de données

     Le serveur MariaDB est fourni par la plateforme : ne l'installe pas dans l'app (ni dans le Dockerfile, ni au démarrage, ni dans un docker-compose).
     - L'app s'y connecte avec `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` et `DB_PASSWORD`, fournies par la plateforme (base `nemo`).
     - À sa création, la base reçoit les fichiers de `base_initiale` (deploy.json), une seule fois ; ensuite l'app la fait évoluer elle-même.
     - Données existantes : un export (`mysqldump --single-transaction nemo | gzip > export.sql.gz`), chargé par la personne qui gère l'app (ou un administrateur) depuis https://tableau.apps.charlesmurgat.com/#/apps/nemo (bouton « Charger une base ») ; jamais dans le dépôt.
     - Détails : partie 3 de `GUIDE-CLAUDE.md`, dépôt `Murgat-Ingenierie/deployer`.
     ```
   - `CLAUDE.md` (lu d'office par le Claude de la personne qui reprendra l'app) : crée-le s'il manque ; s'il existe, ajoute seulement cette section si elle n'y est pas, adaptée à l'app (la ligne sur la base seulement si elle en a une), et corrige ce qui la contredit (une base décrite comme lancée dans le conteneur, une connexion à coder, une mise à jour par push direct sur `main`…). Si la section y est déjà, remplace sa ligne « Mise à jour » par celle ci-dessous, telle quelle :

     ```markdown
     ## Plateforme Charles Murgat

     Cette app est mise en ligne par la plateforme du dépôt `Murgat-Ingenierie/deployer` : avant d'écrire du code, lis son `GUIDE-CLAUDE.md` (« Ton rôle » dit comment construire l'app ; ne modifie pas ce dépôt-là).
     - Connexion : fournie par la plateforme (en-têtes `X-Auth-Request-Email` et `X-Auth-Request-Groups`) ; ne code aucune connexion et ne crée rien dans Keycloak (ni client, ni rôle) : les personnes à qui une partie de l'app est réservée sont listées par e-mail dans l'app.
     - Base de données : MariaDB fournie par la plateforme (variables `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`) ; n'installe aucun serveur de base dans l'app. Les fichiers de départ de la base sont listés dans `base_initiale` (deploy.json) et chargés à sa création ; les données réelles passent par le tableau de bord (README, « Base de données »), jamais par le dépôt ni par une commande sur le serveur.
     - Mise à jour : une branche et une PR par sujet, sans aucune donnée réelle de l'entreprise (base, export, Excel, CSV, PDF…, ni valeurs recopiées dans le code), même si la personne dit « pousse tout » : les données sont dans la base, jamais dans le code, et se chargent par le tableau de bord (`GUIDE-CLAUDE.md`, « Ton rôle » et partie 3). Jamais de push direct sur `main` (repartir de `main` à jour, la plateforme y ajoute parfois un commit). Quand la personne dit que c'est prêt, fusionne la PR (`gh pr merge --squash --delete-branch`) ; sans `gh`, avec la clé du projet : `git push origin HEAD:pret/<sujet>`, et la plateforme ouvre la PR et la fusionne ; correction urgente : pareil, tout de suite. Un changement de réglage (variable d'environnement), de base, de dépendance ou de démarrage met aussi à jour `deploy.json` et le `Dockerfile`, dans la même PR, selon `CONSIGNE.md` du dépôt `Murgat-Ingenierie/deployer` : la plateforme ne les écrit pas. La fusion d'une PR met l'app en ligne toute seule (avec ce qui aurait été poussé directement avant elle), et la personne qui gère l'app en est prévenue dans le chat : ne fusionne jamais une PR que la personne n'a pas déclarée prête. Détails : partie 5 de `GUIDE-CLAUDE.md`.
     ```
   - `.env.example` : une ligne `NOM=` par variable de `variables`, sans valeur, précédée d'un commentaire qui reprend sa description (pas de fichier si `variables` est vide) ;
   - `.gitignore` : ajoute `.env`, les dépendances installées localement et les données (`data/`, `*.db`, `*.xlsx`, `*.docx`, exports, PDF…) s'ils n'y sont pas ; jamais `*.doc*`, qui écarterait aussi `.dockerignore`.
   Ne recopie jamais une vraie valeur trouvée dans un fichier `.env` : seulement le nom de la variable.

## Comment tu vérifies

À chaque mise en ligne, la plateforme construit l'image et la lance avec les contraintes ci-dessus (et les serveurs de base déclarés, vides), puis vérifie l'absence de serveur de base dans l'image, `/healthz`, `/` (aussi avec les en-têtes d'identité de la plateforme : aucun renvoi vers une connexion), l'absence de connexion Keycloak dans le navigateur et un redémarrage. Avant d'envoyer l'app (`GUIDE-CLAUDE.md`, partie 5), tout étant enregistré dans git :

- `git ls-files` montre `Dockerfile`, `.dockerignore` et `deploy.json`, et `deploy.json` est un JSON valide ;
- si l'ordinateur a de quoi la lancer, l'app, avec `PORT=8080` et `DATA_DIR` vers un dossier temporaire, répond 200 sur `/healthz`, et s'ouvre sur `/` avec un en-tête `X-Auth-Request-Email` d'essai ;
- si Docker est déjà installé, clone `https://github.com/Murgat-Ingenierie/deployer.git` dans un dossier temporaire et lance son `verifier.sh <dossier de l'app>` jusqu'à `OK` (il affiche sinon `ECHEC : raison`, et les journaux). N'installe ni Docker ni langage sans l'accord de la personne : la plateforme fait ce contrôle.

En cas d'échec, l'ancienne version reste en ligne, et la raison se lit sans compte GitHub (`GUIDE-CLAUDE.md`, partie 6).

## Interdits

- Changer les fonctionnalités de l'app, sauf l'écran pour saisir et corriger des données sorties du code, ou ajouter des dépendances inutiles.
- Écrire un secret, un mot de passe ou une clé dans un fichier.
- Mettre dans le dépôt une donnée réelle de l'entreprise (base, export, Excel, CSV, PDF, pièce jointe, copie d'écran), même recopiée dans le code, même si la personne dit « pousse tout » : seulement des données d'essai inventées.
- Modifier un fichier hors du dossier de l'app (la base à charger s'y crée, sans toucher aux originaux).
- Si l'app n'est pas une app web capable de tourner dans un conteneur Linux (app mobile, de bureau, besoin d'un GPU…), ne produis rien et explique pourquoi.

## Ce que tu dis à la personne

En français et court : les réglages à renseigner (nom, à quoi ça sert, où l'obtenir), si l'app garde des données personnelles, et ce qu'un administrateur doit faire, s'il y a quelque chose.
