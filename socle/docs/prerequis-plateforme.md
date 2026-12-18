# Prérequis de plateforme, bloquants avant la première app

La CI centrale ne garantit rien si la PR peut choisir ce qui tourne. Sur un événement
`pull_request`, GitHub exécute les workflows **du commit de fusion de la PR** : une PR qui remplace
l'appelant `.github/workflows/controles.yml` (faux workflow réutilisable, job nommé `verdict` qui
fait `run: true`) produit un check « controles / verdict » vert. Les règles de branche comparent les
checks par leur nom. La seule défense dans le dépôt de l'app, S03 (zone socle figée), tourne dans
le workflow remplacé, et les hooks de Claude guident sans garantir. Variante : ramener toute la zone
socle et l'appelant à une version publiée plus ancienne, qui passe sa propre CI et annule un
correctif.

Ce dépôt ne peut pas fermer ce trou seul. Il faut les deux verrous ci-dessous, posés **avant la
première app** : une règle d'organisation GitHub (§1) et une vérification par le deployer avant
toute mise en ligne (§2). Tant qu'ils manquent, une app peut passer la CI sans l'avoir subie.

Dans ce document, `<organisation>` désigne l'organisation GitHub qui héberge le dépôt `socle` et
les apps : celle que citent les références `<organisation>/socle/.github/…@vX.Y.Z` des workflows
publiés (`.github/workflows/controles.yml`, `porte.yml`, appelants). `scripts/publier.py
--organisation` la change dans ces références ; ce document n'écrit aucun nom en dur.

Ce que le socle fournit pour cela :

- `.github/workflows/porte.yml` : workflow « porte », pensé pour être imposé par l'organisation ;
- `outillage/cadrage.py --porte` : vérifie que `.github/workflows/` de l'app ne contient que
  l'appelant publié, identique octet pour octet, et que la version du socle de l'app est admise.
  Elle doit être comprise entre `VERSION_MINIMALE` (constante publiée dans `cadrage.py`) et la
  version du socle qui contrôle. Sans `--porte` (workflow réutilisable), la version doit être
  exactement celle du socle appelé, et l'appelant est vérifié de la même façon. La porte passe
  aussi `--deploy` : pour une app python, chaque variable de `deploy.json` doit avoir un nom admis
  par la source unique du socle (`python/.squelette/variables_reservees.toml`, version 1 : motif,
  noms, préfixes, sous-chaînes « contient » comme `CLIENT_SECRET`), comme S22 en CI.

## 1. Règles d'organisation GitHub (`<organisation>`)

À poser par un admin de l'organisation. Les noms suivent l'interface GitHub (Settings →
Rules → Rulesets) ; certaines règles demandent l'offre Team ou Enterprise.

### 1.1 Ruleset de branche « apps » (tous les dépôts d'app, branche par défaut)

Cible : tous les dépôts de l'organisation sauf `socle`, par exemple via une propriété de dépôt
`type = app` posée à la création.

- **Require a pull request before merging** ; interdire la suppression, les force push et le push
  direct.
- **Require workflows to pass before merging** : dépôt `<organisation>/socle`, fichier
  `.github/workflows/porte.yml`, référence = **le dernier tag publié** (`vX.Y.Z`, ou mieux son SHA).
  Le workflow s'exécute depuis le dépôt socle, quels que soient les fichiers de la PR. À mettre à
  jour à chaque publication du socle.
- **Require status checks to pass** : `controles / verdict`, source attendue « GitHub Actions ».
  Une fois la porte passée, ce check ne peut venir que de l'appelant publié.
- **Bypass list** : l'équipe des devs seulement. Ni « Repository admin », ni intégration.

### 1.2 Ruleset de push « zone socle » (mêmes dépôts)

**Restrict file paths** sur `.github/**` et `.squelette/**`, avec dérogation pour l'équipe des
devs. Une branche qui touche l'appelant est alors refusée dès le push, avant toute CI. Ce n'est pas
un substitut au §1.1 : une règle de push n'empêche ni le remplacement par un dev ni une modification
passée.

### 1.3 Dépôt `socle`

- Ruleset de tags `v*` : création réservée aux devs, ni modification ni suppression. Les appelants
  et la porte citent le socle par tag : un tag déplacé changerait la CI de toutes les apps.
