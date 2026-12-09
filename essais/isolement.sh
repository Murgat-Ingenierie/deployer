#!/bin/bash
# Contrôle du pare-feu des conteneurs (plateforme/parefeu.sh), sur la VM : sudo bash essais/isolement.sh
# Des conteneurs jetables (réseau neuf, réseau de chaque app à exception, construction d'image)
# essaient de joindre le réseau du bureau, la VM, les autres conteneurs et Internet.
# Sortie 1 si une destination interdite répond, ou si une destination permise ne répond pas.
set -u
RACINE=$(cd "$(dirname "$0")/.." && pwd)
image=$(docker inspect -f '{{.Config.Image}}' deployer-redis) # busybox (nc, nslookup), déjà sur la VM
ip_de() { docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$1" | awk '{print $1}'; }
# Cibles « attendu adresse:port », attendu = ouvert ou ferme. Le DNS du routeur est redirigé vers
# 1.1.1.1 (vérifié à la fin) : une connexion à 172.16.0.1:53 aboutit donc, chez 1.1.1.1.
interdites="172.16.0.1:80 172.16.0.1:443 172.16.1.34:22 172.16.1.186:443 172.16.1.32:8080 172.16.1.212:443
172.16.1.30:4000 172.16.1.213:22 10.212.255.1:22 92.103.41.246:80 92.103.41.246:53
$(ip_de deployer-redis):6379 $(ip_de deployer-tableau):8080 $(ip_de oauth2-proxy):4180"
cibles() { for a in $interdites; do echo "ferme $a"; done; echo "ouvert 1.1.1.1:443"; echo "ouvert 51.77.222.190:443"; }
d=$(mktemp -d)
trap 'rm -rf "$d"; docker network rm audit-isolement >/dev/null 2>&1; docker rmi audit-isolement >/dev/null 2>&1' EXIT
cat >"$d/essai.sh" <<'EOF'
for c in "$@"; do
  a=${c#* }
  if nc -z -w 3 "${a%:*}" "${a##*:}" 2>/dev/null; then r=ouvert; else r=ferme; fi
  if [ "$r" = "${c%% *}" ]; then echo "ok     $a $r"; else echo "ÉCHEC  $a $r (attendu ${c%% *})"; fi
done
if nslookup -timeout=3 github.com >/dev/null 2>&1; then echo "ok     DNS"; else echo "ÉCHEC  DNS"; fi
EOF
lancer() { # $1 réseau, puis les cibles
  local reseau=$1; shift
  docker run --rm --network "$reseau" --cap-drop ALL --user 65534 -v "$d/essai.sh:/essai.sh:ro" \
    --entrypoint sh "$image" /essai.sh "$@" 2>&1
}

docker network create audit-isolement >/dev/null
passerelle=$(docker network inspect -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' audit-isolement)
mapfile -t liste < <(cibles; echo "ferme $passerelle:22"; echo "ferme 172.16.1.34:8765")
resultats=$'== réseau neuf\n'$(lancer audit-isolement "${liste[@]}")

while read -r app ip port; do
  docker network inspect "app-$app" >/dev/null 2>&1 || continue
  mapfile -t liste < <(cibles; echo "ouvert $ip:$port")
  resultats+=$'\n'"== app-$app (exception $ip:$port)"$'\n'$(lancer "app-$app" "${liste[@]}")
done < <(grep -vE '^[[:space:]]*(#|$)' "$RACINE/parefeu-exceptions")

# Les RUN d'un Dockerfile tournent en root avec les capacités par défaut, sur docker0.
printf 'FROM %s\nCOPY essai.sh /essai.sh\nRUN sh /essai.sh "ferme 172.16.1.34:8765" "ferme 172.16.1.213:22" "ferme 10.212.255.1:22" "ferme 172.16.0.1:80" "ferme 92.103.41.246:80"\n' "$image" >"$d/Dockerfile"
resultats+=$'\n== construction d\'image\n'$(docker build --no-cache --progress=plain -t audit-isolement "$d" 2>&1 | grep -oE '(ok|ÉCHEC)  .*')
# ADD <url> est téléchargé par dockerd lui-même, depuis la VM et non depuis un conteneur.
for url in http://172.16.1.34:8765/ http://172.16.0.1/; do
  printf 'FROM %s\nADD %s /x\n' "$image" "$url" >"$d/Dockerfile"
  # Ces adresses répondent (401, page du routeur) : un refus de connexion vient donc du pare-feu.
  if docker build --no-cache --progress=plain -t audit-isolement "$d" 2>&1 | grep -q "connection refused"; then
    resultats+=$'\n'"ok     ADD $url refusé"
  else resultats+=$'\n'"ÉCHEC  ADD $url pas refusé par le pare-feu"; fi
done

if iptables -t nat -S DEPLOYER-DNS | grep -q DNAT; then resultats+=$'\n== ok     DNS du routeur redirigé'
else resultats+=$'\n== ÉCHEC  DNS du routeur non redirigé'; fi
# IPv6 local (fe80::, fc00::) : rien n'y répond qui prouverait le refus, on vérifie la règle.
if ip6tables -S DEPLOYER-DEMONS | grep -q fe80::/10; then resultats+=$'\n== ok     IPv6 local refusé à dockerd'
else resultats+=$'\n== ÉCHEC  IPv6 local ouvert à dockerd'; fi
echo "$resultats"
! grep -q ÉCHEC <<<"$resultats"
