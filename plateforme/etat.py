# Écrit l'état de la plateforme pour le tableau de bord : pour chaque app du catalogue, santé
# (/healthz), conso (docker stats), techno (versions posées par l'image officielle) et fiche.
# Lancé chaque minute par deployer-etat.timer, en root (accès à Docker) ; ne modifie rien d'autre.
import datetime, glob, json, os, re, subprocess, time, urllib.error, urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SORTIE = "/var/lib/deployer/etat/etat.json"
PLATEFORME = ["traefik", "oauth2-proxy", "oauth2-proxy-relue", "deployer-redis", "deployer-tableau"]
# Variable posée par l'image officielle de chaque langage -> techno affichée. Jamais les
# variables du conteneur : elles contiennent les secrets de l'app.
TECHNOS = {"NODE_VERSION": "Node", "PYTHON_VERSION": "Python", "NGINX_VERSION": "nginx",
           "GOLANG_VERSION": "Go", "PHP_VERSION": "PHP", "RUBY_VERSION": "Ruby", "JAVA_VERSION": "Java",
           "DOTNET_VERSION": ".NET", "BUN_VERSION": "Bun", "DENO_VERSION": "Deno"}


def docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60).stdout


def inspecter(conteneur):
    try:
        return json.loads(docker("inspect", conteneur))[0]
    except (ValueError, IndexError):
        return None


def techno(image):
    try:
        env = json.loads(docker("image", "inspect", "-f", "{{json .Config.Env}}", image)) or []
    except ValueError:
        return ""
    valeurs = dict(e.split("=", 1) for e in env if "=" in e)
    return ", ".join(f"{nom} {valeurs[var]}" for var, nom in TECHNOS.items() if var in valeurs)


def sante(ip):
    debut = time.monotonic()
    try:
        with urllib.request.urlopen(f"http://{ip}:8080/healthz", timeout=3):
            return "ok", round((time.monotonic() - debut) * 1000)
    except urllib.error.HTTPError as e:
        return f"répond {e.code}", None
    except OSError:
        return "ne répond pas", None


def taille(dossier):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(dossier) for f in fs
               if not os.path.islink(os.path.join(d, f)))


def conteneur(nom, stats):
    c = inspecter(nom)
    if not c:
        return {"etat": "absente"}
    s = stats.get(nom, {})
    return {"etat": c["State"]["Status"], "depuis": c["State"]["StartedAt"], "redemarrages": c["RestartCount"],
            "cpu": s.get("CPUPerc"), "memoire": s.get("MemUsage"), "memoire_pct": s.get("MemPerc"),
            "ip": next((n["IPAddress"] for n in c["NetworkSettings"]["Networks"].values() if n.get("IPAddress")), None)}


conf = {}
for ligne in open(os.path.join(RACINE, "plateforme", "config.env")):
    if "=" in ligne and not ligne.lstrip().startswith("#"):
        cle, valeur = ligne.strip().split("=", 1)
        conf[cle] = valeur.strip('"')

stats = {}
for ligne in docker("stats", "--no-stream", "--format", "{{json .}}").splitlines():
    try:
        s = json.loads(ligne)
        stats[s["Name"]] = s
    except (ValueError, KeyError):
        pass

apps = []
for chemin in sorted(glob.glob(os.path.join(RACINE, "catalogue", "*.json"))):
    try:
        fiche = json.load(open(chemin))
        nom = fiche["nom"]
    except (ValueError, KeyError, OSError):
        continue
    voie = fiche.get("voie")
    hote = {"relue": f"{nom}.relue.{conf.get('DOMAINE_INTERNE')}",
            "publique": f"{nom}.{conf.get('DOMAINE_PUBLIC')}"}.get(voie, f"{nom}.{conf.get('DOMAINE_INTERNE')}")
    app = {"nom": nom, "url": f"https://{hote}", "voie": voie, "active": fiche.get("active") is not False,
           "proprietaire": fiche.get("proprietaire"), "depot": fiche.get("depot"), "commit": fiche.get("commit"),
           "revue_avant": fiche.get("revue_avant"), "donnees": fiche.get("donnees")}
    app.update(conteneur(f"app-{nom}", stats))
    image = docker("inspect", "-f", "{{.Config.Image}}", f"app-{nom}").strip()
    app["image"], app["techno"] = image, techno(image) if image else ""
    if not app["active"]:
        app["sante"] = "désactivée"
    elif app["etat"] == "running" and app.get("ip"):
        app["sante"], app["latence_ms"] = sante(app["ip"])
    else:
        app["sante"] = app["etat"]
    if fiche.get("donnees") and os.path.isdir(f"/srv/apps/{nom}/data"):
        app["taille_donnees"] = taille(f"/srv/apps/{nom}/data")
    app.pop("ip", None)
    apps.append(app)

plateforme = []
for nom in PLATEFORME:
    composant = {"nom": nom, **conteneur(nom, stats)}
    composant.pop("ip", None)
    plateforme.append(composant)

journal = subprocess.run(["journalctl", "-u", "deployer-synchro.service", "--since", "-24h", "-o", "cat", "--no-pager"],
                         capture_output=True, text=True, timeout=30).stdout
evenements = [l for l in journal.splitlines() if re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} ", l)][-15:]

os.makedirs(os.path.dirname(SORTIE), mode=0o755, exist_ok=True)
temporaire = SORTIE + ".tmp"
with open(temporaire, "w") as f:
    json.dump({"genere": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
               "apps": apps, "plateforme": plateforme, "evenements": evenements[::-1]}, f, ensure_ascii=False)
os.chmod(temporaire, 0o644)
os.replace(temporaire, SORTIE)
