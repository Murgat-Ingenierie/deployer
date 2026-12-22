#!/usr/bin/env bash
# Séquence des contrôles du socle (ARCHITECTURE.md §8), source unique. Le deployer l'appelle, avec
# le socle de son propre dépôt (dossier socle/), sur chaque branche pret/<sujet> d'une app posée
# sur le socle, puis sur le commit fusionné avant la mise en ligne ; la CI du socle l'appelle sur le
# témoin ; un dev peut la lancer à la main. Les apps n'ont aucun workflow.
#
# Usage : controler.sh <etape> <dossier-socle> <dossier-app>
#   cadrage    stack et version (outillage/cadrage.py) ; écrit stack= et version= dans
#              $GITHUB_OUTPUT s'il est défini
#   statique   gitleaks, socle_check ; pour python : uv lock --check, ruff, lint-imports, djlint
#              (le code de l'app est lu, jamais exécuté ; aucun interpréteur de l'app n'est lancé
#              sur l'hôte, et aucun outil ne peut y importer un module ou une configuration de
#              l'app : lint-imports voit l'app en fin de sys.path, djlint lit une copie des
#              seuls gabarits)
#   tests      python, dans des conteneurs sans réseau construits depuis uv.lock : mypy ; tests
#              imposés (tests/socle seul) et tests métier dans deux processus pytest séparés,
#              chacun avec son rapport JUnit ; couverture des deux ; migrations.
#              nextjs, dans un conteneur sans réseau : « npm run verifier » sur l'app construite
#              (mise en forme, ESLint, migrations, tests imposés, tests métier et leur couverture),
#              puis ses deux rapports JUnit
#   execution  image finale lancée comme la plateforme, puis boîte noire
# Toutes les configurations viennent du socle, jamais de l'app ; celles de Next.js sont dans la
# zone socle de l'app, comparée à ce socle par l'étape statique (S03).
#
# Variables facultatives :
#   SOCLE_FORMAT   texte | github (défaut : github sous GitHub Actions, texte sinon)
#   SOCLE_DEPOT    dépôt GitHub de l'app (propriétaire/nom) : deploy.json["nom"] doit valoir nom
#   SOCLE_TRAVAIL  dossier de travail gardé d'un lancement à l'autre (défaut : temporaire)
#   SOCLE_RESUME   fichier (hors de l'app et du socle) où chaque contrôle en échec ajoute une
#                  section Markdown, la fin de sa sortie dans un bloc de code (outillage/resume.py) :
#                  le texte que le deployer met dans son rapport (branche controles/<sujet>)
# Codes : 0 vert ; 1 au moins un contrôle en échec ; 2 erreur d'usage.
set -euo pipefail

readonly GITLEAKS_VERSION="8.30.1"
readonly GITLEAKS_URL="https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"
readonly GITLEAKS_SHA256="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
readonly VALEUR_FACTICE="valeur-factice-de-ci"

usage() {
  echo "Usage : controler.sh cadrage|statique|tests|execution <dossier-socle> <dossier-app>" >&2
  exit 2
}

[[ $# -eq 3 ]] || usage
readonly ETAPE="$1"
case "$ETAPE" in
  cadrage | statique | tests | execution) ;;
  *) usage ;;
esac
if ! SOCLE="$(cd -- "$2" 2>/dev/null && pwd -P)" || ! APP="$(cd -- "$3" 2>/dev/null && pwd -P)"
then
  echo "controler.sh : dossier du socle ou de l'app introuvable." >&2
  exit 2
fi
readonly SOCLE APP
readonly OUTILLAGE="$SOCLE/outillage"
readonly CONFIGS="$OUTILLAGE/configs"
if [[ ! -f "$SOCLE/VERSION" || ! -f "$OUTILLAGE/cadrage.py" || "$APP" == "$SOCLE" ]]; then
  echo "controler.sh : $SOCLE n'est pas le dépôt socle, ou l'app est le socle lui-même." >&2
  exit 2
fi

FORMAT="${SOCLE_FORMAT:-}"
if [[ -z "$FORMAT" ]]; then
  if [[ "${GITHUB_ACTIONS:-}" == "true" ]]; then FORMAT="github"; else FORMAT="texte"; fi
fi
case "$FORMAT" in
  texte | github) ;;
  *) echo "controler.sh : SOCLE_FORMAT vaut texte ou github." >&2; exit 2 ;;
