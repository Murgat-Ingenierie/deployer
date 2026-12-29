#!/bin/bash
# L'app seule sur sa VM s'ouvre aussi par l'adresse locale de la VM, toujours derrière Keycloak (synchro.sh, route) :
#   bash essais/adresse_locale.sh        (Docker, curl et openssl ; tout est jetable)
# Vrais Traefik et oauth2-proxy, avec les réglages du dépôt. Simulés : Keycloak (compte déjà connecté), règle du VPS, app.
set -euo pipefail
cd "$(dirname "$0")/../plateforme"
export HOTE=essai.charlesmurgat.com IP_VM=10.213.250.2
d=$(mktemp -d)
trap 'docker rm -f essai-traefik essai-oauth2 essai-faux >/dev/null 2>&1; docker network rm essai-local >/dev/null 2>&1; rm -rf "$d"' EXIT
mkdir "$d/routes"

# Routes écrites par les fonctions de synchro.sh, et ses middlewares.
eval "$(sed -n '/^\(tls\|routeur\|route\|acces\)() {/,/^}/p' synchro.sh)"
# shellcheck source=../plateforme/config.env
. ./config.env
ACCES=$d resolveur="" mode_prive=keycloak
route essai >"$d/routes/app.yml"
acces prive oauth2-proxy "$DOMAINE_INTERNE" keycloak >"$d/routes/prive.yml"
sed -n "/^ecrire \"\$ROUTES\/securite.yml\"/,/^EOF/p" synchro.sh | sed '1d;$d' >"$d/routes/securite.yml"
cat >"$d/routes/faux.yml" <<'EOF'
http:
  routers:
    keycloak: {rule: "Host(`auth.charlesmurgat.com`)", service: app-faux, tls: {}}
    vps: {rule: "Host(`auth.apps.charlesmurgat.com`) && PathPrefix(`/vm/`)", service: app-faux, tls: {}, priority: 2000}
  services:
    app-faux: {loadBalancer: {servers: [{url: "http://app-essai:8080"}]}}
EOF
sed 's/":8443"/":443"/; s/":8000"/":80"/' traefik.yml >"$d/traefik.yml" # ports vus par les navigateurs, sans Docker entre les deux

cat >"$d/faux.py" <<'EOF'
import base64, hashlib, http.server, json, re, sys, time, urllib.parse as u
N, D, REALM = int(sys.argv[1], 16), int(sys.argv[2], 16), "https://auth.charlesmurgat.com/realms/charlesmurgat"
b64 = lambda o: base64.urlsafe_b64encode(o if isinstance(o, bytes) else json.dumps(o).encode()).decode().rstrip("=")
def jeton():
    t = b64({"alg": "RS256", "kid": "1"}) + "." + b64({"iss": REALM, "sub": "1", "aud": "deployer-apps", "email": "a@example.com", "email_verified": True,
        "preferred_username": "a", "iat": int(time.time()), "exp": int(time.time()) + 300, "groups": [], "realm_access": {"roles": []}})
    h = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(t.encode()).digest()
    return t + "." + b64(pow(int.from_bytes(b"\0\1" + b"\xff" * (253 - len(h)) + b"\0" + h, "big"), D, N).to_bytes(256, "big"))
class H(http.server.BaseHTTPRequestHandler):
    def rendre(self, code, corps=b"", vers=None):
        self.send_response(code)
        if vers: self.send_header("Location", vers)
        self.send_header("Content-Type", "application/json" if corps[:1] == b"{" else "text/plain")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)
    def do_GET(self):
        chemin, _, q = self.path.partition("?")
        p, hote = dict(u.parse_qsl(q)), self.headers["Host"]
        corps = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        if hote == "auth.apps.charlesmurgat.com":  # plateforme/vm-dediees/vps.sh
            m = re.fullmatch(r"/vm/([a-z0-9-]+\.charlesmurgat\.com)", chemin)
            return self.rendre(302, vers=f"https://{m[1]}/oauth2/callback?{q}") if m else self.rendre(404)
        if hote != "auth.charlesmurgat.com":  # l'app : ce qu'elle reçoit
            return self.rendre(200, f"{self.command} {self.path}\n{self.headers}".encode())
        fin = chemin.rsplit("/", 1)[1]
        if fin == "openid-configuration":
            f = REALM + "/protocol/openid-connect/"
            return self.rendre(200, json.dumps({"issuer": REALM, "authorization_endpoint": f + "auth", "token_endpoint": f + "token", "jwks_uri": f + "certs",
                "userinfo_endpoint": f + "userinfo", "id_token_signing_alg_values_supported": ["RS256"], "code_challenge_methods_supported": ["S256"]}).encode())
        if fin == "certs":
            return self.rendre(200, json.dumps({"keys": [{"kty": "RSA", "alg": "RS256", "use": "sig", "kid": "1", "e": "AQAB", "n": b64(N.to_bytes(256, "big"))}]}).encode())
        if fin == "auth" and p["redirect_uri"].startswith("https://auth.apps.charlesmurgat.com/vm/"):
            return self.rendre(302, vers=p["redirect_uri"] + "?" + u.urlencode({"state": p["state"], "code": b64([p["redirect_uri"], p["code_challenge"]])}))
        if fin == "token":  # comme Keycloak : même adresse de retour, et la preuve gardée dans le cookie CSRF
            f = dict(u.parse_qsl(corps))
            if f["grant_type"] == "refresh_token" or json.loads(base64.urlsafe_b64decode(f["code"] + "==")) == [f["redirect_uri"], b64(hashlib.sha256(f["code_verifier"].encode()).digest())]:
                return self.rendre(200, json.dumps({"access_token": jeton(), "id_token": jeton(), "refresh_token": "r", "token_type": "Bearer", "expires_in": 300}).encode())
        self.rendre(400, b'{"error": "refus"}')
    do_POST = do_GET
