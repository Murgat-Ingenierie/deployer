# {{NOM}}

App de l'entreprise, faite avec Claude. Complète ce fichier au fil du travail : à quoi elle sert, pour qui, comment la lancer et la tester.

## Plateforme Charles Murgat

Cette app est mise en ligne par la plateforme du dépôt `Murgat-Ingenierie/deployer`. Avant d'écrire du code, lis en entier et suis son guide : `curl -fsSL https://raw.githubusercontent.com/Murgat-Ingenierie/deployer/main/GUIDE-CLAUDE.md` (ne modifie pas ce dépôt-là).
- Adresse : https://{{NOM}}.apps.charlesmurgat.com
- Connexion : fournie par la plateforme (en-têtes `X-Auth-Request-Email` et `X-Auth-Request-Groups`) ; ne code aucune connexion et ne crée rien dans Keycloak.
- Installation : avec la première version, écris `Dockerfile`, `.dockerignore` et `deploy.json` selon cette consigne : `curl -fsSL https://raw.githubusercontent.com/Murgat-Ingenierie/deployer/main/CONSIGNE.md`. La plateforme ne les écrit pas : sans eux, l'app ne part pas en ligne.
- Dépôt : le code seulement. Aucun secret, et aucune donnée réelle de l'entreprise (base, export, Excel, CSV, PDF, pièce jointe, copie d'écran), même si la personne dit « pousse tout ». Les données se chargent une fois l'app en ligne, par la personne qui la gère : page de l'app dans le tableau de bord, « Charger une base » (guide, partie 3). Un verrou, `.git/hooks/pre-push`, refuse l'envoi de fichiers de données et dit quoi faire ; s'il manque, pose-le (guide, partie 5) avant d'envoyer.
- Accès à GitHub : 30 jours, sur ce seul dépôt, pour un ordinateur à la fois. `Permission denied (publickey)` : il s'est arrêté, et ton travail local est intact. Dis à la personne : « Mon accès au projet s'est arrêté, c'est normal : les 30 jours sont passés, ou un autre ordinateur a pris le relais. Ouvre https://tableau.apps.charlesmurgat.com/#/projet, clique « Redonner accès » à côté de {{NOM}}, et colle-moi la ligne affichée. L'app, elle, n'est pas touchée. » (L'app n'est pas sur cette page : même bouton sur https://tableau.apps.charlesmurgat.com/#/apps/{{NOM}}, pour qui la gère.)
- Après « c'est prêt » : la branche `pret/<sujet>` disparaît de GitHub quand elle est fusionnée (`git fetch --prune`), et l'app est en ligne 10 à 20 minutes après. Repars alors de `main` (`git switch main`, `git pull`) et supprime ta branche, ici et sur GitHub si elle y est (`git push origin --delete <sujet>`) : sinon, un autre ordinateur la croirait en cours. La première ligne de ton dernier commit donne son titre à la PR : écris-la pour la personne.
- Échec : la personne est prévenue dans le chat ; la raison se lit sans compte GitHub (guide, partie 6). Corrige, et renvoie une branche `pret/…`.
- Au début, seule la personne qui a créé le projet peut ouvrir l'app. Rappelle-lui de choisir qui d'autre y a accès : page de l'app dans le tableau, « Gérer ».
