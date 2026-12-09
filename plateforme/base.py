#!/usr/bin/env python3
# Bases de données des apps, déclarées par "base" dans deploy.json : un moteur ou une liste.
# - mariadb, mysql, postgres, mongodb, redis, couchdb : un serveur par moteur, conteneur
#   base-<nom>-<moteur> sur le réseau de l'app (nom d'hôte : le moteur), non root, sans capacité,
#   512 Mo ; données dans /srv/apps/<nom>/base/<moteur> ; mot de passe tiré une fois
#   (/etc/deployer/secrets/apps/<nom>.base). L'app reçoit les variables de connexion usuelles :
#   DATABASE_URL, DB_* (et DB_PASS, DB_USERNAME, DB_DATABASE), MYSQL_* ou PG*, MONGODB_URI,
#   REDIS_URL, COUCHDB_URL… La base porte le nom de l'app (tirets changés en _).
# - sqlite:<chemin dans /data> : un fichier dans les données de l'app.
# La base fournie par le projet ("base_initiale" : schéma, données de départ, export, fichier SQLite du
# dépôt, éventuellement coupé en morceaux .00, .01…) est chargée à la création de la base, puis de
# nouveau chaque fois que "recharger_base" change de valeur ; un fichier envoyé depuis le tableau
# (« Charger une base ») est importé dans le moteur choisi.
#
#   base.py lancer <nom> [<base>…]                serveurs prêts, les autres retirés ; variables sur la sortie (root, synchro.sh)
#   base.py garder <nom> <dossier du dépôt>       garde les fichiers de "base_initiale" (root, synchro.sh, à la construction)
#   base.py essai <préfixe> <réseau> <dossier de l'app> <dossier de données>   serveurs jetables pour verifier.sh
#   base.py importer <nom> <moteur> <fichier> <nom d'origine>   (root, lancé par demandes.py)
import contextlib, glob, gzip, json, os, re, secrets as aleas, shutil, subprocess, sys, tempfile, time

MOTEURS = {  # image, port, utilisateur de l'image, données, dossiers inscriptibles (tmpfs)
    "mariadb": ("mariadb:11.8.10", 3306, 999, "/var/lib/mysql", ["/run/mysqld", "/tmp"]),
    "mysql": ("mysql:8.4.13", 3306, 999, "/var/lib/mysql", ["/var/run/mysqld", "/tmp"]),
    "postgres": ("postgres:17.12", 5432, 999, "/var/lib/postgresql/data", ["/var/run/postgresql", "/tmp"]),
    "mongodb": ("mongo:8.0.38", 27017, 999, "/data/db", ["/data/configdb", "/tmp"]),
    "redis": ("redis:8.10.3-alpine", 6379, 999, "/data", ["/tmp"]),  # même image que la plateforme
    "couchdb": ("couchdb:3.5.3", 5984, 5984, "/opt/couchdb/data", ["/opt/couchdb/etc/local.d", "/tmp"]),
}
SQL = ("mariadb", "mysql", "postgres")
BASE = re.compile(r"(mariadb|mysql|postgres|mongodb|redis|couchdb|sqlite:(?!.*\.\.)[A-Za-z0-9._/-]{1,100})")
INITIALE = re.compile(r"(?!/)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}")  # chemin d'un fichier de départ dans le dépôt
DONNEES, SECRETS, IMPORTS = "/srv/apps", "/etc/deployer/secrets", "/var/lib/deployer/etat/imports"
DEPARTS = "/var/lib/deployer/bases-initiales"
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def docker(*args, **options):
    return subprocess.run(["docker", *args], capture_output=True, text=True, **options)


def nom_base(nom):
    return re.sub(r"[^a-z0-9_]", "_", nom)


def environnement(moteur, mdp, db):
    return {"mariadb": {"MARIADB_ROOT_PASSWORD": mdp, "MARIADB_DATABASE": db},
            "mysql": {"MYSQL_ROOT_PASSWORD": mdp, "MYSQL_DATABASE": db},
            "postgres": {"POSTGRES_USER": "app", "POSTGRES_PASSWORD": mdp, "POSTGRES_DB": db},
            "mongodb": {"MONGO_INITDB_ROOT_USERNAME": "root", "MONGO_INITDB_ROOT_PASSWORD": mdp, "MONGO_INITDB_DATABASE": db},
            "redis": {}, "couchdb": {"COUCHDB_USER": "admin", "COUCHDB_PASSWORD": mdp}}[moteur]


