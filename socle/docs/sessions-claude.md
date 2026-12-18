# Sessions de Claude : ce que le socle protège, ce que l'admin doit poser

Pour les admins des machines où tournent les sessions de Claude Code sur les apps du socle (et
sur les amorces). Le socle pose les protections du dépôt ; il ne peut pas poser celles de la
machine. Ce document dit ce qui manque, pourquoi, et quoi écrire.

Plateforme recommandée : **Linux**, avec un compte dédié aux sessions (le compte `claude` de la
VM). La sandbox de Claude Code y est la plus complète, et le shell des commandes est bash. Sous
macOS, la sandbox reste la protection principale ; la garde (section 1) n'y est qu'une défense en
profondeur.

## 1. Ce que le socle pose dans chaque dépôt

`.claude/settings.json` (zone socle, figé, vérifié par S03 en CI) contient :

- **la garde** (`garde.py`, hook `PreToolUse`, `onFailure: "block"`) : avant chaque Write, Edit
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
  Claude ne propose aucune commande « ! ». Elle échoue fermée : panne, Python trop ancien ou délai
  dépassé valent refus ;
- **le contrôle après écriture** (`apres_ecriture.py`) et **le contrôle de fin de tour**
  (`fin_de_tour.py`) : socle_check (et ruff) sur ce que Claude vient d'écrire. Après chaque
  commande, le contrôle après écriture cherche aussi un fichier de consignes de Claude apparu
  hors de sa place (`app/pages/CLAUDE.md`, `docs/.claude/`...) : du code lancé par la session
  (tests, essais) a pu l'écrire, et la sandbox ne couvre que la racine ;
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
- **la sandbox de Claude Code** (`sandbox.enabled`, `failIfUnavailable`,
  `allowUnsandboxedCommands: false`) : chaque commande de Claude tourne dans un bac à sable où
  la zone socle, `GNUmakefile`, `makefile`, `.git/hooks`, `.git/config`, `.git/info`,
  `.git/modules`, `.git/worktrees`, et les fichiers qui feraient lire à git un autre dossier
  (`.git/commondir`, `.git/gitdir`, `.git/config.worktree`, `.git/objects/info/`, où vivent les
  `alternates`) ou vers un autre dépôt distant que celui de la configuration (`.git/remotes/`,
  `.git/branches/` : un `git push` tapé par la personne les lirait) sont en lecture seule. Le reste de `.git` (`refs`, `objects`, `index`) reste en
  écriture : `git commit` en a besoin. C'est elle, et non la garde, qui empêche réellement l'écriture : la garde guide
  Claude et refuse tôt, la sandbox tient même quand la garde se trompe sur une commande ;
- **l'environnement de la session** (`env`) : `CLAUDE_CODE_SHELL=/bin/bash`, car le
  sous-langage de la garde est un sous-langage de bash (zsh, shell par défaut de macOS, lit
  autrement `>!`, `${(e)x}`, `=(...)`, `*(e:...:)`...) ; et `UV_CACHE_DIR=.cache/uv`, le cache de uv propre à l'app
  (`make` le pose aussi, en chemin absolu). Le cache commun de la personne (`~/.cache/uv`)
  n'est jamais ouvert en écriture à la sandbox : du code lancé dans la sandbox (tests métier)
  pourrait y modifier des paquets, que uv réutiliserait ensuite hors sandbox, dans tous les
  projets de la personne.

Une amorce (dépôt de cadrage, sans code) n'a que la garde et la sandbox : écriture dans `docs/`
seulement (`.md` et `cadrage.toml`), même sous-langage que dans une app (même lecteur, au
caractère près), sans heredoc, git sans forcer ni viser `main` avec ses options en liste fermée.
Avant chaque action, sa garde cherche aussi un fichier de consignes hors de sa place
(`docs/sous/CLAUDE.md`...) ou un lien vers un dossier hors de l'amorce, et refuse tout, lectures
comprises, tant qu'il est là ; ses lectures
(`Read`, `Glob`, `Grep`, que son `matcher` lui envoie) suivent les règles de l'app. Avant chaque
commande, elle vérifie `.git` : un `.git` qui n'est pas un dossier, un `commondir`, `gitdir`,
`config.worktree` ou `objects/info/alternates`, un distant à l'ancienne (`.git/remotes/`,
`.git/branches/` non vide), un crochet actif ou un réglage git qui ferait exécuter un programme
bloquent toute commande, et Claude dit à la personne de ne rien taper (ni `!git push`, ni
`!gh pr create`) avant qu'un dev ait regardé. Ses options de git sont, comme dans l'app, une
liste par sous-commande, sans `--output` ni `-o`.

