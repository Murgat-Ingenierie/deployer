# Écrit l'état de la plateforme pour le tableau de bord : pour chaque app du catalogue, santé
# (/healthz), conso (docker stats), techno (versions posées par l'image officielle) et fiche.
# Lancé chaque minute par deployer-etat.timer, en root (accès à Docker) ; ne modifie rien d'autre.
# Pour une app sortie sur sa propre VM (vm.py), ce qui tourne est relevé là-bas, par ce même script.
import datetime, glob, json, os, re, socket, ssl, subprocess, time, urllib.error, urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fiche_reecrite_apres(chemin, quand):  # redéployée depuis la demande de suppression : fiche réécrite ensuite
    r = subprocess.run(["git", "-C", os.path.dirname(chemin), "log", "-1", "--format=%ct", "--", os.path.basename(chemin)],
                       capture_output=True, text=True, timeout=10)
    return r.stdout.strip().isdigit() and int(r.stdout.strip()) > quand
SORTIE = "/var/lib/deployer/etat/etat.json"
PLATEFORME = ["traefik", "oauth2-proxy", "deployer-redis", "deployer-tableau"]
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


class SansSuivre(urllib.request.HTTPRedirectHandler):  # une redirection de l'app ne fait pas appeler une autre adresse par la VM
    def redirect_request(self, *args):
        return None


def sante(ip):
    debut = time.monotonic()
    try:
        with urllib.request.build_opener(SansSuivre).open(f"http://{ip}:8080/healthz", timeout=3):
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
    return {"etat": c["State"]["Status"], "depuis": c["State"]["StartedAt"], "cree": c["Created"], "redemarrages": c["RestartCount"],
            "cpu": s.get("CPUPerc"), "memoire": s.get("MemUsage"), "memoire_pct": s.get("MemPerc"),
            "ip": next((n["IPAddress"] for n in c["NetworkSettings"]["Networks"].values() if n.get("IPAddress")), None)}


def processeur():  # occupation sur une seconde, tous processeurs confondus, d'après /proc/stat
    def lire():
        v = [int(x) for x in open("/proc/stat").readline().split()[1:]]
        return sum(v), v[3] + v[4]  # total, inactif (idle + iowait)
    total1, inactif1 = lire()
    time.sleep(1)
    total2, inactif2 = lire()
    return round(100 * (1 - (inactif2 - inactif1) / max(total2 - total1, 1)), 1)


def memoire():
    m = {}
    for ligne in open("/proc/meminfo"):
        cle, valeur = ligne.split(":", 1)
        m[cle] = int(valeur.split()[0]) * 1024
    return {"total": m["MemTotal"], "disponible": m["MemAvailable"], "echange_total": m["SwapTotal"], "echange_libre": m["SwapFree"]}


def disques():
    vus, liste = set(), []
    for point in ("/", "/var/lib/docker", "/srv"):
        if not os.path.exists(point) or os.stat(point).st_dev in vus:
            continue
        vus.add(os.stat(point).st_dev)
        f = os.statvfs(point)
        total = f.f_blocks * f.f_frsize
        liste.append({"point": point, "total": total, "utilise": total - f.f_bfree * f.f_frsize, "disponible": f.f_bavail * f.f_frsize})
    return liste


