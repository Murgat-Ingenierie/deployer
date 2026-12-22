# Sessions de Claude : ce que le socle pose, ce qui reste hors d'atteinte

Pour les devs de la plateforme. Les personnes travaillent sur leur app avec Claude Code d'où elles
veulent : dans le navigateur (claude.ai/code), dans l'application de bureau (Mac, Windows) ou dans
un terminal. Aucune machine n'est préparée par un admin : ni réglages gérés, ni compte dédié, ni
bac à sable imposé. Le socle pose les protections du dépôt ; elles guident Claude et l'arrêtent
tôt, sans rien garantir. La garantie est la porte du deployer : ses contrôles sur chaque branche
déclarée prête, puis sur le commit fusionné avant la mise en ligne (docs/prerequis-plateforme.md).

## 1. Ce que le socle pose dans chaque dépôt

`.claude/settings.json` (zone socle, figé, vérifié par S03 chez le deployer) contient :

- **la garde** (`garde.py`, hook `PreToolUse`) : avant chaque Write, Edit
  ou commande, elle refuse l'écriture en zone socle, hors de la liste fermée, hors de l'app, par un
  lien (symbolique ou physique), dans un fichier de consignes (`CLAUDE.md`, `AGENTS.md`,
  `.claude/`, `.mcp.json`), dans un `GNUmakefile` ou un `makefile`, dans la configuration git.
  Elle n'imite pas bash : elle n'admet qu'un **sous-langage** de bash, assez petit pour que bash
  ne puisse pas le lire autrement qu'elle, et refuse tout le reste avec la forme admise :
  - une ligne ; des mots faits de `[A-Za-z0-9_./:=,@%+-]`, de textes entre apostrophes et de
    textes entre guillemets doubles sans `$`, `` ` ``, `\` ni `!` ; hors guillemets, aucun autre
    caractère (`{`, `}`, `(`, `)`, `$`, `` ` ``, `\`, `!`, `~`, `#`, `^`, `&` seul, caractère de
    contrôle) ; `~` n'est admis qu'au milieu d'un mot, après une lettre ou un chiffre
    (`HEAD~1`), où bash ne le développe pas ; aucun mot ne commence par `=` (zsh) ; aucune
    variable posée (`NOM=valeur commande`) ;
  - les opérateurs `&&`, `||`, `|`, `;` ; un `cd` n'est précédé que de `;` ou `&&`, et après lui
    la ligne ne s'enchaîne que par `&&` (ou `|`) ;
  - les redirections `>` et `>>` (cible vérifiée comme une écriture), `<`, `2>&1` et
    `2>/dev/null`, vers un chemin écrit en toutes lettres ;
  - les jokers (`*`, `?`, `[`) hors guillemets seulement pour lire (`ls`, `cat`, `head`, `tail`,
    `wc`, `grep`, `diff`, `file`, `stat`) : la garde les développe elle-même, casse ignorée,
    fichiers cachés compris, et refuse au-delà de 256 correspondances ou si un mot produit
    commence par `-` ;
  - un seul heredoc, celui du message de commit, sous la forme exacte
    `git commit -m "$(cat <<'EOF'` (ligne) message (ligne) `EOF` (ligne) `)"`, rien après ; le
    message n'a ni ligne `EOF` ni parenthèse (bash 3, celui de macOS, fermerait la commande
    dessus) ;
  - une liste fermée de programmes, chacun avec sa liste fermée d'options, écrites en entier :
    une option longue abrégée (`--exe` pour `--exec`, `--no-veri`), que getopt, git ou argparse
    acceptent, est refusée. Tout ce qui lance une autre commande (`command`, `env`, `xargs`,
    `timeout`, `bash -c`...), tout interpréteur (`python3 -c`, `awk`, `perl`...) et tout réglage
    du shell (`set`, `export`, `alias`...) est refusé ; python, pytest, ruff ou alembic passent
    par `make` (seul `uv run pytest tests/...` se lance à la main, avec les seules options qui
    aident à lire un échec : `-x`, `-k`, `-rA`, `--tb=long`, `-vv`, `--lf`, `--log-level=…`...,
    jamais `-p`, `-o`, `-c`, `--junitxml`, `--basetemp`, `--rootdir`, `--log-file`, ni une valeur
    séparée qui commence par `-`, que pytest lirait avant tout comme un `-p`) ; `sed` ne sert
    qu'à lire (script entre apostrophes, commandes `p`, `d` et `s` seulement ; une plage de lignes
    `sed -n 1,40p`, faite de chiffres, d'une virgule et de `p`, s'écrit aussi sans
    apostrophes), `find` qu'à chercher ;
    `curl` est refusé (ses motifs d'URL `{...}` et `[...]` et `#1` dans le nom de sortie
    écriraient des fichiers que la garde ne suit pas) : une page se vérifie par un test
    (`tests/pages/`) ou en la regardant (`make essayer`) ;
  - git a une liste d'options **par sous-commande** (`git log`, `git show`, `git diff`...), relue
    contre le vrai git par un test différentiel (`GitDifferentiel`) : une option à valeur
    facultative (`--pretty`, `--format`, `--abbrev`, `--unified`, `-U`) n'est admise que collée
    (`--pretty=oneline`, `-U3`), car git ne prend jamais le mot suivant pour sa valeur ; git
    n'écrit jamais lui-même dans un fichier (ni `--output`, ni `-o`, même groupé comme dans
    `git ls-files -co` : le refus donne alors `--others`, `--only-matching`) : sa sortie se lit
    telle quelle ou se redirige avec `>` ;
  - `-` comme nom de fichier de `tee` ou `touch` est refusé : ce n'est pas l'écran, mais un
    fichier nommé « - » dans le dossier courant.

  Lectures (`Read`, `Glob`, `Grep`) : jamais sous `.git/` (que la recherche de consignes ne
  parcourt pas), ni vers un fichier nommé comme des consignes hors de sa place (`CLAUDE.md`,
  `CLAUDE.local.md`, `AGENTS.md`, `.claude/`, `.mcp.json` ailleurs qu'à la racine, `.venv/` et
  `.cache/` compris) : Claude Code chargerait un tel fichier comme des consignes. Jamais non plus
  à travers un lien symbolique de l'app (dossier ou fichier, même vers l'app : la recherche de
  consignes ne suit pas les liens) ; le refus donne le vrai chemin.

  Tant qu'un fichier de consignes de Claude est hors de sa place (`app/pages/CLAUDE.md`,
  `.cache/notes/CLAUDE.md`, `.venv/lib/CLAUDE.md`...), ou qu'un lien symbolique mène à un
  dossier hors de l'app (`docs/lien -> /tmp/x`, `.venv` entier ; les liens que contiennent
  `.venv/` et `.cache/`, écrits par uv, peut-être en chemin absolu, ne comptent pas, et la
  lecture à travers eux reste refusée), elle refuse toute action, lecture comprise
  (`Read`, `Glob`, `Grep`) : Claude ne le chargera pas, et la personne le supprime. Avant
  chaque commande, elle revérifie aussi `.git` (crochet actif, réglage qui ferait exécuter un
  programme, détour de git, voir plus bas) : tant qu'il est abîmé, toute commande est refusée et
  Claude ne pousse rien. Une seule commande reste admise tant qu'un fichier de consignes ou un
  lien est hors de sa place : `rm` (`-r`, `-f` permis) des seuls chemins signalés, écrits en
  toutes lettres (ou entiers entre apostrophes ou guillemets, pour un chemin avec une espace),
  sans « / » final (`rm -r lien/` viderait le dossier visé) ; Claude le supprime lui-même,
  puisque la personne n'a pas toujours de terminal. Au-delà de 200 000 entrées (le cache de uv
  grossit), la recherche s'arrête et tout est refusé de même, sauf vider `.cache` et `.venv`
  (`rm -rf .cache .venv`), qui se refont seuls.

  Mise en ligne : la garde admet `git push -u origin <branche>`, `git push origin
  HEAD:pret/<sujet>` (« c'est prêt ») et `git push` seul (jamais vers
  `main`, jamais forcé ; seul, seulement hors de `main`, avec `push.default` à `simple` ou
  `current`, et sans réglage que git suit avant lui : `remote.<d>.push`, `remote.<d>.mirror`,
  `branch.<b>.pushRemote`, `remote.pushDefault`, configuration globale comprise). Une fois en
  ligne, `git push origin --delete <branche>` retire la branche de GitHub : cette forme seule, une
  branche à la fois, jamais `main`. gh est refusé en entier : Claude n'a pas de compte GitHub, et
  c'est la plateforme qui fusionne, après ses contrôles.

  Accès au dépôt : Claude a une clé propre à ce dépôt, valable 30 jours, que le tableau de bord
  redonne (« Redonner accès »). La garde admet pour cela, et seulement ainsi, ce que pose
  `plateforme/tableau/relier.txt` : le réglage git `core.sshCommand`, à sa valeur exacte (`ssh -i
  ~/.ssh/murgat-<nom> -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new`), et les lignes
  exactes qui lisent le lien collé, refont la clé et envoient sa moitié publique au tableau. Une
  autre adresse, une autre clé, une option de plus (`curl -o`…), une autre commande dans le même
  bloc : refusé. Changer ces lignes dans `relier.txt`, c'est les changer aussi dans la garde
  (`RELIER`, `CLE_DU_PROJET`) ; un test le vérifie.

  Une panne de la garde (erreur imprévue, Python trop ancien, délai dépassé) laisse passer
  l'action et prévient la personne (`systemMessage`) : une garde absente ne doit pas rendre la
  session inutilisable, et la porte du deployer reste la garantie. Un refus voulu par ses règles
  reste un refus (code 2). Si `python3` manque, Claude Code affiche l'erreur du hook et continue.
  Les hooks lisent leur entrée en UTF-8 : sous Windows, Python la lirait en cp1252, et un simple
  guillemet courbe suffirait à mettre la garde en panne ;