http.server.ThreadingHTTPServer(("", 8080), H).serve_forever()
EOF
chmod -R a+rX "$d"
image() { awk -v s="$1" '$1 == "image:" && index($2, s) {print $2; exit}' compose.yml; }
docker compose --env-file config.env --profile auth -f compose.yml config --format json |
  python3 -I -c 'import json, sys; [print(f"{c}={v}") for c, v in json.load(sys.stdin)["services"]["oauth2-proxy"]["environment"].items() if "REDIS" not in c and "SESSION_STORE" not in c]' >"$d/oauth2.env"
# Sessions dans le cookie : les jetons simulés y tiennent, pas besoin de Redis.
printf 'OAUTH2_PROXY_CLIENT_SECRET=essai\nOAUTH2_PROXY_COOKIE_SECRET=0123456789abcdef0123456789abcdef\nOAUTH2_PROXY_SSL_INSECURE_SKIP_VERIFY=true\n' >>"$d/oauth2.env"
read -r n k < <(openssl genrsa -traditional 2048 2>/dev/null | openssl asn1parse | awk -F: '/INTEGER/ {print $4}' | sed -n '2p;4p' | paste -sd' ')
docker network create --subnet 10.213.250.0/24 essai-local >/dev/null
docker run -d --name essai-faux --network essai-local --ip 10.213.250.4 --network-alias app-essai -v "$d/faux.py:/faux.py:ro" "$(image python)" python3 -I /faux.py "$n" "$k" >/dev/null
docker run -d --name essai-traefik --network essai-local --ip "$IP_VM" --sysctl net.ipv4.ip_unprivileged_port_start=0 --user 65534:65534 \
  -v "$d/traefik.yml:/etc/traefik/traefik.yml:ro" -v "$d/routes:/routes:ro" -v "$PWD/traefik-plugins:/plugins-local:ro" "$(image traefik)" >/dev/null
docker run -d --name essai-oauth2 --network essai-local --ip 10.213.250.3 --network-alias oauth2-proxy --restart on-failure \
  --add-host "auth.charlesmurgat.com:$IP_VM" --env-file "$d/oauth2.env" "$(image oauth2-proxy)" >/dev/null

demander() { curl -sk -m 10 --resolve "*:443:$IP_VM" --resolve "*:80:$IP_VM" "$@"; }
for _ in $(seq 40); do [ "$(demander -o /dev/null -w '%{http_code}' "https://$HOTE/")" = 302 ] && break; sleep 0.5; done
rate() { echo "ÉCHEC : $*" >&2; docker logs essai-oauth2 2>&1 | tail -5 >&2; exit 1; }

for hote in "$IP_VM" "$HOTE"; do
  # Sans connexion : l'app ne reçoit rien, on part chez Keycloak.
  vers=$(demander -o /dev/null -w '%{http_code} %{redirect_url}' "https://$hote/page?x=1")
  [[ "$vers" == "302 https://auth.charlesmurgat.com/realms/charlesmurgat/"* ]] || rate "$hote sans connexion : $vers"
  # Connexion entière, depuis l'adresse tapée (http) : on revient à la page demandée, à la même adresse.
  recu=$(demander -L -c "$d/$hote" -b "$d/$hote" -w '%{url_effective}' "http://$hote/page?x=1")
  [ "$(tail -1 <<<"$recu")" = "https://$hote/page?x=1" ] || rate "$hote : arrivée à $(tail -3 <<<"$recu")"
  grep -qi '^x-auth-request-email: a@example.com' <<<"$recu" || rate "$hote : app ouverte sans identité : $recu"
  ! grep -qi '^cookie:.*_deployer' <<<"$recu" || rate "$hote : cookie de session transmis à l'app"
  # Écriture : admise depuis une page de l'app à cette adresse, refusée depuis ailleurs.
  [ "$(demander -b "$d/$hote" -o /dev/null -w '%{http_code}' -d x -H "Origin: https://$hote" "https://$hote/")" = 200 ] || rate "$hote : écriture refusée"
  [ "$(demander -b "$d/$hote" -o /dev/null -w '%{http_code}' -d x -H "Origin: https://autre.charlesmurgat.com" "https://$hote/")" = 403 ] || rate "$hote : écriture d'un autre site admise"
done
[ "$(demander -o /dev/null -w '%{http_code}' https://10.213.250.99/ --connect-to "::$IP_VM:")" = 404 ] || rate "autre adresse admise"
echo "adresse locale : contrôle OK"
