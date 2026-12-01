#!/bin/sh
# Lance la base puis l'app, dans le même conteneur.
mkdir -p /var/lib/mysql /run/mysqld
mariadb-install-db --user=root --datadir=/var/lib/mysql >/dev/null
mariadbd --user=root --datadir=/var/lib/mysql &
sleep 5
mariadb -uroot -e "CREATE DATABASE IF NOT EXISTS registre; CREATE USER IF NOT EXISTS 'registre'@'%' IDENTIFIED BY 'registre'; GRANT ALL ON registre.* TO 'registre'@'%';"
exec python3 app.py