esac
readonly FORMAT

SUFFIXE="$(printf '%s-%s-%s' "${GITHUB_RUN_ID:-0}" "${GITHUB_RUN_ATTEMPT:-0}" "$$" | tr -cd '0-9-')"
readonly SUFFIXE

TRAVAIL=""
TRAVAIL_TEMPORAIRE=0
STACK=""
VERSION_APP=""
NOM_APP=""
VARIABLES=()
ECHECS=()
JETON=""
CONTENEUR=""
RESEAU=""
IMAGE_TESTS=""
OPTIONS_CONTENEUR=()
RESUME=""
JOURNAL=""

# --- Affichage -------------------------------------------------------------------------------

titre() {
  printf '\n=== %s ===\n' "$1"
}

signaler() {  # signaler <titre> <message> : texte fixe du contrôleur, jamais une donnée de l'app
  if [[ "$FORMAT" == "github" ]]; then
    printf '::error title=%s::%s\n' "$1" "$2"
  else
    printf 'ÉCHEC %s : %s\n' "$1" "$2"
  fi
  if [[ -n "$RESUME" ]]; then
    python3 "$OUTILLAGE/resume.py" --resume "$RESUME" --etape "$ETAPE" --controle "$1" \
      --message "$2" || true
  fi
}

# executer <commande…> : lance la commande ; avec SOCLE_RESUME, sa sortie (erreurs comprises) est
# aussi gardée dans $JOURNAL, pour resumer.
executer() {
  if [[ -z "$RESUME" ]]; then
    "$@"
    return
  fi
  if "$@" 2>&1 | tee -- "$JOURNAL"; then
    return 0
  fi
  return "${PIPESTATUS[0]}"
}

resumer() {  # resumer <contrôle> : ajoute au résumé la fin de la sortie gardée dans $JOURNAL
  [[ -n "$RESUME" ]] || return 0
  python3 "$OUTILLAGE/resume.py" --resume "$RESUME" --etape "$ETAPE" --controle "$1" \
    --journal "$JOURNAL" || true
}

