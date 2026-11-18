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
SECRETS=/etc/deployer/secrets
DONNEES=/srv/apps
# shellcheck source=config.env
. "$RACINE/plateforme/config.env" # DOMAINE_INTERNE, DOMAINE_PUBLIC, KEYCLOAK_ISSUER, HEARTBEAT_URL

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
  local hote="$1.$DOMAINE_INTERNE" zone="$DOMAINE_INTERNE" mw="prive"
  case "$2" in
    relue) hote="$1.relue.$DOMAINE_INTERNE" zone="relue.$DOMAINE_INTERNE" mw="prive-relue" ;;
    publique) hote="$1.$DOMAINE_PUBLIC" zone="$DOMAINE_PUBLIC" mw="" ;;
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
        authResponseHeaders: ["X-Auth-Request-User", "X-Auth-Request-Email"]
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

publier() { # $1 fiche du catalogue
  local vars nom image voie donnees id utilisateur uid empreinte secrets args
  vars=$(python3 -I - "$1" "${DOMAINE_PUBLIC:-}" 2>&1 <<'PY'
import datetime, json, re, shlex, sys
fiche, domaine_public = sys.argv[1], sys.argv[2]
try:
    f = json.load(open(fiche))
except Exception as e:
    sys.exit(f"{fiche} : illisible ({e})")
nom = f.get("nom", "")
def refus(raison):
    sys.exit(f"{nom or fiche} : {raison}")
if not isinstance(nom, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) or nom in ("auth", "relue"):
    refus("nom invalide")
if f.get("voie") not in ("auto", "relue", "publique"):
    refus("voie invalide (auto, relue ou publique)")
if not isinstance(f.get("image"), str) or not f["image"]:
    refus("image manquante")
if f["voie"] != "auto" and "sha256:" not in f["image"]:
    refus("voie relue ou publique : image figée par empreinte sha256 obligatoire")
if f["voie"] == "publique" and not domaine_public:
    refus("voie publique : DOMAINE_PUBLIC non configuré")
if not isinstance(f.get("donnees"), bool):
    refus("donnees doit valoir true ou false")
try:
    revue = datetime.date.fromisoformat(f.get("revue_avant", ""))
except ValueError:
    refus("revue_avant doit être une date AAAA-MM-JJ")
if revue < datetime.date.today():
    refus(f"date de revue dépassée ({revue})")
print(f"nom={nom} voie={f['voie']} donnees={'1' if f['donnees'] else ''} image={shlex.quote(f['image'])}")
PY
  ) || { journal "refusée : $vars"; return 1; }
  eval "$vars"
  voulues+="$nom "

  case "$image" in
    local/* | sha256:*) ;; # image construite sur place : rien à télécharger
    *) docker pull -q "$image" >/dev/null || journal "$nom : téléchargement de l'image impossible, version en place conservée" ;;
  esac
  id=$(docker image inspect -f '{{.Id}}' "$image" 2>/dev/null) || { journal "$nom : image introuvable"; return 1; }
  utilisateur=$(docker image inspect -f '{{.Config.User}}' "$image")
  uid=${utilisateur%%:*}
  [[ "$uid" =~ ^[0-9]+$ && "$uid" != 0 ]] || { journal "$nom : l'image doit déclarer un UID numérique non root"; return 1; }
  if docker image inspect -f '{{json .Config.Labels}}' "$image" | grep -qi traefik; then
    journal "$nom : étiquette traefik interdite dans l'image"
    return 1
  fi

  secrets="$SECRETS/$nom.env"
  empreinte=$({ echo "$id"; cat "$1"; [ -f "$secrets" ] && sha256sum "$secrets"; } | sha256sum | cut -c1-16)
  docker network inspect "app-$nom" >/dev/null 2>&1 || docker network create "app-$nom" >/dev/null
  docker network connect "app-$nom" traefik 2>/dev/null || true

  if [ "$(docker inspect -f '{{index .Config.Labels "deployer.empreinte"}}' "app-$nom" 2>/dev/null)" != "$empreinte" ]; then
    args=(--name "app-$nom" --network "app-$nom" --restart unless-stopped
      --read-only --tmpfs /tmp:rw,size=64m --cap-drop ALL --security-opt no-new-privileges
      --memory 512m --cpus 1 --pids-limit 256 -e PORT=8080
      --label "deployer.app=$nom" --label "deployer.empreinte=$empreinte")
    [ -f "$secrets" ] && args+=(--env-file "$secrets")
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
for f in "$ROUTES"/app-*.yml; do
  [ -e "$f" ] || continue
  nom=$(basename "$f" .yml)
  case "$voulues" in *" ${nom#app-} "*) ;; *) rm -f "$f" ;; esac
done

# 5. Disque : images inutilisées depuis plus de 3 jours.
docker image prune -af --filter "until=72h" >/dev/null 2>&1 || true

# 6. Signal de vie pour la supervision (Uptime Kuma, sonde « push »).
if [ -n "${HEARTBEAT_URL:-}" ]; then
  statut=up
  [ "$erreurs" = 0 ] || statut=down
  curl -fsS -m 10 -o /dev/null "$HEARTBEAT_URL?status=$statut&msg=synchro" || journal "signal de vie non envoyé"
fi
exit "$erreurs"