def commande(moteur, mdp):  # options pour tenir dans 512 Mo
    return {"mysql": ["mysqld", "--performance-schema=OFF"],
            "mongodb": ["mongod", "--wiredTigerCacheSizeGB", "0.25"],
            "redis": ["redis-server", "--requirepass", mdp, "--appendonly", "yes", "--dir", "/data"]}.get(moteur, [])


def test_pret(moteur, conteneur, mdp):
    # Par TCP : le serveur provisoire d'une première initialisation n'écoute que sur sa socket.
    return {"mariadb": ["-e", f"MYSQL_PWD={mdp}", conteneur, "mariadb", "-h", "127.0.0.1", "-uroot", "-e", "SELECT 1"],
            "mysql": ["-e", f"MYSQL_PWD={mdp}", conteneur, "mysql", "-h", "127.0.0.1", "-uroot", "-e", "SELECT 1"],
            "postgres": [conteneur, "pg_isready", "-h", "127.0.0.1", "-U", "app"],
            "mongodb": [conteneur, "mongosh", "--quiet", "--host", "127.0.0.1", "-u", "root", "-p", mdp,
                        "--authenticationDatabase", "admin", "--eval", "db.adminCommand('ping').ok"],
            "redis": ["-e", f"REDISCLI_AUTH={mdp}", conteneur, "redis-cli", "-h", "127.0.0.1", "ping"],
            "couchdb": [conteneur, "curl", "-sf", f"http://admin:{mdp}@127.0.0.1:5984/_up"]}[moteur]


def variables(nom, moteurs, mdp):
    db, v = nom_base(nom), {}
    for sql in (m for m in moteurs if m in SQL):  # DB_* et DATABASE_URL : le premier moteur SQL de la liste
        port, user = MOTEURS[sql][1], "app" if sql == "postgres" else "root"
        schema = "postgresql" if sql == "postgres" else "mysql"
        if "DB_HOST" not in v:
            v.update(DATABASE_URL=f"{schema}://{user}:{mdp}@{sql}:{port}/{db}", DB_HOST=sql, DB_PORT=str(port), DB_NAME=db,
                     DB_DATABASE=db, DB_USER=user, DB_USERNAME=user, DB_PASSWORD=mdp, DB_PASS=mdp)
        if sql == "postgres":
            v.update(PGHOST=sql, PGPORT=str(port), PGUSER=user, PGPASSWORD=mdp, PGDATABASE=db)
        else:
            v.update(MYSQL_HOST=sql, MYSQL_PORT=str(port), MYSQL_USER=user, MYSQL_PASSWORD=mdp, MYSQL_DATABASE=db)
    if "mongodb" in moteurs:
        url = f"mongodb://root:{mdp}@mongodb:27017/{db}?authSource=admin"
        v.update(MONGODB_URI=url, MONGODB_URL=url, MONGO_URL=url)
        v.setdefault("DATABASE_URL", url)
    if "redis" in moteurs:
        v.update(REDIS_URL=f"redis://:{mdp}@redis:6379/0", REDIS_HOST="redis", REDIS_PORT="6379", REDIS_PASSWORD=mdp)
    if "couchdb" in moteurs:
        v.update(COUCHDB_URL=f"http://admin:{mdp}@couchdb:5984", COUCHDB_USER="admin", COUCHDB_PASSWORD=mdp)
    return v


def demarrer(conteneur, moteur, reseau, mdp, db, volume=None, etiquettes=()):
    image, _, uid, donnees, tmpfs = MOTEURS[moteur]
    if moteur == "mongodb" and "avx" not in open("/proc/cpuinfo").read().split():
        raise RuntimeError("MongoDB demande un processeur avec AVX, que ce serveur n'expose pas : dans l'hyperviseur, "
                           "régler le type de processeur de la VM sur « host », puis la redémarrer")
    args = ["run", "-d", "--name", conteneur, "--network", reseau, "--network-alias", moteur, "--user", f"{uid}:{uid}",
            "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", "512m", "--cpus", "1", "--pids-limit", "256"]
    if volume:
        args += ["--restart", "unless-stopped", "-v", f"{volume}:{donnees}"]
    else:  # essai : volume anonyme sur disque (un registre de 250 Mo remplit 450 Mo), retiré avec le conteneur (rm -v)
        args += ["-v", donnees]
    for t in tmpfs:
        args += ["--tmpfs", f"{t}:rw,size=64m,uid={uid},gid={uid}"]
    for cle, valeur in environnement(moteur, mdp, db).items():
        args += ["-e", f"{cle}={valeur}"]
    for e in etiquettes:
        args += ["--label", e]
    r = docker(*args, image, *commande(moteur, mdp))
    if r.returncode:
        raise RuntimeError(f"serveur {moteur} impossible à démarrer : {r.stderr.strip()[-300:]}")


