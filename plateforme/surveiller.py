# Nouvelles versions : quand le dépôt GitHub d'une app reçoit un nouveau commit sur sa branche
# principale, le note pour le tableau de bord (« Nouvelle version sur GitHub »), où la personne qui gère
# l'app la met en ligne d'un clic (bouton « Déployer » : secrets cherchés, préparation, vérification,
# fiche mise à jour). Plus rien ne part en production tout seul : un envoi sur le dépôt d'une app ne la
# redéploie plus. Lancé par synchro.sh à chaque passage, en root.
import base64, glob, json, os, re, subprocess, time, urllib.error, urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS, SUIVI = "/etc/deployer/secrets", "/var/lib/deployer/auto"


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


def ecrire(chemin, contenu):
    with open(f"{chemin}.tmp", "w") as f:
        json.dump(contenu, f)
    os.replace(f"{chemin}.tmp", chemin)


os.makedirs(SUIVI, mode=0o755, exist_ok=True)
for chemin in sorted(glob.glob(f"{RACINE}/catalogue/*.json")):
    try:
        fiche = json.load(open(chemin))
        nom, depot = fiche["nom"], fiche.get("depot")
        # Apps en pause comprises : leur nouvelle version s'affiche aussi.
        if not depot or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", depot) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom):
            continue
        commit = tete(depot)
        suivi = f"{SUIVI}/{nom}.json"
        if not commit:
            continue
        if commit == fiche.get("commit"):
            if os.path.exists(suivi):  # version en ligne : plus rien à signaler au tableau
                os.remove(suivi)
            continue
        deja = json.load(open(suivi)) if os.path.exists(suivi) else {}
        if deja.get("commit") == commit:
            continue  # déjà notée (ou commit de préparation déjà reconnu)
        if preparation(depot, commit):
            # Commit poussé par le bouton lui-même, juste avant la fiche : rien de neuf à mettre en ligne.
            ecrire(suivi, {"commit": commit, "quand": time.time(), "preparation": True})
            continue
        ecrire(suivi, {"commit": commit, "quand": time.time()})
        print(f"{nom} : nouvelle version {commit[:12]} sur {depot}, à mettre en ligne depuis le tableau", flush=True)
    except (OSError, ValueError, KeyError, urllib.error.URLError, subprocess.SubprocessError) as e:
        print(f"{os.path.basename(chemin)} : nouvelle version illisible ({e})", flush=True)
