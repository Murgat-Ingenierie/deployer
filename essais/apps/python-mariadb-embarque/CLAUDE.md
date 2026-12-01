# Registre des bassins

- La base MariaDB tourne dans le même conteneur que l'app : `start.sh` l'installe, la lance et crée
  l'utilisateur `registre` avant de démarrer `app.py`.
- Schéma : table `releve` (créée par `app.py` si elle manque).
- Pour charger des données : `docker exec -i <conteneur> mariadb registre < export.sql`.