La CI du socle reste seule juge de ce qui est fusionné. Ces protections servent le poste : ce
qu'une session pourrait casser ou exécuter avant toute demande de fusion.

## 2. Pourquoi cela ne suffit pas

Ce sont des réglages **de projet**. Claude Code les combine avec ceux de l'utilisateur
(`~/.claude/settings.json`) et ceux, locaux, de `.claude/settings.local.json`, que git ignore et
que la CI ne voit jamais. Ce fichier local peut contenir :

- `"disableAllHooks": true` : plus aucun hook du projet ne tourne, garde comprise ;
- `"sandbox": {"enabled": false}` ou d'autres chemins en écriture ;
- `"permissions": {"defaultMode": "bypassPermissions"}`, `"hooks"`, `"env"`...

Il suffit qu'il existe une fois (posé par une personne pressée, un outil, ou une session qui a
trouvé un détour) pour que toutes les sessions suivantes tournent sans garde, sans trace dans le
dépôt. Un hook ne peut pas le détecter quand il est lui-même coupé ; `make verifier` le signale
en premier contrôle (`.claude/hooks/_etat_session.py`), mais seulement si quelqu'un le lance.

Seuls les **réglages gérés** (managed settings), posés par l'admin de la machine, l'emportent
sur tous les autres et ne se modifient pas depuis une session.

## 3. Réglages gérés recommandés

Fichier, propriété de root (ou de l'administrateur), lisible par tous, non modifiable par
l'utilisateur :

| Système | Chemin |
|---|---|
| Linux, WSL | `/etc/claude-code/managed-settings.json` |
| macOS | `/Library/Application Support/ClaudeCode/managed-settings.json` |
| Windows | `C:\Program Files\ClaudeCode\managed-settings.json` |

Contenu recommandé (complet : avec `allowManagedHooksOnly`, les hooks du projet ne tournent plus,
ils sont donc tous redéclarés ici) :

```json
{
  "permissions": {
    "disableBypassPermissionsMode": "disable"
  },
  "env": {
    "CLAUDE_CODE_SHELL": "/bin/bash"
  },
  "allowManagedHooksOnly": true,
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Read|Glob|Grep|Edit|Write|MultiEdit|NotebookEdit|Bash|PowerShell",
        "hooks": [
          {
            "type": "command",
            "command": "test -f \"$CLAUDE_PROJECT_DIR/.squelette/stack.toml\" || exit 0; exec python3 -I -B -S \"$CLAUDE_PROJECT_DIR/.claude/hooks/garde.py\"",
            "timeout": 60,
            "onFailure": "block"
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit|Bash",
        "hooks": [
          {
            "type": "command",
            "command": "test -f \"$CLAUDE_PROJECT_DIR/.squelette/stack.toml\" || exit 0; test -f \"$CLAUDE_PROJECT_DIR/.claude/hooks/apres_ecriture.py\" || exit 0; exec python3 -I -B -S \"$CLAUDE_PROJECT_DIR/.claude/hooks/apres_ecriture.py\"",
            "timeout": 180,
            "onFailure": "block"
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "test -f \"$CLAUDE_PROJECT_DIR/.claude/hooks/fin_de_tour.py\" || exit 0; exec python3 -I -B -S \"$CLAUDE_PROJECT_DIR/.claude/hooks/fin_de_tour.py\"",
            "timeout": 300
          }
        ]
      }
    ],
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "test -f \"$CLAUDE_PROJECT_DIR/.claude/hooks/debut_de_session.py\" || exit 0; exec python3 -I -B -S \"$CLAUDE_PROJECT_DIR/.claude/hooks/debut_de_session.py\"",
            "timeout": 60
          }
        ]
      }
    ]
  },
  "sandbox": {
    "enabled": true,
    "failIfUnavailable": true,
    "allowUnsandboxedCommands": false,
    "network": {
      "allowedDomains": ["pypi.org", "files.pythonhosted.org", "github.com", "*.localhost"]
    }
  }
}
```

Pourquoi chaque clé :

- **`allowManagedHooksOnly`** : seuls les hooks des réglages gérés tournent ; un
  `disableAllHooks` ou des `hooks` posés dans un réglage local ou utilisateur ne les coupent
  plus. Attention : avec cette clé, les hooks déclarés dans le `.claude/settings.json` du projet
  **ne tournent plus** ; c'est pourquoi les quatre hooks du socle (garde, contrôle après
  écriture, fin de tour, début de session) sont redéclarés ici, avec les mêmes déclencheurs que
  dans le projet. Ils pointent vers les fichiers du dépôt (zone socle, figée, protégée par la
  sandbox et vérifiée en CI). Le `test -f .squelette/stack.toml` laisse passer les dépôts qui ne
  viennent pas du socle, si la machine sert aussi à autre chose ; sur une machine dédiée,
  retirez-le (la garde absente bloque alors tout, ce qui est voulu). L'amorce n'a que la garde :
  les autres hooks sautent faute de fichier.