def taille_docker(texte):  # « 1.321GB » : unités décimales de docker system df
    m = re.match(r"([\d.]+)\s*([kMGT]?B)", texte or "")
    return float(m.group(1)) * {"B": 1, "kB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}[m.group(2)] if m else None


def stockage(utilise, images_total, cache):
    """Qui utilise le disque : chaque app (ses données, sa base, la version en service et les anciennes
    versions de son image), puis le socle commun ; ce qui reste du disque utilisé, c'est le système."""
    try:
        images = json.loads(docker("system", "df", "-v", "--format", "{{json .}}") or "{}").get("Images") or []
    except ValueError:
        images = []
    apps, autres = {}, {"moteurs": 0, "plateforme": 0, "autres": 0}
    for i in images:  # taille propre de chaque image ; les couches partagées sont comptées à part
        propre, depot = taille_docker(i.get("UniqueSize")) or 0, i.get("Repository") or ""
        if depot.startswith("local/"):
            a = apps.setdefault(depot[6:], {"images": 0, "anciennes": 0, "anciennes_octets": 0})
            a["images"] += propre
            if str(i.get("Containers")) == "0":  # version qu'aucun conteneur n'utilise plus
                a["anciennes"] += 1
                a["anciennes_octets"] += propre
        else:
            autres["moteurs" if depot in ("mariadb", "mysql", "postgres", "mongo", "couchdb") else
                   "plateforme" if depot in ("traefik", "quay.io/oauth2-proxy/oauth2-proxy", "redis", "python") else "autres"] += propre
    for nom in os.listdir("/srv/apps") if os.path.isdir("/srv/apps") else []:
        a = apps.setdefault(nom, {"images": 0, "anciennes": 0, "anciennes_octets": 0})
        a["donnees"], a["base"] = (taille(f"/srv/apps/{nom}/{d}") if os.path.isdir(f"/srv/apps/{nom}/{d}") else 0 for d in ("data", "base"))
    autres["plateforme"] += taille("/var/lib/deployer")
    autres["communes"] = max(0, (images_total or 0) - sum(taille_docker(i.get("UniqueSize")) or 0 for i in images))
    # Docker compte le cache de construction en partie avec les images : le vrai reste, c'est ce que ses
    # dossiers occupent sur le disque moins les images (moins d'une seconde pour du).
    r = subprocess.run(["du", "-sxc", "-B1", "/var/lib/containerd", "/var/lib/docker"], capture_output=True, text=True)
    reel = int(r.stdout.split()[-2]) if r.stdout.strip().endswith("total") else None
    autres["cache"] = max(0, reel - (images_total or 0)) if reel else (cache or 0)
    liste = [{"nom": nom, "app": True, "retiree": not os.path.exists(os.path.join(RACINE, "catalogue", f"{nom}.json")) or bool(sortie_vm(nom).get("en_service")),
              "octets": a["images"] + a.get("donnees", 0) + a.get("base", 0), **a} for nom, a in apps.items()]
    liste = [c for c in liste if c["octets"] >= 1_000_000] + [{"cle": cle, "octets": octets} for cle, octets in autres.items()]
    liste.append({"cle": "systeme", "octets": max(0, utilise - sum(c["octets"] for c in liste))})
    return liste


def certificat(hote):  # fin de validité du certificat que voient les navigateurs (celui du VPS)
    try:
        contexte = ssl.create_default_context()
        with socket.create_connection((hote, 443), timeout=5) as brut, contexte.wrap_socket(brut, server_hostname=hote) as tls:
            fin = ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])
        return datetime.datetime.fromtimestamp(fin, datetime.timezone.utc).isoformat()
    except (OSError, KeyError, ValueError):
        return None


def systemd(unite, *proprietes):
    sortie = subprocess.run(["systemctl", "show", "--timestamp=unix", unite, "--property=" + ",".join(proprietes)],
                            capture_output=True, text=True, timeout=30).stdout
    return dict(l.split("=", 1) for l in sortie.splitlines() if "=" in l)


def sortie_vm(nom):
    """Marque de vm.py : l'app a sa propre VM, ou s'y prépare ; {} sinon. Illisible, elle compte comme sortie (synchro.sh)."""
    try:
        vm = dict(json.load(open(f"/var/lib/deployer/vms/{nom}.json")))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError):
        return {"en_service": True}
    if vm.get("etape") and systemd(f"deployer-sortir-{nom}.service", "ActiveState").get("ActiveState") not in ("active", "activating"):
        vm.update(etape=None, erreur="interrompu (serveur redémarré ?)")
    return vm


