# deployer

Plateforme de mise en production des petites apps générées avec Claude.
Stratégie : [document partagé](https://claude.ai/artifact/5SdrWhAVJyC9ZmNaBusmxC).

> **Tu es le Claude d'une personne qui fait ou publie une app ?** Ce dépôt n'est pas son app : c'est
> la plateforme qui la met en ligne. Lis [`GUIDE-CLAUDE.md`](GUIDE-CLAUDE.md) et applique-le dans
> le dépôt de l'app (base de données : sa partie 3 ; connexion des utilisateurs : sa partie 2 ; rien
> à créer dans Keycloak, ni client ni rôle : les administrateurs d'une app se listent dans l'app).
> Installe-le aussi comme skill (Claude Code : `~/.claude/skills/publier-app/SKILL.md`, copie telle
> quelle). Ne modifie pas ce dépôt : il sert à toutes les apps ; s'il y manque quelque chose,
> dis-le à la personne, qui préviendra un administrateur.

## Nouveau projet

Dans le [tableau de bord](https://tableau.apps.charlesmurgat.com/#/projet), **Nouveau projet** (tout
compte Keycloak) : il suffit d'un nom. Trois questions facultatives (ce que fait l'app, pour qui, quelles
données) : les réponses restent dans le navigateur, puis passent à Claude par le lien ci-dessous ; jamais
par un workflow, dont le journal est public. Le workflow
[Nouveau projet](https://github.com/Murgat-Ingenierie/deployer/actions/workflows/nouveau-projet.yml) crée
le dépôt privé `claude-murgat/<nom>`, avec un `CLAUDE.md` qui dit à Claude tout ce qu'il doit savoir
(`plateforme/CLAUDE-projet.md`, le besoin y va aussi). **Toute technique web convient** (Symfony, Vue, Django, Go…) :
celle que la personne demande, ou que son Claude choisit ; une app déjà faite garde son code. La page donne
alors une ligne à coller au Claude de la personne : un lien
du tableau, `/claude/<nom>/<code>`, sans Keycloak, valable une heure et une seule fois. Claude y lit la
marche à suivre (`plateforme/tableau/relier.txt`), crée une clé sur l'ordinateur de la personne et en envoie
la moitié publique ; le workflow
[Clés](https://github.com/Murgat-Ingenierie/deployer/actions/workflows/cles.yml) la pose sur ce seul dépôt
(clé de déploiement GitHub, en écriture). Aucun secret ne passe donc par la conversation, et ce Claude n'a
besoin d'aucun compte GitHub. La clé est retirée au bout de 30 jours (même workflow, chaque nuit) : l'app
reste en ligne, mais Claude ne peut plus la modifier. Le tableau le montre à qui gère l'app (« Accès
expiré », d'après `/var/lib/deployer/relies.json`), et « Redonner accès » donne un nouveau lien. Pour une
app déployée autrement, un administrateur confirme d'abord qui la gère (« Qui la gère ») : avoir cliqué
« Déployer » n'ouvre pas le code. Une app a une seule clé : la nouvelle remplace la précédente.

Quand la personne dit « c'est prêt », Claude pousse `pret/<sujet>`, et `claude-murgat` ouvre la PR et la
fusionne (workflow [Fusionner](https://github.com/Murgat-Ingenierie/deployer/actions/workflows/fusionner.yml),
lancé par `surveiller.py`), après les contrôles pour une app du socle. La première PR fusionnée met l'app en ligne sans autre clic, sous le nom de son
dépôt : au webhook ou à la synchro (5 minutes). Qui a créé le projet en est prévenu dans le chat ; il gère
l'app, et il est seul à pouvoir l'ouvrir au début. Un dépôt fait autrement est refusé. Qui a créé quoi reste
sur la VM (`/var/lib/deployer/deployeurs.json`) ; pour rendre le nom d'un projet abandonné, y effacer son
entrée, et `acces/<nom>.json` à côté, après avoir supprimé le dépôt sur GitHub (sinon la personne suivante
reçoit l'ancien code). Essais : `python3 -I essais/nouveau_projet.py`.

**Aucune donnée réelle dans un dépôt** (base, export, Excel, CSV, PDF, pièce jointe), même si la personne dit à son
Claude « pousse tout » : le code va sur GitHub, les données se chargent par le tableau, « Charger une base ». Les
consignes le disent, et un verrou le vérifie sur l'ordinateur de la personne : `plateforme/pre-push`, crochet git que
Claude télécharge depuis la branche `main` de ce dépôt quand il relie le dossier (`relier.txt`). Il regarde tout ce que
GitHub n'a pas encore, commits d'avant compris, et refuse bases, exports, archives, classeurs, documents et textes de
plus de 50 Ko. Il ne voit pas un petit CSV, une image, des données recopiées dans le code, ni un envoi fait sans lui
(dossier relié avant, `--no-verify`, page de GitHub) : là, les consignes seules jouent (`GUIDE-CLAUDE.md`, « Ton rôle » :
Claude est le développeur de l'app, les données vont dans sa base, jamais dans son code). Essais :
`python3 -I essais/verrou_donnees.py`, que `verrou.yml` rejoue sous Windows et Linux.

**Jeton `PROJETS_TOKEN`.** Jeton fine-grained du compte `claude-murgat`, « All repositories », sans date de fin,
en écriture sur « Administration » (créer les dépôts et leurs clés), « Contents » (leur `CLAUDE.md`) et « Pull
requests » (fusionner). Il se range dans un environnement limité à `main`, pour qu'un workflow poussé sur une
autre branche ne puisse pas le lire. À faire une fois, par un administrateur du dépôt :

1. [Settings > Environments](https://github.com/Murgat-Ingenierie/deployer/settings/environments) : `projets`
   (s'il existe déjà, créé tout seul par un premier passage, il n'a aucune limite : la régler quand même).
2. Deployment branches and tags : « Selected branches and tags », règle `main`. Pas « Protected branches
   only » : sans protection de branche classique, elle laisse passer toutes les branches.
3. Ensuite seulement, « Add environment secret » : `PROJETS_TOKEN`. Jamais dans les secrets du dépôt, que
   toutes les branches lisent ; s'il y est, l'y supprimer.

Vérifier : `curl -s https://api.github.com/repos/Murgat-Ingenierie/deployer/environments/projets/deployment-branch-policies`
montre une seule règle, `main`.

Il ouvre tous les dépôts de `claude-murgat`. Peuvent s'en servir : les personnes qui écrivent dans ce
dépôt-ci (en poussant sur `main`, ou en lançant un des trois workflows à la main) et le tableau, qui les lance
sans lire le jeton. Une de ces personnes s'en va : « Regenerate token » dans les réglages de `claude-murgat`,
puis coller la nouvelle valeur ; les accès des Claude restent. Fuite soupçonnée : supprimer le jeton et en refaire un ;
GitHub retire alors toutes les clés posées avec lui, et chaque personne clique « Redonner accès ». Dans les
deux cas les apps restent en ligne. Il est séparé d'`APPS_TOKEN`, qui sert près du code des apps ; sans lui,
les trois workflows essaient avec `APPS_TOKEN` et disent quel droit manque.

## Déployer une app

1. L'app est dans un dépôt GitHub, par exemple `claude-murgat/heure-beaufort`.
2. Dans le [tableau de bord](https://tableau.apps.charlesmurgat.com/#/deployer), bouton **Déployer une app**
   (tout compte Keycloak pour une nouvelle app d'un dépôt `claude-murgat/…` ; une app déjà publiée, seulement
   son gestionnaire et les administrateurs), ou sur GitHub [Actions → Déployer une app](https://github.com/Murgat-Ingenierie/deployer/actions/workflows/deployer.yml),
   **Run workflow** : saisir le nom du dépôt, valider (une app déjà publiée y demande aussi le commit à
   mettre en ligne : le dernier commit de sa branche principale, en entier (40 caractères) ; il part alors
   sans vérifier qu'il vient d'une PR). L'app est sur
   `https://<nom du dépôt>.apps.charlesmurgat.com`, toujours derrière Keycloak (depuis Internet, sans
   VPN) : pour tous les comptes, ou ceux que choisit la personne qui la gère (voir Tableau de bord).
3. Le code est d'abord passé à gitleaks (un secret écrit dans le code bloque le déploiement).
   `verifier.sh` construit ensuite l'app et l'essaie, la VM la construit et la publie : elle est
   en ligne 5 à 10 minutes plus tard, sans demande à valider.

Chaque app a 1 CPU et 512 Mo de mémoire ; `"memoire"` dans son `deploy.json` (en Mo, 4096 au plus) lui en
donne plus. Le serveur a 8 Go pour toutes les apps (plafonds, pas réservations : une app n'occupe que
ce qu'elle utilise) : au-delà de quelques grosses apps, ajouter de la mémoire à la VM et relever ce
plafond (verifier.sh, synchro.sh).

Toutes les technos qui tournent dans un conteneur Linux passent : site statique (servi par nginx),
PHP (Symfony…), Node, Python… Les WebSockets passent par le port de l'app. Toutes les réponses reçoivent des
en-têtes de sécurité (HTTPS imposé, pas d'intégration dans un site tiers).

Le Claude de la personne écrit `Dockerfile`, `.dockerignore` et `deploy.json` avec l'app, selon `CONSIGNE.md`, avec
son abonnement habituel. **Un Claude expert de la plateforme** (`expert.sh`, sa consigne : `EXPERT.md`) examine
ensuite toute nouvelle app, et toute mise à jour que `verifier.sh` refuse. Il corrige ce qui l'empêche de tourner,
sans changer ce qu'elle fait (commit « Préparation pour la plateforme » dans le dépôt de l'app), ou arrête la mise en
ligne avec la raison précise : ce qui bloque, où, et quoi faire, dans le tableau et dans support-dev. Haiku s'en
charge (0,01 à 0,02 $ par app d'essai). Sonnet (0,07 à 0,20 $) reprend l'app telle qu'envoyée seulement si Haiku veut
la bloquer, ne répond pas ou n'arrive pas à la faire passer. Une mise à jour qui passe la vérification part sans lui :
aucun coût, et une vérification de plus (moins d'une minute). Il ne remplace aucun contrôle (gitleaks et `verifier.sh`
repassent après lui) et ne touche ni à la base ni à l'emplacement des données d'une app en ligne. **Rien ne dépend de
lui** : sans clé, sans crédit ou en panne, une app qui passe la vérification part quand même, et l'échec d'une autre
dit pourquoi il manquait. Les apps du socle ne passent pas par lui : leurs contrôles ont leur propre rapport, et la
plateforme n'y écrit rien. Essais : `python3 -I essais/expert.py`, et ses avis, avec un vrai Claude :
`essais/lancer.sh`.

Secrets du dépôt (Settings → Secrets and variables → Actions) : `APPS_TOKEN` (jeton du compte qui héberge les apps, contenu en lecture et
écriture), `JETON_SANTE` (jeton du tableau, page Réglages : « Attendre la mise en ligne » vérifie
que la nouvelle version tourne ; sans lui, seulement que l'adresse répond) et `ANTHROPIC_API_KEY` (Claude expert : clé
d'un espace de travail de la Console Claude réservé à la plateforme, avec sa limite de dépense mensuelle : elle se règle par
espace, pas par clé ; un examen est arrêté vers 2 $, 1 $ par modèle). Pour les dépôts privés, la VM lit le code avec `/etc/deployer/secrets/github-lecture.token`
(jeton fine-grained en lecture seule : « Contents » et « Pull requests », voir « Mettre à jour une
app »).

## Bases de données

Une app déclare ses bases dans `deploy.json` (`"base"` : un moteur ou une liste) et la plateforme les
fait tourner (`plateforme/base.py`) :
- `mariadb` (11.8), `mysql` (8.4), `postgres` (17), `mongodb` (8.0), `redis` (8.10), `couchdb` (3.5) :
  un serveur par moteur, conteneur `base-<nom>-<moteur>` sur le réseau de l'app (nom d'hôte : le
  moteur), non root, sans capacité, 512 Mo ; données dans `/srv/apps/<nom>/base/<moteur>` ; mot de
  passe tiré une fois (`/etc/deployer/secrets/apps/<nom>.base`). L'app reçoit les variables usuelles
  (`DATABASE_URL`, `DB_*` dont `DB_PASS`, `MYSQL_*` ou `PG*`, `MONGODB_URI`, `REDIS_URL`,
  `COUCHDB_URL`) ; la base porte le nom de l'app ;
- `sqlite:<chemin dans /data>` : un fichier dans les données de l'app.

Le Claude de l'app la déclare (`CONSIGNE.md`). Au déploiement, `plateforme/detecter_base.py` relève les indices du
projet (dépendances, `docker-compose.yml`, `Dockerfile`, scripts, adresses de connexion, fichiers
`.sql`/`.dump`/`.db` et montages `docker-entrypoint-initdb.d`) et les affiche dans le résumé du workflow,
pour comprendre un échec. Une app qui lançait son propre serveur (comme nemo) est passée sur celui de la
plateforme, et le vérificateur refuse toute image qui embarque encore `mysqld`, `mariadbd`, `postgres`, `mongod`,
`redis-server` ou `couchdb`. Une app branchée sur une base existante ailleurs garde son réglage.

**Base fournie par le projet** : `"base_initiale"` (deploy.json) liste, dans l'ordre, les fichiers
du dépôt qui créent la base (schéma, listes de référence ; jamais de données réelles, mais un export
déjà listé avant cette règle continue d'être chargé) ; Claude y reprend ce que le projet chargeait lui-même (dossier
monté dans `/docker-entrypoint-initdb.d`, script qui envoie un `.sql`…). `verifier.sh` les charge dans ses
serveurs jetables (erreur exacte avant toute mise en ligne) ; sur la VM, `synchro.sh` les garde à
la construction de l'image (`/var/lib/deployer/bases-initiales/<nom>`, `base.py garder`) et
`base.py lancer` les charge quand la base est créée (volume vide) ; en cas d'échec, la base à
peine créée est effacée et la raison part dans le chat. Un fichier en morceaux (`split -d` : `.00`,
`.01`…) se déclare sous son nom entier. Quand `"recharger_base"` change de valeur, `base_initiale` est
rechargée dans la base en service, app arrêtée pendant ce temps, une fois par valeur (dernière valeur dans
`/var/lib/deployer/bases-initiales/<nom>.recharge`). Le tableau affiche ces chargements comme les autres.

Les données réelles passent toutes par le tableau de bord, page de l'app, **Charger une base** (1000 Mo
au plus, limite du relais) : `.sql`/`.sql.gz` pour MariaDB et MySQL (un export d'une seule base va
dans celle de l'app, un export de plusieurs garde leurs noms ; bases système sautées, `DEFINER`
retirés ; MariaDB : collations `utf8mb4_0900_*` de MySQL 8 ramenées à `utf8mb4_unicode_ci`),
`.sql`/`.dump` pour PostgreSQL (propriétaires, rôles et droits de l'ancien serveur retirés), archive
de `mongodump` pour MongoDB (ramenée dans la base de l'app), `dump.rdb` pour Redis, fichier pour
SQLite (l'ancien est gardé). Envoi avec sa progression, app arrêtée pendant l'import, puis résultat ou erreur exacte.
CouchDB : pas de fichier, répliquer depuis l'ancienne base.

MongoDB (5 et plus) exige l'instruction AVX : la VM actuelle (processeur « QEMU Virtual CPU » générique)
ne l'expose pas, et la publication d'une app MongoDB échoue avec cette raison. Correctif : dans
l'hyperviseur, type de processeur de la VM sur `host`, puis redémarrage de la VM.

## Mettre à jour une app

Une PR par sujet sur le dépôt de l'app, fusionnée dans la branche principale quand c'est prêt : la
fusion met en ligne toute seule. Le serveur regarde le dépôt de chaque app à chaque synchro (toutes
les 5 minutes) et aussitôt qu'une PR y est fusionnée (webhook, ci-dessous) : `plateforme/surveiller.py`.
Une version prête part en ligne sans clic, une fois (workflow « Déployer une app », commit épinglé) ;
elle est en ligne 5 à 10 minutes plus tard, et le gestionnaire de l'app reçoit un message privé
dans le chat (compte « tableau ») quand c'est fait, si ça a échoué, ou si rien n'a abouti en 45
minutes. Le compte GitHub `claude-murgat` étant partagé, ce message est la trace de ce qui part en
ligne. Un échec avant la publication laisse l'ancienne version en ligne : le bouton « Mettre en ligne la
nouvelle version » de la page de l'app relance après une panne passagère, si elle est toujours la
dernière et prête ; sinon, le Claude de l'app corrige. Après la
publication (image construite, ou app qui ne répond pas), un administrateur regarde.
Des changements poussés sans PR (version « pas prête ») qui attendent depuis plus d'une heure sont
signalés une fois au gestionnaire, avec la phrase à dire à Claude ; `deployer.yml` pose d'office, dans
le `CLAUDE.md` de l'app, la ligne « Mise à jour : une branche et une PR par sujet »
(`plateforme/consigne_claude_md.py`). « En ligne » n'est annoncé qu'une fois la nouvelle version
répondant sur `/healthz`.
Une app en pause le reste après une mise à jour.

**« Prêt » = fusion d'une PR.** Fusionner une PR dans la branche principale veut dire « ce qui
est sur la branche principale est prêt » : une nouvelle version ne part en ligne que si son
dernier commit vient d'une PR fusionnée, et la page liste les PR fusionnées depuis la version en
ligne. Un commit poussé directement sur la branche principale après la dernière fusion (travail en
cours), ou une version que GitHub ne permet pas de vérifier, n'est pas proposé : la page dit
pourquoi, en mots simples, avec la phrase à dire à Claude. La fusion d'une PR suivante débloque
(elle emporte ce qui a été poussé avant elle), sans administrateur. Le serveur du tableau refuse
aussi (`refus_version`), et un administrateur peut forcer (« Mettre en ligne quand même »).
Plusieurs sujets à la fois : une PR chacun, on fusionne celle qui est prête. Correction urgente : une petite PR fusionnée tout de suite. Le jeton de lecture
(`/etc/deployer/secrets/github-lecture.token`) doit avoir, sur les dépôts des apps, les permissions
« Contents » et « Pull requests » en lecture seule. Le guide des apps (GUIDE-CLAUDE.md, partie 5)
dit au Claude de chaque app comment travailler ainsi.

**Webhook : la fusion, tout de suite.** Une GitHub App du compte `claude-murgat` (installée sur tous
ses dépôts, permission « Pull requests » en lecture, événement « Pull request » ; avec « Contents » en
lecture et l'événement « Push », une branche `pret/…` est prise tout de suite, sinon à la synchro) envoie chaque
événement de PR à `https://tableau.<domaine>/github`, route sans Keycloak. Le tableau vérifie la
signature (secret `GITHUB_WEBHOOK_SECRET` dans `/etc/deployer/secrets/github-webhook.env`, le même
que dans la GitHub App) ; pour une PR fusionnée dans la branche principale d'une app publiée, il
dépose une demande « verifier » que `demandes.py` applique aussitôt (`surveiller.py <nom>`). Rien
d'autre n'est cru du message : `surveiller.py` revérifie tout sur GitHub. Sans le secret, `/github`
répond 503 et seule la synchro (5 minutes) repère les fusions.

## Sortir une app sur sa propre VM

Page d'une app dans le tableau, **Sortir sur sa propre VM** (administrateurs) : la plateforme lui crée une VM sur le
nœud Proxmox `preprod` (Debian 13, 2 processeurs, 4 Go de mémoire, 32 Go de disque plus ses données) et l'y installe à
l'adresse `https://<nom>.charlesmurgat.com`. L'app reste en ligne pendant la préparation (une dizaine de minutes), puis
s'arrête une à deux minutes, le temps de copier ses données. Son ancienne adresse renvoie à la nouvelle. Si elle ne fait pas
ses preuves là-bas (`/healthz`, puis la page de connexion à l'adresse publique), elle repart sur la VM commune, où ses données
n'ont pas bougé ; la page de l'app dit pourquoi, et le même bouton reprend où il s'était arrêté.

**De `preprod` à `app`** : à la main dans Proxmox, « Migrer » sur sa VM, même allumée. Rien d'autre à changer : elle garde son
adresse ; relais, sauvegarde de nuit et tableau la retrouvent sur l'un ou l'autre nœud.

**Depuis le réseau local**, l'app s'ouvre aussi par l'adresse IP de sa VM (ligne « Machine » de sa page), toujours derrière
Keycloak : son trafic ne passe alors plus par le relais. Le navigateur y signale un certificat inconnu, aucune autorité n'en
délivrant pour une adresse privée. La connexion, elle, passe par Internet, sauf sur un poste réglé comme dans « Au bureau, sans
Internet ». Une app qui n'admet que son nom (« hôtes autorisés ») refuse cette adresse. Essai : `bash essais/adresse_locale.sh`.

Ensuite, rien ne change pour la personne qui la gère : PR fusionnée, tableau, clés, accès, « Charger une base », alertes.
Sa VM fait tourner cette même plateforme, limitée à elle par `/etc/deployer/vm.env` (`SEULE_APP`, `HOTE`) : son trafic et sa
connexion ne passent plus par la VM commune, qui ne garde que le tableau et les mises en ligne. L'app a droit à tous les
processeurs de sa VM et à sa mémoire moins 1,5 Go (jamais moins que ce que demande son `deploy.json`) : pour l'agrandir,
changer la VM dans Proxmox et la redémarrer (une base garde sa limite de 512 Mo). Code : `plateforme/vm.py` ; essais :
`python3 -I essais/vm.py`.

**À vérifier dans l'app avant de la sortir** : ce qui retient son ancienne adresse (hôtes autorisés, connexion ou webhook d'un
service extérieur ; les liens déjà envoyés restent bons grâce au renvoi) et les machines du bureau qu'elle joint, si elles
n'acceptent que l'adresse de la VM commune. Ce qu'elle garde dans le navigateur (brouillons, installation PWA) ne suit pas :
c'est lié à l'adresse.

**Installation, une fois**, depuis une copie de ce dépôt :

1. Keycloak, client `deployer-apps`, « Valid redirect URIs » : ajouter `https://auth.apps.charlesmurgat.com/vm/*` (garder
   l'existante). Chaque app sortie a ainsi sa propre adresse de retour : un code de connexion qu'elle recevrait n'ouvre
   aucune autre app.
2. Réserver la plage `VM_ADRESSES` de `plateforme/config.env` (rien d'autre dedans, ni DHCP).
3. Proxmox (compte limité au groupe « deployer », image de Debian sur `preprod`, sauvegarde chaque nuit) et relais, depuis le
   nœud `app`, que joint le VPS ; l'accès part droit à la VM commune, sans s'afficher :
   `cat plateforme/config.env plateforme/vm-dediees/noeud.sh | ssh root@172.16.1.186 bash | ssh murgat@172.16.1.213 sudo tar -C /etc/deployer/secrets -x`
4. VPS (certificat `*.charlesmurgat.com`, relais) :
   `cat plateforme/config.env plateforme/vm-dediees/vps.sh | ssh ubuntu@51.77.222.190 sudo bash`

Le bouton apparaît dans la minute. Chemin d'une requête : VPS, nœud `app` (port 8088, à ces apps seulement ; adresse de chaque
VM du groupe « deployer » relevée dans Proxmox chaque minute), puis Traefik de la VM. L'enregistrement DNS de chaque app est créé
chez OVH à sa sortie. Après la première, lancer une fois la sauvegarde `deployer-vms` dans Proxmox pour la voir aboutir.

**Ce qui se fait à la main**, en root sur la VM commune ou dans Proxmox :

- Secret de la plateforme changé (`oauth2-proxy.env`, `github-lecture.token`, `chat.env`, `relais-chat.env`) :
  `bash /srv/deployer/plateforme/installer.sh`, comme après un changement de ce script, met aussi à niveau la VM de chaque app sortie.
- Entrer sur la VM d'une app : `ssh -i /etc/deployer/secrets/vm.cle root@<son adresse>` (dans sa page du tableau).
- L'ancienne copie des données reste dans `/srv/apps/<nom>`, figée : l'effacer une fois l'app installée dans ses habitudes.
- Revenir sur la VM commune : `python3 -I /srv/deployer/plateforme/vm.py revenir <nom>`. L'app s'arrête, le temps de rapporter
  ses données ; si la copie rate, elle repart sur sa VM. Son adresse en `.apps` remarche, l'autre répond 404.
- Restaurer la VM d'une app : sous le même numéro, sans cocher « Unique » (elle changerait de clés ssh, et la VM commune ne lui
  parlerait plus). Détruite entre-temps, elle a quitté le groupe « deployer » : l'y remettre, sa sauvegarde et son adresse en dépendent.
- Supprimer l'app, revenir sur la VM commune ou renoncer après un échec laisse sa VM allumée. Protéger sa dernière sauvegarde
  (Proxmox redonnera son numéro), détruire la VM (option « Protection » à ôter), puis effacer l'enregistrement DNS et
  `/var/lib/deployer/vms/<nom>.*`.
- **VM commune restaurée d'une sauvegarde d'avant la sortie** : la marque `/var/lib/deployer/vms/<nom>.json`, qui dit où tourne
  l'app, manque, et l'app repart ici sur d'anciennes données. La réécrire aussitôt (valeurs dans Proxmox), puis lancer la synchro :
  `{"nom": "gmao", "hote": "gmao.charlesmurgat.com", "vmid": 119, "ip": "172.16.1.220", "etape": null, "erreur": null, "en_service": true}`.
  Sauvegarde d'avant la toute première sortie : `/etc/deployer/secrets/vm.cle` manque aussi. En garder une copie hors de cette
  VM ; sinon, poser une nouvelle clé sur la VM de chaque app par `qm guest exec`, dans Proxmox.

## Au bureau, sans Internet

Les apps, leurs bases et Keycloak sont dans nos locaux, mais on y va par Internet : DNS public, puis VPS. Le nœud `app` sert
donc aussi leurs adresses sur le réseau local (`172.16.1.186`, HTTPS, mêmes règles et mêmes certificats que le VPS). Un poste
ouvre une app sans Internet dès que son DNS y envoie trois noms :

- celui de l'app, `<nom>.charlesmurgat.com`, ou `<nom>.apps.charlesmurgat.com` si elle est sur la VM commune ;
- `auth.charlesmurgat.com` (Keycloak) et `auth.apps.charlesmurgat.com` (retour de la connexion).

**Réglage** : ces noms vont dans le DNS du bureau, celui du routeur Meraki. Tous les postes passent alors par le réseau local,
Internet ou pas ; dehors, rien ne change. Meraki n'a pas d'écran pour ça, seulement une API. Dans un terminal, sur un poste du
bureau, pour chaque app à ajouter :

    python3 plateforme/vm-dediees/dns-bureau.py blood-web.charlesmurgat.com

La commande demande une clé d'API (tableau de bord Meraki, Organization > API & Webhooks > API keys and access), montre ce qu'elle
va écrire et attend un accord. Cette clé a tous les droits de son administrateur et n'expire pas : la révoquer ensuite.
`--retirer` ramène tout le bureau au DNS public. Essais : `python3 -I essais/dns_bureau.py`.

- Un poste peut garder l'ancienne adresse jusqu'à un jour ; le redémarrer suffit.
- Un poste qui n'a pas le DNS du bureau (réglé à la main, VPN) continue de passer par Internet.
- Un réseau qui ne joint pas `172.16.1.186` (Wi-Fi d'invités) n'ouvrirait plus ces adresses, ni donc la connexion d'aucune app.
- Pour essayer sans gêner personne, sur un poste Linux : `sudo ip route del default` lui coupe Internet mais pas le réseau du
  bureau, `sudo ip route add default via 172.16.0.1` le lui rend.

Pendant une coupure, restent fermés l'accès de l'extérieur, les mises en ligne et ce que l'app va chercher sur Internet
(l'annuaire Keycloak de `ANNUAIRE_APPS` et du tableau compris : ils y vont par l'adresse publique).

Les VM ne dépendent pas de ce DNS : oauth2-proxy joint Keycloak par ce relais (`RELAIS_LOCAL`, `config.env`), et ne joint que
lui ; les apps et les outils de la plateforme gardent les adresses publiques (`parefeu.sh`). Relais fermé ou certificat périmé,
plus aucune app ne s'ouvrirait : `essais/isolement.sh` contrôle les deux chaque jour, et le dit dans support-dev.

**Installation, une fois** (faite le 29 décembre 2026) :
`cat plateforme/config.env plateforme/vm-dediees/relais-local.sh | ssh root@172.16.1.186 bash`. Au premier passage, elle s'arrête et
donne une ligne à ajouter sur le VPS ; la lancer alors une seconde fois. Cette ligne est une clé ssh qui ne sait que lire les
deux certificats : le nœud les reprend chaque jour (`/etc/cron.daily/deployer-certs`), puisque le VPS les renouvelle.

## Apps faites avec le socle

**Le socle n'est plus proposé** (28 décembre 2026) : il tenait les nouvelles apps à Python ou à Next.js. Son code
(`socle/`) et cette section ne servent plus qu'à un projet commencé avec lui avant cette date, et s'enlèveront quand ce
projet en sera sorti.

C'est un squelette pour les apps que Claude écrit : cadre, règles et contrôles. La plateforme reconnaît une app du
socle à la seule description de son dépôt GitHub, « Projet créé depuis le tableau de bord (socle) », que la clé du
Claude de la personne ne peut pas changer. Les autres apps suivent le chemin décrit plus haut.

- **Au départ** : Claude part des réponses au formulaire, pose les questions qui manquent, écrit
  `docs/besoin.md`, répond aux cinq questions de `docs/cadrage.toml` et fait valider le tout par la personne.
  Une commande (`socle/scripts/choisir.py`, lancée depuis une copie de ce dépôt) en tire la technique, pose
  le code de départ et donne la raison, en une phrase : Python dès un « oui » ou un doute, Next.js si les
  cinq réponses sont « non ». La plateforme refait ce choix à chaque contrôle ; une app en ligne garde sa
  technique.
- **Avant la fusion** (« c'est prêt », branche `pret/<sujet>`) : `surveiller.py` lance
  [Contrôler une app du socle](.github/workflows/controler.yml), qui fusionne la branche principale dans la
  branche, en local seulement, et passe les contrôles. Vert : le workflow « Fusionner » prend la suite. Rouge,
  ou conflit : rien n'est fusionné, `pret/<sujet>` est retirée, et un rapport part sur la branche
  `controles/<sujet>` du dépôt privé (`ecrire_rapport.sh`), que Claude lit par git, corrige et renvoie. Le
  gestionnaire n'est prévenu que si le même rapport est encore là 30 minutes après. Le passage n'échoue que
  pour un souci de la plateforme (dépôt illisible, contrôles pas allés au bout, rapport non écrit) :
  `alertes.py` le dit dans support-dev, et `surveiller.py` relance au bout de 45 minutes (10 si une autre
  branche a été fusionnée entre-temps).
- **Socle changé depuis la pose de l'app** : son Claude n'a pas le droit d'y toucher. La plateforme le remplace
  donc elle-même (`actualiser_socle.sh`), dans un commit ajouté à `pret/<sujet>`, que le passage suivant
  contrôle. Seulement si l'app n'y a rien changé : sinon, le rapport dit quoi remettre.
- **À la mise en ligne** : pas de commit « Préparation pour la plateforme » (le socle fournit déjà
  `Dockerfile`, `deploy.json` et `CLAUDE.md`). À la place, la porte refait les mêmes contrôles sur le commit à
  publier, puis `verifier.sh` passe comme pour toutes les apps. En échec, rien n'est publié. L'issue va
  toujours sur `controles/_mise-en-ligne` : en ligne, refusée, ou pas confirmée par le serveur. Claude l'attend, et
  corrige seul jusqu'à ce que l'app soit en ligne.

Les contrôles viennent toujours du socle de ce dépôt, jamais de celui de l'app : `controler_socle.sh`
lance `socle/outillage/cadrage.py --porte --deploy`, puis
`socle/outillage/controler.sh` (cadrage, statique, puis tests et exécution) ; code 1 : l'app est à
corriger, code 3 : pas allés au bout pour une raison de la plateforme (socle invalide, docker, outils
de CI). Le code de l'app ne tourne que dans des conteneurs, dans une étape sans secret ; `APPS_TOKEN` n'est
que dans l'environnement des étapes qui lisent le dépôt ou y écrivent le rapport, et `PROJETS_TOKEN` jamais
dans la même tâche que ce code. Les journaux de ces passages sont publics : ils ne montrent que le verdict et
le nom des contrôles en échec. Le détail (chemins, extraits de code) ne va que dans le rapport. Essais :
`python3 -I essais/controler_socle.py`. CI du socle sur toute PR qui touche `socle/` ou
`controler_socle.sh` : [CI du socle](.github/workflows/socle-ci.yml) (tests, pièges et mutants en 8 tranches,
et le témoin contrôlé par `controler_socle.sh` comme une app). Les personnes travaillent sous Windows :
[Poste Windows](.github/workflows/poste.yml) y rejoue les contrôles de la session et `npm run verifier`.

## Connexion Keycloak dans une app

Une app n'a rien à configurer dans Keycloak : la plateforme connecte les salariés et transmet l'e-mail
de la personne dans l'en-tête `X-Auth-Request-Email` et ses rôles dans `X-Auth-Request-Groups`
(`role:<rôle>`, `role:<client>:<rôle>`), retirés des requêtes venues d'Internet. Sur l'adresse de chaque app,
`/oauth2/userinfo` donne la même identité au
navigateur et `/oauth2/sign_out` déconnecte de toutes les apps (tableau compris) et de Keycloak. Le cookie de
session (`_deployer`) n'est jamais transmis au code de l'app : une app pourrait sinon le rejouer
ailleurs au nom de la personne. Une écriture (POST, PUT, PATCH, DELETE) ou une WebSocket lancée
depuis une autre page que celles de l'app (une autre app du domaine, par exemple) est refusée (403),
un serveur (webhook) passe (extension Traefik `plateforme/traefik-plugins`,
contrôle : `sudo bash essais/sans_cookie.sh` sur la VM). La session est revérifiée auprès de Keycloak dès qu'elle a plus de 10 secondes :
rôles à jour, et une déconnexion faite ailleurs (console Keycloak, compte désactivé) coupe l'accès
en quelques secondes ; le tableau (Réglages) montre les rôles reçus. La plateforme fournit
aussi `APP_URL` (adresse publique de l'app). Au déploiement, Claude fait accepter ces en-têtes à
une app qui a sa propre connexion et documente la section « Connexion » de son README ; le
vérificateur refuse une app qui, avec ces en-têtes, renvoie encore vers une connexion, ou qui
embarque keycloak-js (ou équivalent). `GUIDE-CLAUDE.md` le dit à l'IA de la personne dès la
création de l'app, avec des exemples de code. Une app listée par un administrateur dans
`ANNUAIRE_APPS` (`plateforme/config.env`), qui lit l'annuaire Keycloak reçoit `KEYCLOAK_URL`,
`KEYCLOAK_REALM`, `KEYCLOAK_CLIENT_ID` et `KEYCLOAK_CLIENT_SECRET` d'un compte de service en lecture
seule (client `keycloak-users` du realm charlesmurgat, rôle `view-users`, rangé dans
`/etc/deployer/secrets/keycloak-annuaire.env`) ; une valeur posée dans le tableau reste prioritaire.

## Supervision par le healthchecker

Le healthchecker (dépôt healthcheck-supervisor) lit l'état des apps sans passer par Keycloak :
`GET https://tableau.apps.charlesmurgat.com/api/sante/<app>` répond 200 si l'app est en ligne ou en
pause, 503 si elle est en panne (conteneur arrêté, `/healthz` en erreur, serveur de base arrêté),
404 si elle n'est plus sur la plateforme ; `GET …/api/sante` répond pour toutes (503 si une seule
est en panne, la liste dans `en_panne`). Le corps JSON dit pourquoi (`statut`, `message`, `url`,
`version` : celle du conteneur en service, `releve`) ; si l'état n'est plus relevé depuis 3 minutes, la réponse est 503 `inconnu`.
Accès par l'en-tête `Authorization: Bearer <jeton>`, jeton `JETON_SANTE` de
`/etc/deployer/secrets/tableau.env` (le changer : nouvelle valeur, puis `docker restart
deployer-tableau`). Les administrateurs voient les adresses et le jeton dans le tableau, page
Réglages. Côté healthchecker : un check « Site web ou API » par app, statut attendu 200, cet en-tête.

Le healthchecker suit les apps du deployer tout seul : `plateforme/healthchecker.py`, installé sur sa
machine (172.16.1.212, compte murgat) en `~/.config/hcsup/deployer-synchro.py`, lancé toutes les
5 minutes par `hcsup-deployer.timer` (systemd --user), ajoute une appli (étiquette deployer) par
nouvelle app et retire celles étiquetées deployer dont l'app a quitté le deployer (leur historique
reste) ; il fait valider la configuration par hcsup puis la recharge, et ne touche à rien si
`apps.yaml` n'a pas la forme attendue. Jeton dans `~/.config/hcsup/deployer.jeton`. Une app encore
sur le deployer qu'on supprime du healthchecker revient au passage suivant (pour ne plus la suivre,
la mettre en pause là-bas). GMAO, ajoutée à la main avant (sans l'étiquette), n'est jamais retirée.

## Alertes dans le chat

Le serveur annonce dans le salon `support-dev` de MurgaChat (réservé aux admins) la première mise en
ligne de chaque app (pas ses mises à jour), puis seulement les déploiements en échec, sur GitHub ou
sur le serveur, et les contrôles d'une app du socle pas allés au bout (« Contrôler une app du socle » en
échec ; une app à corriger n'en est pas un), avec la raison exacte (ligne « Raison : » ; sur GitHub, l'annotation `::error::` posée
par le workflow) et les liens du détail, du code et de la page du tableau (`plateforme/alertes.py`,
à chaque synchronisation). La publication automatique arrêtée puis repartie est aussi annoncée, comme
un pare-feu des conteneurs en défaut (`essais/isolement.sh`, chaque jour à 6 h et 10 minutes après
chaque démarrage, résultat dans `/var/lib/deployer/isolement.txt`). Il passe par `POST /support/deploy` du chat, avec le même secret que les alertes
de disque du serveur TSE, rangé dans `/etc/deployer/secrets/chat.env` (`CHAT_URL`, `CHAT_TOKEN`).

## Messages privés dans le chat (relais)

Une app qu'un administrateur a listée dans `CHAT_APPS` (`plateforme/config.env`) peut envoyer un
message privé à un salarié dans MurgaChat, par exemple pour lui signaler une facture à valider. Elle
ne parle jamais au chat elle-même et n'a aucun secret : elle appelle le relais de la plateforme
(`plateforme/relais-chat`, conteneur `deployer-relais-chat`) à l'adresse `CHAT_RELAIS_URL` que la
plateforme lui fournit.

```
POST $CHAT_RELAIS_URL/message
{"email": "prenom.nom@charlesmurgat.com", "texte": "Facture Dupont, 1 240 €, à valider", "lien": "https://factures.apps.charlesmurgat.com/factures/123"}
```

- **Qui écrit.** Le relais reconnaît l'app au réseau Docker par lequel elle arrive : `synchro.sh` ne
  le branche que sur le réseau des apps de `CHAT_APPS` (alias `relais-chat`) et lui écrit la table
  sous-réseau → app (`/var/lib/deployer/relais-chat/apps.json`). Partagent aussi ce réseau : Traefik
  (aucune route n'y mène) et les serveurs de base de l'app.
- **Ce qu'il refuse.** Une adresse e-mail mal formée (aucun filtre de domaine : quelques salariés
  n'ont que leur adresse perso ; le chat ne livre qu'au compte qui a cette adresse) ; un texte vide
  ou de plus de 500 caractères, avec un caractère invisible ou de contrôle (catégories Unicode Cc,
  Cf…), ou avec ce qui ressemble à une adresse web ou à du HTML ; un lien qui ne mène pas à l'app
  elle-même (`https://<app>.<DOMAINE_INTERNE>/…`, caractères d'URL seulement, pas vers `/oauth2/`).
  Aucune pièce jointe n'est prévue. Ce filtre est une seconde barrière : l'app peut toujours
  rediriger ailleurs, et c'est l'affichage du chat qui doit rester sûr (plus bas).
- **Plafonds.** Par app : 100 messages par heure, 20 par heure vers un même destinataire (une personne
  peut donc en recevoir 20 de chaque app listée), 8 connexions à la fois (au-delà, la connexion est
  fermée sans réponse). Un envoi que le chat n'a pas pu recevoir (502, 503, 429) ne compte pas.
- **Réponses à l'app.** 200 envoyé ; 400 message refusé, par le relais ou le chat (raison dans
  `erreur`) ; 403 app non listée ; 404 destinataire inconnu du chat, ou mauvaise route ; 411 ou 413
  corps sans `Content-Length` ou de plus de 4 Ko ; 429 trop de messages (`Retry-After`) ; 502 ou 503
  chat en erreur ou injoignable, à réessayer plus tard.
- **Seul le relais joint le chat.** Son réseau (`deployer-relais`, pont `br-relais-chat`) ne sort que
  vers `RELAIS_CHAT_IP:RELAIS_CHAT_PORT` (`parefeu.sh`, règle posée même avant le démarrage de
  Docker), sans Internet ni DNS ; contrôlé chaque jour par `essais/isolement.sh`. Son journal
  (`docker logs deployer-relais-chat`) dit quelle app écrit à qui, jamais le texte.
- **Mise en service.** Le chat crée un jeton pour la route ci-dessous ; un administrateur le pose dans
  `/etc/deployer/secrets/relais-chat.env` (`RELAIS_CHAT_TOKEN=…`, 600, root). La synchro suivante
  démarre le relais (profil compose `chat`) et donne `CHAT_RELAIS_URL` aux apps listées, ce qui
  redémarre leur conteneur. Retirer ce fichier arrête le relais.

Côté chat (dépôt murgatchat, section « Messages privés des petites apps » de son README), la
route, réservée à ce jeton (`RELAIS_TOKEN` côté chat, distinct de celui de `support-dev`) :

```
POST /relais/message
Authorization: Bearer <RELAIS_CHAT_TOKEN>
{"app": "factures", "email": "prenom.nom@charlesmurgat.com", "texte": "…", "lien": "https://factures.apps.charlesmurgat.com/…"}
```

Le chat revérifie le message (texte, lien vers `https://<app>.<RELAIS_APPS_DOMAIN>/` seulement),
puis écrit au compte actif qui a exactement cet e-mail (en minuscules, jamais avec `LIKE`), en
conversation directe, sous un compte technique propre à l'app (affiché « factures »). Le texte
est affiché tel quel (Markdown échappé) ; le lien suit, seul sur sa ligne. La conversation est en
lecture seule : la personne ne peut ni y répondre ni y réagir, elle agit en ouvrant le lien (l'app
ne reçoit jamais rien du chat). Réponses : 200 envoyé,
404 e-mail inconnu ou compte désactivé, 400 message refusé, 401 jeton refusé, 503 route non
configurée (le relais répond alors 502 à l'app).

## Faire publier une app par Claude

`GUIDE-CLAUDE.md` est la consigne à donner au Claude de la personne qui a fait l'app : il prépare
le dépôt (README, `.env.example`, `.gitignore`, aucun secret), fait cliquer « Nouveau projet », envoie
l'app par une PR, puis explique les réglages à renseigner.

- Claude Code (recommandé, il peut envoyer l'app lui-même) : si ce Claude peut lire ce dépôt, il
  suffit de lui demander « installe la skill publier-app depuis GUIDE-CLAUDE.md du dépôt
  Murgat-Ingenierie/deployer » ; sinon, copier le fichier en `~/.claude/skills/publier-app/SKILL.md`.
  Le guide lui dit ensuite de relire la version du dépôt à chaque usage et de mettre sa copie à
  jour : une modification du guide arrive seule. Il sert dès la création de l'app, puis il suffit
  de demander « publie mon app ».
- claude.ai : coller son contenu dans les instructions d'un projet « Publier une app » ; Claude y
  prépare les fichiers, mais il faut un connecteur GitHub qui écrit pour qu'il envoie l'app.

Sa partie 3 explique la base de données à l'agent de la personne : déclaration dans `deploy.json`,
variables de connexion, schéma créé au démarrage, export puis « Charger une base », migration d'une
app qui embarquait son serveur. Au déploiement, la plateforme complète de toute façon `README.md`
et `.env.example` s'ils manquent, et écrit dans le README de chaque app qui a une base une section
« Base de données » (serveur fourni, variables, chargement des données). Elle ajoute aussi au
`CLAUDE.md` de l'app (lu d'office par Claude Code) une section « Plateforme Charles Murgat » qui
renvoie à ce guide, et corrige ce qui la contredit : le Claude de la personne sait comment marche
la plateforme dès sa session suivante, sans skill ni consigne, pourvu qu'il puisse lire ce dépôt.
Les clés et mots de passe ne passent jamais par GitHub : un administrateur les colle dans le
tableau de bord (page de l'app, « Clés et réglages ») et le serveur les garde.

## Tableau de bord

https://tableau.apps.charlesmurgat.com (salariés connectés) : chaque app avec sa santé (`/healthz`),
sa techno, sa consommation (CPU, mémoire, données), qui peut l'ouvrir, qui la gère et son code ; l'état
de la plateforme et les derniers événements de publication. L'état est relevé chaque minute par
`plateforme/etat.py` (minuteur `deployer-etat`). Le tableau s'installe comme une application
(PWA) : « Installer » dans la barre d'adresse sur ordinateur, « Ajouter à l'écran d'accueil » sur
téléphone ; hors connexion, il affiche le dernier état connu. « Se déconnecter » (en haut à droite)
ferme les sessions de toutes les apps et celle de Keycloak.

Chaque app a un gestionnaire : qui l'a déployée depuis le tableau quand elle était nouvelle (tout compte
Keycloak peut déployer), ou la personne qu'un administrateur
désigne dans la page de l'app. Lui et les administrateurs du tableau (eux seuls voient « Gérer »)
désactivent, réactivent ou suppriment l'app (le tableau lance le workflow
[Gérer une app](https://github.com/Murgat-Ingenierie/deployer/actions/workflows/gerer.yml), aussi
utilisable à la main, qui modifie le catalogue ; la VM applique tout de suite et garde les données),
renseignent ses clés, chargent sa base et choisissent qui peut l'ouvrir : tous les comptes Keycloak
(par défaut) ou ceux cochés dans la liste des comptes du realm (lue avec le compte de service de
l'annuaire). Ce choix reste sur la VM (`/var/lib/deployer/acces/<app>.json`, jamais dans ce dépôt
public) : après la connexion, les autres comptes voient une page « Accès réservé » (le tableau, que
Traefik consulte à chaque requête) qui dit à qui demander l'accès, en quelques
secondes. Est administrateur du tableau (gérer toutes les apps, désigner les gestionnaires)
toute personne qui a le **rôle Keycloak `admin-apps`** (rôle du realm charlesmurgat) : l'ajouter ou
le retirer dans Keycloak suffit, effet en 10 secondes. Réglages dans `/etc/deployer/secrets/tableau.env`
sur la VM : `ADMINS` (e-mails toujours administrateurs, en secours, séparés par des espaces),
`ROLE_ADMIN` (autre nom de rôle, facultatif) et `GITHUB_TOKEN` (jeton fine-grained limité à ce dépôt,
Actions en écriture).

## Contenu

- `CONSIGNE.md` : ce que le Claude d'une app écrit pour qu'elle s'installe (`Dockerfile`, `deploy.json`…).
- `verifier.sh <dossier>` : construit l'app et la lance avec les contraintes du serveur.
- `controler_socle.sh <dossier> <dépôt> <rapport.md>` : contrôles du socle sur une app faite
  avec le socle (voir « Apps faites avec le socle ») ; `socle/` : le socle de référence ;
  `actualiser_socle.sh` : socle d'une app remis à celui de ce dépôt, avant ces contrôles.
  `ecrire_rapport.sh` : leur rapport, dans le dépôt privé de l'app.
- `catalogue/<app>.json` : une fiche par app publiée.
- `plateforme/` : ce qui tourne sur la VM (Traefik, oauth2-proxy, script de publication, pare-feu) ;
  `vm-dediees/` : relais et Proxmox des apps sorties sur leur propre VM, relais du bureau ; à lancer une fois.
- `parefeu-exceptions` : les seules machines du réseau local qu'une app peut joindre, « app ip
  port » par ligne ; une app listée perd Internet, sauf les ports rouverts par une ligne
  « app internet port » (elle ne peut pas servir de pont entre Internet et le réseau local). Sinon,
  apps, bases et constructions d'images (client « docker build » compris) ne joignent que Internet :
  ni le réseau du bureau, ni le VPN, ni l'adresse publique du bureau, ni la VM (IPv4 et IPv6). Leur
  DNS passe par 1.1.1.1, même quand Docker le demande pour elles depuis la VM : celui du bureau peut
  donner des adresses locales. Une app listée sans ligne « internet » n'en a pas (`--dns 127.0.0.1`,
  posé par `synchro.sh`). Règles : `plateforme/parefeu.sh`, appliqué à chaque synchro et avant que
  Docker relance les conteneurs au démarrage de la VM. Contrôle : `bash essais/isolement.sh` sur la
  VM (fait aussi chaque jour).
- Comptes de la VM autres que root (sessions SSH, Claude…) : le réseau des conteneurs leur est fermé
  (sauf les ports publiés, 443), `/srv/apps` et `/var/lib/deployer/sources` leur sont illisibles,
  ptrace est restreint, et une app dont l'UID est celui d'un compte de la VM tourne sous le groupe
  `GID_APPS` (`plateforme/groupe.sh`) : ce compte ne lit plus son environnement (ses secrets) par
  `/proc`. Limites : un compte de même UID peut encore lui envoyer des signaux (arrêt) ; et rien de
  tout cela ne tient face à un compte qui a sudo.
- `essais/` : apps d'essai, avis du Claude expert sur elles (`lancer.sh`) et contrôle des bases
  (variables, filtres d'import : `python3 -I essais/controle_bases.py`). Règle « prête » et mise en
  ligne automatique : `python3 -I essais/surveiller_prs.py` ; garde-fous du workflow « Déployer une
  app » : `python3 -I essais/deployer_yml.py` (sans GitHub ni serveur). Exceptions de la recherche de
  secrets : `python3 -I essais/cherche_secrets.py` (télécharge gitleaks).

Sur la VM (172.16.1.213), `/srv/deployer` est un clone de ce dépôt : `plateforme/synchro.sh`
fait `git pull` toutes les 5 minutes et applique le catalogue. Après une modification de
`plateforme/` : `sudo bash /srv/deployer/plateforme/installer.sh`. Les secrets ne sont jamais
dans ce dépôt : ils sont dans `/etc/deployer/secrets` sur la VM, ceux des apps à part dans
`apps/<nom>.env` et `apps/<nom>.base` (une app ne peut donc pas prendre le nom d'un fichier de la
plateforme). Un nom d'app reste à son dépôt, même après suppression, car ses données restent :
`/var/lib/deployer/noms/<nom>` ; un administrateur libère un nom en effaçant ce fichier.
