# Prévient l'équipe dans le salon support-dev du chat (MurgaChat, POST /support/deploy) :
# - app en ligne : sa première publication seulement (les mises à jour restent silencieuses) ;
# - déploiement en échec : sur GitHub (secret, vérification…) ou sur le serveur (construction,
#   démarrage…), avec la raison exacte (champ detail) et les liens (détail, code, tableau) ;
# - contrôles avant fusion d'une app du socle (controler.yml) pas allés au bout : dépôt illisible, délai, rapport non
#   écrit (une app à corriger n'est pas un échec : son Claude lit le rapport dans son dépôt) ;
# Lancé par synchro.sh à chaque passage, en root. Chaque événement n'est annoncé qu'une fois ; un
# échec qui se répète à chaque passage aussi. Rien sans /etc/deployer/secrets/chat.env.
import json, os, re, subprocess, sys, time, urllib.error, urllib.request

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
for cle in ("annonces", "echecs", "runs"):
    etat.setdefault(cle, {} if cle != "runs" else [])


def fiche(nom):
    try:
        return json.load(open(f"{RACINE}/catalogue/{nom}.json"))
    except (OSError, ValueError):
        return {}


def court(texte):  # le chat prend 400 caractères au plus, sur une ligne
    texte = " ".join(texte.split())
    return texte if len(texte) <= 400 else texte[:399] + "…"


class SansSuivre(urllib.request.HTTPRedirectHandler):  # le jeton GitHub ne suit pas la redirection
    def redirect_request(self, *args, **kwargs):
        return None


def liens(nom, f):
    l = {"appUrl": f"https://{os.environ.get('HOTE') or f'{nom}.{DOMAINE}'}", "dashboardUrl": f"https://tableau.{DOMAINE}/#/apps/{nom}"}
    if f.get("depot"):
        l["repoUrl"] = f"https://github.com/{f['depot']}"
    return l


def envoyer(corps):
    if premier_passage:
        return  # premier passage : on prend l'état actuel pour acquis, sans tout annoncer
    if os.environ.get("HOTE") and corps.get("detail"):  # app sur sa propre VM (vm.py) : c'est là qu'il faut regarder
        corps["detail"] = court(f"VM de {os.environ['HOTE']} : {corps['detail']}")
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
    envoyer({"event": "echec", "app": nom, "reason": raison, **liens(nom, fiche(nom)),
             **{k: court(v) if k == "detail" else v for k, v in autres.items()}})


# « alertes.py pare-feu <détail> » : le contrôle du pare-feu des conteneurs a échoué (deployer-isolement,
# chaque jour et après chaque démarrage). Annoncé à chaque fois : un réseau local ouvert ne doit pas passer inaperçu.
if sys.argv[1:2] == ["pare-feu"]:
    premier_passage = False
    envoyer({"event": "echec", "app": "pare-feu", "reason": "autre", "dashboardUrl": f"https://tableau.{DOMAINE}/",
             "detail": court("pare-feu des conteneurs en défaut (essais/isolement.sh) : " + " ".join(sys.argv[2:]))})
    raise SystemExit(0)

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
           (r"récupération de .* impossible", "depot"), (r"le conteneur ne démarre pas|^\S+ : base : ", "demarrage"),
           (r"date de revue dépassée", "refus")]
for ligne in lignes:
    texte = ligne[20:] if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", ligne) else ""
    if m := re.fullmatch(rf"({NOM}) : publiée \(voie \w+\)", texte):
        nom = m.group(1)
        f = fiche(nom)
        version = (f.get("commit") or "")[:7] or f.get("image", "")
        etat["echecs"].pop(nom, None)
        if nom not in etat["annonces"]:  # première mise en ligne seulement
            envoyer({"event": "en-ligne", "app": nom, **({"version": version} if re.fullmatch(r"[0-9a-f]{7}", version) else {}),
                     **liens(nom, f)})
        etat["annonces"][nom] = version
    elif m := re.match(rf"refusée : ({NOM}) : (.*)", texte):
        echec(m.group(1), "refus", detail=m.group(2))
    elif m := re.match(rf"({NOM}) : (.*)", texte):
        raison = next((r for motif, r in RAISONS if re.search(motif, texte)), None)
        if raison:
            echec(m.group(1), raison, detail=m.group(2))

