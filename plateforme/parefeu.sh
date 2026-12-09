#!/bin/bash
# Pare-feu des conteneurs (apps, bases, constructions d'images, plateforme), appliqué au démarrage
# de Docker et à chaque synchro :
# - aucun accès aux réseaux privés (réseau du bureau, VPN…) ni à l'adresse publique du bureau
#   (IP_ENTREPRISE : la box du bureau y répond comme sur le réseau local) ;
# - aucun accès à la VM elle-même (SSH…) ;
# - DNS : le routeur du bureau est remplacé par un résolveur public, sans que l'app le voie ;
# - exceptions par app : /srv/deployer/parefeu-exceptions, « app ip port » (TCP) par ligne.
# Tout est remplacé d'un seul coup (iptables-restore) : aucun instant sans règles.
set -eu
RACINE=$(cd "$(dirname "$0")/.." && pwd)
. "$RACINE/plateforme/config.env" # IP_ENTREPRISE
DNS_PUBLIC=1.1.1.1

regles=$(
  echo "*filter"
  echo ":DOCKER-USER - [0:0]"
  echo ":DEPLOYER-HOTE - [0:0]"
  echo "-A DEPLOYER-HOTE -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN"
  echo "-A DEPLOYER-HOTE -i docker0 -j DROP"
  echo "-A DEPLOYER-HOTE -i br-+ -j DROP"
  echo "-A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN"
  grep -vE '^[[:space:]]*(#|$)' "$RACINE/parefeu-exceptions" 2>/dev/null | while read -r app ip port; do
    if ! [[ "$app" =~ ^[a-z0-9][a-z0-9-]*$ && "$ip" =~ ^[0-9.]+(/[0-9]+)?$ && "$port" =~ ^[0-9]+$ ]]; then
      echo "parefeu-exceptions : ligne ignorée (attendu « app ip port ») : $app $ip $port" >&2
      continue
    fi
    # Le réseau de l'app est un pont br-<12 premiers caractères de son identifiant Docker>.
    id=$(docker network inspect -f '{{.Id}}' "app-$app" 2>/dev/null) || continue # app pas encore lancée
    echo "-A DOCKER-USER -i br-${id:0:12} -o ens18 -d $ip -p tcp --dport $port -j RETURN"
  done
  for reseau in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 $IP_ENTREPRISE; do
    echo "-A DOCKER-USER -o ens18 -d $reseau -j DROP"
  done
  echo "-A DOCKER-USER -j RETURN"
  echo "COMMIT"
  # Seuls les conteneurs passent par PREROUTING pour joindre le DNS du routeur (l'hôte passe par OUTPUT).
  echo "*nat"
  echo ":DEPLOYER-DNS - [0:0]"
  for dns in $(awk '/^nameserver/ {print $2}' /etc/resolv.conf); do
    echo "-A DEPLOYER-DNS -d $dns -p udp --dport 53 -j DNAT --to-destination $DNS_PUBLIC"
    echo "-A DEPLOYER-DNS -d $dns -p tcp --dport 53 -j DNAT --to-destination $DNS_PUBLIC"
  done
  echo "COMMIT"
)
iptables-restore -w -n <<<"$regles"
# Branchements posés une seule fois : iptables-restore -n ne vide que les chaînes déclarées.
iptables -w -C INPUT -j DEPLOYER-HOTE 2>/dev/null || iptables -w -I INPUT -j DEPLOYER-HOTE
iptables -w -t nat -C PREROUTING -j DEPLOYER-DNS 2>/dev/null || iptables -w -t nat -I PREROUTING -j DEPLOYER-DNS
