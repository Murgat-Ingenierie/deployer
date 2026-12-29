# Sort une app de la VM commune : une VM Proxmox à elle seule, à l'adresse https://<nom>.<DOMAINE_DIRECT>.
# Sa VM fait tourner la même plateforme que la VM commune, limitée à cette app (/etc/deployer/vm.env) : une
# fois sortie, ni son trafic ni sa connexion ne passent par la VM commune, qui ne fait plus que la gérer.
# L'app reste en service ici jusqu'à la bascule, et y repart avec ses données si sa VM ne fait pas ses preuves.
#   vm.py sortir <nom>                             bouton du tableau (root, lancé par demandes.py) ; relançable après
#                                                  un échec ou une coupure ; sur une app déjà sortie, remet sa VM à
#                                                  niveau (secrets de la plateforme ou installer.sh changés)
#   vm.py revenir <nom>                            l'inverse, à la main : l'app repart ici avec ses données
#   vm.py etat <nom>                               état relevé par sa VM, sur la sortie (etat.py)
#   vm.py transmettre <nom> <demande> [<fichier>]  demande du tableau, à appliquer par sa VM (demandes.py)
# Marque de chaque app, dans /var/lib/deployer/vms/<nom>.json : adresse et numéro de sa VM, étape en cours,
# erreur, et « en_service » : vrai, elle tourne là-bas et synchro.sh ne la publie plus ici.
# Installation, une fois : plateforme/vm-dediees et README, « Sortir une app sur sa propre VM ».
import fcntl, glob, hashlib, json, os, re, shlex, socket, ssl, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARQUES, SECRETS, DEMANDES = "/var/lib/deployer/vms", "/etc/deployer/secrets", "/var/lib/deployer/demandes"
VERROU = "/run/deployer-synchro.lock"  # celui de synchro.sh
CLE = f"{SECRETS}/vm.cle"  # clé ssh vers les VM des apps, créée à la première sortie
OVH = "https://eu.api.ovh.com/1.0"
GO = 2**30
PROCESSEURS, MEMOIRE, DISQUE = 2, 4, 32  # taille d'une VM (Go, sans ses données) ; ensuite, elle se change dans Proxmox
# Réglages de la machine et secrets de la plateforme utiles à une seule app. Jamais ceux qui pilotent la
# plateforme (tableau.env, traefik-ovh.env, github-webhook.env, proxmox.env).
COMMUNS = ["etc/docker/daemon.json", "etc/apt/keyrings/docker.asc", "etc/apt/sources.list.d/docker.list",
           "etc/apt/apt.conf.d/52deployer-unattended", "etc/deployer/secrets/oauth2-proxy.env",
           "etc/deployer/secrets/github-lecture.token", "etc/deployer/secrets/chat.env"]
# vm.env d'abord : sans lui, la première synchro publierait toutes les apps du catalogue sur cette VM. « _ » : aucune
# app, celle d'un essai raté est retirée (Docker l'a relancée avec la VM).
# resolv.conf : parefeu.sh y lit le DNS du routeur, que le résolveur local de systemd cacherait.
INSTALLER = """set -eu
cloud-init status --wait >/dev/null || [ $? = 2 ]
printf 'SEULE_APP=%s\\nHOTE=%s\\n' "$1" "$2" >/etc/deployer/vm.env
[ "$1" != _ ] || docker ps -aq --filter label=deployer.app | xargs -r docker rm -f >/dev/null
ln -sf ../run/systemd/resolve/resolv.conf /etc/resolv.conf
timedatectl set-timezone Europe/Paris
export DEBIAN_FRONTEND=noninteractive
apt() { apt-get -q -o DPkg::Lock::Timeout=300 "$@" >/dev/null; }
apt update
apt install -y ca-certificates curl git iptables qemu-guest-agent unattended-upgrades \\
  docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
[ -d /srv/deployer/.git ] || git clone -q https://github.com/Murgat-Ingenierie/deployer.git /srv/deployer
"""
# Attend la fin d'une synchro commencée avant le changement de vm.env, puis en lance une ; sa raison en cas d'échec.
SYNCHRO = ("flock /run/deployer-synchro.lock true; systemctl start deployer-synchro.service || "
           "{ journalctl -u deployer-synchro -n 4 -o cat --no-pager >&2; exit 1; }")


