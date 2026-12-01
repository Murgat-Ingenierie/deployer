---
name: publier-app
description: Faire et mettre en ligne une app web pour l'équipe Charles Murgat — connexion Keycloak fournie par la plateforme (n'en coder aucune), dépôt GitHub privé dans claude-murgat, documenté, sans aucun secret, puis bouton « Déployer ». À utiliser dès que la personne crée, modifie, publie, met en ligne ou partage une app pour l'équipe.
---

# Publier une app sur la plateforme Charles Murgat

Consigne pour Claude, quand une personne de l'équipe veut mettre en ligne une app faite avec toi.
Elle n'est peut-être pas développeuse : fais le maximum toi-même, explique simplement ce qui reste
à faire, et ne lui demande jamais de taper une commande que tu peux lancer.

## 1. Vérifier l'app

- C'est une app web qui tourne en local : site statique, Node, Python… Une app mobile ou de
  bureau ne peut pas être publiée ici : dis-le.
- Toute clé d'API, tout mot de passe ou jeton passe par une variable d'environnement
  (`process.env.NOM`, `os.environ["NOM"]`), jamais en dur dans le code. Corrige le code si besoin.
- Si l'app garde des données (fichiers, base SQLite…), elle les écrit dans un dossier donné par
  la variable `DATA_DIR`.
- Connexion des utilisateurs : voir la partie suivante, elle est fournie par la plateforme.

## 2. Connexion, rôles et déconnexion : fournis par la plateforme

Les salariés sont connectés par Keycloak avant même d'atteindre l'app. **Ne code aucune
connexion** : ni bibliothèque OIDC ou Keycloak (keycloak-js, openid-client, passport, authlib…),
ni page de login, ni client à créer dans Keycloak, ni adresse de redirection, ni `APP_URL` à
régler (la plateforme la fournit). Si l'app en a déjà une, fais-lui accepter ce qui suit.

- Côté serveur, chaque requête porte :
  - `X-Auth-Request-Email` : l'e-mail de la personne ;
  - `X-Auth-Request-Groups` : ses rôles Keycloak, `role:<rôle>` pour un rôle du realm et
    `role:<client>:<rôle>` pour un rôle d'un client ; l'en-tête peut être répété ou réunir
    plusieurs valeurs séparées par des virgules.
- Dans le navigateur (app sans serveur) : `fetch('/oauth2/userinfo')` renvoie
  `{"email": …, "groups": […]}`. Les rôles n'y servent qu'à l'affichage : ce qui doit rester
  réservé se vérifie côté serveur.
- Déconnexion : un lien vers `/oauth2/sign_out` (ferme la session de la plateforme et de Keycloak).
- En local, et pour une app publique ou réservée au bureau et au VPN, rien de tout cela n'existe : la personne est traitée comme
  non connectée. Pour essayer en local : `curl -H 'X-Auth-Request-Email: moi@exemple.fr' …`.
- Le README de l'app le dit dans une section « Connexion », pour qu'une prochaine modification
  ne recode pas de connexion.

Node (Express) :

```js
const email = req.get('X-Auth-Request-Email');  // undefined : personne non connectée
const roles = (req.get('X-Auth-Request-Groups') || '').split(',').map(r => r.trim()).filter(Boolean);
if (!roles.includes('role:responsable')) return res.status(403).send('Réservé aux responsables');
```

Python (Flask) :

```python
email = request.headers.get("X-Auth-Request-Email")
roles = [r.strip() for v in request.headers.getlist("X-Auth-Request-Groups") for r in v.split(",") if r.strip()]
```

Liste des comptes Keycloak (annuaire), pour une app qui en a besoin : variables `KEYCLOAK_URL`,
`KEYCLOAK_REALM`, `KEYCLOAK_CLIENT_ID` et `KEYCLOAK_CLIENT_SECRET`, fournies par la plateforme
(compte de service en lecture seule de l'API d'administration de Keycloak).

Le déploiement refuse une app qui renvoie encore vers sa propre connexion, ou qui embarque une
connexion Keycloak dans le navigateur.

## 3. Préparer le dépôt