def attendre(conteneur, moteur, mdp, secondes=180):
    fin, arret = time.time() + secondes, ("exited", "restarting", "dead")
    while time.time() < fin and (etat := docker("inspect", "-f", "{{.State.Status}}", conteneur).stdout.strip()) not in arret:
        if docker("exec", *test_pret(moteur, conteneur, mdp)).returncode == 0:
            if moteur == "couchdb":  # bases système d'un nœud seul, sinon CouchDB 3 les réclame sans cesse
                for b in ("_users", "_replicator"):
                    docker("exec", conteneur, "curl", "-s", "-X", "PUT", f"http://admin:{mdp}@127.0.0.1:5984/{b}")
            return
        time.sleep(2)
    journal = docker("logs", "--tail", "5", conteneur)
    cause = "s'est arrêté" if etat in arret else f"ne répond pas après {secondes} s"
    raise RuntimeError(f"le serveur {moteur} {cause} : {(journal.stdout + journal.stderr).strip()[-300:]}")


def mot_de_passe(nom):
    chemin = f"{SECRETS}/apps/{nom}.base"
    if not os.path.exists(chemin):
        with open(chemin, "x", opener=lambda p, f: os.open(p, f, 0o600)) as f:
            json.dump({"root": aleas.token_hex(24)}, f)
    return json.load(open(chemin))["root"]


def lancer(nom, bases):
    moteurs = [b for b in bases if b in MOTEURS]
    for c in docker("ps", "-a", "--filter", f"label=deployer.base={nom}", "--format", '{{.Names}}|{{.Label "deployer.moteur"}}').stdout.split():
        conteneur, moteur = c.split("|")
        if moteur not in moteurs:  # moteur retiré de deploy.json : serveur arrêté, données gardées
            docker("rm", "-f", conteneur)
    departs, donnees = fichiers_de_depart(nom), f"{DONNEES}/{nom}/data"
    # « recharger_base » changé dans deploy.json : la base fournie par le projet remplace les données en
    # service, une fois par valeur (en échec aussi : changer la valeur pour réessayer).
    demande = str(json.load(open(f"{RACINE}/catalogue/{nom}.json")).get("recharger_base") or "")
    marque = f"{DEPARTS}/{nom}.recharge"
    recharger = bool(demande) and demande != (open(marque).read() if os.path.exists(marque) else "")
    arretee = recharger and bool(departs) and docker("stop", "-t", "15", f"app-{nom}").returncode == 0  # relancée ensuite
    try:
        for chemin, fichier, base in departs:  # SQLite : le fichier du projet, si la base n'existe pas encore
            if base in bases and base.startswith("sqlite:") and os.path.isdir(donnees) \
                    and (recharger or not os.path.exists(f"{donnees}/{base[7:]}")):
                initialiser(nom, base, [(chemin, fichier)], lambda f: poser_sqlite(donnees, base[7:], f))
        if not moteurs:
            return {}
        mdp = mot_de_passe(nom)
        for moteur in moteurs:
            image, _, uid, _, _ = MOTEURS[moteur]
            volume, conteneur = f"{DONNEES}/{nom}/base/{moteur}", f"base-{nom}-{moteur}"
            os.makedirs(volume, exist_ok=True)
            os.chown(volume, uid, uid)
            os.chmod(volume, 0o700)
            neuve = not os.listdir(volume)
            try:
                actuel = docker("inspect", "-f", '{{index .Config.Labels "deployer.empreinte"}}|{{.State.Running}}', conteneur).stdout.strip()
                if actuel != f"{image}|true":
                    docker("rm", "-f", conteneur)
                    demarrer(conteneur, moteur, f"app-{nom}", mdp, nom_base(nom), volume,
                             [f"deployer.base={nom}", f"deployer.moteur={moteur}", f"deployer.empreinte={image}"])
                attendre(conteneur, moteur, mdp)
                if neuve or recharger:  # base créée à l'instant, ou rechargement demandé
                    initialiser(nom, moteur, [(c, f) for c, f, m in departs if m == moteur],
                                lambda f: charger(moteur, conteneur, mdp, nom_base(nom), f))
            except RuntimeError:
                if neuve:  # rien d'utile dedans : la prochaine tentative repart d'une base vide
                    docker("rm", "-f", conteneur)
                    shutil.rmtree(volume, ignore_errors=True)
                raise
        return variables(nom, moteurs, mdp)
    finally:
        if arretee:  # publier la recrée ensuite si la fiche a changé
            docker("start", f"app-{nom}")
        if recharger:
            os.makedirs(DEPARTS, exist_ok=True)
            with open(marque, "w") as f:
                f.write(demande)


