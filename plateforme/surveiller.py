# Mises à jour automatiques : quand le dépôt GitHub d'une app reçoit un nouveau commit sur sa branche
# principale, relance pour elle le bouton « Déployer » (même chemin qu'un clic : secrets cherchés,
# préparation, vérification, fiche mise à jour). Lancé par synchro.sh à chaque passage, en root.
# Rien sans le jeton GitHub du tableau (lancer des workflows) : les mises à jour restent alors manuelles.
import base64, glob, json, os, re, subprocess, time, urllib.error, urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS, SUIVI = "/etc/deployer/secrets", "/var/lib/deployer/auto"
ATTENTE = 20 * 60  # un déploiement dure quelques minutes : pas de deuxième relance avant


def jeton_actions():
    try:
        for ligne in open(f"{SECRETS}/tableau.env"):
            if ligne.startswith("GITHUB_TOKEN="):
                return ligne.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def tete(depot):  # dernier commit de la branche principale, lu avec le jeton de lecture s'il existe
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "0"}
    if os.path.exists(f"{SECRETS}/github-lecture.token"):
        jeton = open(f"{SECRETS}/github-lecture.token").read().strip()
        entete = "Authorization: Basic " + base64.b64encode(f"x-access-token:{jeton}".encode()).decode()
        env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader", "GIT_CONFIG_VALUE_0": entete})
    sortie = subprocess.run(["git", "ls-remote", f"https://github.com/{depot}.git", "HEAD"],
                            env=env, capture_output=True, text=True, timeout=30).stdout.split()
    return sortie[0] if sortie else None


def preparation(depot, commit):  # commit posé par le bouton lui-même : la version qu'il prépare est déjà partie
    entetes = {"Accept": "application/vnd.github+json"}
    if os.path.exists(f"{SECRETS}/github-lecture.token"):
        entetes["Authorization"] = "Bearer " + open(f"{SECRETS}/github-lecture.token").read().strip()
    requete = urllib.request.Request(f"https://api.github.com/repos/{depot}/commits/{commit}", headers=entetes)
    c = json.load(urllib.request.urlopen(requete, timeout=15))["commit"]
    return c["author"]["name"] == "github-actions[bot]" and c["message"].startswith("Préparation pour la plateforme")


jeton = jeton_actions()
if not jeton:
    raise SystemExit(0)
# Apps ouvertes vers le réseau local (parefeu-exceptions) : un push sur leur dépôt ne suffit pas, un
# administrateur les redéploie depuis le tableau.
try:
    reseau_local = {l.split()[0] for l in open(f"{RACINE}/parefeu-exceptions") if l.strip() and not l.lstrip().startswith("#")}
except OSError:
    reseau_local = set()
os.makedirs(SUIVI, mode=0o755, exist_ok=True)
for chemin in sorted(glob.glob(f"{RACINE}/catalogue/*.json")):
    try:
        fiche = json.load(open(chemin))
        nom, depot = fiche["nom"], fiche.get("depot")
        if not depot or fiche.get("active") is False or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", depot):
            continue
        commit = tete(depot)
        suivi = f"{SUIVI}/{nom}.json"
        if commit and commit == fiche.get("commit") and os.path.exists(suivi):
            # Version en ligne (souvent le commit de préparation posé par-dessus celui repéré) :
            # plus rien « en cours » au tableau.
            os.remove(suivi)
        if not commit or commit == fiche.get("commit") or nom in reseau_local:
            continue
        deja = json.load(open(suivi)) if os.path.exists(suivi) else {}
        if deja.get("commit") == commit or time.time() - deja.get("quand", 0) < ATTENTE:
            continue
        if preparation(depot, commit):
            # Commit poussé par le bouton lui-même, juste avant la fiche : rien de neuf à déployer.
            with open(suivi, "w") as f:
                json.dump({"commit": commit, "quand": deja.get("quand", 0), "preparation": True}, f)
            continue
        acces = {"publique": "public", "reseau": "reseau"}.get(fiche.get("voie"), "keycloak")  # mise à jour : même accès
        requete = urllib.request.Request(
            "https://api.github.com/repos/Murgat-Ingenierie/deployer/actions/workflows/deployer.yml/dispatches",
            method="POST", data=json.dumps({"ref": "main", "inputs": {"depot": depot, "acces": acces}}).encode(),
            headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"})
        urllib.request.urlopen(requete, timeout=15).close()
        with open(suivi, "w") as f:
            json.dump({"commit": commit, "quand": time.time()}, f)
        print(f"{nom} : nouvelle version {commit[:12]} sur {depot}, déploiement relancé", flush=True)
    except (OSError, ValueError, KeyError, urllib.error.URLError, subprocess.SubprocessError) as e:
        print(f"{os.path.basename(chemin)} : mise à jour automatique impossible ({e})", flush=True)