def lire_env(chemin):
    return {c: v.strip('"') for c, v in (l.strip().split("=", 1) for l in open(chemin) if "=" in l and not l.startswith("#"))}


CONF = lire_env(f"{RACINE}/plateforme/config.env")


def lire(nom):
    with open(f"{MARQUES}/{nom}.json") as f:
        return json.load(f)


def noter(vm, **champs):
    vm.update(champs)
    os.makedirs(MARQUES, mode=0o700, exist_ok=True)
    chemin = f"{MARQUES}/{vm['nom']}.json"
    with open(f"{chemin}.tmp", "w") as f:
        json.dump(vm, f, ensure_ascii=False)
    os.replace(f"{chemin}.tmp", chemin)
    os.sync()  # « en_service » perdu dans une coupure ferait repartir l'app ici, sur d'anciennes données
    if "etape" in champs:
        print(f"{vm['nom']} : {vm['erreur'] or vm['etape'] or ('en service sur sa propre VM' if vm['en_service'] else 'de retour sur la VM commune')}", flush=True)
        subprocess.run(["systemctl", "start", "--no-block", "deployer-etat.service"])  # le tableau suit


def proxmox(methode, chemin, **champs):
    """API Proxmox, avec un jeton limité au pool « deployer » ; une tâche lancée est attendue."""
    contexte = ssl.create_default_context(cafile=f"{SECRETS}/proxmox-ca.pem")
    contexte.verify_flags &= ~ssl.VERIFY_X509_STRICT  # l'autorité de Proxmox n'a pas l'extension « key usage »
    requete = urllib.request.Request(f"{CONF['PROXMOX_URL']}/api2/json{chemin}", method=methode,
                                     data=urllib.parse.urlencode(champs).encode() if champs else None,
                                     headers={"Authorization": "PVEAPIToken=" + lire_env(f"{SECRETS}/proxmox.env")["PROXMOX_JETON"]})
    try:
        with urllib.request.urlopen(requete, timeout=30, context=contexte) as reponse:
            resultat = json.load(reponse)["data"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Proxmox refuse {methode} {chemin} : {e.reason} {e.read().decode(errors='replace')[:300]}") from e
    if isinstance(resultat, str) and resultat.startswith("UPID:"):
        while (tache := proxmox("GET", f"/nodes/{resultat.split(':')[1]}/tasks/{resultat}/status"))["status"] != "stopped":
            time.sleep(1)
        if not tache["exitstatus"].startswith(("OK", "WARNINGS")):
            raise RuntimeError(f"Proxmox : {tache['exitstatus']}")
    return resultat


def qemu(methode, vm, chemin, **champs):  # sur le nœud où elle est : créée sur PROXMOX_NOEUD, elle est ensuite migrée à la main
    noeud = next((m["node"] for m in proxmox("GET", "/cluster/resources?type=vm") if m["vmid"] == vm["vmid"]), None)
    if not noeud:
        raise RuntimeError(f"la VM {vm['vmid']} n'est plus dans Proxmox, ou plus dans son groupe « deployer »")
    return proxmox(methode, f"/nodes/{noeud}/qemu/{vm['vmid']}/{chemin}", **champs)


def ovh(methode, chemin, corps=None):  # même clé d'API que les certificats de Traefik
    cles, url = lire_env(f"{SECRETS}/traefik-ovh.env"), f"{OVH}/domain/zone/{CONF['DOMAINE_DIRECT']}{chemin}"
    donnees = json.dumps(corps) if corps else ""
    with urllib.request.urlopen(f"{OVH}/auth/time", timeout=15) as reponse:
        heure = reponse.read().decode()
    signature = "+".join([cles["OVH_APPLICATION_SECRET"], cles["OVH_CONSUMER_KEY"], methode, url, donnees, heure])
    requete = urllib.request.Request(url, method=methode, data=donnees.encode() or None, headers={
        "Content-Type": "application/json", "X-Ovh-Application": cles["OVH_APPLICATION_KEY"], "X-Ovh-Consumer": cles["OVH_CONSUMER_KEY"],
        "X-Ovh-Timestamp": heure, "X-Ovh-Signature": "$1$" + hashlib.sha1(signature.encode()).hexdigest()})
    try:
        with urllib.request.urlopen(requete, timeout=30) as reponse:
            return json.load(reponse)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"OVH refuse {methode} {chemin} : {e.read().decode(errors='replace')[:300]}") from e


