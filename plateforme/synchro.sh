#!/usr/bin/env bash
# Publie les apps du catalogue : lance chaque conteneur avec un gabarit fixe, écrit
# ses routes Traefik et retire ce qui n'est plus au catalogue (données conservées).
# Lancé toutes les 5 minutes par deployer-synchro.timer, en root.
set -uo pipefail

# Une seule exécution à la fois : la minuterie et un lancement manuel peuvent se croiser.
exec 9>/run/deployer-synchro.lock
flock -n 9 || { echo "synchro déjà en cours"; exit 0; }

RACINE=$(cd "$(dirname "$0")/.." && pwd)
ROUTES=/var/lib/deployer/traefik
FORCAGES=/var/lib/deployer/forcages # demandes du tableau appliquées avant que GitHub les enregistre
ACCES=/var/lib/deployer/acces # qui peut ouvrir chaque app, choisi dans le tableau (demandes.py)
SECRETS=/etc/deployer/secrets
# Secrets des apps à part : une app ne peut pas porter le nom d'un fichier de la plateforme (traefik-ovh…).
SECRETS_APPS=$SECRETS/apps
DONNEES=/srv/apps
# shellcheck source=config.env
. "$RACINE/plateforme/config.env" # DOMAINE_INTERNE, KEYCLOAK_ISSUER, HEARTBEAT_URL, GID_CONSTRUCTION, GID_APPS
# VM d'une seule app (vm.py) : SEULE_APP et HOTE, son adresse, et IP_VM, celle de la VM sur le réseau local, où l'app
# répond aussi ; exportés pour compose et alertes.py.
if [ -f /etc/deployer/vm.env ]; then
  set -a
  # shellcheck source=/dev/null
  . /etc/deployer/vm.env
  IP_VM=$(ip -4 route get 1.1.1.1 | grep -o 'src [0-9.]*' | cut -d' ' -f2)
  set +a
fi
# shellcheck source=groupe.sh
. "$RACINE/plateforme/groupe.sh" # groupes_origine : groupes d'une app lancée sous GID_APPS

erreurs=0
voulues=" "
journal() { echo "$(date '+%F %T') $*"; }

# Accès : les apps protégées passent par Keycloak dès que le secret du client est posé ; sinon,
# seules les adresses IP_AUTORISEES passent.
mode_prive=ip profils=""
if [[ "$KEYCLOAK_ISSUER" != *A_RENSEIGNER* ]]; then
  [ -f "$SECRETS/oauth2-proxy.env" ] && mode_prive=keycloak profils+="auth,"
fi
# Relais vers le chat (plateforme/relais-chat) : démarré quand son jeton est posé (profil ajouté à
# l'étape 2, une fois son réseau assuré).
relais_chat=""
[ -f "$SECRETS/relais-chat.env" ] && relais_chat=1
TABLE_RELAIS=/var/lib/deployer/relais-chat/apps.json
export COMPOSE_PROFILES=${profils%,}
# Certificats Let's Encrypt dès que les identifiants OVH sont posés ; sinon certificat auto-signé.
resolveur=""
[ -f "$SECRETS/traefik-ovh.env" ] && resolveur=ovh

ecrire() { # $1 fichier ; contenu sur l'entrée standard ; n'écrit que s'il change (Traefik recharge à chaque écriture)
  local tmp
  tmp=$(mktemp "$(dirname "$1")/.tmp.XXXXXX")
  cat >"$tmp"
  if cmp -s "$tmp" "$1"; then rm -f "$tmp"; else chmod 644 "$tmp" && mv "$tmp" "$1"; fi
}

# Relais vers le chat : branché sur le réseau des apps de CHAT_APPS, et d'elles seules (alias
# relais-chat), débranché des autres. Il reconnaît l'app qui lui écrit à son sous-réseau, d'après la
# table écrite ici (il n'a pas accès à Docker), avant tout branchement : un réseau n'y est jamais
# rattaché à une app qu'il ne sert plus. Appelé juste après compose, qui le recrée sans branchement,
# et après le retrait des apps (étape 4 bis).
relais_branchements() {
  local branches reseau nom sous_reseau table="" brancher=() debrancher=()
  docker inspect deployer-relais-chat >/dev/null 2>&1 || return 0
  branches=" $(docker inspect -f '{{range $r, $v := .NetworkSettings.Networks}}{{$r}} {{end}}' deployer-relais-chat) "
  for reseau in $(docker network ls --format '{{.Name}}'); do
    [[ "$reseau" == app-* ]] || continue
    nom=${reseau#app-}
    if [[ " ${CHAT_APPS:-} " == *" $nom "* ]]; then
      for sous_reseau in $(docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}} {{end}}' "$reseau"); do
        table+="${table:+,}\"$sous_reseau\": \"$nom\""
      done
      [[ "$branches" == *" $reseau "* ]] || brancher+=("$reseau")
    elif [[ "$branches" == *" $reseau "* ]]; then
      debrancher+=("$reseau")
    fi
  done
  echo "{$table}" | ecrire "$TABLE_RELAIS"
  for reseau in "${debrancher[@]}"; do
    docker network disconnect "$reseau" deployer-relais-chat >/dev/null || { journal "${reseau#app-} : relais vers le chat non débranché"; erreurs=1; }
  done
  for reseau in "${brancher[@]}"; do
    docker network connect --alias relais-chat "$reseau" deployer-relais-chat >/dev/null || { journal "${reseau#app-} : relais vers le chat non branché"; erreurs=1; }
  done
}

