# Relais public des apps sorties sur leur propre VM (plateforme/vm.py). À lancer une fois, depuis le dépôt :
#   cat plateforme/config.env plateforme/vm-dediees/vps.sh | ssh ubuntu@51.77.222.190 sudo bash
# Rejouable. Rien n'est rechargé si Apache refuse ses réglages ; ceux d'avant sont dans /root/sauvegardes.
set -euo pipefail
cd /etc/apache2/sites-available
sauvegarde=/root/sauvegardes/apache2-$(date +%F-%H%M%S).tar.gz
mkdir -p /root/sauvegardes
tar -C / -czf "$sauvegarde" etc/apache2/sites-available etc/apache2/sites-enabled

certbot certonly -n --keep-until-expiring --cert-name "$DOMAINE_DIRECT" -d "*.$DOMAINE_DIRECT" --authenticator dns-ovh \
  --dns-ovh-credentials /root/.ovh.ini --dns-ovh-propagation-seconds 60 --deploy-hook 'systemctl reload apache2'

# « zz- » : lu en dernier. Apache prend le premier site qui convient : ceux qui ont leur propre fichier gardent leur adresse.
cat >"zz-apps-directes.conf" <<EOF
# Apps du deployer sorties sur leur propre VM : relais vers le nœud app (10.200.0.4). Écrit par plateforme/vm-dediees/vps.sh.
# Dans une macro, que certbot --apache ignore : pour un nouveau site de ce serveur, il choisirait sinon celui-ci, dont le
# « * » convient à tout nom, et y poserait le certificat du nouveau, à la place de celui de toutes ces apps.
<Macro AppsDirectes>
<VirtualHost *:80>
    ServerName apps-directes.$DOMAINE_DIRECT
    ServerAlias *.$DOMAINE_DIRECT
    RewriteEngine on
    RewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [END,R=permanent]
</VirtualHost>
<VirtualHost *:443>
    ServerName apps-directes.$DOMAINE_DIRECT
    ServerAlias *.$DOMAINE_DIRECT

    # 8088 : réservé à ces apps ; sur le port 80, le nœud relaie aussi des sites internes.
    ProxyPreserveHost On
    ProxyPass / http://10.200.0.4:8088/ upgrade=websocket

    ErrorLog \${APACHE_LOG_DIR}/apps_error.log
    CustomLog \${APACHE_LOG_DIR}/apps_access.log combined

    SSLCertificateFile /etc/letsencrypt/live/$DOMAINE_DIRECT/fullchain.pem
    SSLCertificateKeyFile /etc/letsencrypt/live/$DOMAINE_DIRECT/privkey.pem
    Include /etc/letsencrypt/options-ssl-apache.conf
</VirtualHost>
</Macro>
Use AppsDirectes
EOF
a2enmod -q macro
a2ensite -q zz-apps-directes

# Keycloak renvoie chaque app sortie à auth.<zone>/vm/<son adresse> (compose.yml) : la suite se passe chez elle.
site="apps.$DOMAINE_DIRECT.conf"
grep -q '/vm/' "$site" || sed -i "/^ *ProxyPreserveHost On/i\\
    # Retour de Keycloak d'une app sortie sur sa propre VM (deployer, plateforme/vm-dediees/vps.sh).\\
    RewriteEngine on\\
    RewriteCond %{HTTP_HOST} =auth.$DOMAINE_INTERNE\\
    RewriteRule ^/vm/([a-z0-9-]+\\\\.${DOMAINE_DIRECT//./\\\\.})\$ https://\$1/oauth2/callback [END,R=302]\\
" "$site"

if ! grep -q '/vm/' "$site" || ! apache2ctl configtest; then
  rm -f ../sites-enabled/zz-apps-directes.conf
  tar -C / -xzf "$sauvegarde"
  echo "réglages refusés par Apache : ceux d'avant sont remis, rien n'a été rechargé" >&2
  exit 1
fi
systemctl reload apache2
echo "relais public prêt"