def docker(*args):
    r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=180)
    if r.returncode:
        raise RuntimeError(f"docker {args[0]} : {r.stderr.strip()[-300:]}")
    return r.stdout.split()


def ssh(vm, commande, **options):
    """Commande lancée en root sur la VM de l'app ; sa sortie."""
    r = subprocess.run(["ssh", "-F", "none", "-i", CLE, "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "ServerAliveInterval=15",
                        "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={MARQUES}/{vm['nom']}.hote",
                        f"root@{vm['ip']}", commande], stderr=subprocess.PIPE, **{"stdout": subprocess.PIPE, "timeout": 1200, **options})
    if r.returncode:
        raise RuntimeError(f"VM {vm['ip']} : {r.stderr.decode(errors='replace').strip()[-400:] or f'code {r.returncode}'}")
    return (r.stdout or b"").decode()


def envoyer(vm, source, commande):
    """Sortie de la commande « source », lancée ici, reçue par « commande » sur la VM de l'app."""
    with subprocess.Popen(source, stdout=subprocess.PIPE) as p:
        ssh(vm, commande, stdin=p.stdout)
    if p.returncode:
        raise RuntimeError(f"{source[0]} : code {p.returncode}")


def envoyer_fichiers(vm, chemins):  # propriétaires par numéro : un même nom n'a pas forcément le même sur les deux VM
    envoyer(vm, ["tar", "-C", "/", "--numeric-owner", "-c", *(c for c in chemins if os.path.exists(f"/{c}"))], "tar -C / --numeric-owner -x")


def recevoir_fichiers(vm, chemins):
    with subprocess.Popen(["tar", "-C", "/", "--numeric-owner", "-x"], stdin=subprocess.PIPE) as p:
        ssh(vm, f"cd / && ls -d {' '.join(chemins)} 2>/dev/null | tar --numeric-owner -c -T -", stdout=p.stdin)
    if p.returncode:
        raise RuntimeError(f"tar : code {p.returncode}")


def envoyer_images(vm, conteneurs):  # les mêmes images qu'ici : rien à reconstruire ni à télécharger
    envoyer(vm, ["docker", "save", *sorted(set(docker("inspect", "-f", "{{.Config.Image}}", *conteneurs)))], "docker load")


def attendre(essai, secondes, sinon):
    fin = time.time() + secondes
    while not essai():
        if time.time() > fin:
            raise RuntimeError(sinon)
        time.sleep(3)


def repond(vm):
    try:
        return ssh(vm, "echo oui", timeout=20).strip() == "oui"
    except (RuntimeError, subprocess.TimeoutExpired):
        return False


def publique(url):  # comme la voit un navigateur : la page, puis le code et l'adresse où l'on arrive
    return subprocess.run(["curl", "-sL", "-m", "15", "-w", " %{http_code} %{url_effective}", url], capture_output=True, text=True).stdout


def retour(vm):  # où Keycloak renvoie après la connexion (compose.yml) ; le relais public mène de là chez l'app
    return f"https://auth.{CONF['DOMAINE_INTERNE']}/vm/{vm['hote']}"


def verifier_keycloak(vm):  # adresses de retour : à autoriser une fois pour toutes dans Keycloak
    demande = urllib.parse.urlencode({"client_id": "deployer-apps", "response_type": "code", "scope": "openid", "redirect_uri": retour(vm),
                                      "code_challenge": "x" * 43, "code_challenge_method": "S256"})
    try:
        urllib.request.urlopen(f"{CONF['KEYCLOAK_ISSUER']}/protocol/openid-connect/auth?{demande}", timeout=15).close()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Keycloak refuse l'adresse de retour {retour(vm)} : l'autoriser dans son client « deployer-apps »") from e


def relais_pret(vm):  # retour de connexion compris : il doit aboutir sur sa VM, qui ne publie encore rien
    vu = publique(retour(vm))
    return vu.startswith("404 page not found") and vu.endswith(f" 404 https://{vm['hote']}/oauth2/callback")


