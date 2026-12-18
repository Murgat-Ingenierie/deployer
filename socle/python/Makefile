# Commandes de l'app (zone socle : ne pas modifier). « make » seul affiche l'aide.
# nom, message, sujet, fichier, classe, modele, sans_table, email et roles arrivent par
# l'environnement ("$$nom") : jamais recopiés dans une commande. Ils sont figés tels quels
# (override := $(value ...)) avant toute autre ligne : make ne développe jamais leur valeur
# (« nom='$(shell ...)' » reste du texte), ni pour les recettes ni pour les $(shell ...) de ce
# fichier.
override nom := $(value nom)
override message := $(value message)
override sujet := $(value sujet)
override fichier := $(value fichier)
override classe := $(value classe)
override modele := $(value modele)
override sans_table := $(value sans_table)
override email := $(value email)
override roles := $(value roles)
export nom message sujet fichier classe modele sans_table email roles

# Aucune règle ni variable implicite de make : un fichier de l'app (s.Makefile, RCS/Makefile,v,
# Makefile.c...) ne fait jamais refaire le Makefile ni lancer un programme. MAKEFLAGS couvre GNU
# make 4 ; « .SUFFIXES: » et « Makefile: ; » couvrent aussi GNU make 3.81 (macOS), qui ne relit
# pas MAKEFLAGS ; la commande donnée à la personne passe en plus -r -R (scripts/remettre.py).
MAKEFLAGS += --no-builtin-rules --no-builtin-variables
.SUFFIXES:
Makefile: ;

SHELL := /bin/sh
.DEFAULT_GOAL := aide

PYTHON := python3
REFERENTIEL := .squelette
CONFIGS := .squelette/outils/configs
SOCLE_CHECK := $(PYTHON) -I -B .squelette/outils/socle_check
ETAT_SESSION := $(PYTHON) -I -B -S .claude/hooks/_etat_session.py
VERSION_RUFF := 0.17.7
VERSION_MYPY := 2.4.1
VERSION_IMPORT_LINTER := 2.17
RUFF := uv tool run ruff@$(VERSION_RUFF)
OPTIONS_RUFF := --config $(CONFIGS)/ruff.toml --no-cache
PORT_ESSAI := 8080
UV := $(shell command -v uv 2>/dev/null)
# Cache de uv propre à l'app (ignoré par git) : la sandbox n'écrit jamais dans le cache commun
# de la personne (~/.cache/uv), que uv réutiliserait hors sandbox dans ses autres projets.
export UV_CACHE_DIR := $(CURDIR)/.cache/uv
# Nom de l'app (deploy.json), vérifié avant d'entrer dans une commande.
NOM_APP = $(shell $(PYTHON) -I -c 'import json, re; n = json.load(open("deploy.json", encoding="utf-8")).get("nom", ""); print(n if re.fullmatch("[a-z0-9][a-z0-9-]{0,62}", str(n)) else "nom-invalide")')

