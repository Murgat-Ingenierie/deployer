#!/bin/bash
# Les conteneurs ne joignent pas les réseaux privés (LAN, VPN…) par ens18, sauf
# les réponses aux connexions entrantes, le DNS de l'hôte et les exceptions de
# /srv/deployer/parefeu-exceptions (« ip port » par ligne, par exemple Keycloak).
set -eu
iptables -N DOCKER-USER 2>/dev/null || true
iptables -F DOCKER-USER
iptables -A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
for dns in $(awk '/^nameserver/ {print $2}' /etc/resolv.conf); do
  iptables -A DOCKER-USER -o ens18 -d "$dns" -p udp --dport 53 -j RETURN
  iptables -A DOCKER-USER -o ens18 -d "$dns" -p tcp --dport 53 -j RETURN
done
grep -vE '^[[:space:]]*(#|$)' /srv/deployer/parefeu-exceptions 2>/dev/null | while read -r ip port; do
  iptables -A DOCKER-USER -o ens18 -d "$ip" -p tcp --dport "$port" -j RETURN
done
for reseau in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do
  iptables -A DOCKER-USER -o ens18 -d "$reseau" -j DROP
done
iptables -A DOCKER-USER -j RETURN