def adresse_libre():
    debut, fin = CONF["VM_ADRESSES"].split("-")
    reseau, premier = debut.rsplit(".", 1)
    prises = {json.load(open(m)).get("ip") for m in glob.glob(f"{MARQUES}/*.json")}
    for ip in (f"{reseau}.{n}" for n in range(int(premier), int(fin) + 1)):
        if ip in prises:
            continue
        subprocess.run(["ping", "-c", "1", "-W", "1", ip], capture_output=True)
        if "lladdr" not in subprocess.run(["ip", "neigh", "show", ip], capture_output=True, text=True).stdout:  # muette au ping aussi
            return ip
    raise RuntimeError(f"plus d'adresse libre pour une VM (VM_ADRESSES : {CONF['VM_ADRESSES']})")


def poser_dns(vm):
    enregistrements = ovh("GET", f"/record?subDomain={vm['nom']}")
    if enregistrements and enregistrements != [vm.get("dns")]:
        raise RuntimeError(f"l'adresse {vm['hote']} est déjà prise (zone DNS chez OVH)")
    if not enregistrements:
        relais = socket.gethostbyname(f"tableau.{CONF['DOMAINE_INTERNE']}")
        noter(vm, dns=ovh("POST", "/record", {"fieldType": "A", "subDomain": vm["nom"], "target": relais, "ttl": 300})["id"])
    ovh("POST", "/refresh")


def creer(vm):
    """La VM de l'app, démarrée. Une VM de ce nom qui n'est pas celle de la marque n'est jamais reprise : ses
    données seraient écrasées."""
    noeud = f"/nodes/{CONF['PROXMOX_NOEUD']}"
    donnees = subprocess.run(["du", "-s", "--block-size=1G", f"/srv/apps/{vm['nom']}"], capture_output=True, text=True).stdout.split()
    disque = DISQUE + int(donnees[0] if donnees else 0)
    machine = next((m for m in proxmox("GET", "/cluster/resources?type=vm") if m.get("name") == vm["nom"]), None)
    if machine and machine["vmid"] != vm.get("vmid"):
        raise RuntimeError(f"une VM « {vm['nom']} » existe déjà dans Proxmox (VM {machine['vmid']}), sans marque ici. Elle a peut-être les données "
                           "en service : lire le README (« Sortir une app sur sa propre VM ») avant d'y toucher")
    if not machine:  # place à prendre sur le nœud où elle est créée
        memoire, place = proxmox("GET", f"{noeud}/status")["memory"], proxmox("GET", f"{noeud}/storage/local-lvm/status")["avail"]
        libre = memoire["total"] - memoire["used"]  # « free » oublie le cache, que Linux rend à la demande
        if libre < 2 * MEMOIRE * GO or place < 2 * disque * GO:
            raise RuntimeError(f"plus assez de place sur {CONF['PROXMOX_NOEUD']} : {libre // GO} Go de mémoire et {place // GO} Go de disque libres")
        if os.path.exists(f"{MARQUES}/{vm['nom']}.hote"):  # clé d'une VM précédente
            os.remove(f"{MARQUES}/{vm['nom']}.hote")
        if not os.path.exists(CLE):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "deployer", "-f", CLE], check=True)
        noter(vm, vmid=int(proxmox("GET", "/cluster/nextid")))
        # Processeur : ce que les deux nœuds ont en commun. « host » gênerait une migration à chaud ; MongoDB veut AVX.
        proxmox("POST", f"{noeud}/qemu", vmid=vm["vmid"], name=vm["nom"], pool="deployer", ostype="l26",
                description=f"App {vm['nom']} du deployer, https://{vm['hote']} (plateforme/vm.py)", protection=1, agent=1,
                cpu="x86-64-v3", cores=PROCESSEURS, memory=MEMOIRE * 1024, scsihw="virtio-scsi-single", serial0="socket", vga="serial0",
                scsi0="local-lvm:0,import-from=local:import/debian-13-genericcloud-amd64.qcow2,discard=on,iothread=1",
                ide2="local-lvm:cloudinit", boot="order=scsi0", net0="virtio,bridge=vmbr0", ipconfig0=f"ip={vm['ip']}/16,gw=172.16.0.1",
                nameserver="172.16.0.1", ciuser="root", sshkeys=urllib.parse.quote(open(f"{CLE}.pub").read().strip(), safe=""))
    if not machine or machine.get("maxdisk", 0) < disque * GO:  # un disque ne se réduit pas
        qemu("PUT", vm, "resize", disk="scsi0", size=f"{disque}G")
    demarrer(vm)


def demarrer(vm):  # et rallumée avec son nœud
    qemu("PUT", vm, "config", onboot=1)
    if qemu("GET", vm, "status/current")["status"] != "running":
        qemu("POST", vm, "status/start")