def lire_releve(texte, nom):
    releve = json.loads(texte)
    return next(a for a in releve["apps"] if a["nom"] == nom), releve


def releve_vm(nom, url):
    """L'app telle que sa VM la relève chaque minute, cette machine et son historique ; sans relevé récent, elle est en panne."""
    # shortcut: une VM après l'autre, 3 s chacune ; en parallèle au-delà de dix apps sorties.
    try:
        r = subprocess.run(["/usr/bin/python3", "-I", f"{RACINE}/plateforme/vm.py", "etat", nom], capture_output=True, text=True, timeout=30)
        app, releve = lire_releve(r.stdout, nom)
        if time.time() - datetime.datetime.fromisoformat(releve["genere"]).timestamp() > 180:
            raise ValueError("relevé arrêté")
        if app["sante"] == "ok" and not mene_a_la_connexion(url):
            app["sante"] = "adresse publique injoignable"
        return app, {k: releve["serveur"][k] for k in ("processeurs", "memoire", "disques")}, [l for l in releve["evenements"][::-1] if f" {nom} : " in l]
    except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.SubprocessError):
        pass
    try:  # sa base et ses réglages sont toujours là-bas : ceux du relevé d'avant, plutôt que « pas de base », « à renseigner »
        avant, _ = lire_releve(open(SORTIE).read(), nom)
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        avant = {}
    return {**{k: avant[k] for k in ("bases", "renseignees", "acces") if k in avant}, "etat": "injoignable", "sante": "VM injoignable"}, {}, []


def mene_a_la_connexion(url):
    """Adresse publique d'une app sortie : relais, certificat et connexion compris. Sur la VM commune, leur panne coupe
    aussi le tableau et se voit ; là, l'app répondrait encore à /healthz sans que personne puisse l'ouvrir."""
    try:
        urllib.request.build_opener(SansSuivre).open(url, timeout=5).close()
    except urllib.error.HTTPError as e:
        return e.code == 302
    except OSError:
        pass
    return False


conf = {}
for chemin in (os.path.join(RACINE, "plateforme", "config.env"), "/etc/deployer/vm.env"):  # vm.env : VM d'une seule app (vm.py)
    for ligne in open(chemin) if os.path.exists(chemin) else []:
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

apps, ailleurs = [], []  # ailleurs : historique des apps sorties, tenu par leur VM
try:  # dépôt -> qui a lancé son premier déploiement depuis le tableau (demandes.py)
    deployeurs = json.load(open("/var/lib/deployer/deployeurs.json"))
except (OSError, ValueError):
    deployeurs = {}
