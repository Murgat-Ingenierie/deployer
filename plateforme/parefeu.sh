#!/bin/bash
# Pare-feu des conteneurs (apps, bases, constructions d'images, plateforme), appliqué au démarrage
# de Docker (avant qu'il relance les conteneurs, puis une fois prêt) et à chaque synchro :
# - aucun accès aux réseaux privés (réseau du bureau, VPN…) ni à l'adresse publique du bureau
#   (IP_ENTREPRISE : la box du bureau y répond comme sur le réseau local) ;
# - aucun accès à la VM elle-même (SSH…), en IPv4 comme en IPv6 ;
# - DNS des conteneurs et des constructions : le routeur du bureau est remplacé par un résolveur public ;
# - mêmes interdits pour dockerd et containerd, qui téléchargent depuis la VM elle-même ce qu'un
#   Dockerfile demande (ADD <url>, FROM, dépôt git), et pour le client « docker build » (jetons des
#   registres) : seul le DNS du routeur leur reste ouvert, et un refus immédiat (REJECT) fait
#   échouer la construction aussitôt plutôt qu'au bout de 2 minutes ;
# - comptes de la VM autres que root (sessions SSH, Claude…) : aucune connexion directe aux
#   conteneurs (ponts docker0 et br-*), qui leur permettrait de forger les en-têtes d'identité
#   (X-Auth-Request-*) ou de joindre Redis ; les ports publiés (Traefik, 80 et 443) restent ouverts,
#   Traefik efface ces en-têtes ;
# - exceptions par app : /srv/deployer/parefeu-exceptions, « app ip port » (TCP) par ligne. Une app
#   listée ne joint plus rien d'autre que ses lignes, sauf « app internet port » : une app qui touche
#   au réseau local ne peut pas servir de pont avec Internet. Le DNS n'en dépend pas : le résolveur
#   intégré de Docker le fait depuis la VM (dockerd) ; sans ligne « internet »,
#   synchro.sh le coupe au conteneur de l'app (--dns 127.0.0.1) ;
# - relais vers le chat (pont br-relais-chat) : le serveur du chat seulement (config.env) ;
# - connexion (oauth2-proxy, pont br-keycloak) : le relais HTTPS du bureau seulement, qui mène à Keycloak.
# Tout est remplacé d'un seul coup (iptables-restore) : aucun instant sans règles.
# « parefeu.sh avant » : lancé par Docker juste avant son démarrage (ExecStartPre), sans les
# exceptions (elles demandent Docker) : au redémarrage de la VM, aucun conteneur ne tourne sans règles.
set -eu
RACINE=$(cd "$(dirname "$0")/.." && pwd)
. "$RACINE/plateforme/config.env" # IP_ENTREPRISE, GID_CONSTRUCTION
DNS_PUBLIC=1.1.1.1
# Carte réseau de la VM (ens18, ou eth0 nommée par cloud-init) : la seule qui a un matériel derrière, à la
# différence des ponts et des cartes de Docker.
carte=$(ls -d /sys/class/net/*/device | head -n 1 | cut -d/ -f5)
interdits="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 $IP_ENTREPRISE"
routeur=$(awk '/^nameserver/ && $2 !~ /:/ {print $2}' /etc/resolv.conf) # IPv4 : une adresse IPv6 ferait échouer tout iptables-restore
# Le chemin d'un cgroup est résolu au chargement de la règle : rechargée à chaque passage, la
# règle suit un redémarrage de Docker (ce service est aussi relancé avec lui). Le client de
# construction est reconnu à son groupe (synchro.sh le lance sous GID_CONSTRUCTION).
demons=("-m cgroup --path system.slice/docker.service" "-m cgroup --path system.slice/containerd.service"
  "-m owner --gid-owner $GID_CONSTRUCTION")
locales="" sorties="" ponts=""
if [ "${1:-}" != avant ]; then
  while read -r app ip port; do
    if ! [[ "$app" =~ ^[a-z0-9][a-z0-9-]*$ && "$ip" =~ ^([0-9.]+(/[0-9]+)?|internet)$ && "$port" =~ ^[0-9]+$ ]]; then
      echo "parefeu-exceptions : ligne ignorée (attendu « app ip port » ou « app internet port ») : $app $ip $port" >&2
      continue
    fi
    # Le réseau de l'app est un pont br-<12 premiers caractères de son identifiant Docker>.
    id=$(docker network inspect -f '{{.Id}}' "app-$app" 2>/dev/null) || continue # app pas encore lancée
    pont="br-${id:0:12}"
    if [ "$ip" = internet ]; then
      sorties+="-A DOCKER-USER -i $pont -o $carte -p tcp --dport $port -j RETURN"$'\n'
    else
      locales+="-A DOCKER-USER -i $pont -o $carte -d $ip -p tcp --dport $port -j RETURN"$'\n'
    fi
    [[ " $ponts " == *" $pont "* ]] || ponts+="$pont "
  done < <(grep -vE '^[[:space:]]*(#|$)' "$RACINE/parefeu-exceptions" 2>/dev/null || true)
fi
# Relais vers le chat (plateforme/relais-chat) : son pont, nommé à sa création par synchro.sh, ne
# joint que le serveur du chat ; ni Internet, ni le reste du réseau local. Posé aussi « avant » : ce
# nom ne demande pas Docker. Une valeur mal formée ferait échouer tout iptables-restore, et un zéro en
# tête serait lu en octal (172.016.1.30 = 172.14.1.30) : refusée, elle laisse le relais fermé au chat.
PONT_RELAIS=br-relais-chat
ip_valide() { # quatre nombres de 0 à 255, sans zéro en tête
  local o='(0|[1-9][0-9]{0,2})'
  [[ "$1" =~ ^$o\.$o\.$o\.$o$ ]] || return 1
  for o in "${BASH_REMATCH[@]:1}"; do [ "$o" -le 255 ] || return 1; done
}
if ip_valide "${RELAIS_CHAT_IP:-}" && [[ "${RELAIS_CHAT_PORT:-}" =~ ^[1-9][0-9]{0,4}$ ]] && [ "$RELAIS_CHAT_PORT" -le 65535 ]; then
  locales+="-A DOCKER-USER -i $PONT_RELAIS -o $carte -d $RELAIS_CHAT_IP -p tcp --dport $RELAIS_CHAT_PORT -j RETURN"$'\n'
elif [ -n "${RELAIS_CHAT_IP:-}${RELAIS_CHAT_PORT:-}" ]; then
  echo "config.env : RELAIS_CHAT_IP ou RELAIS_CHAT_PORT invalide, le relais ne joint pas le chat" >&2
fi
ponts+="$PONT_RELAIS "
# Connexion : oauth2-proxy (pont nommé dans compose.yml) ne joint que Keycloak, par le relais HTTPS du bureau. Posé aussi
# « avant » : après un redémarrage, il ne démarre pas sans Keycloak.
if ip_valide "${RELAIS_LOCAL:-}"; then
  locales+="-A DOCKER-USER -i br-keycloak -o $carte -d $RELAIS_LOCAL -p tcp --dport 443 -j RETURN"$'\n'
else
  echo "config.env : RELAIS_LOCAL invalide, plus personne ne peut se connecter aux apps" >&2
fi
ponts+="br-keycloak "

# Comptes de la VM autres que root : refus de toute connexion qu'ils ouvrent vers un conteneur, sauf
# vers un port publié (DNAT : Traefik). Les paquets sans processus (réponses du noyau) ne sont pas
# concernés (--socket-exists).
comptes() {
  echo "-A DEPLOYER-COMPTES -m conntrack --ctstate ESTABLISHED,RELATED,DNAT -j RETURN"
  for pont in docker0 br-+; do
    echo "-A DEPLOYER-COMPTES -o $pont -m owner --socket-exists ! --uid-owner 0 -j REJECT"
  done
}

regles=$(
  echo "*filter"
  echo ":DOCKER-USER - [0:0]"
  echo ":DEPLOYER-HOTE - [0:0]"
  echo ":DEPLOYER-DEMONS - [0:0]"
  echo ":DEPLOYER-COMPTES - [0:0]"
  echo "-A DEPLOYER-HOTE -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN"
  echo "-A DEPLOYER-HOTE -i docker0 -j DROP"
  echo "-A DEPLOYER-HOTE -i br-+ -j DROP"
  comptes
  echo "-A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN"
  printf '%s' "$locales"
  for reseau in $interdits; do
    echo "-A DOCKER-USER -o $carte -d $reseau -j DROP"
  done
  # Apps à exception : Internet fermé, sauf leurs lignes « internet » (après les interdits : une
  # telle ligne ne rouvre jamais le réseau local).
  printf '%s' "$sorties"
  for pont in $ponts; do
    echo "-A DOCKER-USER -i $pont -o $carte -j DROP"
  done
  echo "-A DOCKER-USER -j RETURN"
  for m in "${demons[@]}"; do
    for dns in $routeur; do
      echo "-A DEPLOYER-DEMONS $m -d $dns -p udp --dport 53 -j RETURN"
      echo "-A DEPLOYER-DEMONS $m -d $dns -p tcp --dport 53 -j RETURN"
    done
    for reseau in $interdits; do
      echo "-A DEPLOYER-DEMONS $m -o $carte -d $reseau -j REJECT"
    done
  done
  echo "COMMIT"
  # Seuls les conteneurs passent par PREROUTING pour joindre le DNS du routeur (l'hôte passe par OUTPUT).
  echo "*nat"
  echo ":DEPLOYER-DNS - [0:0]"
  echo ":DEPLOYER-DNS-DEMONS - [0:0]"
  for dns in $routeur; do
    echo "-A DEPLOYER-DNS -d $dns -p udp --dport 53 -j DNAT --to-destination $DNS_PUBLIC"
    echo "-A DEPLOYER-DNS -d $dns -p tcp --dport 53 -j DNAT --to-destination $DNS_PUBLIC"
  done
  # Les noms demandés par une app le sont par dockerd, depuis la VM : redirigés aussi. Le DNS interne du bureau donnerait à
  # Keycloak son adresse locale (README, « Au bureau, sans Internet »), fermée aux apps.
  for m in "${demons[@]}"; do echo "-A DEPLOYER-DNS-DEMONS $m -j DEPLOYER-DNS"; done
  echo "COMMIT"
)
# IPv6 : le réseau du bureau n'a que des adresses locales (fe80::, fc00::), joignables par la VM.
regles6=$(
  echo "*filter"
  echo ":DEPLOYER-HOTE - [0:0]"
  echo ":DEPLOYER-DEMONS - [0:0]"
  echo ":DEPLOYER-COMPTES - [0:0]"
  # Les ponts des conteneurs ont une adresse fe80:: : la VM ne doit pas y répondre non plus.
  echo "-A DEPLOYER-HOTE -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN"
  echo "-A DEPLOYER-HOTE -i docker0 -j DROP"
  echo "-A DEPLOYER-HOTE -i br-+ -j DROP"
  comptes
  for m in "${demons[@]}"; do
    echo "-A DEPLOYER-DEMONS $m -o $carte -d fe80::/10 -j REJECT"
    echo "-A DEPLOYER-DEMONS $m -o $carte -d fc00::/7 -j REJECT"
  done
  echo "COMMIT"
)
iptables-restore -w -n <<<"$regles"
ip6tables-restore -w -n <<<"$regles6"
# Branchements posés une seule fois : iptables-restore -n ne vide que les chaînes déclarées. Le saut
# vers DOCKER-USER, que Docker pose aussi : les interdits tiennent même s'il cessait de le poser
# (pare-feu nftables d'une version future).
iptables -w -C FORWARD -j DOCKER-USER 2>/dev/null || iptables -w -I FORWARD -j DOCKER-USER
iptables -w -C INPUT -j DEPLOYER-HOTE 2>/dev/null || iptables -w -I INPUT -j DEPLOYER-HOTE
ip6tables -w -C INPUT -j DEPLOYER-HOTE 2>/dev/null || ip6tables -w -I INPUT -j DEPLOYER-HOTE
iptables -w -C OUTPUT -j DEPLOYER-DEMONS 2>/dev/null || iptables -w -I OUTPUT -j DEPLOYER-DEMONS
ip6tables -w -C OUTPUT -j DEPLOYER-DEMONS 2>/dev/null || ip6tables -w -I OUTPUT -j DEPLOYER-DEMONS
iptables -w -C OUTPUT -j DEPLOYER-COMPTES 2>/dev/null || iptables -w -I OUTPUT -j DEPLOYER-COMPTES
ip6tables -w -C OUTPUT -j DEPLOYER-COMPTES 2>/dev/null || ip6tables -w -I OUTPUT -j DEPLOYER-COMPTES
iptables -w -t nat -C PREROUTING -j DEPLOYER-DNS 2>/dev/null || iptables -w -t nat -I PREROUTING -j DEPLOYER-DNS
iptables -w -t nat -C OUTPUT -j DEPLOYER-DNS-DEMONS 2>/dev/null || iptables -w -t nat -I OUTPUT -j DEPLOYER-DNS-DEMONS