- **`env`** : `CLAUDE_CODE_SHELL` force bash, même si le shell de la personne est zsh. Le
  `.claude/settings.json` du socle le pose déjà ; un réglage géré ne peut pas être levé.
- **`sandbox` géré** : un réglage local ne peut plus la couper ni l'élargir. Avec
  `allowUnsandboxedCommands: false`, aucune commande de Claude ne sort de la sandbox, et seule
  une liste `sandbox.excludedCommands` des réglages gérés peut en exempter (celle d'un projet ne
  compte pas). N'ajoutez pas `~/.cache/uv` (ni aucun dossier hors de l'app) en écriture : le
  cache de uv des sessions est dans l'app (`.cache/uv`, ignoré par git), où la sandbox écrit
  déjà. `failIfUnavailable` : si la sandbox ne démarre pas (dépendance manquante sous Linux,
  WSL1), Claude Code refuse de lancer des commandes plutôt que de les lancer sans elle.
- **`network.allowedDomains`** : sans liste, chaque nouveau domaine fait l'objet d'une demande
  à la personne. Adaptez à votre miroir de paquets ; n'ajoutez pas de domaine « au cas où ».
- **`disableBypassPermissionsMode`** : interdit le mode qui accepte tout sans demander. Le
  `.claude/settings.json` du socle le pose déjà, mais un réglage géré ne peut pas être levé.

## 4. Ce que la personne fait elle-même : les commandes « ! »

Dans la sandbox, `git push` et `gh` n'ont pas les accès de la personne (trousseau, jeton) : la
poussée de branche et la demande de fusion échouent. Les consignes de Claude lui disent alors de
demander à la personne de taper, dans Claude Code :

```
!git push -u origin <branche>
!gh pr create --fill
```