def installer(vm):
    attendre(lambda: repond(vm), 300, f"la VM {vm['vmid']} ({vm['ip']}) ne répond pas : voir sa console dans Proxmox")
    relais_chat = ["etc/deployer/secrets/relais-chat.env"] if vm["nom"] in CONF["CHAT_APPS"].split() else []
    envoyer_fichiers(vm, COMMUNS + relais_chat)
    ssh(vm, f"bash -s {vm['nom'] if vm['en_service'] else '_'} {vm['hote']}", input=INSTALLER.encode())
    ssh(vm, f"flock {VERROU} git -C /srv/deployer pull --ff-only -q; bash /srv/deployer/plateforme/installer.sh >/dev/null; {SYNCHRO}")


def conteneurs(nom):  # l'app d'abord, puis ses serveurs de base
    return [c for genre in ("app", "base") for c in docker("ps", "-aq", "--filter", f"label=deployer.{genre}={nom}")]


def chemins(nom):
    """Ce qui suit l'app d'une VM à l'autre. « recharge » et « acces » avec les données : sans eux, base.py rechargerait
    la base de départ par-dessus, et l'app s'ouvrirait à tous les comptes."""
    return [f"srv/apps/{nom}", f"etc/deployer/secrets/apps/{nom}.env", f"etc/deployer/secrets/apps/{nom}.base",
            *(f"var/lib/deployer/{c}" for c in (f"acces/{nom}.json", f"noms/{nom}", f"bases-initiales/{nom}", f"bases-initiales/{nom}.recharge"))]


def servir(vm, app):  # l'app que publie sa VM ; « _ » : aucune, conteneurs retirés
    ssh(vm, f"sed -i 's/^SEULE_APP=.*/SEULE_APP={app}/' /etc/deployer/vm.env; {SYNCHRO}")


def en_ligne(vm):
    return any(a["nom"] == vm["nom"] and a.get("sante") == "ok" for a in json.loads(etat(vm))["apps"])


def basculer(vm):
    """L'app s'arrête ici et repart sur sa VM avec ses données, sous le verrou de synchro.sh. À tout instant, la marque
    (« en_service ») dit où elle tourne : même après une coupure, elle ne repart jamais aux deux endroits."""
    nom, copie = vm["nom"], [*chemins(vm["nom"]), "var/lib/deployer/deployeurs.json"]
    with open(VERROU, "w") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        # Une version que cette VM n'a pas pu installer ne s'installerait pas non plus là-bas : l'app ne tournerait plus nulle part.
        fiche = json.load(open(f"{RACINE}/catalogue/{nom}.json"))
        version = f"local/{nom}:{fiche['commit'][:12]}" if fiche.get("depot") else fiche["image"]
        if docker("inspect", "-f", "{{.Config.Image}}", f"app-{nom}") != [version]:
            raise RuntimeError("la version en ligne n'est pas celle du catalogue : attendre la fin de sa mise en ligne, ou régler son échec d'abord")
        envoyer_images(vm, conteneurs(nom))
        ssh(vm, "rm -rf " + " ".join(f"/{c}" for c in copie))  # celle d'un essai précédent
        # Conteneurs retirés, pas seulement arrêtés : jusqu'à « en_service », la prochaine synchro relance l'app ici.
        # shortcut: copie d'un bloc, app arrêtée ; rsync en deux passes si des données dépassent 10 Go.
        docker("rm", "-f", f"app-{nom}")  # comme synchro.sh à chaque nouvelle version
        for base in conteneurs(nom):
            docker("stop", "-t", "60", base)
            docker("rm", base)
        envoyer_fichiers(vm, copie)
        noter(vm, en_service=True, etape="Vérification")
        try:
            servir(vm, nom)
            attendre(lambda: en_ligne(vm), 180, "l'app ne répond pas sur sa VM (/healthz)")
            attendre(lambda: f" 200 {CONF['KEYCLOAK_ISSUER']}/" in publique(f"https://{vm['hote']}/"), 60, f"https://{vm['hote']} ne mène pas à la connexion Keycloak")
        except Exception:
            try:
                servir(vm, "_")
            except (RuntimeError, subprocess.TimeoutExpired):  # injoignable : éteinte pour de bon
                qemu("PUT", vm, "config", onboot=0)
                qemu("POST", vm, "status/stop")
            noter(vm, en_service=False)
            raise
        noter(vm, etape=None)


