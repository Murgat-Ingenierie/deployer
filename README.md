# deployer

Plateforme de mise en production des petites apps générées avec Claude.
Stratégie : [document partagé](https://claude.ai/artifact/5SdrWhAVJyC9ZmNaBusmxC).

## Déployer une app

1. L'app est dans un dépôt GitHub, par exemple `claude-murgat/heure-beaufort`.
2. Ouvrir [Actions → Déployer une app](https://github.com/Murgat-Ingenierie/deployer/actions/workflows/deployer.yml),
   cliquer **Run workflow**, saisir le nom du dépôt, valider.
3. Claude prépare l'app, `verifier.sh` la teste, la VM la construit et la publie. Le résumé de
   l'exécution donne l'adresse : `https://<nom du dépôt>.apps.charlesmurgat.com`, derrière Keycloak.
   Une app qui touche des données personnelles attend qu'un référent fusionne sa branche `revue/<nom>`.

Après une modification de l'app, relancer le même bouton.

Secrets du dépôt (Settings → Secrets and variables → Actions) : `ANTHROPIC_API_KEY` (clé avec
plafond de dépense) et `APPS_TOKEN` (jeton du compte qui héberge les apps, contenu en lecture et
écriture). Pour les dépôts privés, la VM lit le code avec `/etc/deployer/secrets/github-lecture.token`
(jeton en lecture seule).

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
