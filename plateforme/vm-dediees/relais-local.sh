# Relais HTTPS du bureau, sur le nœud « app » : mêmes adresses et mêmes règles que le VPS, sans passer par Internet, pour les
# postes que le DNS interne y envoie et pour la connexion des apps (README, « Au bureau, sans Internet »). À lancer une fois,
# depuis le dépôt :
#   cat plateforme/config.env plateforme/vm-dediees/relais-local.sh | ssh root@172.16.1.186 bash
# Rejouable. Rien n'est rechargé si Apache refuse ses réglages ; ceux d'avant sont dans /root/sauvegardes.
set -euo pipefail

# 1. Certificats : copiés chaque jour du VPS, qui les renouvelle, par une clé ssh qui ne sait que les lire.
cle=/root/.ssh/deployer-certs
[ -f "$cle" ] || ssh-keygen -q -t ed25519 -N '' -C 'deployer-certs, relais HTTPS du bureau' -f "$cle"
{
  printf '#!/bin/bash\nnoms="%s %s"\n' "$DOMAINE_DIRECT" "$DOMAINE_INTERNE"
  cat <<'EOF'
# Certificats du relais HTTPS du bureau (Apache, apps-locales.conf), copiés du VPS. Toute erreur s'affiche : cron l'envoie à
# root. Écrit par plateforme/vm-dediees/relais-local.sh (dépôt deployer).
set -euo pipefail
umask 077
cd "$(mktemp -d)"
trap 'rm -rf "$PWD"' EXIT
refus() { echo "relais HTTPS du bureau : $1" >&2; exit 1; }
# Le VPS donne, pour chaque nom, la clé puis le certificat. -n : sinon, ssh avalerait la suite de relais-local.sh, qui arrive
# aussi par l'entrée standard.
ssh -nT -i /root/.ssh/deployer-certs -o BatchMode=yes -o ConnectTimeout=20 -o StrictHostKeyChecking=accept-new ubuntu@10.200.0.1 |
  awk '/BEGIN .*PRIVATE KEY/ {n++} n {print > (n ".pem")}' || refus "le VPS n'a pas donné ses certificats, ceux d'avant restent"
n=0
for nom in $noms; do
  n=$((n + 1))
  openssl x509 -in $n.pem -noout -checkhost "x.$nom" 2>/dev/null | grep -q "does match" || refus "reçu autre chose que le certificat *.$nom"
  [ "$(openssl x509 -in $n.pem -noout -pubkey)" = "$(openssl pkey -in $n.pem -pubout)" ] || refus "certificat *.$nom sans sa clé"
  mv $n.pem "$nom.pem"
done
install -d /etc/deployer-certs
if ! diff -rq . /etc/deployer-certs >/dev/null; then
  for nom in $noms; do install -m 600 "$nom.pem" /etc/deployer-certs/; done
  [ ! -e /etc/apache2/sites-enabled/apps-locales.conf ] || systemctl reload apache2
fi
for nom in $noms; do
  openssl x509 -in "$nom.pem" -noout -checkend 864000 >/dev/null || refus "le certificat *.$nom expire dans moins de 10 jours : le VPS ne le renouvelle plus"
done
EOF
} >/etc/cron.daily/deployer-certs
chmod 755 /etc/cron.daily/deployer-certs
if ! /etc/cron.daily/deployer-certs; then
  echo "Si le VPS a refusé la clé (première fois) : ajouter cette ligne à /home/ubuntu/.ssh/authorized_keys, là-bas, puis relancer." >&2
  lire=""
  for nom in "$DOMAINE_DIRECT" "$DOMAINE_INTERNE"; do lire+=" /etc/letsencrypt/live/$nom/privkey.pem /etc/letsencrypt/live/$nom/fullchain.pem"; done
  echo "restrict,from=\"10.200.0.4\",command=\"sudo cat$lire\" $(cat "$cle.pub")"
  exit 1
fi

# 2. Site : l'ordre compte, « * » convient aussi aux noms en « .apps ».
mkdir -p /root/sauvegardes
tar -C / -czf "/root/sauvegardes/apache2-$(date +%F-%H%M%S).tar.gz" etc/apache2
cat >/etc/apache2/sites-available/apps-locales.conf <<EOF
# Relais HTTPS du bureau : Keycloak et les apps du deployer aux mêmes adresses que par le VPS, sans passer par Internet. Chaque
# demande va au site de ce nœud que le VPS joint par le tunnel. Écrit par plateforme/vm-dediees/relais-local.sh.
SSLProtocol -all +TLSv1.2 +TLSv1.3
# Adresse tapée sans https : même renvoi que sur le VPS. Lui arrive par le tunnel, sur les sites « *:80 ».
<VirtualHost $RELAIS_LOCAL:80>
    ServerName auth.$DOMAINE_DIRECT
    RewriteEngine on
    RewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [END,R=permanent]
</VirtualHost>
<VirtualHost *:443>
    ServerName auth.$DOMAINE_DIRECT
    SSLEngine on
    SSLCertificateFile /etc/deployer-certs/$DOMAINE_DIRECT.pem
    ProxyPreserveHost On
    ProxyPass / http://127.0.0.1:80/
</VirtualHost>
<VirtualHost *:443>
    ServerName $DOMAINE_INTERNE
    ServerAlias *.$DOMAINE_INTERNE
    SSLEngine on
    SSLCertificateFile /etc/deployer-certs/$DOMAINE_INTERNE.pem
    # Retour de Keycloak d'une app sortie sur sa propre VM : même règle que sur le VPS (vps.sh).
    RewriteEngine on
    RewriteCond %{HTTP_HOST} =auth.$DOMAINE_INTERNE
    RewriteRule ^/vm/([a-z0-9-]+\\.${DOMAINE_DIRECT//./\\.})$ https://\$1/oauth2/callback [END,R=302]
    ProxyPreserveHost On
    ProxyPass / http://127.0.0.1:80/ upgrade=websocket
</VirtualHost>
<VirtualHost *:443>
    ServerName apps-directes.$DOMAINE_DIRECT
    ServerAlias *.$DOMAINE_DIRECT
    SSLEngine on
    SSLCertificateFile /etc/deployer-certs/$DOMAINE_DIRECT.pem
    ProxyPreserveHost On
    ProxyPass / http://127.0.0.1:8088/ upgrade=websocket
</VirtualHost>
EOF
a2ensite -q apps-locales
if ! apache2ctl configtest; then
  a2dissite -q apps-locales
  echo "réglages refusés par Apache : relais du bureau retiré, rien n'a été rechargé" >&2
  exit 1
fi
systemctl reload apache2
echo "relais HTTPS du bureau prêt"