# alembic pour « make migration », par le lanceur du socle : il charge les réglages de l'app avec
# une valeur fictive pour chaque variable de deploy.json absente de l'environnement (la CI fait de
# même), puis la retire avant de lancer alembic dans son propre processus. Ces valeurs ne sont
# jamais exportées : ni uv, ni un programme lancé par alembic (ruff), ni rien de ce qu'un
# programme lit à son démarrage (LD_*, LESSOPEN...) ne les voit. Noms permis : la source unique
# .squelette/variables_reservees.toml (motif, noms, prefixes, contient), comme pour socle_check
# (S22) et la CI ; absente ou mal formée, le lanceur s'arrête (scripts/migrer.py).
MIGRER := uv run --locked python -I -B scripts/migrer.py
# pytest comme la CI (outillage/controler.sh) : aucun greffon chargé de lui-même
# (PYTEST_DISABLE_PLUGIN_AUTOLOAD=1, posé sur chaque ligne), tests imposés (tests/socle seul)
# puis tests métier dans deux processus séparés : aucun module de test métier n'est importé dans
# le processus qui juge les tests imposés.
PYTEST := uv run --locked --group tests pytest -c $(CONFIGS)/pytest.ini --rootdir=. -p no:cacheprovider
# Contrats d'imports (couches, imports interdits), comme la CI : -I, l'app en fin de sys.path.
LINT_IMPORTS := 'import sys; sys.path.append(sys.argv.pop(1)); from importlinter.cli import lint_imports_command; sys.exit(lint_imports_command())'
# uv lock lit pyproject.toml, peut-être hors de la sandbox si la personne tape elle-même la
# commande : il ne construit aucun paquet (--no-build, comme « uv lock --check » de la CI et
# « uv sync » de l'image), et ne tourne qu'une fois pyproject.toml accepté par socle_check (S05 :
# ni [tool] ni [build-system] ; S24 : paquets de la liste du socle en « nom==version », sans
# chemin ni URL). Les constats de uv.lock, que make verrou refait, ne l'arrêtent pas.
PYPROJECT_ACCEPTE := 'import json, sys; c = [x["code"] + " " + x["message"] for x in json.load(sys.stdin)["constats"] if x["niveau"] == "bloquant" and x["chemin"] == "pyproject.toml"]; sys.exit("pyproject.toml refusé : uv lock ne tourne pas. Corrige pyproject.toml (Edit), puis make verrou.\n" + "\n".join(c) if c else None)'
# Code métier mis en forme par « make formater » (jamais la zone socle).
CODE_METIER := app tests/pages tests/services tests/depots tests/donnees_fictives migrations/versions

.PHONY: aide verifier essayer page migration verrou demande-dev formater remettre

aide:
	@echo "make verifier                  tous les contrôles : socle_check, puis ruff, imports, mypy et pytest (uv)"
	@echo "make essayer                   l'app en local sur http://<nom>.localhost:$(PORT_ESSAI)"
	@echo "                               (identité d'essai : make essayer email=... roles=role1,role2)"
	@echo "make page nom=<ressource>      ajoute une page complète : routes, service, dépôt, gabarits, tests"
	@echo "                               (nom de classe du modèle : make page nom=... classe=<Nom>)"
	@echo "                               (page sur une table qui existe : make page nom=... modele=<Classe>)"
	@echo "                               (page sans table, synthèse : make page nom=... sans_table=1)"
	@echo "make migration message=\"...\"   prépare l'évolution de la base après un changement de modèle"
	@echo "make verrou                    met à jour uv.lock après un changement de pyproject.toml"
	@echo "make demande-dev sujet=\"...\"   note un besoin hors cadre pour un dev (docs/demandes-dev.md)"
	@echo "make formater                  met en forme le code de l'app (ruff, réglages du socle)"
	@echo "make remettre fichier=<chemin> remet un fichier du socle tel que le socle l'a posé"

verifier:
	$(ETAT_SESSION)
	$(SOCLE_CHECK) verifier --referentiel $(REFERENTIEL) --app .
ifeq ($(UV),)
	@echo "uv absent : ruff, imports, mypy et pytest ne tournent pas ici ; la CI les lancera."
else
	@test -f uv.lock || { echo "uv.lock absent (app neuve) : lance « make verrou » (uv lit PyPI), puis relance « make verifier »." >&2; exit 1; }
	uv tool run ruff@$(VERSION_RUFF) check --config $(CONFIGS)/ruff.toml --ignore-noqa --no-cache .
	uv tool run ruff@$(VERSION_RUFF) format --check --config $(CONFIGS)/ruff.toml --no-cache .
	uv run --locked --group tests --with mypy==$(VERSION_MYPY) mypy --config-file $(CONFIGS)/mypy.ini app socle tests
	uv run --locked --with import-linter==$(VERSION_IMPORT_LINTER) python -I -c $(LINT_IMPORTS) "$(CURDIR)" --no-cache --no-logo -- $(CONFIGS)/importlinter.ini
	PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 $(PYTEST) tests/socle
	PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 $(PYTEST) --ignore=tests/socle tests
