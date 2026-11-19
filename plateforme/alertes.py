# Prévient l'équipe dans le salon support-dev du chat (MurgaChat, POST /support/deploy) :
# - app en ligne : première publication ou nouvelle version, avec ses liens (app, code, tableau) ;
# - déploiement en échec : sur GitHub (secret, vérification…) ou sur le serveur (construction, démarrage…) ;
# - relecture à faire : branche revue/<nom> d'une app publique ou à données personnelles.
# Lancé par synchro.sh à chaque passage, en root. Chaque événement n'est annoncé qu'une fois ; un
# échec qui se répète à chaque passage aussi. Rien sans /etc/deployer/secrets/chat.env.
import json, os, re, subprocess, time, urllib.error, urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS, ETAT = "/etc/deployer/secrets", "/var/lib/deployer/alertes.json"
DEPOT_PLATEFORME = "Murgat-Ingenierie/deployer"
NOM = r"[a-z0-9][a-z0-9-]{0,40}"


def lire_env(chemin):
    try:
        return dict(l.strip().split("=", 1) for l in open(chemin) if "=" in l and not l.startswith("#"))
    except OSError:
        return {}


chat = lire_env(f"{SECRETS}/chat.env")
if not chat.get("CHAT_URL") or not chat.get("CHAT_TOKEN"):
    raise SystemExit(0)
conf = lire_env(f"{RACINE}/plateforme/config.env")
DOMAINE = conf.get("DOMAINE_INTERNE", "").strip('"')
etat = json.load(open(ETAT)) if os.path.exists(ETAT) else {}
premier_passage = not etat
for cle in ("annonces", "echecs", "runs", "revues"):
    etat.setdefault(cle, {} if cle != "runs" else [])


def fiche(nom):
    try:
        return json.load(open(f"{RACINE}/catalogue/{nom}.json"))
    except (OSError, ValueError):
        return {}


def liens(nom, f):
    sous = "relue." if f.get("voie") == "relue" else ""
    l = {"appUrl": f"https://{nom}.{sous}{DOMAINE}", "dashboardUrl": f"https://tableau.{DOMAINE}/#/apps/{nom}"}
    if f.get("depot"):
        l["repoUrl"] = f"https://github.com/{f['depot']}"
    return l