def moteur_du_fichier(chemin, bases):
    """Base qui reçoit un fichier de départ, d'après son extension (None : aucune)."""
    nom = chemin.lower().removesuffix(".gz")
    if nom.endswith(".sql"):
        return next((b for b in bases if b in SQL), None)
    if nom.endswith(".dump"):
        return "postgres" if "postgres" in bases else None
    if nom.endswith(".archive"):
        return "mongodb" if "mongodb" in bases else None
    if nom.endswith((".db", ".sqlite", ".sqlite3")):
        return next((b for b in bases if b.startswith("sqlite:")), None)
    return None


def initiales(dossier, bases, chemins):
    """Fichiers de "base_initiale", vérifiés : [(chemin dans le dépôt, [fichier ou ses morceaux], base qui le reçoit)].
    Un fichier trop gros pour GitHub (100 Mo) se coupe avec split -d (x.sql.gz.00, .01…) : la liste garde x.sql.gz."""
    if not isinstance(chemins, list) or not all(isinstance(c, str) for c in chemins):
        raise RuntimeError("'base_initiale' doit être une liste de chemins de fichiers du dépôt")
    racine, liste = os.path.realpath(dossier), []
    for chemin in chemins:
        brut = os.path.join(racine, chemin)
        morceaux = [brut] if os.path.lexists(brut) else sorted(
            m for m in glob.glob(glob.escape(brut) + ".*") if re.fullmatch(r"\.\d{2,4}", m[len(brut):]))
        fichier = [os.path.realpath(m) for m in morceaux]
        if not INITIALE.fullmatch(chemin) or not fichier or not all(f.startswith(racine + os.sep) and os.path.isfile(f) for f in fichier):
            raise RuntimeError(f"base_initiale : « {chemin} » n'est pas un fichier du dépôt (ni ses morceaux {chemin}.00, .01…)")
        if not (base := moteur_du_fichier(chemin, bases)):
            raise RuntimeError(f"base_initiale : « {chemin} » ne va dans aucune base déclarée (.sql ou .sql.gz : MariaDB, MySQL "
                               "ou PostgreSQL ; .dump : PostgreSQL ; .archive : MongoDB ; .db, .sqlite, .sqlite3 : SQLite)")
        liste.append((chemin, fichier, base))
    return liste


def garder(nom, src):
    """Copie, depuis le dépôt construit, les fichiers de départ de la fiche : base.py lancer les charge
    quand la base est créée (le dépôt, lui, est effacé après la construction de l'image)."""
    fiche = json.load(open(f"{RACINE}/catalogue/{nom}.json"))
    departs = initiales(src, bases_de(fiche), fiche.get("base_initiale") or [])
    tmp, cible = f"{DEPARTS}/{nom}.tmp", f"{DEPARTS}/{nom}"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, mode=0o700)
    for i, (_, morceaux, _) in enumerate(departs):
        with bout_a_bout(morceaux) as fichier:
            shutil.copyfile(fichier, f"{tmp}/{i}")
    with open(f"{tmp}/liste.json", "w") as f:
        json.dump([{"chemin": c, "fichier": str(i), "base": b} for i, (c, _, b) in enumerate(departs)], f, ensure_ascii=False)
    shutil.rmtree(cible, ignore_errors=True)
    os.replace(tmp, cible)


