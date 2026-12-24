# Prérequis de plateforme : la porte du deployer

Une app ne lance aucun workflow GitHub. Ses dépôts restent sur le compte qui les héberge, sans
organisation ni règle payante : rien dans le dépôt de l'app ne décide de ce qui part en ligne.
Une branche peut tout y changer, `.github/` comprise ; seuls les contrôles que le
deployer lance lui-même, avec **le socle de son propre dépôt** (dossier `socle/`), font foi.

Le deployer passe ces contrôles deux fois :

1. avant la fusion (« socle / contrôles », `controler.yml`). Quand la personne dit que c'est prêt,
   le Claude de l'app pousse sa branche sous `pret/<sujet>`. Le deployer y fusionne la branche
   principale chez lui, sans rien repousser, et contrôle le résultat. Vert : il ouvre la demande
   de fusion et la fusionne. Rouge, ou conflit : rien n'est fusionné, un rapport part sur la
   branche `controles/<sujet>` du dépôt privé, et `pret/<sujet>` est retirée dans le même envoi ;
2. sur le commit fusionné, avant de construire et de lancer l'app (la fusion déclenche la mise en
   ligne, `deployer.yml`). Au moindre écart, rien ne change en ligne. L'issue, bonne ou mauvaise, est
   sur `controles/_mise-en-ligne`, et la personne qui gère l'app est prévenue dans le chat.

Avant les contrôles du point 1, une app dont le socle est plus ancien que celui du deployer, et intact
(conforme à son propre manifeste), est mise à jour par `scripts/poser_socle.py --mise-a-jour`, dans un
commit ajouté à `pret/<sujet>` ; le passage suivant la contrôle.

Le Claude de l'app n'a ni compte GitHub ni gh : une clé propre à ce dépôt (30 jours, un
ordinateur à la fois) lui suffit pour pousser et pour lire les rapports.

Les contrôles tournent sur les machines de GitHub, dans les workflows du dépôt deployer (dépôt
public : gratuit). Le dépôt de l'app n'y est qu'une donnée : sa copie est lue, et son code ne
tourne que dans les conteneurs sans réseau de l'étape `tests` et dans le conteneur de l'étape
`execution`.

Une app est « du socle » si la description de son dépôt GitHub est exactement
`Projet créé depuis le tableau de bord (socle)`, posée par « Nouveau projet » : la clé de Claude ne
peut pas la changer. Toute autre app garde son chemin actuel, sans ces contrôles.

## 1. Ce que le deployer lance

Pour un commit d'app (SHA exact, jamais un nom de branche), le deployer :

1. copie le dépôt de l'app à ce SHA dans un dossier `<copie>`, hors du socle ; le socle est
   `<socle>` (dossier `socle/` du dépôt deployer, au commit du workflow) ;
2. lance la porte, depuis un dossier vide, sans réseau ni docker, en moins d'une seconde :
   `python3 -I -B <socle>/outillage/cadrage.py --socle <socle> --app <copie> --porte --deploy`.
   Pour une app en ligne, avec `--en-ligne <stack>` : celle du commit publié. Elle vérifie :
   - la stack (`.squelette/stack.toml`) : elle est là (sinon le besoin seul a été envoyé), et c'est
     celle que donnent les réponses de `docs/cadrage.toml`, ou celle déjà en ligne (C03) ;
   - la version (`.squelette/version`) : exactement celle du socle `<socle>` (C02) ; plus ancienne
     que `VERSION_MINIMALE`, elle est dite retirée ; entre les deux, le deployer met
     l'app à jour (§1), puis son Claude lance `make verrou` si le rapport le demande (Python) ;
   - aucun dossier `.github/workflows` dans l'app (C05) ;
   - la zone socle de l'app, octet pour octet, contre celle que pose `<socle>` (S03 de
     socle_check, avec un référentiel produit par `<socle>/scripts/referentiel.py`) : un fichier
     du socle modifié, retiré ou ajouté est refusé ;
   - les variables de `deploy.json` (C04) : noms admis par la source unique du socle,
     `<socle>/commun/.squelette/variables_reservees.toml` (version 1 : motif, noms, préfixes et
     sous-chaînes réservés, `*CLIENT_SECRET*` compris), comme S22.

   Code 0 : vert, lignes `stack=…`, `version=…`, `nom=…` et `variable=…`. Code 1 :
   constats, un par ligne. Code 2 : socle invalide ou erreur d'usage (rouge, et un dev regarde) ;
3. lance les quatre étapes de `<socle>/outillage/controler.sh`, dans cet ordre, chacune avec
   `<socle>` et `<copie>` : `cadrage`, `statique`, `tests`, `execution`. Toutes doivent finir en
   code 0 ;
