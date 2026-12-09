#!/usr/bin/env python3
# Contrôle de plateforme/base.py sans serveur : variables données aux apps, et filtres d'import sur des
# lignes d'export typiques (mysqldump --all-databases, pg_dump) : python3 -I essais/controle_bases.py
import gzip, importlib.util, os, tempfile
spec = importlib.util.spec_from_file_location("base", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plateforme", "base.py"))
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
def passer(filtre, lignes):
    return [l for l in (filtre(x) for x in lignes) if l is not None]
def fichier(lignes):
    f = tempfile.NamedTemporaryFile(delete=False, suffix=".sql.gz")
    with gzip.open(f.name, "wb") as g:
        g.writelines(lignes)
    return f.name
tout = [b"/*!40000 DROP DATABASE IF EXISTS `mysql`*/;\n", b"CREATE DATABASE /*!32312 IF NOT EXISTS*/ `mysql`;\n", b"USE `mysql`;\n",
        b"DROP TABLE IF EXISTS `global_priv`;\n", b"INSERT INTO `global_priv` VALUES ('localhost','root','{}');\n",
        b"/*!40000 DROP DATABASE IF EXISTS `nemo`*/;\n",
        b"CREATE DATABASE /*!32312 IF NOT EXISTS*/ `nemo` /*!40100 DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci */;\n",
        b"USE `nemo`;\n", b"/*!50013 DEFINER=`vieux`@`%` SQL SECURITY DEFINER */\n", b"INSERT INTO `t` VALUES ('DEFINER=`x`@`y` utf8mb4_0900_ai_ci');\n",
        b"CREATE DATABASE /*!32312 IF NOT EXISTS*/ `aquastock`;\n", b"USE `aquastock`;\n", b"CREATE TABLE s (id int);\n",
        b"/*!40000 DROP DATABASE IF EXISTS `sys`*/;\n", b"USE `sys`;\n", b"CREATE VIEW x AS SELECT 1;\n"]
sortie = passer(b.filtre_mysql(fichier(tout), "mariadb"), tout)
assert not any(b"`mysql`" in l or b"`sys`" in l or b"global_priv" in l or b"VIEW x" in l for l in sortie), sortie
assert sortie[:2] == [b"/*!40000 DROP DATABASE IF EXISTS `nemo`*/;\n",
                      b"CREATE DATABASE /*!32312 IF NOT EXISTS*/ `nemo` /*!40100 DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci */;\n"], sortie[:2]
assert b"USE `nemo`;\n" in sortie and b"USE `aquastock`;\n" in sortie and b"CREATE TABLE s (id int);\n" in sortie
assert b"/*!50013  SQL SECURITY DEFINER */\n" in sortie
assert b"INSERT INTO `t` VALUES ('DEFINER=`x`@`y` utf8mb4_0900_ai_ci');\n" in sortie  # données intactes
seule = [b"/*!40000 DROP DATABASE IF EXISTS `registre`*/;\n", b"CREATE DATABASE IF NOT EXISTS `registre`;\n", b"USE `registre`;\n",
         b"CREATE TABLE r (id int);\n", b"INSERT INTO r VALUES (1);\n"]
assert passer(b.filtre_mysql(fichier(seule), "mysql"), seule) == [b"CREATE TABLE r (id int);\n", b"INSERT INTO r VALUES (1);\n"]
sans_use = [b"CREATE TABLE r (id int) COLLATE=utf8mb4_0900_ai_ci;\n"]
assert passer(b.filtre_mysql(fichier(sans_use), "mysql"), sans_use) == sans_use
pg = [b"CREATE ROLE vieux;\n", b"ALTER ROLE app WITH SUPERUSER PASSWORD 'x';\n", b"SET SESSION AUTHORIZATION 'vieux';\n",
      b"CREATE TABLE public.lot (id integer, note text);\n", b"ALTER TABLE public.lot OWNER TO vieux;\n",
      b"COPY public.lot (id, note) FROM stdin;\n", b"1\tGRANT ALL ON lot TO tous\n", b"2\tALTER TABLE x OWNER TO y\n", b"\\.\n",
      b"GRANT ALL ON SCHEMA public TO vieux;\n", b"REVOKE ALL ON SCHEMA public FROM PUBLIC;\n",
      b"ALTER DEFAULT PRIVILEGES FOR ROLE vieux GRANT ALL ON TABLES TO vieux;\n", b"SELECT 1;\n"]
assert passer(b.filtre_postgres(), pg) == [b"CREATE TABLE public.lot (id integer, note text);\n", b"COPY public.lot (id, note) FROM stdin;\n",
                                           b"1\tGRANT ALL ON lot TO tous\n", b"2\tALTER TABLE x OWNER TO y\n", b"\\.\n", b"SELECT 1;\n"]
v = b.variables("suivi-conges", ["mariadb", "postgres", "redis"], "M")
assert v["DB_HOST"] == "mariadb" and v["DATABASE_URL"] == "mysql://root:M@mariadb:3306/suivi_conges", v
assert v["PGHOST"] == "postgres" and v["PGUSER"] == "app" and v["MYSQL_HOST"] == "mariadb" and v["REDIS_URL"] == "redis://:M@redis:6379/0"
v = b.variables("nemo", ["mongodb"], "M")
assert v["DATABASE_URL"] == v["MONGODB_URI"] == "mongodb://root:M@mongodb:27017/nemo?authSource=admin" and "DB_HOST" not in v
# Détection du SGBD et des fichiers de base fournis par un projet.
spec = importlib.util.spec_from_file_location("detecter_base", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plateforme", "detecter_base.py"))
d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
projet = tempfile.mkdtemp()
for chemin, texte in {"docker-compose.yml": "services:\n  db:\n    image: postgres:16\n    volumes:\n      - ./db/init:/docker-entrypoint-initdb.d:ro\n",
                      "package.json": '{"dependencies": {"pg": "^8.11.0"}}', "db/init/01-schema.sql": "CREATE TABLE a (id int);",
                      "migrations/001.sql": "--", "start.sh": "psql -f /app/sql/ref.sql\n", "sql/ref.sql": "--",
                      "node_modules/mysql2/index.js": "require('mysql2')"}.items():
    os.makedirs(os.path.dirname(os.path.join(projet, chemin)), exist_ok=True)
    open(os.path.join(projet, chemin), "w").write(texte)
texte = d.detecter(projet)
assert "- postgres : " in texte and "mysql" not in texte, texte  # node_modules ignoré
assert "db/init/01-schema.sql (1 Ko) : monté dans docker-entrypoint-initdb.d" in texte, texte
assert "migrations/001.sql (1 Ko) : migration" in texte and "sql/ref.sql (1 Ko) : chargé par start.sh" in texte, texte

# poser_sqlite : base posée, ancienne gardée ; jamais hors des données, même par un lien symbolique.
donnees, ailleurs = tempfile.mkdtemp(), tempfile.mkdtemp()
base_sqlite = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
base_sqlite.write(b"SQLite format 3\x00" + b"\x00" * 100); base_sqlite.close()
assert b.poser_sqlite(donnees, "sous/app.db", base_sqlite.name) == "app.db posé"
assert b.poser_sqlite(donnees, "sous/app.db", base_sqlite.name).startswith("app.db remplacé")
assert sorted(os.listdir(f"{donnees}/sous")) == ["app.db", "app.db.avant-import"], os.listdir(f"{donnees}/sous")
os.symlink(ailleurs, f"{donnees}/lien")
for relatif in ("lien/app.db", "../app.db", "/tmp/app.db", "sous/../../app.db"):
    try:
        b.poser_sqlite(donnees, relatif, base_sqlite.name)
        raise AssertionError(f"{relatif} accepté")
    except (RuntimeError, OSError):
        pass
os.remove(f"{donnees}/sous/app.db"); os.symlink(f"{ailleurs}/vise", f"{donnees}/sous/app.db")  # lien à la place de la base
b.poser_sqlite(donnees, "sous/app.db", base_sqlite.name)
assert not os.path.islink(f"{donnees}/sous/app.db") and os.path.islink(f"{donnees}/sous/app.db.avant-import")
assert os.listdir(ailleurs) == [], "écrit à travers un lien symbolique"
print("bases : auto-contrôle OK")
