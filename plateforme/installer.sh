#!/bin/bash
# Installe (ou réinstalle) la plateforme sur la VM, en root, depuis /srv/deployer.
# Idempotent : on peut le relancer après chaque mise à jour du dépôt.
set -euo pipefail
RACINE=/srv/deployer

install -d -m 700 /etc/deployer/secrets
install -d -m 755 /var/lib/deployer/traefik /srv/apps
install -d -m 700 -o 65534 -g 65534 /var/lib/deployer/certs # acme.json de Traefik (utilisateur 65534)
[ -f "$RACINE/parefeu-exceptions" ] || printf '# « ip port » par ligne, par exemple Keycloak\n' >"$RACINE/parefeu-exceptions"
chmod 755 "$RACINE/plateforme/synchro.sh" "$RACINE/plateforme/parefeu.sh"

cat >/etc/systemd/system/deployer-parefeu.service <<EOF
[Unit]
Description=Bloque l'accès des conteneurs aux réseaux privés
After=docker.service
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$RACINE/plateforme/parefeu.sh

[Install]
WantedBy=docker.service multi-user.target
EOF

cat >/etc/systemd/system/deployer-synchro.service <<EOF
[Unit]
Description=Publie les apps du catalogue
After=docker.service deployer-parefeu.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$RACINE/plateforme/synchro.sh
EOF

cat >/etc/systemd/system/deployer-synchro.timer <<'EOF'
[Unit]
Description=Publie les apps du catalogue toutes les 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
EOF

rm -f /usr/local/sbin/deployer-parefeu.sh # ancienne place du script de pare-feu
systemctl daemon-reload
systemctl enable --now deployer-parefeu.service deployer-synchro.timer >/dev/null 2>&1
systemctl restart deployer-parefeu.service
echo "plateforme installée"
