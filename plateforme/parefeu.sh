#!/bin/bash
# Pare-feu des conteneurs (apps, bases, constructions d'images, plateforme), appliqué au démarrage
# de Docker et à chaque synchro :
# - aucun accès aux réseaux privés (réseau du bureau, VPN…) ni à l'adresse publique du bureau
#   (IP_ENTREPRISE : la box du bureau y répond comme sur le réseau local) ;
# - aucun accès à la VM elle-même (SSH…) ;
# - DNS : le routeur du bureau est remplacé par un résolveur public, sans que l'app le voie ;
# - mêmes interdits pour dockerd et containerd, qui téléchargent depuis la VM elle-même ce qu'un
#   Dockerfile demande (ADD <url>, FROM, dépôt git) : seul le DNS du routeur leur reste ouvert, et un
#   refus immédiat (REJECT) fait échouer la construction aussitôt plutôt qu'au bout de 2 minutes ;
# - exceptions par app : /srv/deployer/parefeu-exceptions, « app ip port » (TCP) par ligne.
# Tout est remplacé d'un seul coup (iptables-restore) : aucun instant sans règles.
set -eu
RACINE=$(cd "$(dirname "$0")/.." && pwd)
. "$RACINE/plateforme/config.env" # IP_ENTREPRISE
DNS_PUBLIC=1.1.1.1
interdits="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 $IP_ENTREPRISE"
routeur=$(awk '/^nameserver/ {print $2}' /etc/resolv.conf)
# Le chemin d'un cgroup est résolu au chargement de la règle : rechargée à chaque passage, la
# règle suit un redémarrage de Docker (ce service est aussi relancé avec lui).
demons="system.slice/docker.service system.slice/containerd.service"

regles=$(
  echo "*filter"
  echo ":DOCKER-USER - [0:0]"
  echo ":DEPLOYER-HOTE - [0:0]"
  echo ":DEPLOYER-DEMONS - [0:0]"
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
  for reseau in $interdits; do
    echo "-A DOCKER-USER -o ens18 -d $reseau -j DROP"
  done
  echo "-A DOCKER-USER -j RETURN"
  for cg in $demons; do
    for dns in $routeur; do
      echo "-A DEPLOYER-DEMONS -m cgroup --path $cg -d $dns -p udp --dport 53 -j RETURN"
      echo "-A DEPLOYER-DEMONS -m cgroup --path $cg -d $dns -p tcp --dport 53 -j RETURN"
    done
    for reseau in $interdits; do
      echo "-A DEPLOYER-DEMONS -m cgroup --path $cg -o ens18 -d $reseau -j REJECT"
    done
  done
  echo "COMMIT"
  # Seuls les conteneurs passent par PREROUTING pour joindre le DNS du routeur (l'hôte passe par OUTPUT).
  echo "*nat"
  echo ":DEPLOYER-DNS - [0:0]"
  for dns in $routeur; do
    echo "-A DEPLOYER-DNS -d $dns -p udp --dport 53 -j DNAT --to-destination $DNS_PUBLIC"
    echo "-A DEPLOYER-DNS -d $dns -p tcp --dport 53 -j DNAT --to-destination $DNS_PUBLIC"
  done
  echo "COMMIT"
)
# IPv6 : le réseau du bureau n'a que des adresses locales (fe80::, fc00::), joignables par la VM.
regles6=$(
  echo "*filter"
  echo ":DEPLOYER-DEMONS - [0:0]"
  for cg in $demons; do
    echo "-A DEPLOYER-DEMONS -m cgroup --path $cg -o ens18 -d fe80::/10 -j REJECT"
    echo "-A DEPLOYER-DEMONS -m cgroup --path $cg -o ens18 -d fc00::/7 -j REJECT"
  done
  echo "COMMIT"
)
iptables-restore -w -n <<<"$regles"
ip6tables-restore -w -n <<<"$regles6"
# Branchements posés une seule fois : iptables-restore -n ne vide que les chaînes déclarées.
iptables -w -C INPUT -j DEPLOYER-HOTE 2>/dev/null || iptables -w -I INPUT -j DEPLOYER-HOTE
iptables -w -C OUTPUT -j DEPLOYER-DEMONS 2>/dev/null || iptables -w -I OUTPUT -j DEPLOYER-DEMONS
ip6tables -w -C OUTPUT -j DEPLOYER-DEMONS 2>/dev/null || ip6tables -w -I OUTPUT -j DEPLOYER-DEMONS
iptables -w -t nat -C PREROUTING -j DEPLOYER-DNS 2>/dev/null || iptables -w -t nat -I PREROUTING -j DEPLOYER-DNS