for chemin in sorted(glob.glob(os.path.join(RACINE, "catalogue", f"{conf.get('SEULE_APP', '*')}.json"))):
    try:
        fiche = json.load(open(chemin))
        nom = fiche["nom"]
    except (ValueError, KeyError, OSError):
        continue
    voie = fiche.get("voie")
    vm = sortie_vm(nom)
    sortie = bool(vm) and vm.get("en_service") is not False
    hote = conf.get("HOTE") or f"{nom}.{conf.get('DOMAINE_DIRECT' if sortie else 'DOMAINE_INTERNE')}"
    # Même règle que synchro.sh : une demande du tableau compte jusqu'à ce que le catalogue dise pareil.
    actif, forcage = fiche.get("active") is not False, None
    try:
        demande = json.load(open(f"/var/lib/deployer/forcages/{nom}.json"))
        voulu = demande.get("action") == "reactiver"
        if time.time() - float(demande["quand"]) <= 900 and (demande.get("action") == "supprimer" or voulu != actif) \
                and not (demande.get("action") == "supprimer" and fiche_reecrite_apres(chemin, float(demande["quand"]))):
            forcage, actif = demande.get("action"), voulu
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        pass
    # Même règle que synchro.sh : date de revue dépassée, l'app est en pause jusqu'à un redéploiement.
    try:
        revue_depassee = datetime.date.fromisoformat(fiche.get("revue_avant") or "") < datetime.date.today()
    except (TypeError, ValueError):
        revue_depassee = False
    if revue_depassee:
        actif = False
    app = {"nom": nom, "url": f"https://{hote}", "voie": voie, "active": actif, "forcage": forcage, "revue_depassee": revue_depassee,
           "pause_fiche": fiche.get("active") is False,  # mise en pause depuis le tableau (elle survit au redéploiement)
           "proprietaire": fiche.get("proprietaire"), "depot": fiche.get("depot"), "commit": fiche.get("commit"),
           "revue_avant": fiche.get("revue_avant"), "donnees": fiche.get("donnees"), "base": fiche.get("base")}
    # Réglages attendus (fiche) et ceux déjà posés sur le serveur : les noms seulement, jamais les valeurs.
    app["variables"] = [{"nom": v["nom"], "secret": bool(v.get("secret")), "obligatoire": bool(v.get("obligatoire")),
                         "description": str(v.get("description") or "")[:200]}
                        for v in fiche.get("variables") or []
                        if isinstance(v, dict) and re.fullmatch(r"[A-Z_][A-Z0-9_]{0,63}", str(v.get("nom")))]
    try:
        app["renseignees"] = sorted({l.split("=", 1)[0] for l in open(f"/etc/deployer/secrets/apps/{nom}.env").read().splitlines() if "=" in l})
    except OSError:
        app["renseignees"] = []
    try:  # qui peut l'ouvrir (« acces », vide : tous les comptes Keycloak) et qui la gère, choisis dans le tableau
        app.update({k: v for k, v in json.load(open(f"/var/lib/deployer/acces/{nom}.json")).items() if k in ("acces", "gestionnaire")})
    except (OSError, ValueError, AttributeError):
        pass
    app["designe"] = "gestionnaire" in app  # choisi par un administrateur, ou créateur du projet : peut y relier un Claude
    if "gestionnaire" not in app:  # par défaut : qui l'a déployée depuis le tableau quand elle était nouvelle
        qui = deployeurs.get(str(fiche.get("depot") or "").lower())
        app["gestionnaire"] = qui.get("email") if isinstance(qui, dict) else qui  # ancien format : l'e-mail seul
    try:  # nouvelle version repérée sur GitHub (surveiller.py), partie en ligne toute seule si « valide » :
        # dernier commit issu d'une PR fusionnée (prs : celles depuis la version en ligne) ; sinon,
        # travail poussé hors PR (en attente d'une fusion), vérification en cours ou erreur.
        suivi = json.load(open(f"/var/lib/deployer/auto/{nom}.json"))
        if suivi.get("commit") != fiche.get("commit"):
            app["nouvelle_version"] = {"commit": suivi["commit"], "quand": suivi["quand"], "valide": suivi.get("valide") is True,
                                       **{k: suivi[k] for k in ("prs", "hors_pr", "nb_hors_pr", "erreur") if k in suivi}}
            if "valide" not in suivi:  # notée avant la vérification des PR : refaite au passage suivant
                app["nouvelle_version"]["en_attente"] = True
            try:  # mise en ligne automatique de cette version (surveiller.py) : lancée, ou son issue
                lancement = json.load(open(f"/var/lib/deployer/lancements/{nom}.json"))
                if lancement.get("commit") == suivi["commit"]:
                    app["nouvelle_version"]["auto"] = lancement.get("fin") or "en_cours"
            except (OSError, ValueError, AttributeError):
                pass
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    if vm:
        app["vm"] = {k: vm.get(k) for k in ("vmid", "ip", "etape", "erreur", "en_service")}
    if sortie:
        distante, machine, historique = releve_vm(nom, app["url"])
        ailleurs += historique
        if "renseignees" in distante:  # la liste et les réglages qui s'appliquent vraiment : ceux de sa VM
            app.pop("acces", None), app.pop("renseignees")
        apps.append({**distante, **app, "vm": {**app["vm"], **machine}})
        continue
    app.update(conteneur(f"app-{nom}", stats))
    image = docker("inspect", "-f", "{{.Config.Image}}", f"app-{nom}").strip()
    app["image"], app["techno"] = image, techno(image) if image else ""
    if image:
        app["image_taille"] = int(docker("image", "inspect", "-f", "{{.Size}}", image).strip() or 0)
    if not app["active"]:
        app["sante"] = "désactivée"
    elif app["etat"] == "running" and app.get("ip"):
        app["sante"], app["latence_ms"] = sante(app["ip"])
    else:
        app["sante"] = app["etat"]
    if fiche.get("donnees") and os.path.isdir(f"/srv/apps/{nom}/data"):
        app["taille_donnees"] = taille(f"/srv/apps/{nom}/data")
    base = fiche.get("base")
    app["bases"] = []  # serveurs à part (base.py) ou fichier SQLite dans les données
    for moteur in [base] if isinstance(base, str) else base or []:
        if moteur.startswith("sqlite:"):
            chemin = f"/srv/apps/{nom}/data/{moteur[7:]}"
            app["bases"].append({"moteur": moteur, "taille": os.path.getsize(chemin) if os.path.isfile(chemin) else 0})
        else:
            app["bases"].append({"moteur": moteur, "etat": docker("inspect", "-f", "{{.State.Status}}", f"base-{nom}-{moteur}").strip() or "absente",
                                 "taille": taille(f"/srv/apps/{nom}/base/{moteur}") if os.path.isdir(f"/srv/apps/{nom}/base/{moteur}") else 0})
    try:
        app["import"] = json.load(open(f"/var/lib/deployer/etat/imports/{nom}.json"))
    except (OSError, ValueError):
        pass
    app.pop("ip", None)
    apps.append(app)

