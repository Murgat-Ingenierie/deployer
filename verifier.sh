#!/usr/bin/env bash
# Vérifie qu'une app respecte les contraintes de la plateforme : construit l'image,
# la lance comme le serveur le fera, puis teste /healthz, / (aussi avec l'identité posée par la
# plateforme : pas de renvoi vers une connexion) et un redémarrage.
# Usage : verifier.sh <dossier-de-l-app>    Sortie : OK, ou ECHEC : raison (code 1).
set -euo pipefail

dir=$(cd "${1:?usage : verifier.sh <dossier-de-l-app>}" && pwd)
racine=$(cd "$(dirname "$0")" && pwd)
echec() { echo "ECHEC : $*"; exit 1; }

manquants=""
for fichier in Dockerfile deploy.json; do [ -f "$dir/$fichier" ] || manquants+="${manquants:+ et }$fichier"; done
[ -z "$manquants" ] || echec "manque à la racine du dépôt : $manquants. Le Claude de l'app l'écrit, selon https://raw.githubusercontent.com/Murgat-Ingenierie/deployer/main/CONSIGNE.md"
grep -qiE '^[[:space:]]*LABEL[[:space:]].*traefik' "$dir/Dockerfile" && echec "étiquette traefik interdite dans le Dockerfile"

# deploy.json : nom, besoin de /data, variables obligatoires (valeurs de test injectées).
vars=$(python3 -I - "$dir/deploy.json" <<'PY'
import json, os, re, shlex, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception as e:
    sys.exit(f"ECHEC : deploy.json illisible ({e})")
if not isinstance(d, dict) or not all(isinstance(v, dict) for v in d.get("variables") or []):
    sys.exit("ECHEC : deploy.json : un objet, dont 'variables' est une liste d'objets {nom, secret, obligatoire, description} (CONSIGNE.md)")
nom = d.get("nom", "")
if not isinstance(nom, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) or nom in ("auth", "relue", "tableau"):
    sys.exit("ECHEC : 'nom' doit être en minuscules, chiffres et tirets (auth, relue et tableau sont réservés)")
for champ in ("donnees", "donnees_personnelles"):
    if not isinstance(d.get(champ), bool):
        sys.exit(f"ECHEC : '{champ}' doit valoir true ou false")
if not isinstance(d.get("variables"), list) or not isinstance(d.get("sorties_reseau"), list):
    sys.exit("ECHEC : 'variables' et 'sorties_reseau' doivent être des listes")
envs = [v.get("nom", "") for v in d["variables"] if v.get("obligatoire")]
if any(not re.fullmatch(r"[A-Z_][A-Z0-9_]*", e) for e in envs):
    sys.exit("ECHEC : nom de variable invalide dans 'variables'")
# Réglages que le tableau ne proposera pas : signalés, sans arrêter la mise en ligne.
valides = {str(v.get("nom")) for v in d["variables"] if re.fullmatch(r"[A-Z_][A-Z0-9_]{0,63}", str(v.get("nom")))}
exemple = os.path.join(os.path.dirname(sys.argv[1]), ".env.example")
lues = re.findall(r"^\s*(?:export\s+)?(\w+)\s*=", open(exemple, encoding="utf-8", errors="replace").read(), re.M) if os.path.isfile(exemple) else []
fournies = r"PORT|APP_URL|DATA_DIR|DATABASE_URL|(DB|MYSQL|MARIADB|PG|POSTGRES|MONGO|REDIS|COUCHDB).*"  # par la plateforme
oubliees = sorted({n for n in [str(v.get("nom")) for v in d["variables"]] + lues if n not in valides and not re.fullmatch(fournies, n)})
if oubliees:
    print(f"{'::warning::' if os.environ.get('GITHUB_ACTIONS') else 'ATTENTION : '}Réglages impossibles à renseigner dans le tableau : "
          f"{', '.join(oubliees)[:300]}. À déclarer dans 'variables' (deploy.json), en majuscules, chiffres et _.", file=sys.stderr)
memoire = d.get("memoire", 512)
if not isinstance(memoire, int) or isinstance(memoire, bool) or not 128 <= memoire <= 4096:
    sys.exit("ECHEC : 'memoire' doit être un nombre de Mo entre 128 et 4096 (512 si absent)")
base = d.get("base")
bases = [base] if isinstance(base, str) else base if isinstance(base, list) else [] if base is None else None
if bases is None or not all(isinstance(x, str) and re.fullmatch(r"mariadb|mysql|postgres|mongodb|redis|couchdb|sqlite:(?!.*\.\.)[A-Za-z0-9._/-]{1,100}", x) for x in bases) \
        or len(set(bases)) != len(bases):
    sys.exit("ECHEC : 'base' : un moteur ou une liste parmi mariadb, mysql, postgres, mongodb, redis, couchdb, sqlite:<chemin dans /data>")
if any(x.startswith("sqlite:") for x in bases) and not d["donnees"]:
    sys.exit("ECHEC : une base SQLite vit dans /data : 'donnees' doit valoir true")
if not isinstance(d.get("recharger_base", ""), (str, int)) or len(str(d.get("recharger_base", ""))) > 100:
    sys.exit("ECHEC : 'recharger_base' : une valeur courte (une date, un numéro)")
if d.get("base_initiale") and not bases:
    sys.exit("ECHEC : 'base_initiale' sans 'base' : déclare la base qui reçoit ces fichiers")
print(f"nom={shlex.quote(nom)}; donnees={'1' if d['donnees'] else ''}; memoire={memoire}; avec_base={'1' if bases else ''}; "
      f"envs=({' '.join(map(shlex.quote, envs))})")
PY
) || exit 1
eval "$vars"

