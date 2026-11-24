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
SECRETS=/etc/deployer/secrets
DONNEES=/srv/apps
# shellcheck source=config.env
. "$RACINE/plateforme/config.env" # DOMAINE_INTERNE, KEYCLOAK_ISSUER, HEARTBEAT_URL

erreurs=0
voulues=" "
journal() { echo "$(date '+%F %T') $*"; }

# Accès : chaque protection (apps courantes, apps relues) passe sur Keycloak dès que le secret
# de son client est posé ; sinon, seules les adresses IP_AUTORISEES passent.
mode_prive=ip mode_relue=ip profils=""
if [[ "$KEYCLOAK_ISSUER" != *A_RENSEIGNER* ]]; then
  [ -f "$SECRETS/oauth2-proxy.env" ] && mode_prive=keycloak profils+="auth,"
  [ -f "$SECRETS/oauth2-proxy-relue.env" ] && mode_relue=keycloak profils+="auth-relue,"
fi
export COMPOSE_PROFILES=${profils%,}
# Certificats Let's Encrypt dès que les identifiants OVH sont posés ; sinon certificat auto-signé.
resolveur=""
[ -f "$SECRETS/traefik-ovh.env" ] && resolveur=ovh

ecrire() { # $1 fichier ; contenu sur l'entrée standard ; n'écrit que s'il change (Traefik recharge à chaque écriture)
  local tmp
  tmp=$(mktemp "$ROUTES/.tmp.XXXXXX")
  cat >"$tmp"
  if cmp -s "$tmp" "$1"; then rm -f "$tmp"; else chmod 644 "$tmp" && mv "$tmp" "$1"; fi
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

route() { # $1 nom, $2 voie
  local hote="$1.$DOMAINE_INTERNE" zone="$DOMAINE_INTERNE" mw="securite, prive" proxy=oauth2-proxy mode=$mode_prive
  case "$2" in
    relue) hote="$1.relue.$DOMAINE_INTERNE" zone="relue.$DOMAINE_INTERNE" mw="securite, prive-relue" proxy=oauth2-proxy-relue mode=$mode_relue ;;
    publique) mw="securite" mode=ip ;; # même domaine, sans Keycloak
  esac
  cat <<EOF
http:
  routers:
    app-$1:
      rule: "Host(\`$hote\`)"
      entryPoints: [websecure]
      service: app-$1
      middlewares: [${mw}]
$(tls "$zone")
EOF
  # Déconnexion : /oauth2/sign_out sur l'adresse de l'app ferme la session de la plateforme et celle de Keycloak.
  if [ "$mode" = keycloak ]; then
    cat <<EOF
    app-$1-oauth2:
      rule: "Host(\`$hote\`) && PathPrefix(\`/oauth2/\`)"
      entryPoints: [websecure]
      service: $proxy
      middlewares: [securite]
$(tls "$zone")
EOF
    [ "$mode_prive" = keycloak ] && [ "$mode_relue" = keycloak ] && cat <<EOF
    app-$1-deconnexion:
      rule: "Host(\`$hote\`) && Path(\`/oauth2/sign_out\`)"
      entryPoints: [websecure]
      service: $proxy
      middlewares: [securite, deconnexion]
$(tls "$zone")
EOF
  fi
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
  cat <<EOF
http:
  middlewares:
    $1:
      forwardAuth:
        address: "http://$2:4180/"
        trustForwardHeader: true
        authResponseHeaders: ["X-Auth-Request-User", "X-Auth-Request-Email", "X-Auth-Request-Groups"]
  routers:
    auth-$1:
      rule: "Host(\`auth.$3\`)"
      entryPoints: [websecure]
      service: $2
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
  if ! GIT_TERMINAL_PROMPT=0 GIT_CONFIG_COUNT=$n GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="$entete" \
    git -C "$src" fetch -q --depth 1 "https://github.com/$2.git" "$3"; then
    journal "$1 : récupération de $2@${3:0:12} impossible (commit absent, ou dépôt privé sans jeton de lecture valide dans $SECRETS/github-lecture.token)"
    return 1
  fi
  git -C "$src" checkout -q FETCH_HEAD
  if ! sortie=$(docker build -q -t "$4" "$src" 2>&1); then
    journal "$1 : construction de l'image impossible : $(tail -n 5 <<<"$sortie" | tr '\n' ' ')"
    return 1
  fi
  rm -rf "$src"
  journal "$1 : image construite depuis $2@${3:0:12}"
}

