#!/usr/bin/env python3
# Bases de données des apps. Une app qui déclare "base" dans son deploy.json reçoit :
# - "mariadb" ou "postgres" : un serveur à elle, conteneur base-<nom> sur le réseau de l'app (nom
#   d'hôte « base »), données dans /srv/apps/<nom>/base/<type>, mots de passe tirés une fois et
#   gardés dans /etc/deployer/secrets/<nom>.base ; l'app lit DATABASE_URL ou DB_HOST, DB_PORT,
#   DB_NAME, DB_USER, DB_PASSWORD ;
# - "sqlite:<chemin dans /data>" : rien à faire tourner, le fichier vit dans les données de l'app.
# Un fichier envoyé depuis le tableau (bouton « Charger une base ») y est importé.
#
#   base.py lancer <nom> <type>                 serveur prêt, variables de l'app sur la sortie (root, synchro.sh)
#   base.py essai <conteneur> <type> <réseau>   serveur jetable pour verifier.sh, variables sur la sortie
#   base.py importer <nom> <fichier> <nom d'origine>   (root, lancé par demandes.py)
import gzip, json, os, re, secrets as aleas, shutil, subprocess, sys, tempfile, time

IMAGES = {"mariadb": "mariadb:11.8.10", "postgres": "postgres:17.12"}
PORTS = {"mariadb": 3306, "postgres": 5432}
CHEMINS = {"mariadb": "/var/lib/mysql", "postgres": "/var/lib/postgresql/data"}
TMPFS = {"mariadb": ["/run/mysqld", "/tmp"], "postgres": ["/var/run/postgresql", "/tmp"]}
UID = 999  # utilisateur mysql et postgres des images officielles
DONNEES, SECRETS, IMPORTS = "/srv/apps", "/etc/deployer/secrets", "/var/lib/deployer/etat/imports"
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TYPE = re.compile(r"mariadb|postgres|sqlite:(?!.*\.\.)[A-Za-z0-9._/-]{1,100}")


def docker(*args, **options):
    return subprocess.run(["docker", *args], capture_output=True, text=True, **options)


def variables(type_, mot_de_passe):
    port = PORTS[type_]
    schema = {"mariadb": "mysql", "postgres": "postgresql"}[type_]
    return {"DATABASE_URL": f"{schema}://app:{mot_de_passe}@base:{port}/app", "DB_HOST": "base", "DB_PORT": str(port),
            "DB_NAME": "app", "DB_USER": "app", "DB_PASSWORD": mot_de_passe}