@contextlib.contextmanager
def bout_a_bout(morceaux):
    """Un fichier, ou ses morceaux remis bout à bout dans un fichier temporaire."""
    if len(morceaux) == 1:
        yield morceaux[0]
        return
    with tempfile.NamedTemporaryFile() as tmp:
        for m in morceaux:
            with open(m, "rb") as f:
                shutil.copyfileobj(f, tmp)
        tmp.flush()
        yield tmp.name


def fichiers_de_depart(nom):
    try:
        return [(e["chemin"], f"{DEPARTS}/{nom}/{e['fichier']}", e["base"]) for e in json.load(open(f"{DEPARTS}/{nom}/liste.json"))]
    except FileNotFoundError:
        return []


def initialiser(nom, base, fichiers, charge):
    """Charge la base fournie par le projet (création ou rechargement) ; l'état s'affiche dans le tableau."""
    if not fichiers:
        return
    etat = {"fichier": ", ".join(c for c, _ in fichiers) + " (fournis par le projet)", "moteur": base, "debut": time.time(),
            "etat": "en-cours", "taille": sum(os.path.getsize(f) for _, f in fichiers)}
    noter(nom, etat)
    try:
        for chemin, fichier in fichiers:
            try:
                charge(fichier)
            except (OSError, RuntimeError, EOFError) as e:
                raise RuntimeError(f"base fournie par le projet, {chemin} : {e}") from e
        etat["etat"] = "reussi"
    except RuntimeError as e:
        etat.update(etat="echec", message=str(e)[-500:])
        raise
    finally:
        etat["fin"] = time.time()
        noter(nom, etat)


def bases_de(fiche):
    b = fiche.get("base")
    return [b] if isinstance(b, str) else list(b or [])


def noter(nom, etat):
    os.makedirs(IMPORTS, mode=0o755, exist_ok=True)
    with open(f"{IMPORTS}/{nom}.tmp", "w") as f:
        json.dump(etat, f, ensure_ascii=False)
    os.replace(f"{IMPORTS}/{nom}.tmp", f"{IMPORTS}/{nom}.json")


def compresse(fichier):
    with open(fichier, "rb") as f:
        return f.read(2) == b"\x1f\x8b"


def ouvrir(fichier):  # .gz décompressé au fil de la lecture
    return gzip.open(fichier, "rb") if compresse(fichier) else open(fichier, "rb")


def executer(commande_, flux, filtre=None):
    """Envoie le flux à la commande ; en cas d'échec, ses lignes d'erreur."""
    with tempfile.TemporaryFile() as sortie:
        p = subprocess.Popen(commande_, stdin=subprocess.PIPE, stdout=sortie, stderr=sortie)
        try:
            for ligne in flux:
                ligne = filtre(ligne) if filtre else ligne
                if ligne is not None:
                    p.stdin.write(ligne)
            p.stdin.close()
        except BrokenPipeError:
            pass
        p.wait()
        sortie.seek(0)
        texte = sortie.read().decode("utf-8", "replace").strip()
    if p.returncode:  # les lignes « ERROR … » d'abord, sans les cadres de tirets de mariadb
        erreurs = [l for l in texte.splitlines() if re.match(r"(ERROR|ERREUR|pg_restore: error|Failed|error)", l, re.I)]
        raise RuntimeError(" ".join(erreurs[-3:])[-500:] or texte[-500:] or f"code {p.returncode}")
    return texte


SYSTEME = (b"mysql", b"sys", b"performance_schema", b"information_schema")
USE = re.compile(rb"USE `?([^`;]+)`?;")
BASE_SQL = re.compile(rb"(?:/\*!\d+ )?(?:CREATE|DROP) DATABASE .*?`([^`]+)`")  # mysqldump : /*!40000 DROP DATABASE …*/