def sortir(nom):
    vm = {"en_service": False, **(lire(nom) if os.path.exists(f"{MARQUES}/{nom}.json") else {}),
          "nom": nom, "hote": f"{nom}.{CONF['DOMAINE_DIRECT']}", "erreur": None}
    try:
        if vm["en_service"]:  # sa VM est remise à niveau ; l'app y démarre si la sortie a été coupée juste après la copie
            demarrer(vm)
            installer(vm)
            return noter(vm, etape=None)
        noter(vm, etape="Dans la file : une sortie à la fois")
        with open(f"{MARQUES}/verrou", "w") as verrou:  # une à la fois : deux VM pourraient choisir la même adresse
            fcntl.flock(verrou, fcntl.LOCK_EX)
            if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,39}[a-z0-9])?", nom):
                raise RuntimeError(f"« {nom} » ne peut pas être une adresse web")
            if not docker("ps", "-q", "--filter", f"name=^app-{nom}$"):
                raise RuntimeError("l'app doit être en ligne pour être sortie")
            if subprocess.run(["systemctl", "is-active", "--quiet", f"deployer-import-{nom}.service"]).returncode == 0:
                raise RuntimeError("une base est en cours de chargement : attendre la fin")
            noter(vm, etape="Création de sa machine", ip=vm["ip"] if vm.get("vmid") else adresse_libre())
            verifier_keycloak(vm)
            poser_dns(vm)
            creer(vm)
            noter(vm, etape="Installation")
            installer(vm)
            attendre(lambda: relais_pret(vm), 600, f"{retour(vm)} n'arrive pas jusqu'à sa VM : voir les relais (plateforme/vm-dediees) et le DNS")
            subprocess.run(["systemctl", "start", "deployer-synchro.service"])  # version publiée entre-temps : installée ici d'abord
            noter(vm, etape="Copie des données")
            try:
                basculer(vm)
            finally:  # réussi : l'ancienne adresse renvoie vers la nouvelle ; raté : l'app repart ici
                subprocess.run(["systemctl", "start", "deployer-synchro.service"])
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as e:
        noter(vm, erreur=str(e)[-500:], etape=None)
        sys.exit(1)


def revenir(nom):
    """L'app s'arrête sur sa VM, qui reste allumée, et repart ici avec ses données. Copie ratée : elle repart là-bas."""
    vm, donnees = lire(nom), f"/srv/apps/{nom}"
    if not vm["en_service"]:
        sys.exit(f"{nom} tourne déjà sur la VM commune")
    try:
        ssh(vm, f"docker stop app-{nom}; docker ps -q --filter label=deployer.base={nom} | xargs -r docker stop -t 60")
        servir(vm, "_")
        if os.path.exists(donnees):  # copie d'avant la sortie, gardée à côté
            os.rename(donnees, f"{donnees}.avant-{int(time.time())}")
        recevoir_fichiers(vm, chemins(nom))
    except BaseException:
        servir(vm, nom)
        raise
    noter(vm, en_service=False, etape=None, erreur=None)
    subprocess.run(["systemctl", "start", "deployer-synchro.service"])


def etat(vm):  # refait à l'instant : un réglage tout juste transmis s'y voit
    return ssh(vm, "systemctl start deployer-etat.service; cat /var/lib/deployer/etat/etat.json", timeout=40)


def transmettre(nom, *fichiers):
    # Catalogue à jour d'abord : la demande peut porter sur une clé ou une base ajoutée il y a une minute.
    ssh(lire(nom), f"flock -n {VERROU} git -C /srv/deployer pull --ff-only -q || true")
    for chemin in reversed(fichiers):  # la demande après son fichier : sa VM la traite dès qu'elle la voit
        cible = shlex.quote(f"{DEMANDES}/{os.path.basename(chemin)}")
        with open(chemin, "rb") as f:
            ssh(lire(nom), f"cat >{cible}.tmp && mv {cible}.tmp {cible}", stdin=f)


if __name__ == "__main__":
    action, app, *reste = sys.argv[1:]
    if action == "sortir":
        sortir(app)
    elif action == "revenir":
        revenir(app)
    elif action == "etat":
        print(etat(lire(app)))
    elif action == "transmettre":
        transmettre(app, *reste)