def demarrer(conteneur, type_, reseau, mots, volume=None, etiquettes=()):
    env = {"mariadb": {"MARIADB_DATABASE": "app", "MARIADB_USER": "app", "MARIADB_PASSWORD": mots["app"],
                       "MARIADB_ROOT_PASSWORD": mots["root"]},
           "postgres": {"POSTGRES_DB": "app", "POSTGRES_USER": "app", "POSTGRES_PASSWORD": mots["app"]}}[type_]
    args = ["run", "-d", "--name", conteneur, "--network", reseau, "--network-alias", "base",
            "--user", f"{UID}:{UID}", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", "512m", "--cpus", "1", "--pids-limit", "256"]
    if volume:
        args += ["--restart", "unless-stopped", "-v", f"{volume}:{CHEMINS[type_]}"]
    else:  # essai : données en mémoire
        args += ["--tmpfs", f"{CHEMINS[type_]}:rw,size=512m,uid={UID},gid={UID}"]
    for t in TMPFS[type_]:
        args += ["--tmpfs", f"{t}:rw,size=64m,uid={UID},gid={UID}"]
    for cle, valeur in env.items():
        args += ["-e", f"{cle}={valeur}"]
    for e in etiquettes:
        args += ["--label", e]
    r = docker(*args, IMAGES[type_])
    if r.returncode:
        raise RuntimeError(f"serveur {type_} impossible à démarrer : {r.stderr.strip()[-300:]}")


def attendre(conteneur, type_, mots, secondes=120):
    # Par TCP : le serveur provisoire de la première initialisation n'écoute que sur sa socket.
    test = {"mariadb": ["-e", f"MYSQL_PWD={mots['root']}", conteneur, "mariadb", "-h", "127.0.0.1", "-uroot", "-e", "SELECT 1"],
            "postgres": [conteneur, "pg_isready", "-h", "127.0.0.1", "-U", "app", "-d", "app"]}[type_]
    fin = time.time() + secondes
    while time.time() < fin:
        if docker("exec", *test).returncode == 0:
            return
        time.sleep(2)
    raise RuntimeError(f"le serveur {type_} ne répond pas après {secondes} s : {docker('logs', '--tail', '5', conteneur).stderr.strip()[-300:]}")


def mots_de_passe(nom):
    chemin = f"{SECRETS}/{nom}.base"
    if not os.path.exists(chemin):
        with open(chemin, "x", opener=lambda p, f: os.open(p, f, 0o600)) as f:
            json.dump({"app": aleas.token_hex(24), "root": aleas.token_hex(24)}, f)
    return json.load(open(chemin))


def lancer(nom, type_):
    mots, conteneur = mots_de_passe(nom), f"base-{nom}"
    volume = f"{DONNEES}/{nom}/base/{type_}"
    os.makedirs(volume, exist_ok=True)
    os.chown(volume, UID, UID)
    os.chmod(volume, 0o700)
    empreinte = IMAGES[type_]
    actuel = docker("inspect", "-f", '{{index .Config.Labels "deployer.empreinte"}}|{{.State.Running}}', conteneur).stdout.strip()
    if actuel != f"{empreinte}|true":
        docker("rm", "-f", conteneur)
        demarrer(conteneur, type_, f"app-{nom}", mots, volume, [f"deployer.base={nom}", f"deployer.empreinte={empreinte}"])
    attendre(conteneur, type_, mots)
    return variables(type_, mots["app"])


def fiche(nom):
    return json.load(open(f"{RACINE}/catalogue/{nom}.json"))


def noter(nom, etat):
    os.makedirs(IMPORTS, mode=0o755, exist_ok=True)
    with open(f"{IMPORTS}/{nom}.tmp", "w") as f:
        json.dump(etat, f, ensure_ascii=False)
    os.replace(f"{IMPORTS}/{nom}.tmp", f"{IMPORTS}/{nom}.json")


def ouvrir(fichier):  # .gz décompressé au fil de la lecture
    with open(fichier, "rb") as f:
        gz = f.read(2) == b"\x1f\x8b"
    return gzip.open(fichier, "rb") if gz else open(fichier, "rb")


def executer(commande, flux, filtre=None):
    """Envoie le flux à la commande ligne par ligne ; erreur avec la fin de sa sortie si elle échoue."""
    with tempfile.TemporaryFile() as sortie:
        p = subprocess.Popen(commande, stdin=subprocess.PIPE, stdout=sortie, stderr=sortie)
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
    if p.returncode:  # les lignes « ERROR … » de mariadb/psql d'abord, sans leurs cadres de tirets
        erreurs = [l for l in texte.splitlines() if re.match(r"(ERROR|ERREUR|pg_restore: error)", l)]
        raise RuntimeError(" ".join(erreurs[-3:])[-500:] or texte[-500:] or f"code {p.returncode}")
    return texte


def filtre_mariadb(ligne):
    # Dump MySQL 8 ou d'une autre base : les tables vont dans la base de l'app, collations MySQL 8 ramenées
    # à une collation que MariaDB connaît.
    if re.match(rb"\s*(CREATE DATABASE|USE\s)", ligne, re.I):
        return None
    return re.sub(rb"utf8mb4_0900_\w+", b"utf8mb4_unicode_ci", ligne)


def importer(nom, fichier, nom_fichier):
    etat = {"fichier": nom_fichier, "taille": os.path.getsize(fichier), "debut": time.time(), "etat": "en-cours"}
    noter(nom, etat)
    app = f"app-{nom}"
    arretee = docker("stop", "-t", "20", app).returncode == 0  # pas d'écriture pendant l'import
    try:
        type_ = fiche(nom).get("base") or ""
        if type_ == "mariadb":
            mots = mots_de_passe(nom)
            etat["message"] = executer(["docker", "exec", "-i", "-e", f"MYSQL_PWD={mots['root']}", f"base-{nom}", "mariadb",
                                        "-uroot", "--default-character-set=utf8mb4", "app"], ouvrir(fichier), filtre_mariadb)
        elif type_ == "postgres":
            with ouvrir(fichier) as flux:
                entete = flux.peek(5)[:5] if hasattr(flux, "peek") else b""
            if entete == b"PGDMP":  # format personnalisé de pg_dump
                commande = ["pg_restore", "--clean", "--if-exists", "--no-owner", "--no-privileges", "-U", "app", "-d", "app"]
            else:
                commande = ["psql", "-v", "ON_ERROR_STOP=1", "-q", "-U", "app", "-d", "app"]
            etat["message"] = executer(["docker", "exec", "-i", f"base-{nom}", *commande], ouvrir(fichier))
        elif type_.startswith("sqlite:"):
            donnees = os.path.realpath(f"{DONNEES}/{nom}/data")
            cible = os.path.realpath(os.path.join(donnees, type_[len("sqlite:"):]))
            if not cible.startswith(donnees + os.sep):
                raise RuntimeError("chemin de base hors des données de l'app")
            st = os.stat(donnees)
            dossier = os.path.dirname(cible)
            if not os.path.isdir(dossier):
                os.makedirs(dossier)
                os.chown(dossier, st.st_uid, st.st_gid)
            with ouvrir(fichier) as flux:
                if flux.read(16) != b"SQLite format 3\x00":
                    raise RuntimeError("ce n'est pas une base SQLite (fichier .sqlite, .db ou .sqlite3 attendu)")
                with tempfile.NamedTemporaryFile(dir=dossier, delete=False) as tmp:
                    tmp.write(b"SQLite format 3\x00")
                    shutil.copyfileobj(flux, tmp)
            os.chown(tmp.name, st.st_uid, st.st_gid)
            os.chmod(tmp.name, 0o644)
            for suffixe in ("", "-wal", "-shm"):  # l'ancienne base et son journal, gardés à part
                if os.path.exists(cible + suffixe):
                    os.replace(cible + suffixe, f"{cible}.avant-import{suffixe}")
            os.replace(tmp.name, cible)
            etat["message"] = f"{os.path.basename(cible)} remplacé (l'ancien est gardé en {os.path.basename(cible)}.avant-import)"
        else:
            raise RuntimeError("cette app ne déclare pas de base (champ « base » de deploy.json)")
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
    print(f"{nom} : import de {nom_fichier} {'réussi' if etat['etat'] == 'reussi' else 'en échec : ' + etat['message']}", flush=True)


if __name__ == "__main__":
    action, *args = sys.argv[1:] or [""]
    try:
        if action == "lancer" and len(args) == 2 and args[1] in IMAGES:
            sortie = lancer(*args)
        elif action == "essai" and len(args) == 3 and args[1] in IMAGES:
            conteneur, type_, reseau = args
            mots = {"app": aleas.token_hex(12), "root": aleas.token_hex(12)}
            demarrer(conteneur, type_, reseau, mots)
            attendre(conteneur, type_, mots, 180)
            sortie = variables(type_, mots["app"])
        elif action == "importer" and len(args) == 3:
            importer(*args)
            sys.exit(0)
        else:
            sys.exit("usage : base.py lancer <nom> <mariadb|postgres> | essai <conteneur> <type> <réseau> | importer <nom> <fichier> <nom>")
    except RuntimeError as e:
        sys.exit(str(e))
    for cle, valeur in sortie.items():
        print(f"{cle}={valeur}")