def filtre_mysql(fichier, moteur):
    """Export MySQL/MariaDB : bases système sautées (sinon root changerait de mot de passe), une base seule
    ramenée dans celle de l'app, DEFINER retirés (son utilisateur n'existe pas ici), collations MySQL 8 pour MariaDB."""
    with ouvrir(fichier) as flux:
        noms = {m.group(1) for ligne in flux if (m := USE.match(ligne))} - set(SYSTEME)
    courante = None

    def filtre(ligne):
        nonlocal courante
        if m := USE.match(ligne):
            courante = m.group(1)
            garder = len(noms) > 1 and courante not in SYSTEME
        elif m := BASE_SQL.match(ligne):  # CREATE/DROP DATABASE, avant le USE de leur base
            garder = len(noms) > 1 and m.group(1) not in SYSTEME
        else:
            garder = courante not in SYSTEME
        if not garder:
            return None
        if ligne.startswith(b"INSERT"):  # données : intactes
            return ligne
        ligne = re.sub(rb"DEFINER=`[^`]*`@`[^`]*`", b"", ligne)
        return re.sub(rb"utf8mb4_0900_\w+", b"utf8mb4_unicode_ci", ligne) if moteur == "mariadb" else ligne
    return filtre


DROITS_PG = re.compile(rb"(ALTER .* OWNER TO |ALTER DEFAULT PRIVILEGES |GRANT |REVOKE |CREATE ROLE |ALTER ROLE |SET SESSION AUTHORIZATION )")


def filtre_postgres():
    """Export SQL de pg_dump : propriétaires, rôles et droits de l'ancien serveur retirés (inconnus ici, comme
    pg_restore --no-owner --no-privileges) ; les données des blocs COPY passent telles quelles."""
    copie = False

    def filtre(ligne):
        nonlocal copie
        if copie:
            copie = ligne.rstrip(b"\r\n") != b"\\."
            return ligne
        copie = ligne.startswith(b"COPY ") and ligne.rstrip().endswith(b"FROM stdin;")
        return None if DROITS_PG.match(ligne) else ligne
    return filtre


def charger(moteur, conteneur, mdp, db, fichier):
    """Charge un export dans le serveur d'un moteur SQL ou MongoDB ; renvoie la sortie de l'outil."""
    if moteur in ("mariadb", "mysql"):  # une base (avec USE ou non) va dans celle de l'app ; plusieurs gardent leur nom
        return executer(["docker", "exec", "-i", "-e", f"MYSQL_PWD={mdp}", conteneur, moteur, "-uroot",
                         "--default-character-set=utf8mb4", db], ouvrir(fichier), filtre_mysql(fichier, moteur))
    if moteur == "postgres":
        with ouvrir(fichier) as flux:
            personnalise = flux.read(5) == b"PGDMP"  # format de pg_dump -Fc
        commande_ = (["pg_restore", "--clean", "--if-exists", "--no-owner", "--no-privileges", "-U", "app", "-d", db] if personnalise
                     else ["psql", "-v", "ON_ERROR_STOP=1", "-q", "-U", "app", "-d", db])
        return executer(["docker", "exec", "-i", conteneur, *commande_], ouvrir(fichier), None if personnalise else filtre_postgres())
    if moteur == "mongodb":  # archive de mongodump (--archive, --gzip ou non), ramenée dans la base de l'app
        with open(fichier, "rb") as flux:
            return executer(["docker", "exec", "-i", conteneur, "mongorestore", "--archive", "--drop", "-u", "root",
                             "-p", mdp, "--authenticationDatabase", "admin", "--nsExclude", "admin.*",
                             "--nsExclude", "config.*", "--nsExclude", "local.*", "--nsFrom", "$db$.$coll$",
                             "--nsTo", f"{db}.$coll$", *(["--gzip"] if compresse(fichier) else [])], flux)
    raise RuntimeError(f"pas de chargement de fichier pour {moteur}")