# resumer_verifier <contrôle> : comme resumer, pour scripts/verifier.mjs, qui enchaîne des contrôles
# (« === a === » avant chacun, « En échec : a ; b » à la fin). Une section par contrôle en échec : la
# fin de la sortie ne montrerait que le dernier. Arrêté avant cette fin : la sortie telle quelle.
resumer_verifier() {
  [[ -n "$RESUME" ]] || return 0
  local entier="$JOURNAL.entier" echec echecs=()
  cp -- "$JOURNAL" "$entier" || return 0
  mapfile -t echecs < <(sed -n 's/^En échec : //p' "$entier" | tail -n 1 | sed 's/ ; /\n/g')
  [[ ${#echecs[@]} -gt 0 ]] || resumer "$1"
  for echec in "${echecs[@]}"; do
    awk -v titre="=== $echec ===" '/^=== .+ ===$/ { garder = $0 == titre } garder' "$entier" \
      >"$JOURNAL"
    resumer "$1"
  done
}

# La sortie des outils peut citer l'app (code, noms, journaux) : sous GitHub Actions, les
# commandes de workflow (::…::) y sont suspendues par un jeton aléatoire.
suspendre_commandes() {
  [[ "${GITHUB_ACTIONS:-}" == "true" ]] || return 0
  JETON="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
  printf '::stop-commands::%s\n' "$JETON"
}

reprendre_commandes() {
  [[ -n "$JETON" ]] || return 0
  printf '::%s::\n' "$JETON"
  JETON=""
}

sans_commandes() {
  local code=0
  suspendre_commandes
  executer "$@" || code=$?
  reprendre_commandes
  return "$code"
}

lancer() {  # lancer <nom> <commande…> : lance un contrôle et note son échec
  local nom="$1"
  shift
  titre "$nom"
  if sans_commandes "$@"; then
    return 0
  fi
  ECHECS+=("$nom")
  resumer "$nom"
  return 1
}

bilan() {
  if [[ ${#ECHECS[@]} -gt 0 ]]; then
    local liste
    printf -v liste '%s ; ' "${ECHECS[@]}"
    signaler "Étape ${ETAPE}" "en échec : ${liste% ; }"
    return 1
  fi
  printf '\nÉtape %s : tous les contrôles sont passés.\n' "$ETAPE"
}

nettoyer() {
  reprendre_commandes
  if [[ -n "$CONTENEUR" ]]; then
    bash "$OUTILLAGE/lancer_conteneur.sh" arreter "$CONTENEUR" "$RESEAU" || true
  fi
  if [[ "$TRAVAIL_TEMPORAIRE" == "1" && -n "$TRAVAIL" ]]; then
    rm -rf -- "$TRAVAIL" 2>/dev/null || true
  fi
}

# --- Briques ---------------------------------------------------------------------------------

dans_app() {
  (cd -- "$APP" && "$@")
}

socle_check() {
  PYTHONPATH="$OUTILLAGE" python3 -m socle_check "$@"
}

cadrer() {  # cadrer [--deploy] : remplit STACK, VERSION_APP et, avec --deploy, NOM_APP, VARIABLES
  local sortie code=0 cle valeur
  sortie="$(python3 "$OUTILLAGE/cadrage.py" --socle "$SOCLE" --app "$APP" \
    --format "$FORMAT" "$@")" || code=$?
  if [[ $code -ne 0 ]]; then
    [[ -z "$sortie" ]] || printf '%s\n' "$sortie"
    if [[ -n "$RESUME" ]]; then
      printf '%s\n' "$sortie" >"$JOURNAL"
      resumer "Cadrage"
    fi
    signaler "Cadrage" "l'app n'est pas cadrée pour ce socle (constats ci-dessus)."
    return 1
  fi
  while IFS='=' read -r cle valeur; do
    case "$cle" in
      stack) STACK="$valeur" ;;
      version) VERSION_APP="$valeur" ;;
      nom) NOM_APP="$valeur" ;;
      variable) VARIABLES+=("$valeur") ;;
    esac
  done <<<"$sortie"
  if [[ ! "$STACK" =~ ^(python|nextjs)$ || ! "$VERSION_APP" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    signaler "Cadrage" "réponse inattendue de cadrage.py."
    return 1
  fi
  local motif_nom='^[a-z]([a-z0-9-]{0,61}[a-z0-9])?$'
  if [[ $# -gt 0 && ! "$NOM_APP" =~ $motif_nom ]]; then
    signaler "Cadrage" "nom d'app inattendu."
    return 1
  fi
  printf 'Stack : %s ; socle %s\n' "$STACK" "$VERSION_APP"
}

preparer_referentiel() {  # preparer_referentiel <dossier>
  titre "Référentiel (${STACK})"
  rm -rf -- "$1"
  if ! python3 "$SOCLE/scripts/referentiel.py" --stack "$STACK" --sortie "$1"; then
    signaler "Référentiel" "scripts/referentiel.py a échoué : erreur du socle, à signaler à un dev."
    return 1
  fi
}

exiger_docker() {
  if ! docker info >/dev/null 2>&1; then
    signaler "Docker" "docker est indisponible : cette étape lance l'app dans un conteneur."
    return 1
  fi
}

fichier_ordinaire() {  # écrit par un conteneur : ni lien symbolique ni fichier spécial
  [[ -f "$1" && ! -L "$1" ]]
}

# L'image de l'app s'installe depuis uv.lock (Dockerfile du socle : uv sync --locked) : sans
# verrou, docker build échouerait sur un message obscur. Celui de Next.js est en zone socle : S03.
exiger_verrou() {
  [[ "$STACK" == "nextjs" ]] || fichier_ordinaire "$APP/uv.lock" && return 0
  signaler "uv.lock" "uv.lock absent de l'app : lance « make verrou » dans l'app, puis ajoute \
uv.lock au dépôt avec pyproject.toml."
  return 1
}

# gitleaks : binaire officiel vérifié par sha256, configuration du socle, sans les exemptions
# « gitleaks:allow » de l'app.
chercher_secrets() {
  if [[ "$(uname -s)/$(uname -m)" != "Linux/x86_64" ]]; then
    echo "gitleaks : seul le binaire Linux x86_64 est vérifié par le socle." >&2
    return 1
  fi
  local dossier="$TRAVAIL/gitleaks"
  local archive="$dossier/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"
  mkdir -p -- "$dossier" || return 1
  if [[ ! -f "$archive" ]]; then
    curl --proto '=https' --proto-redir '=https' --tlsv1.2 --fail --silent --show-error \
      --location --retry 3 --max-time 300 --output "$archive.part" "$GITLEAKS_URL" || return 1
    mv -- "$archive.part" "$archive" || return 1
  fi
  if [[ "$(sha256sum -- "$archive" | cut -d ' ' -f 1)" != "$GITLEAKS_SHA256" ]]; then
    echo "gitleaks : somme sha256 inattendue, archive refusée." >&2
    rm -f -- "$archive"
    return 1
  fi
  tar -xzf "$archive" -C "$dossier" gitleaks || return 1
  local options=(--config "$CONFIGS/gitleaks.toml" --ignore-gitleaks-allow --redact --no-banner
    --exit-code 1)
  "$dossier/gitleaks" dir "${options[@]}" "$APP" || return 1
  if [[ -d "$APP/.git" ]]; then
    "$dossier/gitleaks" git "${options[@]}" "$APP" || return 1
  fi
}

# lint-imports : -I (ni PYTHONPATH, ni dossier courant, ni site de l'utilisateur), lancé depuis
# le dossier vide du contrôleur. L'app n'entre dans sys.path qu'après le démarrage, en dernier :
# un sitecustomize.py ou un module de l'app (click.py, grimp.py…) n'est ni exécuté ni préféré à
# celui des outils. grimp lit les fichiers de l'app sans les importer.
lint_imports_isole() {  # lint_imports_isole <venv des outils>
  "$1/bin/python" -I -c 'import sys
sys.path.append(sys.argv.pop(1))
from importlinter.cli import lint_imports_command
sys.exit(lint_imports_command())' "$APP" --no-cache --no-logo -- "$CONFIGS/importlinter.ini"
}

# djlint : sur une copie des seuls fichiers .html de app/templates (ordinaires, sans lien),
# avec la configuration du socle copiée à la racine de la copie. Aucune configuration de l'app
# (pyproject.toml, .djlintrc, .djlint_rules.yaml, .editorconfig) n'est lue, et aucune règle
# « python_module » (code importé par djlint) ne peut venir de l'app : --rules donne une liste
# vide, --prefer-configuration fait primer la configuration du socle.
djlint_isole() {  # djlint_isole <venv des outils>
  local copie="$TRAVAIL/djlint" regles="$TRAVAIL/djlint-regles.yaml"
  rm -rf -- "$copie" || return 1
  mkdir -p -- "$copie/app/templates" || return 1
  (cd -- "$APP" && find app/templates -type f -name '*.html' -print0) \
    | (cd -- "$APP" && xargs -0 -r cp --parents -t "$copie" --) || return 1
  cp -- "$CONFIGS/djlint.toml" "$copie/djlint.toml" || return 1
  printf '[]\n' >"$regles" || return 1
  (cd -- "$copie" && "$1/bin/djlint" --lint --configuration "$CONFIGS/djlint.toml" \
    --prefer-configuration --rules "$regles" app/templates)
}

# Outils lancés sur l'hôte : ils lisent le code de l'app sans l'exécuter ni l'importer. mypy,
# qui a besoin des dépendances de l'app (installées depuis son uv.lock), tourne à l'étape tests,
# dans le conteneur : l'hôte ne lance jamais l'interpréteur d'un environnement construit depuis
# uv.lock.
outils_python() {
  local outils="$TRAVAIL/outils"
  titre "Installation des outils de CI"
  if ! executer bash "$OUTILLAGE/installer_outils.sh" "$outils"; then
    ECHECS+=("installation des outils")
    resumer "Installation des outils de CI"
    return 1
  fi
  if exiger_verrou; then
    lancer "uv lock --check" dans_app "$outils/bin/uv" lock --check --no-build --no-config || true
  else
    ECHECS+=("uv.lock absent")
  fi
  lancer "ruff check" dans_app "$outils/bin/ruff" check --config "$CONFIGS/ruff.toml" \
    --ignore-noqa --no-cache . || true
  lancer "ruff format --check" dans_app "$outils/bin/ruff" format --check \
    --config "$CONFIGS/ruff.toml" --no-cache . || true
  # import-linter 2.17 : configuration en argument positionnel (--config est déprécié).
  lancer "lint-imports" lint_imports_isole "$outils" || true
  if [[ -d "$APP/app/templates" ]]; then
    lancer "djlint --lint" djlint_isole "$outils" || true
  fi
}

# Couverture (S25) : mesurée dans chacun des deux processus pytest (tests imposés et tests
# métier), chacun dans son propre dossier de sortie, puis combinée par un troisième conteneur qui
# ne lit ces données qu'en lecture seule. [report] annule les exclusions par défaut de coverage
# (« pragma: no cover », « pragma no branch », « if TYPE_CHECKING: », « ... ») : rien dans le
# code de l'app ne retire une ligne ou une branche du compte. (?!) ne correspond à rien.
ecrire_config_couverture() {
  cat <<'FIN'
[run]
branch = True
source = app
relative_files = True

[report]
exclude_lines = (?!)
partial_branches = (?!)
FIN
}

# --- Étapes ----------------------------------------------------------------------------------

etape_cadrage() {
  cadrer || return 1
  if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    printf 'stack=%s\nversion=%s\n' "$STACK" "$VERSION_APP" >>"$GITHUB_OUTPUT" || return 1
  fi
}

etape_statique() {
  cadrer || return 1
  local referentiel="$TRAVAIL/referentiel" options_depot=()
  preparer_referentiel "$referentiel" || return 1

  lancer "gitleaks" chercher_secrets || true

  if [[ -n "${SOCLE_DEPOT:-}" ]]; then
    local depot="${SOCLE_DEPOT##*/}"
    if [[ ! "$depot" =~ ^[A-Za-z0-9._-]{1,100}$ ]]; then
      signaler "socle_check" "SOCLE_DEPOT invalide."
      return 1
    fi
    options_depot=(--depot "$depot")
  fi
  titre "socle_check"
  if ! executer socle_check verifier --referentiel "$referentiel" --app "$APP" \
    --format "$FORMAT" "${options_depot[@]}"; then
    ECHECS+=("socle_check")
    resumer "socle_check"
    # Les outils suivants s'appuient sur une structure vérifiée (aucun fichier hors liste) :
    # sans elle, ils ne sont pas lancés.
    signaler "socle_check" "structure non conforme : les autres outils ne sont pas lancés."
    bilan
    return 1
  fi

  if [[ "$STACK" == "python" ]]; then
    outils_python || true
  fi
  bilan
}

# lancer_pytest <nom> <sortie> <cible…> : un processus pytest dans son propre conteneur, avec sa
# couverture et son rapport JUnit dans <sortie> (seul dossier où il écrit).
lancer_pytest() {
  local nom="$1" sortie="$2"
  shift 2
  lancer "$nom" docker run "${OPTIONS_CONTENEUR[@]}" --volume "$sortie:/sortie" \
    --env COVERAGE_FILE=/sortie/.coverage --entrypoint python "$IMAGE_TESTS" \
    -m coverage run --rcfile=/socle/configs/couverture-ci.ini \
    -m pytest -c /socle/configs/pytest.ini --rootdir=. -p no:cacheprovider \
    --junitxml=/sortie/junit.xml "$@"
}

verifier_junit() {  # verifier_junit <titre> <rapport> <options de junit.py…>
  local nom="$1" rapport="$2"
  shift 2
  titre "$nom"
  if ! executer python3 "$OUTILLAGE/junit.py" --rapport "$rapport" --format "$FORMAT" "$@"; then
    ECHECS+=("$nom")
    resumer "$nom"
  fi
}

# Tests d'une app Next.js : son verifier.mjs (zone socle) enchaîne tout sur l'app construite dans
# l'image ; son code de sortie et les deux rapports doivent être bons.
tests_nextjs() {  # tests_nextjs <sortie>
  local sortie="$1" nom="npm run verifier (dans le conteneur, sans réseau)"
  titre "$nom"
  if ! sans_commandes docker run "${OPTIONS_CONTENEUR[@]}" --volume "$sortie:/sortie" \
    --entrypoint node "$IMAGE_TESTS" scripts/verifier.mjs --construite --rapports=/sortie
  then
    ECHECS+=("$nom")
    resumer_verifier "$nom"
  fi
  verifier_junit "Rapport JUnit des tests imposés" "$sortie/socle.xml" \
    --attendus "$SOCLE/nextjs/tests/socle"
  verifier_junit "Rapport JUnit des tests métier" "$sortie/metier.xml" --metier
}

etape_tests() {
  cadrer --deploy || return 1
  exiger_verrou || return 1
  exiger_docker || return 1
  IMAGE_TESTS="socle-ci-${NOM_APP}:tests-${SUFFIXE}"
  local resultats="$TRAVAIL/resultats" configs="$TRAVAIL/configs" variable variables=() dossier

  if ! lancer "Image de tests (Dockerfile du socle, cible tests)" docker build \
    --file "$SOCLE/$STACK/Dockerfile" --target tests --tag "$IMAGE_TESTS" "$APP"; then
    bilan
    return 1
  fi

  # Configurations du socle copiées lisibles par l'utilisateur 10001 du conteneur ; un dossier
  # de résultats par processus, où lui seul écrit.
  rm -rf -- "$resultats" "$configs" || return 1
  cp -R -- "$CONFIGS" "$configs" || return 1
  ecrire_config_couverture >"$configs/couverture-ci.ini" || return 1
  chmod -R a+rX -- "$configs" || return 1
  for dossier in socle metier couverture nextjs; do
    mkdir -p -- "$resultats/$dossier" || return 1
    chmod 0777 -- "$resultats/$dossier" || return 1
  done

  # PYTEST_DISABLE_PLUGIN_AUTOLOAD : aucun greffon pytest (point d'entrée pytest11 d'un paquet
  # de uv.lock) ne se charge de lui-même, surtout pas dans le processus qui juge les tests imposés.
  # Les tests n'en demandent aucun : coverage enveloppe pytest (python -m coverage run).
  # Ces réglages de Python et ces configurations sont sans effet pour Next.js.
  OPTIONS_CONTENEUR=(
    --rm --network none --read-only
    --tmpfs /tmp:rw,nosuid,nodev,noexec,size=512m
    --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges
    --memory 2g --memory-swap 2g --pids-limit 512
    --env HOME=/tmp --env PYTHONDONTWRITEBYTECODE=1 --env PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
    --volume "$configs:/socle/configs:ro"
  )
  if [[ "$STACK" == "nextjs" ]]; then
    tests_nextjs "$resultats/nextjs"
    bilan
    return
  fi

  # tests/conftest.py pose lui-même les variables de deploy.json ; alembic, lancé seul, les attend.
  for variable in "${VARIABLES[@]}"; do
    variables+=(--env "${variable}=${VALEUR_FACTICE}")
  done

  lancer "mypy (dans le conteneur, sans réseau)" docker run "${OPTIONS_CONTENEUR[@]}" \
    --entrypoint python "$IMAGE_TESTS" -m mypy --config-file /socle/configs/mypy.ini \
    --cache-dir /tmp/cache-mypy app socle tests || true

  # Tests imposés : un processus qui ne collecte que tests/socle (aucun module de test métier n'y
  # est importé), avec son propre rapport. Les tests métier tournent dans un autre processus.
  lancer_pytest "pytest : tests imposés (tests/socle seul, sans réseau)" "$resultats/socle" \
    tests/socle || true
  lancer_pytest "pytest : tests métier (hors tests/socle, sans réseau)" "$resultats/metier" \
    --ignore=tests/socle tests || true

  verifier_junit "Rapport JUnit des tests imposés" "$resultats/socle/junit.xml" \
    --attendus "$SOCLE/python/tests/socle"
  verifier_junit "Rapport JUnit des tests métier" "$resultats/metier/junit.xml" --metier

  # Couverture : un troisième conteneur combine les données des deux processus, montées en
  # lecture seule, et écrit le rapport dans un dossier à lui.
  local lecture=(--volume "$resultats/socle:/entree/socle:ro"
    --volume "$resultats/metier:/entree/metier:ro" --volume "$resultats/couverture:/sortie")
  local regles=--rcfile=/socle/configs/couverture-ci.ini donnees=--data-file=/sortie/.coverage
  if lancer "Couverture : tests imposés et tests métier combinés" docker run \
    "${OPTIONS_CONTENEUR[@]}" "${lecture[@]}" --entrypoint python "$IMAGE_TESTS" \
    -m coverage combine --keep --quiet "$regles" "$donnees" \
    /entree/socle/.coverage /entree/metier/.coverage
  then
    lancer "Rapport de couverture" docker run "${OPTIONS_CONTENEUR[@]}" "${lecture[@]}" \
      --entrypoint python "$IMAGE_TESTS" \
      -m coverage json "$regles" "$donnees" -o /sortie/coverage.json || true
  fi

  if fichier_ordinaire "$resultats/couverture/coverage.json" \
    && preparer_referentiel "$TRAVAIL/referentiel"
  then
    titre "Couverture (socle_check)"
    if ! executer socle_check couverture --referentiel "$TRAVAIL/referentiel" --app "$APP" \
      --rapport "$resultats/couverture/coverage.json" --format "$FORMAT"; then
      ECHECS+=("couverture")
      resumer "Couverture (socle_check)"
    fi
  else
    ECHECS+=("couverture (rapport absent)")
  fi

  lancer "Migrations : base vide, alembic upgrade head puis alembic check" docker run \
    "${OPTIONS_CONTENEUR[@]}" "${variables[@]}" \
    --env "APP_URL=https://${NOM_APP}.exemple.invalid" \
    --env DATA_DIR=/tmp/donnees --entrypoint sh "$IMAGE_TESTS" \
    -c 'mkdir -p /tmp/donnees && python -m alembic upgrade head && python -m alembic check' \
    || true
  bilan
}

journal_conteneur() {
  titre "Journal de l'app (200 dernières lignes)"
  sans_commandes docker logs --tail 200 "$CONTENEUR" 2>&1 || true
  resumer "Journal de l'app"
}

etape_execution() {
  cadrer --deploy || return 1
  exiger_verrou || return 1
  exiger_docker || return 1
  local image="socle-ci-${NOM_APP}:app-${SUFFIXE}"
  if ! lancer "Image finale (Dockerfile du socle)" docker build \
    --file "$SOCLE/$STACK/Dockerfile" --tag "$image" "$APP"; then
    bilan
    return 1
  fi

  CONTENEUR="socle-ci-${NOM_APP}-${SUFFIXE}"
  RESEAU="socle-ci-${SUFFIXE}"
  titre "Lancement comme la plateforme"
  if ! bash "$OUTILLAGE/lancer_conteneur.sh" demarrer "$image" "$CONTENEUR" "$RESEAU" \
    "$NOM_APP" "${VARIABLES[@]}"; then
    ECHECS+=("lancement du conteneur")
    journal_conteneur
    bilan
    return 1
  fi

  titre "Boîte noire"
  if ! python3 "$OUTILLAGE/boite_noire.py" --conteneur "$CONTENEUR" --reseau "$RESEAU" \
    --nom-app "$NOM_APP" --format "$FORMAT"; then
    ECHECS+=("boîte noire")
    journal_conteneur
  fi
  bilan
}

# --- Lancement -------------------------------------------------------------------------------

trap nettoyer EXIT
if [[ -n "${SOCLE_TRAVAIL:-}" ]]; then
  mkdir -p -- "$SOCLE_TRAVAIL"
  TRAVAIL="$(cd -- "$SOCLE_TRAVAIL" && pwd -P)"
else
  TRAVAIL_TEMPORAIRE=1
  TRAVAIL="$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/socle-ci.XXXXXX")"
fi
readonly TRAVAIL TRAVAIL_TEMPORAIRE
case "$TRAVAIL/" in
  "$APP/"* | "$SOCLE/"*)
    echo "controler.sh : le dossier de travail doit être hors de l'app et du socle." >&2
    exit 2
    ;;
esac
if [[ -n "${SOCLE_RESUME:-}" ]]; then
  dossier_resume="$(cd -- "$(dirname -- "$SOCLE_RESUME")" 2>/dev/null && pwd -P)" \
    || dossier_resume=""
  RESUME="$dossier_resume/$(basename -- "$SOCLE_RESUME")"
  case "$RESUME" in
    "$APP/"* | "$SOCLE/"*)
      echo "controler.sh : SOCLE_RESUME doit être hors de l'app et du socle." >&2
      exit 2
      ;;
  esac
  if [[ -z "$dossier_resume" || -L "$RESUME" ]] || ! touch -- "$RESUME" 2>/dev/null; then
    echo "controler.sh : SOCLE_RESUME n'est pas un fichier où écrire." >&2
    exit 2
  fi
  JOURNAL="$TRAVAIL/journal-du-controle.txt"
fi
readonly RESUME JOURNAL
# Les scripts Python du socle tournent depuis un dossier vide : rien de l'app ne peut y masquer
# un module.
mkdir -p -- "$TRAVAIL/vide"
cd -- "$TRAVAIL/vide"

code=0
"etape_${ETAPE}" || code=1
exit "$code"
