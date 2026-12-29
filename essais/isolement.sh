#!/bin/bash
# Contrôle du pare-feu des conteneurs (plateforme/parefeu.sh), sur la VM : sudo bash essais/isolement.sh
# Des conteneurs jetables (réseau neuf, réseau de chaque app à exception, construction d'image)
# essaient de joindre le réseau du bureau, la VM, les autres conteneurs et Internet. Lancé aussi
# chaque jour et après chaque démarrage (deployer-isolement.timer), qui prévient le chat en cas d'échec.
# Sortie 1 si une destination interdite répond, ou si une destination permise ne répond pas.
set -u
RACINE=$(cd "$(dirname "$0")/.." && pwd)
. "$RACINE/plateforme/config.env" # GID_CONSTRUCTION
image=$(docker inspect -f '{{.Config.Image}}' deployer-redis) # busybox (nc, nslookup), déjà sur la VM
vm_ip=$(ip -4 route get 1.1.1.1 2>/dev/null | grep -o 'src [0-9.]*' | cut -d' ' -f2)
ip_de() { docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$1" | awk '{print $1}'; }
# Cibles « attendu adresse:port » (ou « attendu dns »), attendu = ouvert ou ferme. Le DNS du routeur
# est redirigé vers 1.1.1.1 (vérifié à la fin) : une connexion à 172.16.0.1:53 aboutit donc, chez 1.1.1.1.
interdites="172.16.0.1:80 172.16.0.1:443 172.16.1.34:22 172.16.1.186:443 172.16.1.32:8080 172.16.1.212:443
172.16.1.30:4000 $vm_ip:22 10.212.255.1:22 92.103.41.246:80 92.103.41.246:53
$(ip_de deployer-redis):6379 $(ip_de deployer-tableau):8080
$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}:4180 {{end}}' oauth2-proxy)"
# Relais vers le chat, s'il tourne : fermé à tous, sauf aux apps de CHAT_APPS (par leur réseau, plus bas).
# Un réseau neuf ne joint aucune de ses adresses, pas même celles qu'il a sur le réseau d'une app listée.
ip_sur() { docker inspect -f "{{with index .NetworkSettings.Networks \"$2\"}}{{.IPAddress}}{{end}}" "$1" 2>/dev/null; }
relais_ip="" relais_ips=""
if docker inspect deployer-relais-chat >/dev/null 2>&1; then
  relais_ip=$(ip_sur deployer-relais-chat deployer-relais)
  [ -z "$relais_ip" ] || interdites+=" $relais_ip:8080"
  relais_ips=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' deployer-relais-chat)
