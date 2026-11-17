# deployer

Plateforme de mise en production des petites apps générées avec Claude.
Stratégie : [document partagé](https://claude.ai/artifact/5SdrWhAVJyC9ZmNaBusmxC).

- `CONSIGNE.md` : la consigne donnée à Claude pour préparer une app.
- `verifier.sh <dossier>` : construit l'app et la lance avec les contraintes du serveur.
- `catalogue/<app>.json` : une fiche par app publiée.
- `plateforme/` : ce qui tourne sur la VM (Traefik, oauth2-proxy, script de publication, pare-feu).
- `essais/` : apps d'essai et script de test de la consigne.

Sur la VM (172.16.1.213), `/srv/deployer` est un clone de ce dépôt : `plateforme/synchro.sh`
fait `git pull` toutes les 5 minutes et applique le catalogue. Après une modification de
`plateforme/` : `sudo bash /srv/deployer/plateforme/installer.sh`. Les secrets ne sont jamais
dans ce dépôt : ils sont dans `/etc/deployer/secrets` sur la VM.
