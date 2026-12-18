# Prérequis de plateforme : la porte du deployer

Une app ne lance aucun workflow GitHub. Ses dépôts restent sur le compte qui les héberge, sans
organisation ni règle payante : rien dans le dépôt de l'app ne décide de ce qui part en ligne.
Une demande de fusion peut tout y changer, `.github/` comprise ; seuls les contrôles que le
deployer lance lui-même, avec **le socle de son propre dépôt** (dossier `socle/`), font foi.

Le deployer passe ces contrôles deux fois :

1. sur chaque demande de fusion (PR) d'une app posée sur le socle : il pose sur la PR le statut
   « socle / contrôles » et, s'il est rouge, un commentaire qui dit pourquoi. Le Claude de l'app
   le lit (`gh pr checks <n> --watch`, `gh pr view <n> --comments`), corrige et repousse ; vert,
   il fusionne si la personne a dit que c'est prêt ;
2. sur le commit fusionné, avant de construire et de lancer l'app (la fusion déclenche la mise en
   ligne). Au moindre écart, rien ne change en ligne : le deployer l'écrit sur la PR et prévient
   la personne qui gère l'app dans le chat.

Les contrôles tournent sur les machines de GitHub, dans les workflows du dépôt deployer (dépôt
public : gratuit). Le dépôt de l'app n'y est qu'une donnée : sa copie est lue, et son code ne
tourne que dans les conteneurs sans réseau de l'étape `tests` et dans le conteneur de l'étape
`execution`.

Une app sans `.squelette/` (les apps en ligne avant le socle) garde son chemin actuel : le
deployer ne lui applique aucun de ces contrôles.

## 1. Ce que le deployer lance

Pour un commit d'app (SHA exact, jamais un nom de branche), le deployer :

1. copie le dépôt de l'app à ce SHA dans un dossier `<copie>`, hors du socle ; le socle est
   `<socle>` (dossier `socle/` du dépôt deployer, au commit du workflow) ;
2. lance la porte, depuis un dossier vide, sans réseau ni docker, en moins d'une seconde :
   `python3 -I -B <socle>/outillage/cadrage.py --socle <socle> --app <copie> --porte --deploy`.
   Elle vérifie :
   - la stack (`.squelette/stack.toml` : `python` ou `amorce`) ;
   - la version (`.squelette/version`) : exactement celle du socle `<socle>` (C02) ; plus ancienne
     que `VERSION_MINIMALE`, elle est dite retirée ; entre les deux, un dev met l'app à jour
     (`scripts/poser_socle.py --mise-a-jour`, puis `make verrou`) ;
   - aucun dossier `.github/workflows` dans l'app (C05) ;
   - la zone socle de l'app, octet pour octet, contre celle que pose `<socle>` (S03 de
     socle_check, avec un référentiel produit par `<socle>/scripts/referentiel.py`) : un fichier
     du socle modifié, retiré ou ajouté est refusé ;
   - les variables de `deploy.json` (C04) : noms admis par la source unique du socle,
     `<socle>/python/.squelette/variables_reservees.toml` (version 1 : motif, noms, préfixes et
     sous-chaînes réservés, `*CLIENT_SECRET*` compris), comme S22.

   Code 0 : vert, lignes `stack=…`, `version=…`, et pour python `nom=…` et `variable=…`. Code 1 :
   constats, un par ligne. Code 2 : socle invalide ou erreur d'usage (rouge, et un dev regarde) ;
3. lance les quatre étapes de `<socle>/outillage/controler.sh`, dans cet ordre, chacune avec
   `<socle>` et `<copie>` : `cadrage`, `statique`, `tests`, `execution`. Toutes doivent finir en
   code 0 ; pour une amorce, `tests` et `execution` répondent « sans objet » en code 0 ;
4. pose le statut « socle / contrôles » sur le SHA : vert si tout est en code 0, rouge sinon.
   Rouge, il poste le commentaire (§2).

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

Le commentaire du deployer sur la PR est fait pour le Claude de l'app, qui corrige seul :

- porte rouge : chaque constat de cadrage.py, une ligne
  `chemin:ligne: CODE [niveau] message — Pour la personne : phrase` (le message dit à Claude quoi
  faire, la phrase le dit à la personne sans jargon) ; avec `--format json`, les mêmes dans
  `constats[]` (`code`, `niveau`, `chemin`, `ligne`, `message`, `phrase`) ;
- étape rouge : le fichier `SOCLE_RESUME`, en Markdown, une section par contrôle en échec
  (« ### Étape <étape> : <contrôle> », puis la fin de sa sortie dans un bloc de code que le texte
  de l'app ne peut pas fermer). Le deployer le poste tel quel ; il est vide si tout est vert. La
  sortie complète est aussi sur la sortie standard (`ÉCHEC <titre> : <message>` en fin d'étape).

## 3. Limites voulues

- Une app dont la version n'est pas celle du socle du deployer est rouge jusqu'à sa mise à jour
  par un dev : à chaque publication du socle (scripts/publier.py), les apps posées montent par
  `scripts/poser_socle.py --mise-a-jour`. Le deployer ne garde pas plusieurs socles.
- Les hooks de Claude dans l'app (garde, contrôles après écriture et de fin de tour) aident la
  session à rester dans le cadre ; ils ne garantissent rien. La garantie est cette porte.

## 4. Liste à cocher avant la première app

- [ ] Deployer : porte, quatre étapes, statut « socle / contrôles » et commentaire sur chaque PR
      d'une app posée sur le socle (§1, §2), et de nouveau sur le commit fusionné avant toute
      mise en ligne.
- [ ] `temoins/python/uv.lock` versionné par un dev (`uv lock`). En attendant, la CI du socle le
      produit et l'annonce en avertissement.
- [ ] Hachages de `outillage/requirements-outils.txt` générés (`uv pip compile --generate-hashes`).
- [ ] Premier passage de la CI du socle : durée de chaque tranche du job `pieges` (8 tranches
      parallèles, 60 minutes au plus) relevée, et budgets de `scripts/essayer_pieges.py`
      (`BUDGET_*`, estimés sans docker ni GitHub) corrigés d'après elle ; `tests/test_ci.py`
      relie le délai du job à ces budgets.
- [ ] À chaque publication du socle : `VERSION_MINIMALE` relevée si la publication corrige une
      faille ; apps posées mises à jour.