endif

essayer:
	$(PYTHON) -I -B scripts/essayer.py

page:
	@test -n "$$nom" || { echo "Usage : make page nom=<ressource> (minuscules, sans accent)" >&2; exit 2; }
	$(PYTHON) scripts/nouvelle_page.py "$$nom" $${classe:+--classe "$$classe"} $${modele:+--modele "$$modele"} $${sans_table:+--sans-table "$$sans_table"}

# Migration générée contre une base vide amenée à la dernière version, dans un dossier jetable.
# Fichier : migrations/versions/<numéro sur 4 chiffres>_<message>.py (motif de structure.toml).
migration:
	@test -n "$$message" || { echo 'Usage : make migration message="ajout des demandes"' >&2; exit 2; }
	@printf '%s' "$$message" | LC_ALL=C grep -Eq '^[A-Za-z0-9 _-]{1,60}$$' || { \
		echo "message : 60 caractères au plus, lettres sans accent, chiffres, espaces, - ou _." >&2; \
		exit 2; }
	@test -n "$(UV)" || { echo "uv absent : demande à un dev de l'installer." >&2; exit 2; }
	@dernier=$$(ls migrations/versions | sed -n 's/^\([0-9][0-9][0-9][0-9]\)_.*\.py$$/\1/p' | sort | tail -n 1); \
	numero=$$(printf '%04d' "$$(expr "$${dernier:-0}" + 1)"); \
	donnees=$$(mktemp -d); \
	trap 'rm -rf "$$donnees"' EXIT; \
	export APP_URL="http://$(NOM_APP).localhost:$(PORT_ESSAI)" DATA_DIR="$$donnees"; \
	$(MIGRER) upgrade head && \
	$(MIGRER) revision --autogenerate --rev-id "$$numero" -m "$$message" && \
	cree=$$(ls migrations/versions/"$$numero"_*.py) && \
	{ $(RUFF) format --quiet $(OPTIONS_RUFF) "$$cree"; \
	  $(RUFF) check --fix --quiet $(OPTIONS_RUFF) "$$cree"; \
	  $(RUFF) format --check --quiet $(OPTIONS_RUFF) "$$cree" && \
	  $(RUFF) check --ignore-noqa $(OPTIONS_RUFF) "$$cree"; } || { \
		echo "La migration $$cree ne passe pas ruff : corrige ce qui est signalé (Edit), puis make verifier." >&2; \
		exit 1; }

verrou:
	@$(SOCLE_CHECK) verifier --referentiel $(REFERENTIEL) --app . --fichiers pyproject.toml --regles S05,S24 --format json | $(PYTHON) -I -c $(PYPROJECT_ACCEPTE)
	uv lock --no-config --no-build

# Mise en forme du code métier seulement : « ruff format . » réécrirait aussi la zone socle.
formater:
	@test -n "$(UV)" || { echo "uv absent : demande à un dev de l'installer." >&2; exit 2; }
	@chemins=""; for chemin in $(CODE_METIER); do test -e "$$chemin" && chemins="$$chemins $$chemin"; done; \
	$(RUFF) check --fix --quiet $(OPTIONS_RUFF) $$chemins; \
	$(RUFF) format $(OPTIONS_RUFF) $$chemins

# Remise en état d'un fichier de la zone socle (constat S03), vérifiée par le manifeste du socle.
remettre:
	@test -n "$$fichier" || { echo "Usage : make remettre fichier=<chemin d'un fichier du socle>" >&2; exit 2; }
	$(PYTHON) -I -B -S scripts/remettre.py "$$fichier"

demande-dev:
	@test -n "$$sujet" || { echo 'Usage : make demande-dev sujet="ce qui manque"' >&2; exit 2; }
	$(PYTHON) scripts/demande_dev.py "$$sujet"
