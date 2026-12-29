#!/bin/bash
# Installe (ou réinstalle) la plateforme sur la VM, en root, depuis /srv/deployer.
# Idempotent : on peut le relancer après chaque mise à jour du dépôt.
set -euo pipefail
RACINE=/srv/deployer

install -d -m 700 /etc/deployer/secrets /etc/deployer/secrets/apps # apps/ : secrets des apps, à part de ceux de la plateforme
install -d -m 755 /var/lib/deployer/traefik /var/lib/deployer/etat /var/lib/deployer/forcages /var/lib/deployer/relais-chat
install -d -m 700 /srv/apps # données des apps : root seulement (synchro.sh le maintient)
install -d -m 700 /var/lib/deployer/sources # code cloné des apps pendant leur construction : root seulement aussi
install -d -m 700 -o 65534 -g 65534 /var/lib/deployer/demandes # le tableau (utilisateur 65534) y dépose ses demandes
install -d -m 700 -o 65534 -g 65534 /var/lib/deployer/certs # acme.json de Traefik (utilisateur 65534)
[ -f "$RACINE/parefeu-exceptions" ] || printf '# « app ip port » par ligne : destination du réseau local ouverte à cette app\n' >"$RACINE/parefeu-exceptions"
# Pare-feu posé avant que Docker relance les conteneurs (redémarrage de la VM), puis complété par
# deployer-parefeu.service une fois Docker prêt. Un échec n'empêche pas Docker de démarrer.
install -d /etc/systemd/system/docker.service.d
printf '[Service]\nExecStartPre=-%s/plateforme/parefeu.sh avant\n' "$RACINE" >/etc/systemd/system/docker.service.d/deployer-parefeu.conf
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
# Une étape bloquée (construction sans fin…) ne garde pas le verrou pour toujours.
TimeoutStartSec=1h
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

cat >/etc/systemd/system/deployer-etat.service <<EOF
[Unit]
Description=Écrit l'état des apps pour le tableau de bord
After=docker.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I $RACINE/plateforme/etat.py
EOF

# Contrôle du pare-feu des conteneurs chaque jour et après chaque démarrage (mises à jour de Docker
# comprises) ; un échec est annoncé dans le chat. « $$ » : un « $ » pour le shell, pas pour systemd.
cat >/etc/systemd/system/deployer-isolement.service <<EOF
[Unit]
Description=Contrôle du pare-feu des conteneurs (essais/isolement.sh)
After=docker.service deployer-parefeu.service
# Machine neuve : pas avant un premier passage complet, il lui manquerait les conteneurs à joindre.
ConditionPathExists=/var/lib/deployer/synchro-ok

[Service]
Type=oneshot
EnvironmentFile=-/etc/deployer/vm.env
ExecStart=/bin/sh -c 'bash $RACINE/essais/isolement.sh >/var/lib/deployer/isolement.txt 2>&1 || { python3 -I $RACINE/plateforme/alertes.py pare-feu "\$\$(grep -m 3 ÉCHEC /var/lib/deployer/isolement.txt)"; exit 1; }'
EOF
cat >/etc/systemd/system/deployer-isolement.timer <<'EOF'
[Unit]
Description=Contrôle du pare-feu des conteneurs, chaque jour et après chaque démarrage

[Timer]
OnBootSec=10min
OnCalendar=*-*-* 06:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat >/etc/systemd/system/deployer-etat.timer <<'EOF'
[Unit]
Description=État des apps pour le tableau de bord, chaque minute

[Timer]
OnBootSec=1min
OnUnitActiveSec=1min
AccuracySec=5s

[Install]
WantedBy=timers.target
EOF

cat >/etc/systemd/system/deployer-demandes.service <<EOF
[Unit]
Description=Applique tout de suite les demandes du tableau de bord

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I $RACINE/plateforme/demandes.py
EOF

cat >/etc/systemd/system/deployer-demandes.path <<'EOF'
[Unit]
Description=Surveille les demandes du tableau de bord

[Path]
PathExistsGlob=/var/lib/deployer/demandes/*.json

[Install]
WantedBy=multi-user.target
EOF

rm -f /usr/local/sbin/deployer-parefeu.sh # ancienne place du script de pare-feu
systemctl daemon-reload
systemctl enable --now deployer-parefeu.service deployer-synchro.timer deployer-etat.timer deployer-isolement.timer deployer-demandes.path >/dev/null 2>&1
systemctl restart deployer-parefeu.service
echo "plateforme installée"

# Apps sorties sur leur propre VM (vm.py) : ces réglages et les secrets de la plateforme y sont remis aussi. Pas pendant
# une sortie (« etape ») : si elle échouait au même moment, l'app se retrouverait aux deux endroits.
for marque in $(grep -ls '"en_service": true' /var/lib/deployer/vms/*.json | xargs -r grep -l '"etape": null'); do
  python3 -I "$RACINE/plateforme/vm.py" sortir "$(basename "$marque" .json)" || echo "$marque : VM pas remise à niveau, relancer ce script" >&2
done
