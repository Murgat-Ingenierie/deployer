#!/bin/bash
# Contrôle de l'extension Traefik « sanscookie » (plateforme/traefik-plugins), sur la VM :
#   sudo bash essais/sans_cookie.sh
# Un Traefik jetable (même image, mêmes restrictions qu'en service) fait passer une requête par
# forwardAuth puis sanscookie : l'authentification doit voir le cookie de session de la plateforme,
# l'app derrière ne doit plus le voir, et garder ses propres cookies.
set -eu
RACINE=$(cd "$(dirname "$0")/.." && pwd)
image=$(awk '/image: traefik:/ {print $2}' "$RACINE/plateforme/compose.yml")
python=$(docker inspect -f '{{.Config.Image}}' deployer-tableau)
outil=$(docker inspect -f '{{.Config.Image}}' deployer-redis) # wget de busybox
d=$(mktemp -d)
trap 'docker rm -f essai-traefik essai-app essai-auth >/dev/null 2>&1; docker network rm essai-cookie >/dev/null 2>&1; rm -rf "$d"' EXIT
mkdir "$d/routes"
cat >"$d/traefik.yml" <<'EOF'
entryPoints:
  web:
    address: ":8000"
providers:
  file:
    directory: /routes
experimental:
  localPlugins:
    sanscookie:
      moduleName: charlesmurgat.com/sanscookie
EOF
cat >"$d/routes/essai.yml" <<'EOF'
http:
  routers:
    essai:
      rule: "PathPrefix(`/`)"
      entryPoints: [web]
      service: app
      middlewares: [auth, sans-cookie]
    rappel:
      rule: "PathPrefix(`/oauth2/callback`)"
      entryPoints: [web]
      service: app
      middlewares: [sans-session]
  middlewares:
    auth:
      forwardAuth:
        address: "http://essai-auth:8080/"
        authResponseHeaders: ["X-Vu-Par-Auth"]
    sans-cookie:
      plugin:
        sanscookie:
          prefixe: _deployer
    sans-session:
      plugin:
        sanscookie:
          prefixe: "_deployer="
  services:
    app:
      loadBalancer:
        servers:
          - url: "http://essai-app:8080"
EOF
chmod -R a+rX "$d"
docker network create essai-cookie >/dev/null
# auth : accepte tout et dit quel cookie il a reçu ; app : renvoie les en-têtes reçus.
serveur='import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        if sys.argv[1] == "auth":
            self.send_header("X-Vu-Par-Auth", self.headers.get("Cookie", "(aucun)"))
        self.end_headers()
        if sys.argv[1] == "app":
            self.wfile.write(str(self.headers).encode())
http.server.HTTPServer(("", 8080), H).serve_forever()'
for role in app auth; do
  docker run -d --name "essai-$role" --network essai-cookie --user 65534:65534 "$python" python3 -c "$serveur" "$role" >/dev/null
done
docker run -d --name essai-traefik --network essai-cookie --user 65534:65534 --read-only --cap-drop ALL \
  --security-opt no-new-privileges:true -v "$d/traefik.yml:/etc/traefik/traefik.yml:ro" -v "$d/routes:/routes:ro" \
  -v "$RACINE/plateforme/traefik-plugins:/plugins-local:ro" "$image" >/dev/null
requete() { docker run --rm --network essai-cookie "$outil" wget -qO- --header "Cookie: $1" "http://essai-traefik:8000${2:-/}" 2>/dev/null; }
for _ in $(seq 30); do recu=$(requete "_deployer=SECRET; garde=1; _deployer_csrf=X") && break; sleep 1; done
[ -n "${recu:-}" ] || { docker logs essai-traefik 2>&1 | tail -20; echo "ÉCHEC : Traefik ne répond pas"; exit 1; }
echo "$recu" | grep -E '^(Cookie|X-Vu-Par-Auth):'
grep -qx 'X-Vu-Par-Auth: _deployer=SECRET; garde=1; _deployer_csrf=X' <<<"$recu" || { echo "ÉCHEC : forwardAuth n'a pas vu le cookie"; exit 1; }
grep -qx 'Cookie: garde=1' <<<"$recu" || { echo "ÉCHEC : cookie de session transmis à l'app"; exit 1; }
seul=$(requete "_deployer=SECRET")
! grep -q '^Cookie:' <<<"$seul" || { echo "ÉCHEC : cookie de session seul transmis à l'app"; exit 1; }
# Retour de Keycloak : seul le cookie de session part, celui de CSRF reste.
rappel=$(requete "_deployer=SECRET; _deployer_abc_csrf=C; garde=1" /oauth2/callback)
grep -qx 'Cookie: _deployer_abc_csrf=C; garde=1' <<<"$rappel" || { echo "ÉCHEC : retour de Keycloak : $(grep '^Cookie' <<<"$rappel")"; exit 1; }
echo "sanscookie : contrôle OK"