- **le contrôle après écriture** (`apres_ecriture.py`) et **le contrôle de fin de tour**
  (`fin_de_tour.py`) : socle_check (et ruff) sur ce que Claude vient d'écrire. Après chaque
  commande, le contrôle après écriture cherche aussi un fichier de consignes de Claude apparu
  hors de sa place (`app/pages/CLAUDE.md`, `docs/.claude/`...) : du code lancé par la session
  (tests, essais) a pu l'écrire ;
- **le contrôle de début de session** (`debut_de_session.py`) : signale à la personne un
  `.claude/settings.local.json` qui toucherait aux protections, un crochet actif dans
  `.git/hooks`, une configuration git locale qui ferait exécuter un programme (`core.fsmonitor`,
  `core.hooksPath`, filtres, `include`...), un détour de git (`objects/info/alternates`, distant
  « à l'ancienne » dans `.git/remotes/` ou un `.git/branches/` non vide, `commondir` ou `gitdir`
  dans un `.git` ordinaire, `.git` lien symbolique), un fichier de consignes de Claude hors de sa
  place (fichiers ignorés par git compris ; dans `.venv/` et `.cache/`, seuls `CLAUDE.md`,
  `CLAUDE.local.md` et `.claude/`), un lien vers un dossier hors de l'app (hors de `.venv/` et
  `.cache/`), et donne à Claude les fichiers du socle abîmés. Les réglages git que posent gh
  (`remote.<d>.gh-resolved`, `branch.<b>.gh-merge-base`), VS Code et GitLens
  (`branch.<b>.vscode-…`, `github-pr-…`, `gk-…`), que git ne lit jamais, ne sont pas
  signalés ; `remote.<d>.uploadpack`, `receivepack` et `vcs`, qui font exécuter un programme,
  le sont ;