# La plateforme connecte déjà la personne : pas de connexion Keycloak dans le navigateur.
if grep -rIlqE --include=package.json --include='*.html' --exclude-dir=node_modules --exclude-dir=.git \
    '"(keycloak-js|oidc-client|oidc-client-ts|react-oidc-context|@react-keycloak/web|@axa-fr/react-oidc|angular-auth-oidc-client)"|keycloak(\.min)?\.js' "$dir"; then
  echec "connexion Keycloak dans le navigateur (keycloak-js ou équivalent) : la plateforme connecte déjà la personne ; retire cette bibliothèque et lis l'identité avec fetch('/oauth2/userinfo')"
fi

image="verif-$nom:test"
conteneur="verif-$nom-$$"
journal=$(mktemp)
data=$(mktemp -d)
chmod 777 "$data" # test seulement : sur le serveur, /data appartient à l'UID de l'image
serveurs="verif-base-$nom-$$" reseau=""
nettoyer() {
  docker ps -aq --filter "name=^$serveurs-" | xargs -r docker rm -f -v >/dev/null 2>&1 || true
  docker rm -f "$conteneur" >/dev/null 2>&1 || true
  [ -z "$reseau" ] || docker network rm "$reseau" >/dev/null 2>&1 || true
  rm -rf "$data" "$journal" 2>/dev/null || true
}
trap nettoyer EXIT

docker build -t "$image" "$dir" >"$journal" 2>&1 || { tail -40 "$journal"; echec "la construction de l'image échoue"; }

# Même règle que sur le serveur : un nom d'utilisateur (USER node) y serait refusé.
utilisateur=$(docker image inspect -f '{{.Config.User}}' "$image")
[[ "${utilisateur%%:*}" =~ ^[1-9][0-9]*$ ]] || echec "l'image doit déclarer USER avec un UID numérique non nul (exemple : USER 1000), pas « ${utilisateur:-root} »"
docker image inspect -f '{{json .Config.Labels}}' "$image" | grep -qi traefik && echec "étiquette traefik interdite dans l'image"
# Groupes du serveur (plateforme/groupe.sh) : principal GID_APPS, ceux de l'image en plus. La VM les
# applique quand l'UID est celui d'un de ses comptes ; ici toujours, le cas le plus strict.
. "$racine/plateforme/config.env"
. "$racine/plateforme/groupe.sh"
groupes=$(groupes_origine "$image" "$utilisateur") || echec "groupes de l'image illisibles (USER « $utilisateur »)"