- Branche `main` : PR obligatoire, check `verdict` de « CI du socle » requis.
- Settings → Actions → General → Access : « Accessible from repositories in the organization »
  (sinon les apps ne peuvent ni appeler le workflow réutilisable ni l'action `outils`).

### 1.4 Réglages Actions de l'organisation

- **Workflow permissions** : « Read repository contents » (le `GITHUB_TOKEN` par défaut est en
  lecture seule ; les workflows du socle déclarent de toute façon `contents: read`).
- Décocher **Allow GitHub Actions to create and approve pull requests**.
- Actions autorisées : celles de `<organisation>`, plus `actions/checkout` et
  `actions/setup-python`, épinglées par SHA (option « Require actions to be pinned to a
  full-length commit SHA » si l'offre la propose). Aucune autre action n'est utilisée par les
  workflows du socle (tests/test_ci.py le vérifie).
- Dépôts privés : ne pas exécuter les workflows des PR venues de forks.

### 1.5 Ce que ces règles ferment, et ce qui reste

- Une PR qui remplace l'appelant, ajoute un workflow ou en retire un : la porte répond C05, la PR
  ne fusionne pas.
- Une zone socle ramenée sous `VERSION_MINIMALE` : la porte répond C02. Pour retirer une version
  (correctif de sécurité), relever `VERSION_MINIMALE` dans `outillage/cadrage.py`, publier, puis
  pointer le ruleset (§1.1) sur le nouveau tag.
- Reste admis : une app restée sur une version entre le minimum et la dernière. Elle est contrôlée
  par le workflow réutilisable de sa version, et c'est voulu : le minimum dit ce qui est encore sûr.
- La porte compare l'appelant au modèle du socle le plus récent, ramené à la version de l'app. Si le
  texte de l'appelant change d'une version à l'autre, les apps plus anciennes sont refusées par la
  porte jusqu'à leur mise à jour. C'est accepté (échec fermé), mais à prévoir à la publication.

## 2. Vérification par le deployer avant toute mise en ligne

La porte du deployer est hors v0.1 (ARCHITECTURE.md §12). Elle est pourtant **bloquante avant la
première app** : sans elle, une règle d'organisation mal posée ou contournée par un admin suffit.
Avant de construire et de lancer un commit d'app (clic « mettre en ligne » du gestionnaire), le
deployer :

1. travaille sur un **SHA de commit** exact de la branche par défaut, jamais sur un nom de branche ;
2. prend le socle à son dernier tag publié (récupéré par SHA, pas par nom de tag modifiable) et
   lance, sur une copie du commit, sans exécuter aucun code de l'app :
   `python3 -I -B <socle>/outillage/cadrage.py --socle <socle> --app <copie> --porte --deploy`.
   Code 0 exigé. Les variables de `deploy.json` y sont contrôlées contre la source unique du
   socle, `<socle>/python/.squelette/variables_reservees.toml` (celle de socle_check, S22 :
   version 1, noms, préfixes et sous-chaînes réservés, `*CLIENT_SECRET*` compris) : rien n'est lu
   dans l'app pour en juger. Une version de ce fichier que `cadrage.py` ne connaît pas est une
   erreur (code 2), jamais un contrôle à moitié ;
3. vérifie par l'API GitHub (Checks) que, **pour ce SHA**, le check run `controles / verdict` est
   `success`, vient de l'application GitHub Actions et appartient à une exécution du fichier
   `.github/workflows/controles.yml`. Le check de la porte (`porte`) doit aussi être `success` ;
4. vérifie la zone socle contre le socle **à la version annoncée par l'app**
   (`.squelette/version`, déjà validée à l'étape 2), `<socle>` étant cette fois le socle à ce tag :
   `python3 -I -B <socle>/scripts/referentiel.py --stack python --sortie <R>`, puis
   `python3 -I -B <socle>/outillage/socle_check manifeste --referentiel <R> --app <copie>`
   (S03). Code 0 exigé à chacune. Le Dockerfile utilisé est donc celui du socle. socle_check se
   lance comme un dossier : `-I` ignore `PYTHONPATH`, et la forme `-m socle_check` ne le
   trouverait pas (tests/test_ci.py lance ces commandes telles qu'écrites ici) ;
5. refuse la mise en ligne au moindre écart et le dit au gestionnaire (« les contrôles de l'app
   n'ont pas tourné comme prévu ; un dev regarde »).

## 3. Machines des sessions de Claude (recommandé, non posé par le socle)

La garde des sessions repose sur les hooks de `.claude/settings.json` (zone socle) et sur la
sandbox de Claude Code. Sur les machines où tournent les sessions, un admin pose en plus
`/etc/claude-code/managed-settings.json` avec `allowManagedHooksOnly`, pour que des réglages
locaux ne désactivent pas ces hooks. Le socle ne pose pas ce fichier : il le recommande. La garantie
reste la CI et les verrous ci-dessus.

Attention : `allowManagedHooksOnly` coupe **aussi les hooks du projet**, donc ceux du socle. Les
réglages gérés doivent alors redéclarer eux-mêmes les quatre hooks de `.claude/settings.json`
(`garde`, `apres_ecriture`, `fin_de_tour`, `debut_de_session`), avec les mêmes événements et les
mêmes commandes ; sans quoi la session tourne sans garde. Le JSON complet à poser est donné dans
`docs/sessions-claude.md`.

## 4. Liste à cocher avant la première app

- [ ] Ruleset de branche « apps » : porte requise (`porte.yml` au dernier tag), check
      `controles / verdict` requis, dérogation devs seulement (§1.1).
- [ ] Ruleset de push « zone socle » sur `.github/**` et `.squelette/**` (§1.2).
- [ ] Tags `v*` du socle protégés ; `main` du socle protégée ; accès Actions ouvert à
      l'organisation (§1.3).
- [ ] `GITHUB_TOKEN` en lecture par défaut ; Actions sans droit d'approuver des PR (§1.4).
- [ ] Deployer : étapes 1 à 5 du §2 avant toute mise en ligne.
- [ ] `temoins/python/uv.lock` versionné par un dev (`uv lock`). En attendant, la CI du socle le
      produit et l'annonce en avertissement.
- [ ] Hachages de `outillage/requirements-outils.txt` générés (`uv pip compile --generate-hashes`).
- [ ] Premier passage de la CI du socle : durée de chaque tranche du job `pieges` (8 tranches
      parallèles, 60 minutes au plus) relevée, et budgets de `scripts/essayer_pieges.py`
      (`BUDGET_*`, estimés sans docker ni GitHub) corrigés d'après elle ; `tests/test_ci.py`
      relie le délai du job à ces budgets.
- [ ] À chaque publication du socle : ruleset (§1.1) pointé sur le nouveau tag ;
      `VERSION_MINIMALE` relevée si la publication corrige une faille.