# 2. Runs en échec sur GitHub : déploiements (avant d'arriver au serveur), contrôles avant fusion.
jeton = lire_env(f"{SECRETS}/tableau.env").get("GITHUB_TOKEN", "")
ETAPES = {"Récupérer l'app": "depot", "Chercher des secrets dans le code": "secret", "Claude examine l'app": "verification", "Vérification indépendante": "verification"}
# Workflows dont les runs en échec sont annoncées : premier mot de leur titre, début du détail.
WORKFLOWS_SUIVIS = {"deployer.yml": ("Déployer", ""), "controler.yml": ("Contrôler", "contrôles avant fusion : ")}
if jeton:
    def api(chemin):
        requete = urllib.request.Request(f"https://api.github.com/repos/{DEPOT_PLATEFORME}/{chemin}",
                                         headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json"})
        return json.load(urllib.request.urlopen(requete, timeout=15))

    def raison_exacte(job):  # première erreur posée par le workflow (::error::) dans le journal du job
        requete = urllib.request.Request(f"https://api.github.com/repos/{DEPOT_PLATEFORME}/actions/jobs/{job}/logs",
                                         headers={"Authorization": f"Bearer {jeton}"})
        try:
            urllib.request.build_opener(SansSuivre).open(requete, timeout=15).close()
            return ""
        except urllib.error.HTTPError as e:
            lien = e.headers.get("Location") if 300 <= e.code < 400 else None
        if not lien:
            return ""
        journal = urllib.request.urlopen(lien, timeout=30).read().decode("utf-8", "replace")  # lien signé, sans jeton
        return next((l.split("##[error]", 1)[1] for l in journal.splitlines()
                     if "##[error]" in l and "Process completed with exit code" not in l), "")
    try:
        for workflow, (verbe, debut) in WORKFLOWS_SUIVIS.items():
            for run in api(f"actions/workflows/{workflow}/runs?status=failure&per_page=10")["workflow_runs"]:
                if run["id"] in etat["runs"] or time.time() - time.mktime(time.strptime(run["created_at"], "%Y-%m-%dT%H:%M:%SZ")) > 86400:
                    continue
                etat["runs"] = (etat["runs"] + [run["id"]])[-50:]
                m = re.match(rf"{verbe} ([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)", run.get("display_title", ""))
                nom = re.sub(r"[^a-z0-9-]", "-", m.group(2).lower()).strip("-")[:41] if m else ""
                if not re.fullmatch(NOM, nom):
                    continue
                jobs = api(f"actions/runs/{run['id']}/jobs")["jobs"]
                etapes = [e["name"] for j in jobs for e in j.get("steps", []) if e.get("conclusion") == "failure"]
                if etapes == ["Attendre la mise en ligne"]:
                    continue  # le serveur annonce lui-même pourquoi il n'a pas publié (construction, démarrage…)
                raison = next((ETAPES[e] for e in etapes if e in ETAPES), "autre")
                try:
                    detail = next((d for j in jobs if (d := raison_exacte(j["id"]))), "")
                except (urllib.error.URLError, OSError) as e:
                    detail = ""
                detail = debut + (detail or (f"échec à l'étape « {etapes[0]} »" if etapes else ""))
                f = fiche(nom)
                envoyer({"event": "echec", "app": nom, "reason": raison, **({"detail": court(detail)} if detail else {}),
                         **(liens(nom, f) if f.get("nom") else {}), "detailUrl": run["html_url"],
                         "repoUrl": f"https://github.com/{m.group(1)}/{m.group(2)}"})
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        print(f"alertes : runs GitHub illisibles ({e})", flush=True)

etat["annonces"] = {n: v for n, v in etat["annonces"].items() if os.path.exists(f"{RACINE}/catalogue/{n}.json")}
with open(f"{ETAT}.tmp", "w") as f:
    json.dump(etat, f)
os.replace(f"{ETAT}.tmp", ETAT)