def envoyer(corps):
    if premier_passage:
        return  # premier passage : on prend l'état actuel pour acquis, sans tout annoncer
    requete = urllib.request.Request(f"{chat['CHAT_URL'].rstrip('/')}/support/deploy", method="POST",
                                     data=json.dumps(corps).encode(),
                                     headers={"Authorization": f"Bearer {chat['CHAT_TOKEN']}", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(requete, timeout=10).close()
        print(f"alertes : {corps['event']} {corps['app']} envoyé au chat", flush=True)
    except (urllib.error.URLError, OSError) as e:
        print(f"alertes : {corps['event']} {corps['app']} non envoyé ({e})", flush=True)


def echec(nom, raison, **autres):
    if etat["echecs"].get(nom) == raison:
        return  # déjà annoncé : la synchronisation réessaie toutes les 5 minutes
    etat["echecs"][nom] = raison
    envoyer({"event": "echec", "app": nom, "reason": raison, **liens(nom, fiche(nom)), **autres})


if premier_passage:  # les apps déjà en ligne ne sont pas annoncées comme nouvelles
    for chemin in os.listdir(f"{RACINE}/catalogue"):
        if chemin.endswith(".json") and (f := fiche(chemin[:-5])).get("nom"):
            etat["annonces"][f["nom"]] = (f.get("commit") or "")[:7] or f.get("image", "")

# 1. Ce que le serveur a fait depuis le dernier passage (journal de deployer-synchro).
commande = ["journalctl", "-u", "deployer-synchro.service", "-o", "cat", "--no-pager", "--show-cursor"]
commande += [f"--after-cursor={etat['curseur']}"] if etat.get("curseur") else ["-n", "0"]
lignes = subprocess.run(commande, capture_output=True, text=True, timeout=30).stdout.splitlines()
if lignes and lignes[-1].startswith("-- cursor: "):
    etat["curseur"] = lignes.pop()[len("-- cursor: "):]
RAISONS = [(r"construction de l'image impossible|image introuvable|l'image doit déclarer|étiquette traefik", "construction"),
           (r"récupération de .* impossible", "depot"), (r"le conteneur ne démarre pas", "demarrage")]
for ligne in lignes:
    texte = ligne[20:] if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", ligne) else ""
    if m := re.fullmatch(rf"({NOM}) : publiée \(voie \w+\)", texte):
        nom = m.group(1)
        f = fiche(nom)
        version = (f.get("commit") or "")[:7] or f.get("image", "")
        etat["echecs"].pop(nom, None)
        if etat["annonces"].get(nom) != version:
            etat["annonces"][nom] = version
            envoyer({"event": "en-ligne", "app": nom, **({"version": version} if re.fullmatch(r"[0-9a-f]{7}", version) else {}),
                     **liens(nom, f)})
    elif m := re.match(rf"refusée : ({NOM}) : ", texte):
        echec(m.group(1), "refus")
    elif m := re.match(rf"({NOM}) : ", texte):
        for motif, raison in RAISONS:
            if re.search(motif, texte):
                echec(m.group(1), raison)

# 2. Déploiements en échec sur GitHub (avant d'arriver au serveur).
jeton = lire_env(f"{SECRETS}/tableau.env").get("GITHUB_TOKEN", "")
ETAPES = {"Récupérer l'app": "depot", "Chercher des secrets dans le code": "secret", "Vérification indépendante": "verification"}
if jeton:
    def api(chemin):
        requete = urllib.request.Request(f"https://api.github.com/repos/{DEPOT_PLATEFORME}/{chemin}",
                                         headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json"})
        return json.load(urllib.request.urlopen(requete, timeout=15))
    try:
        for run in api("actions/workflows/deployer.yml/runs?status=failure&per_page=10")["workflow_runs"]:
            if run["id"] in etat["runs"] or time.time() - time.mktime(time.strptime(run["created_at"], "%Y-%m-%dT%H:%M:%SZ")) > 86400:
                continue
            etat["runs"] = (etat["runs"] + [run["id"]])[-50:]
            m = re.match(r"Déployer ([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)", run.get("display_title", ""))
            nom = re.sub(r"[^a-z0-9-]", "-", m.group(2).lower()).strip("-")[:41] if m else ""
            if not re.fullmatch(NOM, nom):
                continue
            etapes = [e["name"] for j in api(f"actions/runs/{run['id']}/jobs")["jobs"] for e in j.get("steps", []) if e.get("conclusion") == "failure"]
            raison = next((ETAPES[e] for e in etapes if e in ETAPES), "autre")
            envoyer({"event": "echec", "app": nom, "reason": raison, "detailUrl": run["html_url"],
                     "repoUrl": f"https://github.com/{m.group(1)}/{m.group(2)}"})
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        print(f"alertes : déploiements GitHub illisibles ({e})", flush=True)

# 3. Relectures à faire : branches revue/<nom> du dépôt de la plateforme.
sortie = subprocess.run(["git", "-C", RACINE, "ls-remote", "origin", "refs/heads/revue/*"],
                        capture_output=True, text=True, timeout=30)
if sortie.returncode == 0:
    branches = dict(reversed(l.split("\trefs/heads/revue/")) for l in sortie.stdout.splitlines() if "\trefs/heads/revue/" in l)
    for nom, sha in branches.items():
        if re.fullmatch(NOM, nom) and etat["revues"].get(nom) != sha:
            etat["revues"][nom] = sha
            envoyer({"event": "relecture", "app": nom, **liens(nom, fiche(nom)),
                     "detailUrl": f"https://github.com/{DEPOT_PLATEFORME}/compare/main...revue/{nom}?expand=1"})
    etat["revues"] = {n: s for n, s in etat["revues"].items() if n in branches}

etat["annonces"] = {n: v for n, v in etat["annonces"].items() if os.path.exists(f"{RACINE}/catalogue/{n}.json")}
with open(f"{ETAT}.tmp", "w") as f:
    json.dump(etat, f)
os.replace(f"{ETAT}.tmp", ETAT)