plateforme = []
for nom in PLATEFORME:
    composant = {"nom": nom, **conteneur(nom, stats)}
    composant.pop("ip", None)
    plateforme.append(composant)

journal = subprocess.run(["journalctl", "-u", "deployer-synchro.service", "--since", "-7d", "-o", "cat", "--no-pager"],
                         capture_output=True, text=True, timeout=30).stdout
evenements = [l for l in journal.splitlines() if re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} ", l)]
evenements = sorted(evenements + ailleurs, key=lambda l: l[:19])[-80:]

secrets = "/etc/deployer/secrets"


def lire_lignes(chemin):
    try:
        return open(chemin).read().splitlines()
    except OSError:
        return []


def etat_chat():  # alertes support-dev : un corps vide est refusé (400) sans rien publier
    chat = dict(l.split("=", 1) for l in lire_lignes(f"{secrets}/chat.env") if "=" in l)
    if not chat.get("CHAT_URL") or not chat.get("CHAT_TOKEN"):
        return None
    requete = urllib.request.Request(f"{chat['CHAT_URL'].rstrip('/')}/support/deploy", method="POST", data=b"{}",
                                     headers={"Authorization": f"Bearer {chat['CHAT_TOKEN']}", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(requete, timeout=5).close()
        return "ok"
    except urllib.error.HTTPError as e:
        return {400: "ok", 404: "chat-a-mettre-a-jour", 401: "secret-refuse", 503: "desactive"}.get(e.code, f"erreur {e.code}")
    except OSError:
        return "injoignable"


synchro = systemd("deployer-synchro.service", "Result", "ExecMainExitTimestamp")
os_release = dict(l.strip().split("=", 1) for l in open("/etc/os-release") if "=" in l)
serveur = {
    "nom": os.uname().nodename,
    "adresse": (subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split() or [None])[0],
    "systeme": os_release.get("PRETTY_NAME", "").strip('"'),
    "noyau": os.uname().release,
    "docker": docker("version", "--format", "{{.Server.Version}}").strip(),
    "processeurs": os.cpu_count(),
    "charge": [round(c, 2) for c in os.getloadavg()],
    "processeur_pct": processeur(),
    "memoire": memoire(),
    "disques": (disq := disques()),
    "allume_depuis_s": float(open("/proc/uptime").read().split()[0]),
    "redemarrage_requis": os.path.exists("/run/reboot-required"),
    "certificat_https": certificat(f"tableau.{conf.get('DOMAINE_INTERNE')}"),
    "donnees_apps": taille("/srv/apps") if os.path.isdir("/srv/apps") else 0,
    "docker_disque": (dd := {d.get("Type"): taille_docker(d.get("Size")) for d in
                             (json.loads(l) for l in docker("system", "df", "--format", "{{json .}}").splitlines() if l.strip())}),
    "stockage": stockage(sum(d["utilise"] for d in disq), dd.get("Images"), dd.get("Build Cache")),
    "synchro": {"resultat": synchro.get("Result"), "fin": synchro.get("ExecMainExitTimestamp", "").lstrip("@") or None},
}
reglages = {
    "keycloak": os.path.exists(f"{secrets}/oauth2-proxy.env"),
    "certificats_ovh": os.path.exists(f"{secrets}/traefik-ovh.env"),
    "jeton_lecture": os.path.exists(f"{secrets}/github-lecture.token"),
    "domaine_interne": conf.get("DOMAINE_INTERNE"),
    "domaine_direct": conf.get("DOMAINE_DIRECT"),
    "vm_dediees": os.path.exists(f"{secrets}/proxmox.env"),  # sortir une app sur sa propre VM (vm.py)
    "supervision": bool(conf.get("HEARTBEAT_URL")),
    "sauvegardes": os.path.exists("/etc/systemd/system/deployer-sauvegarde.timer"),
    "mises_a_jour_auto": any(l.startswith("GITHUB_TOKEN=") for l in lire_lignes(f"{secrets}/tableau.env")),
    "chat": etat_chat(),
}

def github(url, jeton):
    requete = urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(requete, timeout=10) as reponse:
        return json.load(reponse)


def deploiements():  # derniers passages du bouton « Déployer » (GitHub ou tableau), pour suivre le sien
    jeton = next((l.split("=", 1)[1] for l in lire_lignes(f"{secrets}/tableau.env") if l.startswith("GITHUB_TOKEN=")), "")
    try:
        runs = github("https://api.github.com/repos/Murgat-Ingenierie/deployer/actions/workflows/deployer.yml/runs?per_page=8",
                      jeton)["workflow_runs"] if jeton else []
    except (OSError, ValueError, KeyError):
        return []
    return [{"titre": r["display_title"], "statut": r["status"], "conclusion": r["conclusion"],
             "url": r["html_url"], "quand": r["created_at"]} for r in runs]


def depots():  # dépôts que le serveur peut déployer (jeton de lecture), relus au plus toutes les 5 minutes
    cache = "/var/lib/deployer/depots.json"
    try:
        if time.time() - os.path.getmtime(cache) < 300:
            return json.load(open(cache))
    except (OSError, ValueError):
        pass
    jeton = "".join(lire_lignes(f"{secrets}/github-lecture.token")).strip()
    try:
        liste = sorted(r["full_name"] for r in github("https://api.github.com/user/repos?per_page=100", jeton)) if jeton else []
    except (OSError, ValueError, KeyError, TypeError):
        return []
    with open(cache, "w") as f:
        json.dump(liste, f)
    return liste


def depots_retires():  # dépôts des apps supprimées (registre des noms de synchro.sh) : leurs données restent sur le serveur
    liste = set()
    for chemin in glob.glob("/var/lib/deployer/noms/*"):
        nom = os.path.basename(chemin)
        if not os.path.exists(os.path.join(RACINE, "catalogue", f"{nom}.json")):
            try:  # fichiers parfois annotés à la main : ni l'encodage ni le texte libre ne doivent arrêter le relevé
                liste.add(open(chemin, errors="replace").read().strip())
            except (OSError, ValueError):
                pass
    return sorted(d for d in liste if re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", d))


def noms_pris():  # registre des noms (synchro.sh) : un nom reste à son dépôt, même après suppression de l'app
    return sorted(os.path.basename(c) for c in glob.glob("/var/lib/deployer/noms/*"))


def projets():  # dépôt -> e-mail de qui l'a créé (« Nouveau projet »), tant que l'app n'a jamais été publiée
    connus = {*noms_pris(), *(a["nom"] for a in apps)}
    return {d: q["email"] for d, q in deployeurs.items() if isinstance(q, dict) and q.get("projet") and d.split("/", 1)[1] not in connus}


def relies():  # nom -> date du dernier accès donné à un Claude (demandes.py)
    try:
        return {n: q for n, q in json.load(open("/var/lib/deployer/relies.json")).items() if isinstance(q, (int, float))}
    except (OSError, ValueError, AttributeError):
        return {}


# Publication arrêtée : ce relevé tourne sur son propre minuteur, il voit donc la synchronisation
# ne plus finir de passage (minuteur arrêté, script cassé…) et prévient support-dev, puis la reprise.
def surveiller_publication():
    chat = dict(l.split("=", 1) for l in lire_lignes(f"{secrets}/chat.env") if "=" in l)
    try:
        dernier = float(open("/var/lib/deployer/synchro-ok").read())
    except (OSError, ValueError):
        return  # pas encore de passage complet noté : rien à comparer
    suivi = "/var/lib/deployer/alerte-publication.json"
    arretee = json.load(open(suivi)).get("arretee", False) if os.path.exists(suivi) else False
    minutes = int((time.time() - dernier) / 60)
    if (minutes >= 20) == arretee or not chat.get("CHAT_URL") or not chat.get("CHAT_TOKEN"):
        return
    seule = conf.get("SEULE_APP")
    corps = {"event": "arret" if minutes >= 20 else "reprise", "app": seule or "plateforme",
             "dashboardUrl": f"https://tableau.{conf.get('DOMAINE_INTERNE')}/#/" + (f"apps/{seule}" if seule else "serveur")}
    if minutes >= 20:
        corps["minutes"] = minutes
    requete = urllib.request.Request(f"{chat['CHAT_URL'].rstrip('/')}/support/deploy", method="POST", data=json.dumps(corps).encode(),
                                     headers={"Authorization": f"Bearer {chat['CHAT_TOKEN']}", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(requete, timeout=5).close()
    except (urllib.error.URLError, OSError):
        return  # réessayé au relevé suivant
    with open(suivi, "w") as f:
        json.dump({"arretee": minutes >= 20}, f)


surveiller_publication()
passages = deploiements()
for app in apps:  # déploiement de ce dépôt en file ou en cours : sa version arrive, pas de second clic
    titre = f"Déployer {app.get('depot') or ''}".lower()
    if app.get("depot") and any(str(p.get("titre") or "").lower() == titre and p.get("statut") != "completed" for p in passages):
        app["deploiement_en_cours"] = True
        app.pop("nouvelle_version", None)
os.makedirs(os.path.dirname(SORTIE), mode=0o755, exist_ok=True)
temporaire = SORTIE + ".tmp"
with open(temporaire, "w") as f:
    json.dump({"genere": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
               "apps": apps, "plateforme": plateforme, "evenements": evenements[::-1],
               "serveur": serveur, "reglages": reglages,
               "deploiements": passages, "depots": depots(),
               "depots_retires": depots_retires(), "projets": projets(), "noms_pris": noms_pris(), "relies": relies()}, f, ensure_ascii=False)
os.chmod(temporaire, 0o644)
os.replace(temporaire, SORTIE)