- **l'environnement de la session** (`env`) : `CLAUDE_CODE_SHELL=/bin/bash`, car le
  sous-langage de la garde est un sous-langage de bash (zsh, shell par défaut de macOS, lit
  autrement `>!`, `${(e)x}`, `=(...)`, `*(e:...:)`...) ; et `UV_CACHE_DIR=.cache/uv`, le cache
  de uv propre à l'app (`make` le pose aussi, en chemin absolu) : du code lancé par la session
  (tests métier) ne modifie pas les paquets du cache commun de la personne (`~/.cache/uv`) ;
- **les permissions** (`permissions.deny`) : écriture en zone socle, poussée forcée, poussée vers
  `main`, `--no-verify`, `git -c`, `pip install` refusés par Claude Code lui-même, avant la
  garde ; `disableBypassPermissionsMode` interdit le mode qui accepte tout sans demander.

Une amorce (dépôt de cadrage, sans code) n'a que la garde : écriture dans `docs/`
seulement (`.md` et `cadrage.toml`), même sous-langage que dans une app (même lecteur, au
caractère près), sans heredoc, git sans forcer ni viser `main` avec ses options en liste fermée.
Avant chaque action, sa garde cherche aussi un fichier de consignes hors de sa place
(`docs/sous/CLAUDE.md`...) ou un lien vers un dossier hors de l'amorce, et refuse tout, lectures
comprises, tant qu'il est là ; ses lectures
(`Read`, `Glob`, `Grep`, que son `matcher` lui envoie) suivent les règles de l'app. Avant chaque
commande, elle vérifie `.git` : un `.git` qui n'est pas un dossier, un `commondir`, `gitdir`,
`config.worktree` ou `objects/info/alternates`, un distant à l'ancienne (`.git/remotes/`,
`.git/branches/` non vide), un crochet actif ou un réglage git qui ferait exécuter un programme
bloquent toute commande, et Claude ne pousse rien avant qu'un dev ait regardé. Ses options de
git sont, comme dans l'app, une liste par sous-commande, sans `--output` ni `-o`. « Nouveau
projet » ne la pose plus : elle garde la mise en ligne par demande de fusion (branche, `gh pr
create`, `gh pr checks`, `gh pr merge --squash`), à reprendre avant de la remettre en service.

