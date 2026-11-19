# deployer

Plateforme de mise en production des petites apps générées avec Claude.
Stratégie : [document partagé](https://claude.ai/artifact/5SdrWhAVJyC9ZmNaBusmxC).

## Déployer une app

1. L'app est dans un dépôt GitHub, par exemple `claude-murgat/heure-beaufort`.
2. Ouvrir [Actions → Déployer une app](https://github.com/Murgat-Ingenierie/deployer/actions/workflows/deployer.yml),
   cliquer **Run workflow**, saisir le nom du dépôt, choisir l'accès, valider :
   - `keycloak` (par défaut) : `https://<nom du dépôt>.apps.charlesmurgat.com`, pour les salariés
     après connexion, depuis Internet sans VPN ;
   - `public` : `https://<nom du dépôt>.public.charlesmurgat.com`, pour tout Internet sans connexion,
     sur un domaine à part pour que le cookie Keycloak des salariés ne lui soit jamais envoyé
     (ouvert quand `DOMAINE_PUBLIC` est renseigné dans `plateforme/config.env`).
3. Le code est d'abord passé à gitleaks (un secret écrit dans le code bloque le déploiement).
   Claude prépare ensuite l'app, `verifier.sh` la teste, la VM la construit et la publie, et le
   résumé de l'exécution donne l'adresse. Une app publique, ou qui touche des données personnelles,
   attend qu'un référent fusionne sa branche `revue/<nom>`.

Toutes les technos qui tournent dans un conteneur Linux passent : site statique (servi par nginx),
Node, Python… Les WebSockets passent par le port de l'app. Toutes les réponses reçoivent des
en-têtes de sécurité (HTTPS imposé, pas d'intégration dans un site tiers).

Claude Haiku 5.5 prépare l'app (environ 0,005 $ par app d'essai) ; Claude Sonnet 5.5 reprend
seulement si le vérificateur échoue encore. Après une modification de l'app, relancer le même bouton.

Secrets du dépôt (Settings → Secrets and variables → Actions) : `ANTHROPIC_API_KEY` (clé avec
plafond de dépense) et `APPS_TOKEN` (jeton du compte qui héberge les apps, contenu en lecture et
écriture). Pour les dépôts privés, la VM lit le code avec `/etc/deployer/secrets/github-lecture.token`
(jeton en lecture seule).

## Tableau de bord

https://tableau.apps.charlesmurgat.com (salariés connectés) : chaque app avec sa santé (`/healthz`),
sa techno, sa consommation (CPU, mémoire, données), son accès, son propriétaire et son code ; l'état
de la plateforme et les derniers événements de publication. L'état est relevé chaque minute par
`plateforme/etat.py` (minuteur `deployer-etat`). Le tableau s'installe comme une application
(PWA) : « Installer » dans la barre d'adresse sur ordinateur, « Ajouter à l'écran d'accueil » sur
téléphone ; hors connexion, il affiche le dernier état connu.

Les administrateurs du tableau peuvent désactiver, réactiver ou supprimer une app : le tableau lance
le workflow [Gérer une app](https://github.com/Murgat-Ingenierie/deployer/actions/workflows/gerer.yml)
(aussi utilisable à la main), qui modifie le catalogue ; la VM applique en 5 minutes au plus et garde
les données. Réglages dans `/etc/deployer/secrets/tableau.env` sur la VM : `ADMINS` (e-mails Keycloak,
séparés par des espaces) et `GITHUB_TOKEN` (jeton fine-grained limité à ce dépôt, Actions en écriture).

## Contenu

- `CONSIGNE.md` : la consigne donnée à Claude pour préparer une app.
- `preparer.sh <dossier>` : lance Claude sur une app avec cette consigne, sans interaction.
- `verifier.sh <dossier>` : construit l'app et la lance avec les contraintes du serveur.
- `catalogue/<app>.json` : une fiche par app publiée.
- `plateforme/` : ce qui tourne sur la VM (Traefik, oauth2-proxy, script de publication, pare-feu).
- `essais/` : apps d'essai et script de test de la consigne.

Sur la VM (172.16.1.213), `/srv/deployer` est un clone de ce dépôt : `plateforme/synchro.sh`
fait `git pull` toutes les 5 minutes et applique le catalogue. Après une modification de
`plateforme/` : `sudo bash /srv/deployer/plateforme/installer.sh`. Les secrets ne sont jamais
dans ce dépôt : ils sont dans `/etc/deployer/secrets` sur la VM.