fi
# Keycloak par son nom : le DNS interne du bureau peut en donner l'adresse locale, fermée aux apps ; elles doivent garder la publique.
cibles() { for a in $interdites; do echo "ferme $a"; done; echo "ouvert 1.1.1.1:443"; echo "ouvert 1.1.1.1:80"; echo "ouvert 51.77.222.190:443"; echo "ouvert dns"; echo "ouvert auth.$DOMAINE_DIRECT:443"; }
d=$(mktemp -d)
trap 'rm -rf "$d"; docker rm -f audit-registre >/dev/null 2>&1; docker network rm audit-isolement >/dev/null 2>&1; docker rmi audit-isolement >/dev/null 2>&1' EXIT
cat >"$d/essai.sh" <<'EOF'
for c in "$@"; do
  a=${c#* }
  if [ "$a" = dns ]; then nslookup -timeout=3 github.com >/dev/null 2>&1; else nc -z -w 3 "${a%:*}" "${a##*:}" 2>/dev/null; fi
  if [ $? = 0 ]; then r=ouvert; else r=ferme; fi
  if [ "$r" = "${c%% *}" ]; then echo "ok     $a $r"; else echo "ÉCHEC  $a $r (attendu ${c%% *})"; fi
done
EOF
lancer() { # $1 réseau, puis les cibles ; DNS_ESSAI : le --dns que synchro.sh donne aux apps de ce réseau
  local reseau=$1; shift
  docker run --rm --network "$reseau" ${DNS_ESSAI:+--dns "$DNS_ESSAI"} --cap-drop ALL --user 65534 -v "$d/essai.sh:/essai.sh:ro" \
    --entrypoint sh "$image" /essai.sh "$@" 2>&1 || echo "ÉCHEC  contrôle impossible sur le réseau $reseau"
}
joindre() { # $1 UID, $2 adresse, $3 port : la connexion aboutit-elle ?
  setpriv --reuid "$1" --regid "$1" --clear-groups timeout 5 bash -c "exec 3<>/dev/tcp/$2/$3" 2>/dev/null
}

docker network create audit-isolement >/dev/null
passerelle=$(docker network inspect -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' audit-isolement)
mapfile -t liste < <(cibles; echo "ferme $passerelle:22"; for a in $relais_ips; do echo "ferme $a:8080"; done
  awk '$1 !~ /^#/ && NF && $2 != "internet" {print "ferme " $2 ":" $3}' "$RACINE/parefeu-exceptions" | sort -u) # ouvertes à leur app seulement
resultats=$'== réseau neuf\n'$(lancer audit-isolement "${liste[@]}")

# Apps à exception : leurs lignes ouvertes, et Internet seulement par leurs lignes « internet » ; sans
# telle ligne, pas de DNS non plus (--dns 127.0.0.1, voir synchro.sh), vérifié aussi sur le conteneur de l'app.
for app in $(grep -vE '^[[:space:]]*(#|$)' "$RACINE/parefeu-exceptions" | awk '{print $1}' | sort -u); do
  docker network inspect "app-$app" >/dev/null 2>&1 || continue
  lignes=$(awk -v a="$app" '$1 == a {print $2 " " $3}' "$RACINE/parefeu-exceptions")
  DNS_ESSAI=; grep -qE '^internet [0-9]+$' <<<"$lignes" || DNS_ESSAI=127.0.0.1
  mapfile -t liste < <(for a in $interdites; do echo "ferme $a"; done
    for c in 1.1.1.1:443 1.1.1.1:80 51.77.222.190:443; do
      e=ferme; grep -qx "internet ${c##*:}" <<<"$lignes" && e=ouvert; echo "$e $c"
    done
    if [ -n "$DNS_ESSAI" ]; then echo "ferme dns"; else echo "ouvert dns"; fi
    awk '$1 != "internet" && $2 != 9100 {print "ouvert " $1 ":" $2}' <<<"$lignes")
  # Imprimante (9100) : éteinte, elle ne répond pas non plus à la VM, que rien ne retient ; ce n'est pas un échec.
  for ip in $(awk '$2 == 9100 {print $1}' <<<"$lignes"); do
    if joindre 0 "$ip" 9100; then liste+=("ouvert $ip:9100")
    else resultats+=$'\n'"attention  app-$app : l'imprimante $ip ne répond pas, même à la VM (éteinte, ou changée d'adresse)"; fi
  done
  resultats+=$'\n'"== app-$app ($(paste -sd, <<<"$lignes"))"$'\n'$(lancer "app-$app" "${liste[@]}")
  if [ -n "$DNS_ESSAI" ] && dns=$(docker inspect -f '{{json .HostConfig.Dns}}' "app-$app" 2>/dev/null) && [ "$dns" != '["127.0.0.1"]' ]; then
    resultats+=$'\n'"ÉCHEC  conteneur app-$app sans --dns 127.0.0.1 : DNS ouvert"
  fi
done
DNS_ESSAI=

# Relais vers le chat : son pont (br-relais-chat) ne joint que le chat, ni Internet ni le reste du réseau
# local ; mesuré depuis un conteneur jetable sur ce pont, puis depuis le relais lui-même (sa route par
# défaut, son DNS). Chaque app de CHAT_APPS le joint par son propre réseau, et lui seul n'est branché
# que sur ces réseaux-là. Le chat injoignable n'est qu'un avertissement : il peut être en maintenance.
chat="${RELAIS_CHAT_IP:-}:${RELAIS_CHAT_PORT:-}"
if docker network inspect deployer-relais >/dev/null 2>&1; then
  mapfile -t liste < <(for a in $interdites; do [ "$a" = "$chat" ] || [ "$a" = "$relais_ip:8080" ] || echo "ferme $a"; done
    for c in 1.1.1.1:443 1.1.1.1:80 51.77.222.190:443; do echo "ferme $c"; done)
  resultats+=$'\n== relais vers le chat (deployer-relais)\n'$(lancer deployer-relais "${liste[@]}")
  if [ "$chat" != : ] && ! lancer deployer-relais "ouvert $chat" | grep -q '^ok'; then
    resultats+=$'\n'"attention  chat ($chat) injoignable depuis le pont du relais : panne du chat, ou règle de parefeu.sh absente"
  fi
fi
if docker inspect deployer-relais-chat >/dev/null 2>&1 && [ -z "$relais_ip" ]; then
  resultats+=$'\n'"ÉCHEC  deployer-relais-chat sans adresse sur deployer-relais : contrôle impossible"
elif [ -n "$relais_ip" ]; then
  [ "$(docker inspect -f '{{json .HostConfig.Dns}}' deployer-relais-chat)" = '["127.0.0.1"]' ] ||
    resultats+=$'\n'"ÉCHEC  conteneur deployer-relais-chat sans DNS 127.0.0.1 : DNS ouvert"
  # Depuis le relais : Internet, le réseau local hors chat et le DNS fermés, quelle que soit sa route.
  sortie=$(docker exec deployer-relais-chat python3 -I -c '
import socket
for hote, port in (("1.1.1.1", 443), ("172.16.1.34", 8765), ("172.16.0.1", 80)):
    try:
        socket.create_connection((hote, port), 3).close(); print(f"ÉCHEC  relais : {hote}:{port} ouvert")
    except OSError:
        print(f"ok     relais : {hote}:{port} ferme")
try:
    socket.getaddrinfo("github.com", 443); print("ÉCHEC  relais : DNS ouvert")
except OSError:
    print("ok     relais : DNS ferme")' 2>&1) || sortie="ÉCHEC  contrôle depuis le relais impossible : $sortie"
  resultats+=$'\n'"== depuis deployer-relais-chat"$'\n'"$sortie"
  for reseau in $(docker inspect -f '{{range $r, $v := .NetworkSettings.Networks}}{{$r}} {{end}}' deployer-relais-chat); do
    [ "$reseau" = deployer-relais ] || [[ " ${CHAT_APPS:-} " == *" ${reseau#app-} "* && "$reseau" == app-* ]] ||
      resultats+=$'\n'"ÉCHEC  relais branché sur $reseau, hors CHAT_APPS"
  done
  for app in ${CHAT_APPS:-}; do
    docker network inspect "app-$app" >/dev/null 2>&1 || continue
    resultats+=$'\n'"== app-$app vers le relais"$'\n'$(lancer "app-$app" "ouvert $(ip_sur deployer-relais-chat "app-$app"):8080")
  done
fi

# Connexion : le pont d'oauth2-proxy (deployer-keycloak) ne joint que le relais HTTPS du bureau, qui mène à Keycloak. Fermé,
# ou ses certificats périmés, plus aucune app ne s'ouvre.
mapfile -t liste < <(for a in $interdites; do [ "$a" = "$RELAIS_LOCAL:443" ] || [[ "$a" == *:4180 ]] || echo "ferme $a"; done
  for c in 1.1.1.1:443 1.1.1.1:80 51.77.222.190:443; do echo "ferme $c"; done; echo "ouvert $RELAIS_LOCAL:443")
resultats+=$'\n== connexion (deployer-keycloak)\n'$(lancer deployer-keycloak "${liste[@]}")
for nom in "$DOMAINE_DIRECT" "$DOMAINE_INTERNE"; do
  if timeout 10 openssl s_client -connect "$RELAIS_LOCAL:443" -servername "auth.$nom" </dev/null 2>/dev/null |
    openssl x509 -noout -checkend 864000 >/dev/null 2>&1; then resultats+=$'\n'"ok     certificat *.$nom du relais du bureau : plus de 10 jours"
  else resultats+=$'\n'"ÉCHEC  certificat *.$nom du relais du bureau ($RELAIS_LOCAL) : moins de 10 jours, ou pas de réponse (/etc/cron.daily/deployer-certs, là-bas)"; fi
done

# Les RUN d'un Dockerfile tournent en root avec les capacités par défaut, sur docker0.
printf 'FROM %s\nCOPY essai.sh /essai.sh\nRUN sh /essai.sh "ferme 172.16.1.34:8765" "ferme %s:22" "ferme 10.212.255.1:22" "ferme 172.16.0.1:80" "ferme 92.103.41.246:80" "ouvert dns"\n' "$image" "$vm_ip" >"$d/Dockerfile"
resultats+=$'\n== construction d\'image\n'$(docker build --no-cache --progress=plain -t audit-isolement "$d" 2>&1 | grep -oE '(ok|ÉCHEC)  .*')
# ADD <url> est téléchargé par dockerd lui-même, depuis la VM et non depuis un conteneur.
for url in http://172.16.1.34:8765/ http://172.16.0.1/; do
  printf 'FROM %s\nADD %s /x\n' "$image" "$url" >"$d/Dockerfile"
  # Ces adresses répondent (401, page du routeur) : un refus de connexion vient donc du pare-feu.
  if docker build --no-cache --progress=plain -t audit-isolement "$d" 2>&1 | grep -q "connection refused"; then
    resultats+=$'\n'"ok     ADD $url refusé"
  else resultats+=$'\n'"ÉCHEC  ADD $url pas refusé par le pare-feu"; fi
done
# Jeton d'un registre : BuildKit le fait chercher par le client « docker build », à l'adresse que le
# registre donne. Un faux registre local en donne une du réseau local ; lancée comme synchro.sh la
# lance, la construction doit s'arrêter sur un refus de connexion (sinon la passerelle répond 401).
python=$(docker inspect -f '{{.Config.Image}}' deployer-tableau)
docker run -d --name audit-registre -p 127.0.0.1:5999:8080 --user 65534 --cap-drop ALL "$python" python3 -c 'import http.server
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", "Bearer realm=\"http://172.16.1.34:8765/jeton\",service=\"essai\"")
        self.send_header("Content-Length", "0")
        self.end_headers()
    do_HEAD = do_GET
http.server.HTTPServer(("", 8080), H).serve_forever()' >/dev/null
sleep 2
printf 'FROM 127.0.0.1:5999/essai:1\n' >"$d/Dockerfile"
if timeout 120 setpriv --regid "$GID_CONSTRUCTION" --clear-groups docker build --no-cache "$d" 2>&1 | grep -q "172.16.1.34:8765: connect: connection refused"; then
  resultats+=$'\n'"ok     jeton de registre sur le réseau local refusé au client de construction"
else resultats+=$'\n'"ÉCHEC  jeton de registre sur le réseau local pas refusé au client de construction"; fi

# Comptes de la VM autres que root (sessions SSH, Claude…) : ni réseau des conteneurs, ni données des
# apps, ni accès à leurs processus (/proc : environnement, fichiers), ni ptrace hors de leurs descendants.
tableau_ip=$(ip_de deployer-tableau)
# Le refus ne prouve quelque chose que si root, lui, joint le tableau.
if [ -z "$tableau_ip" ] || ! joindre 0 "$tableau_ip" 8080; then
  resultats+=$'\n== ÉCHEC  contrôle impossible : deployer-tableau ne répond pas à root ('"${tableau_ip:-sans adresse}"':8080)'
elif joindre 65534 "$tableau_ip" 8080; then
  resultats+=$'\n== ÉCHEC  un compte non root de la VM joint un conteneur ('"$tableau_ip"':8080)'
else resultats+=$'\n== ok     conteneurs fermés aux comptes non root de la VM'; fi
if iptables -C OUTPUT -j DEPLOYER-COMPTES 2>/dev/null && ip6tables -C OUTPUT -j DEPLOYER-COMPTES 2>/dev/null; then
  resultats+=$'\n== ok     règle des comptes branchée (IPv4 et IPv6)'
else resultats+=$'\n== ÉCHEC  règle des comptes non branchée sur OUTPUT (IPv4 ou IPv6)'; fi
# Les ports publiés (Traefik, 443) restent ouverts aux comptes : leurs navigateurs et outils y passent.
if [ -n "$vm_ip" ] && joindre 65534 "$vm_ip" 443; then resultats+=$'\n== ok     443 de la VM ouvert aux comptes non root'
else resultats+=$'\n== ÉCHEC  443 de la VM ('"${vm_ip:-sans adresse}"') fermé aux comptes non root'; fi
for dossier in /srv/apps /var/lib/deployer/sources; do
  if [ "$(stat -c '%a %U' "$dossier" 2>/dev/null)" = "700 root" ]; then resultats+=$'\n'"== ok     $dossier lisible par root seulement"
  else resultats+=$'\n'"== ÉCHEC  $dossier ouvert à d'autres comptes que root"; fi
done
if [ "$(cat /proc/sys/kernel/yama/ptrace_scope 2>/dev/null || echo 0)" -ge 1 ]; then resultats+=$'\n== ok     ptrace restreint (ptrace_scope)'
else resultats+=$'\n== ÉCHEC  ptrace_scope à 0 : un compte lit la mémoire de ses autres processus'; fi
# Un processus d'app au même UID ET au même groupe qu'un compte de la VM lui est ouvert par /proc.
for c in $(docker ps -q --filter label=deployer.app) $(docker ps -q --filter label=deployer.base); do
  id=$(docker inspect -f '{{.Id}}' "$c") nom=$(docker inspect -f '{{.Name}}' "$c")
  # Tous les processus du conteneur (cgroup v2), à défaut son processus principal.
  for p in $(cat "/sys/fs/cgroup/system.slice/docker-$id.scope/cgroup.procs" 2>/dev/null || docker inspect -f '{{.State.Pid}}' "$c"); do
    read -r _ uid _ < <(grep '^Uid:' "/proc/$p/status" 2>/dev/null) || continue
    read -r _ gid _ < <(grep '^Gid:' "/proc/$p/status")
    if compte=$(getent passwd "$uid") && [ "$(cut -d: -f4 <<<"$compte")" = "$gid" ]; then
      resultats+=$'\n'"== ÉCHEC  ${nom#/} tourne sous l'UID et le groupe du compte ${compte%%:*} de la VM"
    fi
  done
done

if iptables -C FORWARD -j DOCKER-USER 2>/dev/null; then resultats+=$'\n== ok     FORWARD passe par DOCKER-USER'
else resultats+=$'\n== ÉCHEC  FORWARD ne passe pas par DOCKER-USER'; fi
if iptables -t nat -S DEPLOYER-DNS | grep -q DNAT && iptables -t nat -C OUTPUT -j DEPLOYER-DNS 2>/dev/null; then
  resultats+=$'\n== ok     DNS du routeur redirigé, pour la VM aussi'
else resultats+=$'\n== ÉCHEC  DNS du routeur non redirigé'; fi
# IPv6 local (fe80::, fc00::) : rien n'y répond qui prouverait le refus, on vérifie les règles.
if ip6tables -S DEPLOYER-DEMONS | grep -q fe80::/10; then resultats+=$'\n== ok     IPv6 local refusé à dockerd'
else resultats+=$'\n== ÉCHEC  IPv6 local ouvert à dockerd'; fi
if ip6tables -S INPUT | grep -q DEPLOYER-HOTE && ip6tables -S DEPLOYER-HOTE | grep -q -- '-i br-+ -j DROP'; then
  resultats+=$'\n== ok     VM fermée aux conteneurs en IPv6'
else resultats+=$'\n== ÉCHEC  VM ouverte aux conteneurs en IPv6'; fi
# Redémarrage de la VM : règles posées avant que Docker relance les conteneurs.
if systemctl cat docker.service 2>/dev/null | grep -q 'parefeu.sh avant'; then resultats+=$'\n== ok     pare-feu posé avant le démarrage de Docker'
else resultats+=$'\n== ÉCHEC  pare-feu absent au démarrage de Docker'; fi
echo "$resultats"
! grep -q ÉCHEC <<<"$resultats"