def poser_sqlite(donnees, relatif, fichier, essai=False):
    """Pose un fichier SQLite dans les données de l'app ; l'ancien est gardé en .avant-import.
    L'app peut changer ce dossier pendant ce temps (un lien symbolique vers /etc…) : root y descend
    sans suivre aucun lien et n'agit que par rapport au dossier ouvert, donc jamais ailleurs."""
    parties = os.path.normpath(relatif).split(os.sep)
    if os.path.isabs(relatif) or ".." in parties or parties[-1] in ("", "."):
        raise RuntimeError("chemin de base hors des données de l'app")
    *dossiers, nom = parties
    st = os.stat(donnees)
    fd = os.open(donnees, os.O_RDONLY | os.O_DIRECTORY)

    def existe(n):
        try:
            os.stat(n, dir_fd=fd, follow_symlinks=False)
            return True
        except FileNotFoundError:
            return False

    try:
        for dossier in dossiers:
            cree = False
            with contextlib.suppress(FileExistsError):
                os.mkdir(dossier, 0o755, dir_fd=fd)
                cree = True
            suivant = os.open(dossier, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = suivant
            if cree:
                os.fchown(fd, st.st_uid, st.st_gid)
                if essai:  # données de l'essai : l'app y écrit sous un autre UID
                    os.fchmod(fd, 0o777)
        tmp = f".{nom}.{aleas.token_hex(6)}"
        with ouvrir(fichier) as flux:
            if flux.read(16) != b"SQLite format 3\x00":
                raise RuntimeError("ce n'est pas une base SQLite (fichier .sqlite, .db ou .sqlite3 attendu)")
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd), "wb") as sortie:
                sortie.write(b"SQLite format 3\x00")
                shutil.copyfileobj(flux, sortie)
                os.fchown(sortie.fileno(), st.st_uid, st.st_gid)
                os.fchmod(sortie.fileno(), 0o666 if essai else 0o644)
        ancienne = existe(nom)
        for suffixe in ("", "-wal", "-shm"):  # l'ancienne base et son journal, gardés à part
            if existe(nom + suffixe):
                os.replace(nom + suffixe, f"{nom}.avant-import{suffixe}", src_dir_fd=fd, dst_dir_fd=fd)
        os.replace(tmp, nom, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        os.close(fd)
    return f"{nom} remplacé (l'ancien est gardé en {nom}.avant-import)" if ancienne else f"{nom} posé"


def importer(nom, moteur, fichier, nom_fichier):
    etat = {"fichier": nom_fichier, "moteur": moteur, "taille": os.path.getsize(fichier), "debut": time.time(), "etat": "en-cours"}
    noter(nom, etat)
    app, db, arretee = f"app-{nom}", nom_base(nom), False
    try:
        if moteur not in bases_de(json.load(open(f"{RACINE}/catalogue/{nom}.json"))):
            raise RuntimeError(f"cette app ne déclare pas de base {moteur}")
        if moteur == "couchdb":
            raise RuntimeError("pas de chargement de fichier pour CouchDB : répliquer depuis l'ancienne base (_replicate)")
        arretee = docker("stop", "-t", "15", app).returncode == 0  # pas d'écriture pendant l'import
        conteneur = f"base-{nom}-{moteur}"
        mdp = mot_de_passe(nom) if moteur in MOTEURS else ""
        if moteur in ("mariadb", "mysql", "postgres", "mongodb"):
            etat["message"] = charger(moteur, conteneur, mdp, db, fichier)
        elif moteur == "redis":  # dump.rdb : remplace les données, serveur arrêté
            volume, uid = f"{DONNEES}/{nom}/base/redis", MOTEURS["redis"][2]
            with ouvrir(fichier) as flux:
                if flux.read(5) != b"REDIS":
                    raise RuntimeError("ce n'est pas un fichier .rdb de Redis")
                docker("stop", "-t", "15", conteneur)
                with open(f"{volume}/dump.rdb.tmp", "wb") as sortie:
                    sortie.write(b"REDIS")
                    shutil.copyfileobj(flux, sortie)
            os.chown(f"{volume}/dump.rdb.tmp", uid, uid)
            os.replace(f"{volume}/dump.rdb.tmp", f"{volume}/dump.rdb")
            if os.path.isdir(f"{volume}/appendonlydir"):  # l'ancien journal, gardé à part
                shutil.rmtree(f"{volume}/appendonlydir.avant-import", ignore_errors=True)
                os.replace(f"{volume}/appendonlydir", f"{volume}/appendonlydir.avant-import")
            # Journal activé, Redis ignorerait dump.rdb : chargé d'abord sans journal, puis « config set appendonly
            # yes » écrit le journal depuis la mémoire (passage documenté de RDB à AOF).
            temporaire, limite = f"{conteneur}-import", time.time() + 900

            def attendre_redis(*attendu, commande_=("ping",)):
                while not all(a in docker("exec", temporaire, "redis-cli", *commande_).stdout for a in attendu):
                    if time.time() > limite or docker("inspect", "-f", "{{.State.Running}}", temporaire).stdout.strip() != "true":
                        raise RuntimeError(f"Redis ne lit pas ce fichier : {docker('logs', '--tail', '3', temporaire).stdout.strip()[-300:]}")
                    time.sleep(1)

            docker("rm", "-f", temporaire)
            r = docker("run", "-d", "--name", temporaire, "--network", "none", "--user", f"{uid}:{uid}", "-v", f"{volume}:/data",
                       MOTEURS["redis"][0], "redis-server", "--dir", "/data", "--appendonly", "no")
            try:
                if r.returncode:
                    raise RuntimeError(f"Redis ne démarre pas : {r.stderr.strip()[-300:]}")
                attendre_redis("PONG")  # LOADING tant qu'il lit le fichier
                docker("exec", temporaire, "redis-cli", "config", "set", "appendonly", "yes")
                attendre_redis("aof_enabled:1", "aof_rewrite_in_progress:0", "aof_rewrite_scheduled:0", "aof_last_bgrewrite_status:ok",
                               commande_=("info", "persistence"))
                cles = docker("exec", temporaire, "redis-cli", "dbsize").stdout.strip()
                docker("exec", temporaire, "redis-cli", "shutdown")
            finally:
                docker("rm", "-f", temporaire)
            if docker("start", conteneur).returncode:
                raise RuntimeError("Redis ne redémarre pas avec ce fichier")
            attendre(conteneur, "redis", mdp, 900)
            etat["message"] = f"dump.rdb chargé : {cles} clés dans la base 0" if cles.isdigit() else "dump.rdb chargé"
        elif moteur.startswith("sqlite:"):
            etat["message"] = poser_sqlite(f"{DONNEES}/{nom}/data", moteur[len("sqlite:"):], fichier)
        else:
            raise RuntimeError(f"moteur inconnu : {moteur}")
        etat["etat"] = "reussi"
    except (OSError, RuntimeError, ValueError, KeyError, EOFError) as e:
        etat.update(etat="echec", message=str(e)[-500:])
    finally:
        if arretee:
            docker("start", app)
        etat["fin"] = time.time()
        noter(nom, etat)
        try:
            os.remove(fichier)
        except OSError:
            pass
    print(f"{nom} : import de {nom_fichier} ({moteur}) {'réussi' if etat['etat'] == 'reussi' else 'en échec : ' + etat['message']}", flush=True)


if __name__ == "__main__":
    action, *args = sys.argv[1:] or [""]
    try:
        if action == "lancer" and args and all(BASE.fullmatch(b) for b in args[1:]):
            sortie = lancer(args[0], args[1:])
        elif action == "garder" and len(args) == 2:
            garder(*args)
            sys.exit(0)
        elif action == "essai" and len(args) == 4:  # bases validées par verifier.sh
            prefixe, reseau, dossier, donnees = args
            fiche = json.load(open(f"{dossier}/deploy.json"))
            bases = bases_de(fiche)
            departs = initiales(dossier, bases, fiche.get("base_initiale") or [])
            moteurs, mdp = [b for b in bases if b in MOTEURS], aleas.token_hex(12)
            for moteur in moteurs:
                demarrer(f"{prefixe}-{moteur}", moteur, reseau, mdp, "verification")
            for moteur in moteurs:
                attendre(f"{prefixe}-{moteur}", moteur, mdp)
            for chemin, morceaux, base in departs:  # la base fournie par le projet, comme à la création sur le serveur
                try:
                    with bout_a_bout(morceaux) as fichier:
                        if base.startswith("sqlite:"):
                            poser_sqlite(donnees, base[7:], fichier, essai=True)
                        else:
                            charger(base, f"{prefixe}-{base}", mdp, "verification", fichier)
                except (OSError, EOFError, RuntimeError) as e:
                    raise RuntimeError(f"base fournie par le projet, {chemin} : {e}") from e
            sortie = variables("verification", moteurs, mdp)
        elif action == "importer" and len(args) == 4:
            importer(*args)
            sys.exit(0)
        else:
            sys.exit("usage : base.py lancer <nom> [<base>…] | garder <nom> <dossier> | essai <préfixe> <réseau> <dossier> <données>"
                     " | importer <nom> <moteur> <fichier> <nom>")
    except (RuntimeError, OSError, ValueError) as e:
        sys.exit(str(e))
    for cle, valeur in sortie.items():
        print(f"{cle}={valeur}")