4. rend son verdict : vert si tout est en code 0, rouge sinon, avec le rapport (§2). Une panne de
   la plateforme n'est ni l'un ni l'autre : rien n'est écrit, `pret/<sujet>` reste, et le contrôle
   est relancé.

Prérequis de la machine (ceux d'un runner `ubuntu-24.04` de GitHub) : Linux x86_64, bash, git,
curl, `python3` 3.11 ou plus (3.13 conseillé) avec son module `venv` (paquet `python3-venv` sous
Debian : sans lui, `statique` échoue à « Installation des outils de CI »), docker, et le réseau
vers github.com (gitleaks, vérifié par sha256) et PyPI (outils de CI de
`outillage/requirements-outils.txt`, paquets de l'image de l'app).

Variables de `controler.sh` :

- `SOCLE_DEPOT=<propriétaire>/<nom>` : le dépôt de l'app ; `deploy.json["nom"]` doit valoir
  `<nom>` ;
- `SOCLE_FORMAT=texte` : messages en clair (le format `github` ferait des annotations sur le run
  du deployer, que la personne ne voit pas) ;
- `SOCLE_TRAVAIL=<dossier>` (facultatif) : outils de CI, gitleaks et référentiel gardés d'un
  lancement à l'autre, hors de `<socle>` et de `<copie>` ;
- `SOCLE_RESUME=<fichier>` : résumé des contrôles en échec (§2), hors de `<socle>` et de
  `<copie>`.

Durées relevées sur le témoin (VM de développement, outils déjà installés) : porte 0,3 s,
`cadrage` 0,05 s, `statique` 1,5 s. Non mesurées ici : la première installation des outils et
de gitleaks (`SOCLE_TRAVAIL` neuf ; la VM n'a pas `python3-venv`), et `tests` et `execution`,
qui construisent les images de l'app (pas de docker sur la VM) : quelques minutes chacune
(budgets de `scripts/essayer_pieges.py` : 4 et 3 minutes, à relever au premier passage). Leur
équivalent sur l'hôte (`essayer_pieges.py --local`, mêmes deux processus pytest sous coverage
et même `socle_check couverture`) passe en 35 s sur le témoin.

## 2. Ce que la personne et Claude lisent

Claude répète `git fetch --prune origin` jusqu'à ce que `origin/pret/<sujet>` disparaisse. Si
`origin/controles/<sujet>` existe alors, il lit `git show origin/controles/<sujet>:rapport.md`,
corrige et repousse sur `pret/<sujet>` ; sinon, c'est fusionné. La première ligne du rapport nomme
le commit contrôlé ; la suite est faite pour le Claude de l'app, qui corrige seul :

- porte rouge : chaque constat de cadrage.py, une ligne
  `chemin:ligne: CODE [niveau] message — Pour la personne : phrase` (le message dit à Claude quoi
  faire, la phrase le dit à la personne sans jargon) ; avec `--format json`, les mêmes dans
  `constats[]` (`code`, `niveau`, `chemin`, `ligne`, `message`, `phrase`) ;
- étape rouge : le fichier `SOCLE_RESUME`, en Markdown, une section par contrôle en échec
  (« ### Étape <étape> : <contrôle> », puis la fin de sa sortie dans un bloc de code que le texte
  de l'app ne peut pas fermer). Le deployer le met tel quel dans le rapport ; il est vide si tout est vert. La
  sortie complète est aussi sur la sortie standard (`ÉCHEC <titre> : <message>` en fin d'étape).

## 3. Limites voulues

- Le deployer ne garde pas plusieurs socles : il met une app posée au sien au prochain envoi de son
  Claude (§1). Une app dont le socle a été changé à la main reste rouge jusqu'à ce qu'il soit remis.
- Les hooks de Claude dans l'app (garde, contrôles après écriture et de fin de tour) aident la
  session à rester dans le cadre ; ils ne garantissent rien. La garantie est cette porte.

## 4. Liste à cocher avant la première app

- [ ] Deployer : porte, quatre étapes, fusion ou rapport pour chaque branche `pret/<sujet>` d'une
      app du socle (§1, §2), et de nouveau sur le commit fusionné avant toute mise en ligne,
      essayés sur une vraie app.
- [ ] Hachages de `outillage/requirements-outils.txt` générés (`uv pip compile --generate-hashes`).
- [ ] Premier passage de la CI du socle : durée de chaque tranche du job `pieges` (8 tranches
      parallèles, 60 minutes au plus) relevée, et budgets de `scripts/essayer_pieges.py`
      (`BUDGET_*`, estimés sans docker ni GitHub) corrigés d'après elle ; `tests/test_ci.py`
      relie le délai du job à ces budgets.
- [ ] À chaque publication du socle : `python/uv.lock` et `temoins/python/uv.lock` refaits si une
      épingle change ; `VERSION_MINIMALE` relevée si la publication corrige une
      faille.
