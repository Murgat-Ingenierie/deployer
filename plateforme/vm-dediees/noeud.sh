# Prépare Proxmox pour les VM des apps sorties (plateforme/vm.py), créées sur le nœud PROXMOX_NOEUD (config.env), et leur
# relais. À lancer une fois, depuis le dépôt, sur le nœud « app » : c'est lui que joint le VPS. L'accès à Proxmox va droit à la
# VM commune, sans s'afficher :
#   cat plateforme/config.env plateforme/vm-dediees/noeud.sh | ssh root@172.16.1.186 bash |
#     ssh murgat@172.16.1.213 sudo tar -C /etc/deployer/secrets -x
# Rejouable (le jeton est alors refait). Rien n'est rechargé si Apache refuse ses réglages.
set -euo pipefail
exec 3>&1 1>&2 # sortie : l'accès à Proxmox, et rien d'autre

# 1. Compte de la plateforme : ne crée et ne touche que des VM du groupe « deployer ».
pvesh get /pools/deployer >/dev/null 2>&1 || pveum pool add deployer --comment "Apps du deployer, chacune sur sa VM"
pveum user list --output-format json | grep -q '"deployer@pve"' || pveum user add deployer@pve --comment "Tableau de bord du deployer (plateforme/vm.py)"
droit() { pveum acl modify "$1" --users deployer@pve --roles "$2"; }
droit /pool/deployer PVEVMAdmin
droit /storage/local-lvm PVEDatastoreUser
droit /storage/local PVEAuditor # lire l'image de Debian
droit "/nodes/$PROXMOX_NOEUD" PVEAuditor # place libre
droit /sdn/zones/localnetwork/vmbr0 PVESDNUser # réseau du bureau

# 2. Debian 13, dont part chaque VM ; elle se met à jour à son premier démarrage.
image=debian-13-genericcloud-amd64.qcow2 url=https://cloud.debian.org/images/cloud/trixie/latest stock=/nodes/$PROXMOX_NOEUD/storage/local
contenu=$(pvesh get /storage/local --output-format json | grep -oP '"content":"\K[^"]+')
[[ ",$contenu," == *,import,* ]] || pvesm set local --content "$contenu,import"
presente() { pvesh get "$stock/content" --content import --output-format json | grep -q "\"local:import/$image\""; }
if ! presente; then
  somme=$(curl -fsS "$url/SHA512SUMS" | awk -v i="$image" '$2 == i {print $1}')
  pvesh create "$stock/download-url" --content import --filename "$image" --url "$url/$image" --checksum-algorithm sha512 --checksum "${somme:?}"
  presente || { echo "image de Debian non téléchargée : voir la tâche dans Proxmox" >&2; exit 1; } # pvesh, lui, réussit toujours
fi

# 3. Sauvegarde de chaque nuit, au même endroit que la VM commune.
pvesh get /cluster/backup/deployer-vms >/dev/null 2>&1 || pvesh create /cluster/backup --id deployer-vms --pool deployer --schedule 02:15 \
  --storage preprod-PBS-DEPLOYER --mode snapshot --enabled 1 --notes-template '{{guestname}}' --comment "deployer, apps sur leur propre VM - Important"

# 4. Relais : adresse de la VM de chaque app, relevée dans Proxmox chaque minute. /etc/pve démonté : dernier relevé gardé.
cat >/usr/local/sbin/deployer-vms <<'EOF'
#!/bin/sh
# Apps du deployer sorties sur leur propre VM (groupe « deployer ») : « nom adresse », pour Apache (apps-directes.conf).
[ -f /etc/pve/user.cfg ] || exit 0
for vm in $(awk -F: '$1 == "pool" && $2 == "deployer" {gsub(",", " ", $4); print $4}' /etc/pve/user.cfg); do
  awk -F': ' '/^\[/ {exit} {v[$1] = $2} # « [ » : instantanés
    END {if (match(v["ipconfig0"], /ip=[0-9.]+/)) print v["name"], substr(v["ipconfig0"], RSTART + 3, RLENGTH - 3)}' /etc/pve/nodes/*/qemu-server/"$vm".conf
done >/var/lib/deployer-vms.tmp
mv /var/lib/deployer-vms.tmp /var/lib/deployer-vms.txt
EOF
chmod 755 /usr/local/sbin/deployer-vms
touch /var/lib/deployer-vms.txt # sans ce fichier, Apache ne démarrerait plus
/usr/local/sbin/deployer-vms
echo '* * * * * root /usr/local/sbin/deployer-vms' >/etc/cron.d/deployer-vms

mkdir -p /root/sauvegardes
tar -C / -czf "/root/sauvegardes/apache2-$(date +%F-%H%M%S).tar.gz" etc/apache2
cat >/etc/apache2/sites-available/apps-directes.conf <<EOF
# Apps du deployer sorties sur leur propre VM : relais du VPS vers la VM de chacune (son Traefik, en HTTPS).
# Port à elles seules : le VPS y envoie tout nom en $DOMAINE_DIRECT qu'il ne connaît pas ; sur le port 80, un site
# interne de ce nœud répondrait, ouvert à Internet. Écrit par plateforme/vm-dediees/noeud.sh.
Listen 8088
<VirtualHost *:8088>
    ProxyPreserveHost On
    SSLProxyEngine on
    SSLProxyVerify none
    SSLProxyCheckPeerName off
    SSLProxyCheckPeerCN off
    SSLProxyCheckPeerExpire off

    RewriteEngine on
    RewriteMap vms txt:/var/lib/deployer-vms.txt
    RewriteCond %{HTTP_HOST} ^([a-z0-9-]+)\.${DOMAINE_DIRECT//./\\.}$
    RewriteCond \${vms:%1} ^(.+)$
    RewriteRule ^ - [E=VM_APP:%1]
    RewriteCond %{ENV:VM_APP} ^$
    RewriteRule ^ - [R=404,L]
    RewriteCond %{HTTP:Upgrade} ^websocket$ [NC]
    RewriteRule ^(/.*)$ wss://%{ENV:VM_APP}\$1 [P]
    # Le reste par ProxyPass : RewriteRule refuserait une adresse avec un « ? » encodé (nom de fichier).
    ProxyPassInterpolateEnv On
    ProxyPass / https://\${VM_APP}/ interpolate

    ErrorLog \${APACHE_LOG_DIR}/apps_error.log
    CustomLog \${APACHE_LOG_DIR}/apps_access.log combined
</VirtualHost>
EOF
a2ensite -q apps-directes
if ! apache2ctl configtest; then
  a2dissite -q apps-directes
  echo "réglages refusés par Apache : relais des apps sorties retiré, rien n'a été rechargé" >&2
  exit 1
fi
systemctl reload apache2

# 5. Accès de la VM commune.
umask 077
acces=$(mktemp -d)
trap 'rm -rf "$acces"' EXIT
pveum user token remove deployer@pve tableau >/dev/null 2>&1 || true
jeton=$(pveum user token add deployer@pve tableau --privsep 0 --output-format json | grep -oP '"value":"\K[^"]+')
echo "PROXMOX_JETON=deployer@pve!tableau=$jeton" >"$acces/proxmox.env"
cp /etc/pve/pve-root-ca.pem "$acces/proxmox-ca.pem"
tar -C "$acces" -c proxmox.env proxmox-ca.pem >&3
echo "Proxmox prêt : VM créées sur $PROXMOX_NOEUD, relais ici"