- `README.md`, en français : à quoi sert l'app, pour qui, comment s'en servir, et la liste de ses
  réglages (nom de la variable, à quoi elle sert, où obtenir la valeur, par exemple « compte
  gratuit sur openweathermap.org »).
- `.env.example` : une ligne `NOM=` par variable, sans valeur, avec un commentaire au-dessus.
- `.gitignore` : au moins `.env`, `node_modules/`, `__pycache__/`, les bases et fichiers de
  données locaux.
- Base de données : la plateforme fait tourner les serveurs (MariaDB, MySQL, PostgreSQL,
  MongoDB, Redis, CouchDB) à côté de l'app ; n'en installe jamais dans l'app ni dans un script de
  démarrage. L'app s'y connecte avec les variables usuelles qu'elle reçoit (`DATABASE_URL`,
  `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `MONGODB_URI`, `REDIS_URL`,
  `COUCHDB_URL`…) et crée ses tables si elles manquent : la base est vide au premier lancement.
  SQLite : un fichier dans `/data`. Au déploiement, la plateforme repère la base que l'app utilise
  et s'occupe du reste. Les données existantes (export .sql ou .sql.gz, .dump de pg_dump, archive
  de mongodump, dump.rdb, fichier .sqlite) ne vont jamais dans le dépôt : un administrateur les
  charge depuis le tableau de bord, page de l'app, bouton « Charger une base » (1000 Mo au plus).
- Pas de `Dockerfile` ni de `deploy.json` : la plateforme les écrit au déploiement. Exceptions :
  si l'app a réellement besoin de plus de 512 Mo de mémoire, crée `deploy.json` avec seulement
  ce champ, par exemple `{"memoire": 1024}` (en Mo, 2048 au plus) ; la plateforme le complète.
  Le serveur n'a que 4 Go pour toutes les apps : n'augmente la mémoire que si besoin.
- **Jamais de secret sur GitHub** : ni le fichier `.env`, ni une vraie valeur de clé dans un
  fichier ou un message de commit. Vérifie la liste des fichiers avant chaque envoi. Le
  déploiement est bloqué si un secret est trouvé dans le code, et il faut alors le changer chez
  son fournisseur, car il a fuité.

## 4. Créer le dépôt sur GitHub

- Compte `claude-murgat`, dépôt **privé**.
- Nom court, en minuscules et tirets : il devient l'adresse de l'app,
  `https://<nom>.apps.charlesmurgat.com`.
- Avec Claude Code, connecté au compte claude-murgat :
  `gh repo create claude-murgat/<nom> --private --source . --push`.
- Messages de commit courts et clairs, en français.
- Pour une mise à jour : pousser sur le même dépôt ; la plateforme redéploie d'elle-même.

## 5. Dire à la personne ce qui reste à faire

1. **Déployer** : un administrateur du tableau de bord passe par
   https://tableau.apps.charlesmurgat.com/#/deployer ; sinon, ouvrir
   https://github.com/Murgat-Ingenierie/deployer/actions/workflows/deployer.yml et cliquer
   « Run workflow ». Saisir `claude-murgat/<nom>`, choisir l'accès : `keycloak` (les salariés,
   après connexion), `reseau` (le bureau et le VPN, sans connexion) ou `public`
   (tout Internet, sans connexion). Valider. L'app est en ligne en
   5 à 10 minutes, sans rien d'autre à valider.
2. **Renseigner les réglages**, s'il y en a (rien pour Keycloak : connexion, rôles et annuaire
   sont fournis) : un administrateur du tableau de bord colle les
   valeurs dans la page de l'app, section « Clés et réglages » :
   https://tableau.apps.charlesmurgat.com/#/apps/<nom>. Donne-lui la liste exacte (nom, à quoi ça
   sert, où l'obtenir). Les valeurs restent sur le serveur : elles ne vont jamais sur GitHub.
3. **Mettre à jour** plus tard : pousser les changements sur le même dépôt, c'est tout. La
   plateforme repère le nouveau commit et redéploie l'app d'elle-même en 5 à 10 minutes.