tls() { # $1 zone couverte par un certificat générique
  if [ -z "$resolveur" ]; then
    echo "      tls: {}"
    return
  fi
  cat <<EOF
      tls:
        certResolver: $resolveur
        domains:
          - main: "$1"
            sans: ["*.$1"]
EOF
}

routeur() { # $1 nom, $2 règle, $3 service, $4 middlewares, $5 priorité (facultative)
  cat <<EOF
    $1:
      rule: "$2"
      entryPoints: [websecure]
      service: $3
      middlewares: [$4]${5:+
      priority: $5}
$(tls "$DOMAINE_INTERNE")
EOF
}

route() { # $1 nom ; toutes les apps passent par Keycloak
  local hote="Host(\`${HOTE:-$1.$DOMAINE_INTERNE}\`)" comptes=""
  [ -n "${IP_VM:-}" ] && hote="($hote || Host(\`$IP_VM\`))"
  # Comptes choisis dans le tableau (vide : tous) : après la connexion, le tableau dit à Traefik si le
  # compte est dans la liste ; les autres voient à qui demander l'accès (403). Fichier illisible :
  # personne plutôt que tout le monde.
  [ -f "$ACCES/$1.json" ] && comptes=$(python3 -I -c 'import json, sys, urllib.parse
print(",".join(urllib.parse.quote(e, safe="@") for e in json.load(open(sys.argv[1])).get("acces") or []))' "$ACCES/$1.json" 2>/dev/null || echo personne)
  echo "http:"
  echo "  routers:"
  # sans-cookie après l'authentification : l'app ne reçoit pas le cookie de session (rejouable ailleurs).
  routeur "app-$1" "$hote" "app-$1" "securite, meme-origine, prive${comptes:+, comptes-$1}, sans-cookie"
  # /oauth2/ sur l'adresse de l'app : /oauth2/userinfo, et /oauth2/sign_out qui ferme la session de
  # la plateforme et celle de Keycloak. Priorité haute : passe avant les règles de l'app.
  [ "$mode_prive" = keycloak ] && routeur "app-$1-oauth2" "$hote && PathPrefix(\`/oauth2/\`)" oauth2-proxy securite 1000
  # Retour de Keycloak d'une app sur sa propre VM (compose.yml) : sans le cookie de session, comme sur auth.<zone>.
  [ -n "${HOTE:-}" ] && routeur "app-$1-retour" "$hote && Path(\`/oauth2/callback\`)" oauth2-proxy "securite, sans-session" 1001
  # Connexion commencée par l'adresse locale : Keycloak la rend au nom de l'app, seul qu'il connaisse ; elle finit là où
  # elle a commencé (state d'oauth2-proxy : « nonce:adresse demandée », encodée), son cookie CSRF y est.
  [ -n "${IP_VM:-}" ] && routeur "app-$1-retour-local" \
    "Host(\`$HOTE\`) && Path(\`/oauth2/callback\`) && QueryRegexp(\`state\`, \`^[^:]+:https%3A%2F%2F${IP_VM//./[.]}%2F\`)" noop@internal adresse-locale 1002
  [ -n "$comptes${IP_VM:-}" ] && echo "  middlewares:"
  [ -n "${IP_VM:-}" ] && cat <<EOF
    adresse-locale:
      redirectRegex:
        regex: "^https?://[^/]+/"
        replacement: "https://$IP_VM/"
EOF
  [ -n "$comptes" ] && cat <<EOF
    comptes-$1:
      forwardAuth:
        address: "http://deployer-tableau:8080/autoriser?app=$1&comptes=$comptes"
        trustForwardHeader: false
EOF
  cat <<EOF
  services:
    app-$1:
      loadBalancer:
        servers:
          - url: "http://app-$1:8080"
EOF
}

acces() { # $1 middleware, $2 conteneur oauth2-proxy, $3 zone, $4 mode (ip ou keycloak)
  if [ "$4" = ip ]; then
    cat <<EOF
http:
  middlewares:
    $1:
      ipAllowList:
        sourceRange: [$(printf '"%s", ' $IP_AUTORISEES | sed 's/, $//')]
EOF
    return
  fi
  # Chaque requête est vérifiée par oauth2-proxy ; auth.<zone> reçoit le retour de Keycloak.
  # trustForwardHeader à false : oauth2-proxy calcule l'adresse de retour après connexion depuis
  # l'hôte vu par Traefik. Le relais (deux Apache) envoie « X-Forwarded-Host: x, x », que Traefik
  # garde (forwardedHeaders.trustedIPs) : oauth2-proxy rejetait cette adresse et la personne
  # finissait sur auth.<zone> au lieu de l'app.
  cat <<EOF
http:
  middlewares:
    $1:
      forwardAuth:
        address: "http://$2:4180/"
        trustForwardHeader: false
        authResponseHeaders: ["X-Auth-Request-User", "X-Auth-Request-Email", "X-Auth-Request-Groups"]
  routers:
    auth-$1:
      rule: "Host(\`auth.$3\`)"
      entryPoints: [websecure]
      service: $2
      middlewares: [sans-session]
$(tls "$3")
  services:
    $2:
      loadBalancer:
        servers:
          - url: "http://$2:4180"
EOF
}

construire() { # $1 nom, $2 dépôt GitHub, $3 commit, $4 image à produire
  docker image inspect "$4" >/dev/null 2>&1 && return 0 # déjà construite
  local src="/var/lib/deployer/sources/$1" n=0 entete="" sortie
  # Jeton de lecture facultatif (dépôts publics). Passé par l'environnement : il n'apparaît
  # ni dans la liste des processus ni dans .git/config.
  if [ -f "$SECRETS/github-lecture.token" ]; then
    n=1 entete="Authorization: Basic $(printf 'x-access-token:%s' "$(cat "$SECRETS/github-lecture.token")" | base64 -w0)"
  fi
  rm -rf "$src" && mkdir -p "$src" && git -C "$src" init -q
  # Durées bornées : la synchro garde son verrou pendant la construction (pauses, suppressions en attente).
  if ! GIT_TERMINAL_PROMPT=0 GIT_CONFIG_COUNT=$n GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="$entete" \
    timeout 300 git -C "$src" fetch -q --depth 1 "https://github.com/$2.git" "$3"; then
    journal "$1 : récupération de $2@${3:0:12} impossible (commit absent, ou dépôt privé sans jeton de lecture valide dans $SECRETS/github-lecture.token)"
    return 1
  fi
  git -C "$src" checkout -q FETCH_HEAD
  # Base fournie par le projet (« base_initiale ») : gardée pour la création de la base, le dépôt est effacé ensuite.
  if ! sortie=$(python3 -I "$RACINE/plateforme/base.py" garder "$1" "$src" 2>&1); then
    journal "$1 : base : $sortie"
    return 1
  fi
  rm -rf "$src/.git" # comme à la vérification : l'historique du dépôt n'entre jamais dans l'image
  # Client sous GID_CONSTRUCTION : il va chercher les jetons des registres, réseau local fermé (parefeu.sh).
  if ! sortie=$(timeout 1800 setpriv --regid "$GID_CONSTRUCTION" --clear-groups docker build -q -t "$4" "$src" 2>&1); then
    journal "$1 : construction de l'image impossible : $(tail -n 5 <<<"$sortie" | tr '\n' ' ')"
    return 1
  fi
  rm -rf "$src"
  journal "$1 : image construite depuis $2@${3:0:12}"
}

publier() { # $1 fiche du catalogue
  local vars nom image voie donnees memoire bases depot commit actif revue sortie ligne envbase=() id utilisateur uid groupe groupes empreinte secrets args dns=() lance_par=() chat=()
  vars=$(python3 -I - "$1" "$FORCAGES" 2>&1 <<'PY'
import datetime, json, os, re, shlex, subprocess, sys, time
fiche, forcages = sys.argv[1], sys.argv[2]
def fiche_reecrite_apres(chemin, quand):  # redéployée depuis la demande de suppression : fiche réécrite ensuite
    r = subprocess.run(["git", "-C", os.path.dirname(chemin), "log", "-1", "--format=%ct", "--", os.path.basename(chemin)],
                       capture_output=True, text=True, timeout=10)
    return r.stdout.strip().isdigit() and int(r.stdout.strip()) > quand

try:
    f = json.load(open(fiche))
except Exception as e:
    sys.exit(f"{fiche} : illisible ({e})")
nom = f.get("nom", "")
def refus(raison):
    sys.exit(f"{nom or fiche} : {raison}")
if not isinstance(nom, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) or nom in ("auth", "relue", "tableau"):
    refus("nom invalide")
if f.get("voie") not in ("auto", "relue"):  # relue : ancienne zone *.relue, fusionnée dans les apps protégées
    refus("voie invalide : auto (toutes les apps passent par Keycloak)")
voie = "auto"
depot, commit, image = f.get("depot", ""), f.get("commit", ""), f.get("image", "")
if depot:
    # App publiée depuis son code source : image construite sur la VM à ce commit précis.
    if not isinstance(depot, str) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", depot):
        refus("depot invalide (propriétaire/nom)")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        refus("commit doit être une empreinte git complète (40 caractères)")
    image = f"local/{nom}:{commit[:12]}"
    # Un nom reste à son dépôt, même après suppression : données et secrets de l'app restent sur la VM.
    registre = f"/var/lib/deployer/noms/{nom}"
    try:
        titulaire = open(registre).read().strip()
    except FileNotFoundError:
        os.makedirs(os.path.dirname(registre), exist_ok=True)
        with open(registre, "w") as r:
            r.write(depot + "\n")
        titulaire = depot
    if titulaire.lower() != depot.lower():
        refus(f"nom déjà pris par {titulaire} : un administrateur le libère en effaçant {registre} sur la VM")
elif not isinstance(image, str) or not image:
    refus("image ou depot manquant")
if not isinstance(f.get("donnees"), bool):
    refus("donnees doit valoir true ou false")
memoire = f.get("memoire", 512)
if not isinstance(memoire, int) or isinstance(memoire, bool) or not 128 <= memoire <= 4096:
    refus("memoire invalide (Mo, de 128 à 4096)")
base = f.get("base")
bases = [base] if isinstance(base, str) else base if isinstance(base, list) else [] if base is None else None
if bases is None or not all(isinstance(x, str) and re.fullmatch(r"mariadb|mysql|postgres|mongodb|redis|couchdb|sqlite:(?!.*\.\.)[A-Za-z0-9._/-]{1,100}", x) for x in bases):
    refus("base invalide (moteurs : mariadb, mysql, postgres, mongodb, redis, couchdb, sqlite:<chemin>)")
initiales = f.get("base_initiale") or []
if not isinstance(initiales, list) or not all(isinstance(x, str) and re.fullmatch(r"(?!/)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}", x) for x in initiales):
    refus("base_initiale invalide (chemins de fichiers du dépôt)")
if not isinstance(f.get("recharger_base") or "", (str, int)) or len(str(f.get("recharger_base") or "")) > 100:
    refus("recharger_base invalide (une valeur courte)")
try:
    revue = datetime.date.fromisoformat(f.get("revue_avant", ""))
except ValueError:
    refus("revue_avant doit être une date AAAA-MM-JJ")
# Date de revue dépassée : l'app passe en pause (fiche et données gardées) ; un redéploiement la
# remet en ligne pour 6 mois. Une demande « Remettre en ligne » du tableau n'y suffit pas.
revue_depassee = revue < datetime.date.today()
actif = f.get("active") is not False
# Pause, remise en ligne ou suppression demandée au tableau : appliquée tout de suite, jusqu'à ce que
# le catalogue dise la même chose (GitHub l'enregistre en parallèle) ; 15 minutes au plus, au cas où.
# Une app redéployée après une demande de suppression repart tout de suite.
forcage = os.path.join(forcages, f"{nom}.json")
try:
    demande = json.load(open(forcage))
    voulu = demande.get("action") == "reactiver"
    if time.time() - float(demande["quand"]) > 900 or (demande.get("action") != "supprimer" and voulu == actif) \
            or (demande.get("action") == "supprimer" and fiche_reecrite_apres(fiche, float(demande["quand"]))):
        os.remove(forcage)
    else:
        actif = voulu
except (OSError, ValueError, KeyError, AttributeError, TypeError):
    pass
if revue_depassee:
    actif = False
print(f"nom={nom} voie={voie} donnees={'1' if f['donnees'] else ''} memoire={memoire} bases={shlex.quote(' '.join(bases))} image={shlex.quote(image)} depot={shlex.quote(depot)} commit={shlex.quote(commit)}"
      f" actif={'1' if actif else ''} revue={shlex.quote(revue.isoformat() if revue_depassee else '')}")
PY
  ) || { journal "refusée : $vars"; return 1; }
  eval "$vars"
  # Annoncé une fois, au passage qui l'arrête (alertes.py) ; l'étape 4 retire le conteneur.
  if [ -n "$revue" ] && docker inspect "app-$nom" >/dev/null 2>&1; then
    journal "$nom : en pause, date de revue dépassée ($revue) : un redéploiement la remet en ligne"
  fi
  [ -n "$actif" ] || return 0 # en pause (ou suppression demandée) : retirée, fiche et données gardées
  case "$sorties" in *" $nom "*) return 0 ;; esac # publiée par sa propre VM (vm.py)
  # Seule sur sa VM : toute la machine, moins 1,5 Go pour sa base et la plateforme (par pas de 256 Mo, pour
  # qu'un noyau mis à jour ne recrée pas l'app).
  local cpus=1 place=0
  if [ -n "${SEULE_APP:-}" ]; then
    cpus=$(nproc) place=$((($(awk '/^MemTotal/ {print $2}' /proc/meminfo) / 1024 - 1536) / 256 * 256))
    [ "$place" -le "$memoire" ] || memoire=$place
  fi
  voulues+="$nom "
  # Route d'abord : un retrait d'accès s'applique même quand la nouvelle version ne se construit pas.
  route "$nom" | ecrire "$ROUTES/app-$nom.yml"
  if [ -n "$depot" ]; then construire "$nom" "$depot" "$commit" "$image" || return 1; fi

  case "$image" in
    local/* | sha256:*) ;; # image construite sur place : rien à télécharger
    *) docker pull -q "$image" >/dev/null || journal "$nom : téléchargement de l'image impossible, version en place conservée" ;;
  esac
  id=$(docker image inspect -f '{{.Id}}' "$image" 2>/dev/null) || { journal "$nom : image introuvable"; return 1; }
  utilisateur=$(docker image inspect -f '{{.Config.User}}' "$image")
  uid=${utilisateur%%:*}
  [[ "$uid" =~ ^[1-9][0-9]*$ ]] || { journal "$nom : l'image doit déclarer un UID numérique non root"; return 1; }
  # UID d'un compte de la VM (murgat : 1000, celui de beaucoup d'images) : l'app tourne sous le groupe
  # GID_APPS, qu'aucun compte n'a (groupe.sh). Un compte de même UID et de même groupe lirait par /proc
  # l'environnement de l'app (ses secrets) et ses fichiers. Ses groupes d'origine restent en groupes
  # supplémentaires (fichiers de l'image) ; essais/isolement.sh le vérifie. Limite : un compte de même
  # UID peut encore lui envoyer des signaux (kill) ; seul un UID sans compte sur la VM l'évite.
  if getent passwd "$uid" >/dev/null; then
    groupes=$(groupes_origine "$image" "$utilisateur") || { journal "$nom : groupes de l'image illisibles ($utilisateur), version en place conservée"; return 1; }
    lance_par=(--user "$uid:$GID_APPS")
    for groupe in $groupes; do lance_par+=(--group-add "$groupe"); done
  fi
  if docker image inspect -f '{{json .Config.Labels}}' "$image" | grep -qi traefik; then
    journal "$nom : étiquette traefik interdite dans l'image"
    return 1
  fi

  secrets="$SECRETS_APPS/$nom.env"
  # Annuaire Keycloak (compte de service en lecture seule) : rempli pour une app qui le déclare et
  # qu'un administrateur a listée (ANNUAIRE_APPS, config.env) ; une valeur posée dans le tableau
  # reste prioritaire.
  if [[ " $ANNUAIRE_APPS " == *" $nom "* ]] && [ -f "$SECRETS/keycloak-annuaire.env" ] &&
    grep -q '"nom": "KEYCLOAK_CLIENT_SECRET"' "$1"; then
    while IFS= read -r ligne; do
      if [[ "$ligne" =~ ^[A-Z_][A-Z0-9_]*= ]] && ! grep -q "^${ligne%%=*}=" "$secrets" 2>/dev/null; then
        (umask 077; printf '%s\n' "$ligne" >>"$secrets")
      fi
    done <"$SECRETS/keycloak-annuaire.env"
  fi
  # App à exception sans ligne « internet » : pas de DNS non plus. Le résolveur de Docker interroge le
  # routeur depuis la VM, hors de portée du pare-feu de l'app : ce serait un canal vers Internet. Avec
  # 127.0.0.1, où rien ne répond, un nom échoue aussitôt (contrôlé par essais/isolement.sh).
  # shortcut: les conteneurs de base de l'app gardent le DNS ; à couvrir (base.py) si une telle app déclare une base.
  awk -v a="$nom" '$1 == a {e = 1} $1 == a && $2 == "internet" && $3 ~ /^[0-9]+$/ {i = 1} END {exit !(e && !i)}' \
    "$RACINE/parefeu-exceptions" 2>/dev/null && dns=(--dns 127.0.0.1)
  # Relais vers le chat : son adresse pour une app qu'un administrateur a listée (CHAT_APPS), une fois
  # le relais en service ; il est branché sur le réseau de l'app plus bas (étape 4 bis).
  chat=()
  [ -n "$relais_chat" ] && [[ " ${CHAT_APPS:-} " == *" $nom "* ]] && chat=(-e "CHAT_RELAIS_URL=http://relais-chat:8080")
  empreinte=$({ echo "$id"; cat "$1"; [ -f "$secrets" ] && sha256sum <"$secrets"; [ -z "${dns[*]}" ] || echo "${dns[*]}"
    [ -z "${lance_par[*]}" ] || echo "${lance_par[*]}"; [ -z "${chat[*]}" ] || echo "${chat[*]}"
    [ -z "${SEULE_APP:-}" ] || echo "$memoire $cpus"; } | sha256sum | cut -c1-16)
  # Nouveau réseau : ses exceptions de pare-feu (parefeu-exceptions) avant le premier démarrage.
  docker network inspect "app-$nom" >/dev/null 2>&1 || { docker network create "app-$nom" >/dev/null && "$RACINE/plateforme/parefeu.sh"; }
  docker network connect "app-$nom" traefik 2>/dev/null || true
  # Dossier de données d'abord : une base SQLite fournie par le projet y est posée.
  [ -z "$donnees" ] || { mkdir -p "$DONNEES/$nom/data" && chown "$utilisateur" "$DONNEES/$nom/data"; }
  # Serveurs de base de l'app (plateforme/base.py) : démarrés au besoin, ceux qu'elle ne déclare plus
  # arrêtés (données gardées), base fournie par le projet chargée à leur création ; variables pour l'app.
  # shellcheck disable=SC2086 # une base par mot
  sortie=$(python3 -I "$RACINE/plateforme/base.py" lancer "$nom" $bases 2>&1) || { journal "$nom : base : $sortie"; return 1; }
  while IFS= read -r ligne; do [ -n "$ligne" ] && envbase+=(-e "$ligne"); done <<<"$sortie"

  if [ "$(docker inspect -f '{{index .Config.Labels "deployer.empreinte"}}' "app-$nom" 2>/dev/null)" != "$empreinte" ]; then
    args=(--name "app-$nom" --network "app-$nom" --restart unless-stopped
      --read-only --tmpfs /tmp:rw,size=64m --cap-drop ALL --security-opt no-new-privileges
      --memory "${memoire}m" --cpus "$cpus" --pids-limit 256 -e PORT=8080
      --label "deployer.app=$nom" --label "deployer.empreinte=$empreinte" "${dns[@]}" "${lance_par[@]}")
    [ -f "$secrets" ] && args+=(--env-file "$secrets")
    # Adresse publique de l'app ; -e l'emporte sur une valeur posée dans le tableau.
    args+=(-e "APP_URL=https://${HOTE:-$nom.$DOMAINE_INTERNE}" "${envbase[@]}" "${chat[@]}")
    if [ -n "$donnees" ]; then
      args+=(-v "$DONNEES/$nom/data:/data")
    fi
    docker rm -f "app-$nom" >/dev/null 2>&1
    docker run -d "${args[@]}" "$image" >/dev/null || { journal "$nom : le conteneur ne démarre pas"; return 1; }
    journal "$nom : publiée (voie $voie)"
  fi
}

# 1. Dépôt à jour, dès que /srv/deployer est un clone du dépôt GitHub.
if [ -d "$RACINE/.git" ]; then
  git -C "$RACINE" pull --ff-only -q || { journal "git pull échoue, catalogue en place conservé"; erreurs=1; }
fi
# Pare-feu des conteneurs à jour (parefeu-exceptions a pu changer) ; en cas d'échec, l'ancien reste.
"$RACINE/plateforme/parefeu.sh" || { journal "pare-feu des conteneurs non mis à jour"; erreurs=1; }
# Comptes de la VM autres que root (sessions SSH, Claude…) tenus à l'écart des apps : leurs données
# illisibles, et pas de ptrace vers un processus qui n'est pas leur descendant (le réseau des
# conteneurs leur est fermé par parefeu.sh, leur accès aux processus des apps par GID_APPS, plus bas).
mkdir -p "$DONNEES" && chmod 700 "$DONNEES"
mkdir -p /var/lib/deployer/sources && chmod 700 /var/lib/deployer/sources # code cloné des apps (base_initiale comprise)
[ -f /etc/sysctl.d/60-deployer.conf ] || echo "kernel.yama.ptrace_scope = 1" >/etc/sysctl.d/60-deployer.conf
if [ "$(cat /proc/sys/kernel/yama/ptrace_scope 2>/dev/null || echo 0)" -lt 1 ]; then
  sysctl -q -w kernel.yama.ptrace_scope=1 || { journal "ptrace_scope non posé"; erreurs=1; }
fi

# 2. Traefik, oauth2-proxy et réglages d'accès.
mkdir -p "$ROUTES"
rm -f "$ROUTES/acces.yml" "$ROUTES/auth.yml" "$ROUTES/reseau.yml" # anciens noms ; plus de voie « reseau »
acces prive oauth2-proxy "$DOMAINE_INTERNE" "$mode_prive" | ecrire "$ROUTES/prive.yml"
# Ancienne zone des apps à données personnelles (*.relue.<domaine>), fusionnée le 2026-11-26 : ses
# adresses mènent à la nouvelle (même chemin), pour que les anciens liens marchent encore.
rm -f "$ROUTES/prive-relue.yml" "$ROUTES/deconnexion.yml"
ecrire "$ROUTES/ancienne-zone.yml" <<EOF
http:
  routers:
    ancienne-zone:
      rule: 'HostRegexp(\`^[a-z0-9-]+\.relue\.${DOMAINE_INTERNE//./\\.}$\`)'
      entryPoints: [websecure]
      service: noop@internal
      middlewares: [ancienne-zone]
$(tls "relue.$DOMAINE_INTERNE")
  middlewares:
    ancienne-zone:
      redirectRegex:
        regex: '^https?://([a-z0-9-]+)\.relue\.(.*)$'
        replacement: 'https://\${1}.\${2}'
        permanent: true
EOF
# Apps sorties sur leur propre VM (vm.py) : plus publiées ici, leur ancienne adresse renvoie à la nouvelle.
# Une marque illisible compte comme une sortie : relancée ici, l'app repartirait sur d'anciennes données.
sorties=" " regle=""
for f in /var/lib/deployer/vms/*.json; do
  [ -e "$f" ] || continue
  grep -q '"en_service": false' "$f" && continue
  nom=$(basename "$f" .json)
  sorties+="$nom " regle+="${regle:+ || }Host(\`$nom.$DOMAINE_INTERNE\`)"
done
if [ -n "$regle" ]; then
  ecrire "$ROUTES/sorties.yml" <<EOF
http:
  routers:
$(routeur sorties "$regle" noop@internal sorties)
  middlewares:
    sorties:
      redirectRegex:
        regex: '^https?://([a-z0-9-]+)\.${DOMAINE_INTERNE//./\\.}/(.*)$'
        replacement: 'https://\${1}.$DOMAINE_DIRECT/\${2}'
EOF
else
  rm -f "$ROUTES/sorties.yml"
fi
# En-têtes de sécurité sur les réponses de toutes les apps (HTTPS imposé, pas de devinette de type,
# pas d'intégration dans un site tiers).
# Les en-têtes d'identité venus du navigateur sont effacés : seul oauth2-proxy les pose ensuite.
ecrire "$ROUTES/securite.yml" <<'EOF'
http:
  middlewares:
    securite:
      headers:
        customRequestHeaders:
          X-Auth-Request-Email: ""
          X-Auth-Request-User: ""
          X-Auth-Request-Groups: ""
          # Autres noms d'identité courants (logiciels « derrière un proxy ») : jamais crus du navigateur.
          X-Auth-Request-Preferred-Username: ""
          X-Auth-Request-Access-Token: ""
          X-Forwarded-User: ""
          X-Forwarded-Email: ""
          X-Forwarded-Groups: ""
          X-Forwarded-Preferred-Username: ""
          Remote-User: ""
          X-Remote-User: ""
          X-Webauth-User: ""
        stsSeconds: 31536000
        contentTypeNosniff: true
        referrerPolicy: strict-origin-when-cross-origin
        customFrameOptionsValue: SAMEORIGIN
    # Cookie de session de la plateforme (_deployer, _deployer_csrf) retiré des requêtes vers les apps.
    sans-cookie:
      plugin:
        sanscookie:
          prefixe: _deployer
    # Retour de Keycloak (auth.<zone>) sans le cookie de session : oauth2-proxy crée toujours un ticket
    # neuf. Sinon une app qui a posé son propre ticket chez la personne (Set-Cookie sur le domaine
    # commun) récupérerait sa session. Le cookie CSRF (_deployer_…_csrf), lui, reste.
    sans-session:
      plugin:
        sanscookie:
          prefixe: "_deployer="
    # Écriture (POST…) ou WebSocket lancée depuis une autre page que celles de l'app (une autre app du
    # domaine, par exemple) : refusée avant l'authentification.
    meme-origine:
      plugin:
        sanscookie:
          memeOrigine: true
EOF
# Tableau de bord des apps (plateforme/tableau), pour les salariés connectés. Son manifeste et ses
# icônes restent publics : le navigateur les lit sans cookie pour installer l'application.
sortie_tableau="" # bouton « Se déconnecter » : /oauth2/sign_out
[ "$mode_prive" = keycloak ] && sortie_tableau="    tableau-oauth2:
      rule: \"Host(\`tableau.$DOMAINE_INTERNE\`) && PathPrefix(\`/oauth2/\`)\"
      entryPoints: [websecure]
      service: oauth2-proxy
      middlewares: [securite]
$(tls "$DOMAINE_INTERNE")"
ecrire "$ROUTES/tableau.yml" <<EOF
http:
  routers:
    tableau:
      rule: "Host(\`tableau.$DOMAINE_INTERNE\`)"
      entryPoints: [websecure]
      service: tableau
      middlewares: [securite, prive]
$(tls "$DOMAINE_INTERNE")
    tableau-public:
      rule: "Host(\`tableau.$DOMAINE_INTERNE\`) && (Path(\`/manifest.webmanifest\`) || PathPrefix(\`/icones/\`))"
      entryPoints: [websecure]
      service: tableau
      middlewares: [securite]
$(tls "$DOMAINE_INTERNE")
    tableau-sante:
      # État des apps pour le healthchecker, sans Keycloak : le tableau exige son jeton (JETON_SANTE).
      rule: "Host(\`tableau.$DOMAINE_INTERNE\`) && PathPrefix(\`/api/sante\`)"
      entryPoints: [websecure]
      service: tableau
      middlewares: [securite]
$(tls "$DOMAINE_INTERNE")
    tableau-github:
      # Webhook de la GitHub App des dépôts d'apps, sans Keycloak : le tableau vérifie la signature.
      rule: "Host(\`tableau.$DOMAINE_INTERNE\`) && Path(\`/github\`)"
      entryPoints: [websecure]
      service: tableau
      middlewares: [securite]
$(tls "$DOMAINE_INTERNE")
    tableau-claude:
      # Lien donné à un Claude pour le relier à son dépôt, sans Keycloak : le tableau vérifie son code, à usage unique.
      rule: "Host(\`tableau.$DOMAINE_INTERNE\`) && PathPrefix(\`/claude/\`)"
      entryPoints: [websecure]
      service: tableau
      middlewares: [securite]
$(tls "$DOMAINE_INTERNE")
$sortie_tableau
  services:
    tableau:
      loadBalancer:
        servers:
          - url: "http://deployer-tableau:8080"
EOF
# Réseau du relais vers le chat, créé ici (compose le déclare externe) avec un pont nommé :
# parefeu.sh lui ferme tout sauf le chat sans avoir à demander son identifiant à Docker. Sans lui,
# pas de profil « chat » : compose refuserait de démarrer tous les services de la plateforme.
mkdir -p /var/lib/deployer/relais-chat && chmod 755 /var/lib/deployer/relais-chat
if [ -n "$relais_chat" ]; then
  if docker network inspect deployer-relais >/dev/null 2>&1 ||
    docker network create -o com.docker.network.bridge.name=br-relais-chat deployer-relais >/dev/null; then
    COMPOSE_PROFILES+="${COMPOSE_PROFILES:+,}chat"
  else
    journal "réseau du relais vers le chat non créé : relais arrêté"; erreurs=1; relais_chat=""
  fi
fi
# Empreinte du code du tableau et du relais : quand un pull le change, compose recrée le conteneur,
# qui le relit (python ne relit pas son code tout seul ; index.html, lui, est relu à chaque requête).
TABLEAU_CODE=$(cat "$RACINE"/plateforme/tableau/*.py | sha256sum | cut -c1-16) \
RELAIS_CODE=$(cat "$RACINE"/plateforme/relais-chat/*.py | sha256sum | cut -c1-16) \
  docker compose --env-file "$RACINE/plateforme/config.env" -f "$RACINE/plateforme/compose.yml" up -d --quiet-pull --remove-orphans >/dev/null 2>&1 ||
  { journal "un service de la plateforme (Traefik, oauth2-proxy, tableau, relais) ne démarre pas"; erreurs=1; }
[ -z "$relais_chat" ] || relais_branchements

# 3. Chaque app du catalogue ; une app en erreur ne bloque pas les autres.
for fiche in "$RACINE"/catalogue/${SEULE_APP:-*}.json; do
  [ -e "$fiche" ] || continue
  publier "$fiche" || erreurs=1
done

# 4. Retrait des apps sorties du catalogue, refusées ou périmées (données gardées), serveurs de base d'abord.
for serveur in $(docker ps -a --filter label=deployer.base --format '{{.Names}}|{{.Label "deployer.base"}}'); do
  case "$voulues" in *" ${serveur#*|} "*) continue ;; esac
  docker rm -f "${serveur%|*}" >/dev/null && journal "${serveur#*|} : serveur de base ${serveur%|*} arrêté (données gardées dans $DONNEES/${serveur#*|}/base)"
done
for nom in $(docker ps -a --filter label=deployer.app --format '{{.Label "deployer.app"}}'); do
  case "$voulues" in *" $nom "*) continue ;; esac
  docker rm -f "app-$nom" >/dev/null
  docker network disconnect "app-$nom" traefik 2>/dev/null
  docker network disconnect "app-$nom" deployer-relais-chat 2>/dev/null
  docker network rm "app-$nom" >/dev/null 2>&1
  journal "$nom : retirée (données gardées dans $DONNEES/$nom)"
done
for f in "$FORCAGES"/*.json; do # demandes dont la fiche a quitté le catalogue
  [ -e "$f" ] && [ ! -f "$RACINE/catalogue/$(basename "$f")" ] && rm -f "$f"
done
for f in "$ROUTES"/app-*.yml; do
  [ -e "$f" ] || continue
  nom=$(basename "$f" .yml)
  case "$voulues" in *" ${nom#app-} "*) ;; *) rm -f "$f" ;; esac
done

# 4 bis. Relais vers le chat : rebranché sans les apps retirées. Jeton retiré : compose n'arrête pas
#    un service dont le profil est éteint, on l'arrête ici, et sa table est vidée.
if [ -n "$relais_chat" ]; then
  relais_branchements
elif docker inspect deployer-relais-chat >/dev/null 2>&1; then
  docker rm -f deployer-relais-chat >/dev/null && journal "relais vers le chat arrêté (jeton retiré ou réseau absent)"
fi
[ -n "$relais_chat" ] || echo "{}" | ecrire "$TABLE_RELAIS"

# 5. Nouvelles versions : un nouveau commit sur le dépôt d'une app est signalé au tableau ; si son
#    dernier commit vient d'une PR fusionnée, il part en ligne tout seul et son gestionnaire est
#    prévenu dans le chat (aussi lancé aussitôt par un webhook GitHub, via demandes.py). La VM commune
#    s'en charge aussi pour les apps qui ont leur propre VM.
[ -n "${SEULE_APP:-}" ] || python3 -I "$RACINE/plateforme/surveiller.py" || erreurs=1
# Annonces dans le salon support-dev du chat : app en ligne, échec.
python3 -I "$RACINE/plateforme/alertes.py" || erreurs=1

# 6. Disque : images inutilisées depuis plus de 3 jours.
docker image prune -af --filter "until=72h" >/dev/null 2>&1 || true

# 7. Passage complet : etat.py prévient support-dev si plus aucun ne finit pendant 20 minutes.
date +%s >/var/lib/deployer/synchro-ok
# Signal de vie pour une supervision extérieure (Uptime Kuma, sonde « push »), si configurée.
if [ -n "${HEARTBEAT_URL:-}" ]; then
  statut=up
  [ "$erreurs" = 0 ] || statut=down
  curl -fsS -m 10 -o /dev/null "$HEARTBEAT_URL?status=$statut&msg=synchro" || journal "signal de vie non envoyé"
fi
exit "$erreurs"