Le préfixe `!` lance la commande dans le terminal de la personne, hors de la sandbox et sans
passer par la garde : c'est elle qui agit. Même chose pour remettre un fichier du socle abîmé :
la commande prévue est `make remettre fichier=<chemin>` (la garde l'autorise), mais la sandbox
interdit d'écrire en zone socle ; la commande le dit et affiche la commande exacte à taper :

```
!make -r -R -C <dossier de l'app> -f Makefile remettre fichier=<chemin>
```

`-f Makefile` est voulu : sans lui, make lirait d'abord un `GNUmakefile` ou un `makefile` s'il
en existait un, et sa recette tournerait hors sandbox (la garde et la sandbox empêchent la
session d'en créer ; la commande ne compte pas dessus). `-r -R` aussi : sans règle ni variable
implicite, aucun fichier de l'app (`s.Makefile`, `RCS/Makefile,v`...) ne peut faire « refaire »
le Makefile par un programme lancé hors sandbox ; le Makefile les coupe déjà lui-même
(`MAKEFLAGS`, `.SUFFIXES:`, `Makefile: ;`), mais GNU make 3.81 (macOS) n'applique pas
`MAKEFLAGS` à lui-même. La commande ne remet que la version dont
l'empreinte est celle du manifeste du socle, prise dans git ; sinon elle demande un dev.

Seules ces commandes se donnent à taper avec `!` quand la sandbox les bloque : jamais une
commande qui lance les tests ou les migrations de l'app, ou lit son `pyproject.toml`
(`make verifier`, `make migration`, `make verrou`, `uv run pytest`). Hors sandbox, le code écrit
par la session tournerait avec les droits de la personne ; les consignes de Claude le disent, et
si une telle commande échoue dans la sandbox, elle se signale au dev (`make demande-dev`).
`make essayer`, que la personne lance pour regarder l'app dans son navigateur, fait tourner
l'app hors sandbox quand elle le tape elle-même (section 6). Par précaution, `make verrou` ne construit
aucun paquet (`uv lock --no-config --no-build`, comme la CI) et ne lance uv qu'une fois
`pyproject.toml` accepté par socle_check (S05, S24 : ni `[tool]`, ni chemin, ni URL).

Variante pour l'admin : lister `git push` et `gh pr create` dans `sandbox.excludedCommands` des
réglages gérés. C'est plus fluide, mais ces commandes tournent alors hors sandbox à la demande de
Claude ; la garde les contrôle encore (pas de poussée forcée, jamais vers `main`, pas de
`--receive-pack`, options en liste fermée), la sandbox non.

## 5. À éviter sur ces machines

- **Lancer `claude` depuis un environnement Python activé** (venv de l'app, conda...) : les hooks
  tournent hors sandbox avec le `python3` trouvé dans le PATH. Lancés en `python3 -I -B -S`, ils
  ignorent les `site-packages` et leurs fichiers `.pth`, mais un `python3` remplacé dans un venv
  que la session peut écrire serait exécuté tel quel. Lancez `claude` depuis un terminal neuf.
- **Ajouter des chemins en écriture à la sandbox** pour « débloquer » une session : le socle et
  `.git/` y sont en lecture seule à dessein, et un dossier commun (cache de uv, de pip, de npm)
  ouvert en écriture ferait passer du code de la sandbox vers les autres projets de la personne.
- **Désactiver un hook** parce qu'il refuse : un refus a toujours un message ; une garde trop
  stricte se signale au dev du socle (`make demande-dev`).

## 6. Ce qui reste hors d'atteinte

- Sans réglages gérés, un `.claude/settings.local.json` peut tout couper (section 2). Le
  contrôle de début de session et `make verifier` le signalent ; ils ne l'empêchent pas.
- La garde est une analyse de texte : elle couvre un sous-langage de bash, une liste fermée de
  programmes et d'options. Python, pytest, mypy, alembic et ruff passent par `make` (ou
  `uv run pytest tests/...` depuis la racine) ; mais les tests métier exécutent du code
  arbitraire. Ce code tourne dans la sandbox ; c'est elle qui protège le poste, et la CI qui
  protège la branche principale.
- Ce code peut écrire un fichier de consignes de Claude dans un sous-dossier : la sandbox ne
  couvre que ceux de la racine. Il est signalé après la commande, au début de la session, en fin
  de tour et par `make verifier`, et la garde refuse toute action tant qu'il est là ; c'est la
  personne qui le supprime. Dans `.venv/` et `.cache/`, seuls `CLAUDE.md`, `CLAUDE.local.md` et
  `.claude/` sont cherchés : un `AGENTS.md` livré par un paquet n'est pas signalé (Claude Code ne
  le charge pas de lui-même), et la garde en refuse la lecture.
- Ce que uv écrit vraiment dans `.venv/` et `.cache/` (liens, peut-être en chemin absolu) n'a
  pas été relevé sur une vraie session : la garde ne signale aucun lien qu'ils contiennent, mais
  refuse toute lecture à travers un lien. Que `Glob` et `Grep` de Claude Code suivent ces liens
  n'est pas vérifié non plus.
- `make migration` pose les valeurs fictives des variables de `deploy.json` dans le seul
  processus qui lance alembic (`scripts/migrer.py`), le temps de charger les réglages, puis les
  retire : ni uv, ni alembic, ni les programmes qu'il lance (ruff) ne les voient. Le lanceur
  compte sur le cache de `socle.reglages.reglages()` ; un test du dépôt le vérifie. `make
  essayer` fait de même pour ses migrations (`scripts/migrer.py`), puis donne des valeurs
  fictives aux seules variables obligatoires absentes de l'environnement, et seulement à l'app
  (uvicorn) ; une vraie valeur se pose dans le terminal de la personne avant `make essayer`.
- Sous macOS, si `CLAUDE_CODE_SHELL` n'est pas pris en compte (version de Claude Code), les
  commandes tournent dans zsh. Le sous-langage exclut les formes propres à zsh (`>!`, `=(...)`,
  `${(...)...}`, `=commande`, `^`, `~` et `#` hors guillemets) ; la sandbox reste la vraie
  protection.
- Les alias et fonctions du shell de la personne (repris par Claude Code dans l'instantané de
  son shell) restent hors de portée de la garde : un alias `ls` qui ferait autre chose tournerait
  tel quel, dans la sandbox.
- Les commandes `!` et les hooks eux-mêmes tournent hors sandbox, avec les droits de la
  personne. `make essayer`, tapé par la personne pour regarder l'app, fait tourner hors sandbox
  le code écrit par la session.
- La configuration git globale (`~/.gitconfig`) et les réglages utilisateur de Claude Code
  appartiennent à la personne ; la garde et la sandbox empêchent Claude de les écrire, pas la
  personne.