publier() { # $1 fiche du catalogue
  local vars nom image voie donnees depot commit actif id utilisateur uid empreinte secrets args
  vars=$(python3 -I - "$1" "$FORCAGES" 2>&1 <<'PY'
import datetime, json, os, re, shlex, sys, time
fiche, forcages = sys.argv[1], sys.argv[2]
try:
    f = json.load(open(fiche))
except Exception as e:
    sys.exit(f"{fiche} : illisible ({e})")
nom = f.get("nom", "")
def refus(raison):
    sys.exit(f"{nom or fiche} : {raison}")
if not isinstance(nom, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) or nom in ("auth", "relue", "tableau"):
    refus("nom invalide")
if f.get("voie") not in ("auto", "relue", "publique"):
    refus("voie invalide (auto, relue ou publique)")
depot, commit, image = f.get("depot", ""), f.get("commit", ""), f.get("image", "")
if depot:
    # App publiée depuis son code source : image construite sur la VM à ce commit précis.
    if not isinstance(depot, str) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", depot):
        refus("depot invalide (propriétaire/nom)")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        refus("commit doit être une empreinte git complète (40 caractères)")
    image = f"local/{nom}:{commit[:12]}"
elif not isinstance(image, str) or not image:
    refus("image ou depot manquant")
elif f["voie"] != "auto" and "sha256:" not in image:
    refus("voie relue ou publique : image figée par empreinte sha256 ou commit obligatoire")
if not isinstance(f.get("donnees"), bool):
    refus("donnees doit valoir true ou false")
try:
    revue = datetime.date.fromisoformat(f.get("revue_avant", ""))
except ValueError:
    refus("revue_avant doit être une date AAAA-MM-JJ")
if revue < datetime.date.today():
    refus(f"date de revue dépassée ({revue})")
actif = f.get("active") is not False
# Pause, remise en ligne ou suppression demandée au tableau : appliquée tout de suite, jusqu'à ce que
# le catalogue dise la même chose (GitHub l'enregistre en parallèle) ; 15 minutes au plus, au cas où.
forcage = os.path.join(forcages, f"{nom}.json")
try:
    demande = json.load(open(forcage))
    voulu = demande.get("action") == "reactiver"
    if time.time() - float(demande["quand"]) > 900 or (demande.get("action") != "supprimer" and voulu == actif):
        os.remove(forcage)
    else:
        actif = voulu
except (OSError, ValueError, KeyError, AttributeError, TypeError):
    pass
print(f"nom={nom} voie={f['voie']} donnees={'1' if f['donnees'] else ''} image={shlex.quote(image)} depot={shlex.quote(depot)} commit={commit}"
      f" actif={'1' if actif else ''}")
PY
  ) || { journal "refusée : $vars"; return 1; }
  eval "$vars"
  [ -n "$actif" ] || return 0 # en pause (ou suppression demandée) : retirée, fiche et données gardées
  voulues+="$nom "
  if [ -n "$depot" ]; then construire "$nom" "$depot" "$commit" "$image" || return 1; fi

  case "$image" in
    local/* | sha256:*) ;; # image construite sur place : rien à télécharger
    *) docker pull -q "$image" >/dev/null || journal "$nom : téléchargement de l'image impossible, version en place conservée" ;;
  esac
  id=$(docker image inspect -f '{{.Id}}' "$image" 2>/dev/null) || { journal "$nom : image introuvable"; return 1; }
  utilisateur=$(docker image inspect -f '{{.Config.User}}' "$image")
  uid=${utilisateur%%:*}
  [[ "$uid" =~ ^[1-9][0-9]*$ ]] || { journal "$nom : l'image doit déclarer un UID numérique non root"; return 1; }
  if docker image inspect -f '{{json .Config.Labels}}' "$image" | grep -qi traefik; then
    journal "$nom : étiquette traefik interdite dans l'image"
    return 1
  fi

  secrets="$SECRETS/$nom.env"
  # Annuaire Keycloak (compte de service en lecture seule) : rempli pour une app à données
  # personnelles qui le déclare ; une valeur posée dans le tableau reste prioritaire.
  if [ "$voie" = relue ] && [ -f "$SECRETS/keycloak-annuaire.env" ] && grep -q '"nom": "KEYCLOAK_CLIENT_SECRET"' "$1"; then
    while IFS= read -r ligne; do
      if [[ "$ligne" =~ ^[A-Z_][A-Z0-9_]*= ]] && ! grep -q "^${ligne%%=*}=" "$secrets" 2>/dev/null; then
        (umask 077; printf '%s\n' "$ligne" >>"$secrets")
      fi
    done <"$SECRETS/keycloak-annuaire.env"
  fi
  empreinte=$({ echo "$id"; cat "$1"; [ -f "$secrets" ] && sha256sum "$secrets"; } | sha256sum | cut -c1-16)
  docker network inspect "app-$nom" >/dev/null 2>&1 || docker network create "app-$nom" >/dev/null
  docker network connect "app-$nom" traefik 2>/dev/null || true

  if [ "$(docker inspect -f '{{index .Config.Labels "deployer.empreinte"}}' "app-$nom" 2>/dev/null)" != "$empreinte" ]; then
    args=(--name "app-$nom" --network "app-$nom" --restart unless-stopped
      --read-only --tmpfs /tmp:rw,size=64m --cap-drop ALL --security-opt no-new-privileges
      --memory 512m --cpus 1 --pids-limit 256 -e PORT=8080
      --label "deployer.app=$nom" --label "deployer.empreinte=$empreinte")
    [ -f "$secrets" ] && args+=(--env-file "$secrets")
    # Adresse publique de l'app ; -e l'emporte sur une valeur posée dans le tableau.
    if [ "$voie" = relue ]; then args+=(-e "APP_URL=https://$nom.relue.$DOMAINE_INTERNE"); else args+=(-e "APP_URL=https://$nom.$DOMAINE_INTERNE"); fi
    if [ -n "$donnees" ]; then
      mkdir -p "$DONNEES/$nom/data" && chown "$utilisateur" "$DONNEES/$nom/data"
      args+=(-v "$DONNEES/$nom/data:/data")
    fi
    docker rm -f "app-$nom" >/dev/null 2>&1
    docker run -d "${args[@]}" "$image" >/dev/null || { journal "$nom : le conteneur ne démarre pas"; return 1; }
    journal "$nom : publiée (voie $voie)"
  fi
  route "$nom" "$voie" | ecrire "$ROUTES/app-$nom.yml"
}

# 1. Dépôt à jour, dès que /srv/deployer est un clone du dépôt GitHub.
if [ -d "$RACINE/.git" ]; then
  git -C "$RACINE" pull --ff-only -q || { journal "git pull échoue, catalogue en place conservé"; erreurs=1; }
fi

# 2. Traefik, oauth2-proxy et réglages d'accès.
mkdir -p "$ROUTES"
rm -f "$ROUTES/acces.yml" "$ROUTES/auth.yml" # anciens noms
acces prive oauth2-proxy "$DOMAINE_INTERNE" "$mode_prive" | ecrire "$ROUTES/prive.yml"
acces prive-relue oauth2-proxy-relue "relue.$DOMAINE_INTERNE" "$mode_relue" | ecrire "$ROUTES/prive-relue.yml"
# Déconnexion : /oauth2/sign_out d'une app ferme les deux sessions de la plateforme (apps et apps à
# données personnelles) et celle de Keycloak, puis revient sur l'app, qui redemande la connexion.
if [ "$mode_prive" = keycloak ] && [ "$mode_relue" = keycloak ]; then
  ecrire "$ROUTES/deconnexion.yml" <<EOF
http:
  middlewares:
    deconnexion:
      redirectRegex:
        regex: "^https?://([^/]+)/oauth2/sign_out"
        replacement: "https://auth.relue.$DOMAINE_INTERNE/oauth2/sign_out?rd=https%3A%2F%2Fauth.$DOMAINE_INTERNE%2Foauth2%2Fsign_out%3Frd%3Dhttps%253A%252F%252F\${1}%252F"
  routers:
    tableau-deconnexion: # bouton « Se déconnecter » du tableau
      rule: "Host(\`tableau.$DOMAINE_INTERNE\`) && Path(\`/oauth2/sign_out\`)"
      entryPoints: [websecure]
      service: oauth2-proxy
      middlewares: [securite, deconnexion]
$(tls "$DOMAINE_INTERNE")
EOF
else
  rm -f "$ROUTES/deconnexion.yml"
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
        stsSeconds: 31536000
        contentTypeNosniff: true
        referrerPolicy: strict-origin-when-cross-origin
        customFrameOptionsValue: SAMEORIGIN
EOF
# Tableau de bord des apps (plateforme/tableau), pour les salariés connectés. Son manifeste et ses
# icônes restent publics : le navigateur les lit sans cookie pour installer l'application.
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
  services:
    tableau:
      loadBalancer:
        servers:
          - url: "http://deployer-tableau:8080"
EOF
docker compose --env-file "$RACINE/plateforme/config.env" -f "$RACINE/plateforme/compose.yml" up -d --quiet-pull --remove-orphans >/dev/null 2>&1 ||
  { journal "Traefik ou oauth2-proxy ne démarre pas"; erreurs=1; }

# 3. Chaque app du catalogue ; une app en erreur ne bloque pas les autres.
for fiche in "$RACINE"/catalogue/*.json; do
  [ -e "$fiche" ] || continue
  publier "$fiche" || erreurs=1
done

# 4. Retrait des apps sorties du catalogue, refusées ou périmées (données gardées).
for nom in $(docker ps -a --filter label=deployer.app --format '{{.Label "deployer.app"}}'); do
  case "$voulues" in *" $nom "*) continue ;; esac
  docker rm -f "app-$nom" >/dev/null
  docker network disconnect "app-$nom" traefik 2>/dev/null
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

# 5. Mises à jour automatiques : un nouveau commit sur le dépôt d'une app relance son déploiement.
python3 -I "$RACINE/plateforme/surveiller.py" || erreurs=1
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