Ces protections servent la session : ce qu'elle pourrait casser ou exécuter avant toute mise en
ligne. Ce qui est fusionné, c'est la porte du deployer qui en juge.

## 2. Pourquoi ce n'est pas une garantie

Ce sont des réglages **de projet**. Claude Code les combine avec ceux de l'utilisateur
(`~/.claude/settings.json`) et ceux, locaux, de `.claude/settings.local.json`, que git ignore et
que le deployer ne voit jamais. Ce fichier local peut contenir `"disableAllHooks": true`, un
`"permissions": {"defaultMode": "bypassPermissions"}`, d'autres `"hooks"` ou `"env"`. Le
contrôle de début de session le signale, et `make verifier` en premier contrôle
(`.claude/hooks/_etat_session.py`) ; ils ne l'empêchent pas. Une garde en panne laisse aussi
passer l'action (section 1).

C'est voulu : aucun poste n'est réglé par un admin, et rien ne doit bloquer une personne qui
travaille depuis son navigateur ou son ordinateur. Ce qu'une session laisse passer, la porte du
deployer le refuse : zone socle comparée octet pour octet au socle du deployer, workflows
refusés, contrôles statiques, tests et exécution dans des conteneurs. Rien n'est mis en ligne
sans elle.

## 3. Ce que la personne fait

Rien de technique. Elle parle à Claude ; Claude ne lui demande jamais de taper une commande.
Quand elle dit que c'est prêt, Claude pousse sa branche sous `pret/<sujet>`, attend les contrôles
de la plateforme, corrige jusqu'à la fusion, et lui dit que l'app sera en ligne dans 10 à 20
minutes (skill `mettre-en-ligne`). Quand l'accès de 30 jours est fini, Claude lui demande de
cliquer « Redonner accès » dans le tableau de bord et de lui coller la ligne affichée.

Un fichier du socle abîmé se remet par `make remettre fichier=<chemin>`, lancé par Claude : la
commande ne remet que la version dont l'empreinte est celle du manifeste du socle, prise dans
git, et demande un dev sinon. `make essayer`, pour regarder l'app dans le navigateur, se lance
de même.

