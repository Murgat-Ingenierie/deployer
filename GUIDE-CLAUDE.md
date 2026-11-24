---
name: publier-app
description: Mettre en ligne une app sur la plateforme Charles Murgat — dépôt GitHub privé dans claude-murgat, documenté, sans aucun secret, puis bouton « Déployer ». À utiliser dès que la personne veut publier, mettre en ligne ou partager une app qu'elle a faite.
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
- Connexion des utilisateurs : n'en code pas. Sur la plateforme, les salariés sont déjà connectés
  par Keycloak ; l'app reçoit l'e-mail de la personne dans l'en-tête HTTP `X-Auth-Request-Email`
  et ses rôles Keycloak dans `X-Auth-Request-Groups` (`role:<rôle>` ; en-tête répété ou valeurs
  séparées par des virgules). Absents en local et pour une app publique : la personne est alors
  traitée comme non connectée. Bouton de déconnexion : un lien vers `/oauth2/sign_out`. Rien à
  créer dans Keycloak.
- Si l'app lit la liste des comptes Keycloak : variables `KEYCLOAK_URL`, `KEYCLOAK_REALM`,
  `KEYCLOAK_CLIENT_ID` et `KEYCLOAK_CLIENT_SECRET`, fournies par la plateforme.

## 2. Préparer le dépôt

- `README.md`, en français : à quoi sert l'app, pour qui, comment s'en servir, et la liste de ses
  réglages (nom de la variable, à quoi elle sert, où obtenir la valeur, par exemple « compte
  gratuit sur openweathermap.org »).
- `.env.example` : une ligne `NOM=` par variable, sans valeur, avec un commentaire au-dessus.
- `.gitignore` : au moins `.env`, `node_modules/`, `__pycache__/`, les bases et fichiers de
  données locaux.
- Pas de `Dockerfile` ni de `deploy.json` : la plateforme les écrit au déploiement.
- **Jamais de secret sur GitHub** : ni le fichier `.env`, ni une vraie valeur de clé dans un
  fichier ou un message de commit. Vérifie la liste des fichiers avant chaque envoi. Le
  déploiement est bloqué si un secret est trouvé dans le code, et il faut alors le changer chez
  son fournisseur, car il a fuité.

## 3. Créer le dépôt sur GitHub

- Compte `claude-murgat`, dépôt **privé**.
- Nom court, en minuscules et tirets : il devient l'adresse de l'app,
  `https://<nom>.apps.charlesmurgat.com`.
- Avec Claude Code, connecté au compte claude-murgat :
  `gh repo create claude-murgat/<nom> --private --source . --push`.
- Messages de commit courts et clairs, en français.
- Pour une mise à jour : pousser sur le même dépôt ; la plateforme redéploie d'elle-même.

## 4. Dire à la personne ce qui reste à faire

1. **Déployer** : un administrateur du tableau de bord passe par
   https://tableau.apps.charlesmurgat.com/#/deployer ; sinon, ouvrir
   https://github.com/Murgat-Ingenierie/deployer/actions/workflows/deployer.yml et cliquer
   « Run workflow ». Saisir `claude-murgat/<nom>`, choisir l'accès : `keycloak` (les salariés,
   après connexion) ou `public` (tout Internet, sans connexion). Valider. L'app est en ligne en
   5 à 10 minutes, sans rien d'autre à valider.
2. **Renseigner les réglages**, s'il y en a : un administrateur du tableau de bord colle les
   valeurs dans la page de l'app, section « Clés et réglages » :
   https://tableau.apps.charlesmurgat.com/#/apps/<nom>. Donne-lui la liste exacte (nom, à quoi ça
   sert, où l'obtenir). Les valeurs restent sur le serveur : elles ne vont jamais sur GitHub.
3. **Mettre à jour** plus tard : pousser les changements sur le même dépôt, c'est tout. La
   plateforme repère le nouveau commit et redéploie l'app d'elle-même en 5 à 10 minutes.