# Mêmes contraintes que sur le serveur. APP_URL a la forme du serveur (https://<nom>.<domaine>) : une app du
# socle refuse de démarrer si le premier mot de l'hôte n'est pas son nom.
args=(--read-only --tmpfs /tmp:rw,size=64m --cap-drop ALL --security-opt no-new-privileges --user "${utilisateur%%:*}:$GID_APPS"
      --memory "${memoire}m" --cpus 1 -e PORT=8080 -e "APP_URL=https://$nom.verification.invalid" -p 127.0.0.1::8080)
for groupe in $groupes; do args+=(--group-add "$groupe"); done
[ -n "$donnees" ] && args+=(-v "$data:/data")
for e in "${envs[@]}"; do args+=(-e "$e=valeur-de-test"); done

journaux() { docker logs --tail 50 "$conteneur" 2>&1 || true; }
attendre_sante() {
  local port
  for _ in $(seq 30); do
    port=$(docker port "$conteneur" 8080/tcp 2>/dev/null | head -1 | sed 's/.*://')
    [ -n "$port" ] && curl -fs -o /dev/null "http://127.0.0.1:$port/healthz" && echo "$port" && return 0
    sleep 1
  done
  return 1
}

# La plateforme fournit les serveurs de base : l'image n'en embarque pas (sinon données hors de portée).
embarque=$(docker run --rm --network none --entrypoint "" "$image" sh -c \
  'for b in mysqld mariadbd mongod redis-server couchdb; do command -v "$b"; done; ls -d /usr/lib/postgresql/*/bin/postgres 2>/dev/null' 2>/dev/null || true)
[ -z "$embarque" ] || echec "l'image embarque un serveur de base (${embarque//$'\n'/ }) : la plateforme le fournit. Déclare-le dans « base » de deploy.json, retire-le de l'image et du démarrage, et fais lire à l'app les variables de connexion fournies (DATABASE_URL, DB_HOST…)"
# Bases déclarées : les mêmes serveurs que sur la plateforme, jetables, sur un réseau à part, avec la
# base fournie par le projet (« base_initiale ») chargée comme à leur création sur le serveur.
if [ -n "$avec_base" ]; then
  reseau="verif-$nom-$$"
  docker network create "$reseau" >/dev/null
  vars_base=$(python3 -I "$racine/plateforme/base.py" essai "$serveurs" "$reseau" "$dir" "$data" 2>&1) || echec "base : $vars_base"
  while IFS= read -r ligne; do [ -z "$ligne" ] || args+=(-e "$ligne"); done <<<"$vars_base"
  args+=(--network "$reseau")
fi
docker run -d --name "$conteneur" "${args[@]}" "$image" >/dev/null || echec "le conteneur ne démarre pas"
port=$(attendre_sante) || { journaux; echec "/healthz ne répond pas 200 en 30 s"; }
code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/")
[ "$code" -lt 500 ] || { journaux; echec "/ répond $code"; }
# Avec l'identité posée par la plateforme, l'app ne relance pas sa propre connexion.
reponse=$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' -H "X-Auth-Request-Email: verification@exemple.invalid" \
  -H "X-Auth-Request-Groups: role:verification" "http://127.0.0.1:$port/")
if [[ "$reponse" == 3* && "${reponse,,}" =~ (openid-connect|oauth|/log-?in|/sign-?in|/connexion|/auth([/?#]|$)) ]]; then
  journaux; echec "avec l'en-tête X-Auth-Request-Email posé par la plateforme, / renvoie encore vers une connexion (${reponse#* }) : l'app doit accepter cet en-tête au lieu de lancer sa propre connexion"
fi
docker restart "$conteneur" >/dev/null
attendre_sante >/dev/null || { journaux; echec "l'app ne redémarre pas"; }
echo "OK"