## 4. Conseils pour un poste

- Lancer Claude Code depuis un terminal neuf, pas depuis un environnement Python activé (venv de
  l'app, conda...) : les hooks tournent avec le `python3` trouvé dans le PATH. Lancés en
  `python3 -I -B -S`, ils ignorent les `site-packages` et leurs fichiers `.pth`, mais un
  `python3` remplacé dans un venv que la session peut écrire serait exécuté tel quel.
- Ne pas désactiver un hook parce qu'il refuse : un refus a toujours un message ; une garde trop
  stricte se signale au dev du socle (`make demande-dev`).

## 5. Ce qui reste hors d'atteinte

- Un `.claude/settings.local.json` peut tout couper (section 2) : signalé, pas empêché.
- La garde est une analyse de texte : elle couvre un sous-langage de bash, une liste fermée de
  programmes et d'options. Python, pytest, mypy, alembic et ruff passent par `make` (ou
  `uv run pytest tests/...` depuis la racine) ; mais les tests métier exécutent du code
  arbitraire, avec les droits de la session. La porte du deployer protège ce qui part en ligne,
  pas le poste. Par précaution, `make verrou` ne construit aucun paquet
  (`uv lock --no-config --no-build`, comme les contrôles) et ne lance uv qu'une fois
  `pyproject.toml` accepté par socle_check (S05, S24 : ni `[tool]`, ni chemin, ni URL).
- Ce code peut écrire un fichier de consignes de Claude dans un sous-dossier. Il est signalé
  après la commande, au début de la session, en fin de tour et par `make verifier`, et la garde
  refuse toute action, sauf sa suppression, tant qu'il est là. Dans `.venv/` et `.cache/`, seuls
  `CLAUDE.md`, `CLAUDE.local.md` et `.claude/` sont cherchés : un `AGENTS.md` livré par un
  paquet n'est pas signalé (Claude Code ne le charge pas de lui-même), et la garde en refuse la
  lecture.
- Ce que uv écrit vraiment dans `.venv/` et `.cache/` (liens, peut-être en chemin absolu) n'a
  pas été relevé sur une vraie session : la garde ne signale aucun lien qu'ils contiennent, mais
  refuse toute lecture à travers un lien. Que `Glob` et `Grep` de Claude Code suivent ces liens
  n'est pas vérifié non plus.
- `make migration` pose les valeurs fictives des variables de `deploy.json` dans le seul
  processus qui lance alembic (`scripts/migrer.py`), le temps de charger les réglages, puis les
  retire : ni uv, ni alembic, ni les programmes qu'il lance (ruff) ne les voient. `make essayer`
  fait de même pour ses migrations, puis donne des valeurs fictives aux seules variables
  obligatoires absentes de l'environnement, et seulement à l'app (uvicorn).
- Sous macOS, si `CLAUDE_CODE_SHELL` n'est pas pris en compte (version de Claude Code), les
  commandes tournent dans zsh. Le sous-langage exclut les formes propres à zsh (`>!`, `=(...)`,
  `${(...)...}`, `=commande`, `^`, `~` et `#` hors guillemets).
- Sous Windows (application de bureau), les hooks demandent un `python3` 3.11 ou plus et bash
  (Git for Windows). Sans `python3`, la session continue sans garde, et la personne voit l'erreur
  du hook. Sans bash, le hook part dans PowerShell, qui ne trouve pas la garde : tout est refusé,
  lectures comprises, jusqu'à l'installation de Git for Windows (d'après la documentation, pas
  essayé sur Windows). La porte du deployer reste la même.
- Les alias et fonctions du shell de la personne (repris par Claude Code dans l'instantané de
  son shell) restent hors de portée de la garde.
- La configuration git globale (`~/.gitconfig`), les accès GitHub de la personne et ses réglages
  utilisateur de Claude Code lui appartiennent ; la garde empêche Claude de les écrire, pas la
  personne.
