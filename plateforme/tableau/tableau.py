# Tableau de bord des apps : sert la page et l'état écrit chaque minute par etat.py, et transmet
# à GitHub (workflow « Gérer une app ») les désactivations et suppressions demandées. L'identité vient
# de Keycloak : Traefik efface les en-têtes X-Auth-Request-Email et X-Auth-Request-Groups venus du
# navigateur, puis les pose d'après oauth2-proxy.
# Administrateur : le rôle Keycloak ROLE_ADMIN (rôle du realm, relu toutes les 10 s), ou un e-mail
# de la liste de secours ADMINS. Tout compte Keycloak publie une nouvelle app depuis un dépôt des
# comptes DEPOTS_OUVERTS (claude-murgat) ; elle se gère (mise à jour, pause, suppression, réglages,
# base, qui peut l'ouvrir) par son gestionnaire (qui l'a déployée depuis le tableau quand elle était
# nouvelle, ou désigné par un administrateur) et par les administrateurs.
# Tout compte Keycloak crée aussi un projet (POST /projet) : le workflow « Nouveau projet » crée son dépôt privé
# sous claude-murgat, puis la personne donne à son Claude un lien à usage unique (/claude/…, sans Keycloak), par
# lequel il obtient l'accès à ce seul dépôt. La première PR fusionnée publie l'app sans autre clic (surveiller.py).
# Pour une app réservée à quelques comptes, Traefik lui demande avant chaque requête si le compte est
# dans la liste (GET /autoriser) ; aux autres, il montre à qui demander l'accès.
import datetime, hashlib, hmac, html, json, os, re, secrets, shutil, string, threading, time, urllib.error, urllib.parse, urllib.request, uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ETAT = "/etat/etat.json"
DEPOT = "Murgat-Ingenierie/deployer"
ACTIONS = {"desactiver", "reactiver", "supprimer"}
ADMINS = {e.lower() for e in os.environ.get("ADMINS", "").split()}
# Comptes GitHub dont tout compte Keycloak peut publier un dépôt comme nouvelle app ; un autre dépôt
# passe par un administrateur.
DEPOTS_OUVERTS = {c.lower() for c in os.environ.get("DEPOTS_OUVERTS", "claude-murgat").split()}
ROLE_ADMIN = os.environ.get("ROLE_ADMIN", "admin-apps")
JETON = os.environ.get("GITHUB_TOKEN", "")
JETON_SANTE = os.environ.get("JETON_SANTE", "")  # lecture de /api/sante par un superviseur (healthchecker)
# Webhook de la GitHub App des dépôts d'apps (POST /github, route Traefik sans Keycloak) : secret partagé
# avec GitHub, qui signe chaque envoi (X-Hub-Signature-256). Sans lui, /github répond 503.
SECRET_WEBHOOK = os.environ.get("GITHUB_WEBHOOK_SECRET", "")
DOMAINE = os.environ.get("DOMAINE", "")  # tableau.<DOMAINE> : liens de la page « Accès réservé »
# Annuaire Keycloak (compte de service en lecture seule, keycloak-annuaire.env) : la liste des comptes,
# pour choisir qui peut ouvrir une app. Relue au plus une fois par minute.
ANNUAIRE = {k: os.environ.get(k, "") for k in ("KEYCLOAK_URL", "KEYCLOAK_REALM", "KEYCLOAK_CLIENT_ID", "KEYCLOAK_CLIENT_SECRET")}
COMPTES = [0.0, []]  # relevé : heure, liste
PROJET = re.compile(r"(?!(?:auth|relue|tableau)$)[a-z][a-z0-9-]{0,39}[a-z0-9]")  # mêmes règles que nouveau-projet.yml
PAUSE_PROJET = 5  # secondes entre deux relectures de la création d'un projet
CLE = re.compile(r"ssh-ed25519 [A-Za-z0-9+/]{68}")
PROJETS_LANCES, PROJETS_CREES = {}, set()  # dépôt -> e-mail : créations lancées d'ici, et celles réussies, le temps qu'etat.py les relève
# Questions facultatives de « Nouveau projet » : leurs réponses vont au Claude de la personne avec le lien (relier.txt), et
# nulle part ailleurs : ni sur le serveur, ni dans un workflow, dont le journal est public.
QUESTIONS, MAX_REPONSE = {"but": "Ce que doit faire l'app", "qui": "Qui s'en sert, et qui a des droits en plus", "donnees": "Les données"}, 1500
# Liens donnés à un Claude : code -> {nom, fin, besoin}. En mémoire : tableau relancé, la personne en redemande un.
LIENS, VERROU_LIENS, DUREE_LIEN = {}, threading.Lock(), 3600
EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")  # même règle que demandes.py
# Étapes du workflow « Déployer une app », dans l'ordre : la page les suit en direct (GET /suivi).
ETAPES = ["Récupérer l'app", "Chercher des secrets dans le code", "Préparer l'app",
          "Vérification indépendante", "Publier", "Attendre la mise en ligne"]
SUIVIS, RAISONS = {}, {}
MAX_IMPORT = 1000 * 2**20  # base à charger : le relais (Apache) refuse plus d'1 Go  # réponses récentes (3 s : plusieurs onglets, un seul appel) ; raisons d'échec, définitives
# Seuls ces fichiers du dossier sont servis (pas ce script) ; l'application installable (PWA) en a besoin.
FICHIERS = re.compile(r"/(index\.html|manifest\.webmanifest|sw\.js|police\.woff2|police-licence\.txt|icones/[a-z0-9-]+\.(svg|png))")
# Page d'un compte connecté qui n'est pas dans la liste d'une app (GET /autoriser), servie sur l'adresse de l'app.
REFUS = string.Template("""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Accès réservé · $nom</title>
<link rel="icon" href="data:,">
<style>
  :root { color-scheme: light dark; --encre: #141A19; --galet: #EEF1EF; --ecume: #FFFFFF; }
  @media (prefers-color-scheme: dark) { :root { --encre: #E9F0EE; --galet: #0F1514; --ecume: #172120; } }
  body { margin: 0; min-height: 100vh; box-sizing: border-box; display: grid; place-items: center; padding: 20px;
         background: var(--galet); color: var(--encre); font: 17px/1.5 system-ui, sans-serif; }
  main { background: var(--ecume); border-radius: 16px; padding: 28px; max-width: 34rem; }
  h1 { font-size: 26px; line-height: 1.2; margin: 0 0 14px; }
  p { margin: 0 0 10px; }
  a { color: inherit; }
  .suite { margin: 22px 0 0; }
</style>
</head>
<body>
<main>
<h1>Accès réservé</h1>
<p><strong>$nom</strong> n'est ouverte qu'à quelques comptes, et pas à <strong>$moi</strong>.</p>
<p>$demande</p>
<p class="suite"><a href="$tableau">Tableau de bord des apps</a></p>
</main>
</body>
</html>
""")


def lire_etat():
    try:
        with open(ETAT) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"apps": [], "plateforme": [], "evenements": []}


def age_etat(etat):  # secondes depuis le relevé d'etat.py (chaque minute), None s'il n'y en a pas
    try:
        return time.time() - datetime.datetime.fromisoformat(etat["genere"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def trouver(nom):  # l'app de ce nom dans l'état relevé, ou None
    return next((a for a in lire_etat()["apps"] if a["nom"] == nom), None)


def signature_valide(secret, corps, signature):  # X-Hub-Signature-256 : HMAC-SHA256 du corps avec le secret
    if not secret or not isinstance(signature, str) or not signature.startswith("sha256="):
        return False
    attendu = "sha256=" + hmac.new(secret.encode(), corps, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attendu.encode(), signature.encode())


def depot_a_verifier(evenement, charge):
    """Dépôt dont une PR vient d'être fusionnée dans la branche principale, ou dont une branche « pret/… » vient
    d'être poussée, d'après un webhook signé ; sinon None. Ce n'est qu'un signal : surveiller.py revérifie tout
    sur GitHub avec son propre jeton."""
    depot = charge.get("repository") if isinstance(charge, dict) else None
    if not isinstance(depot, dict):
        return None
    if evenement == "push":
        if not str(charge.get("ref")).startswith("refs/heads/pret/") or charge.get("deleted") is True:
            return None
    else:
        pr = charge.get("pull_request")
        if evenement != "pull_request" or charge.get("action") != "closed" or not isinstance(pr, dict) or pr.get("merged") is not True:
            return None
        if not isinstance(pr.get("base"), dict) or pr["base"].get("ref") != depot.get("default_branch"):
            return None
    nom = depot.get("full_name")
    return nom if isinstance(nom, str) and re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", nom) else None


def pr_a_controler(evenement, charge):
    """(dépôt, numéro, commit de tête) d'une PR ouverte, mise à jour ou rouverte vers la branche principale,
    depuis une branche du dépôt lui-même, d'après un webhook signé ; sinon None. Une PR venue d'un fork (dépôt
    public : n'importe quel compte peut en ouvrir) ne lance rien : seul qui peut pousser dans le dépôt, donc
    fusionner, fait tourner les contrôles. Ce n'est qu'un signal : controler.yml revérifie sur GitHub que ce
    commit est bien la tête de la PR, et ne contrôle qu'une app faite avec le socle."""
    if evenement != "pull_request" or not isinstance(charge, dict) or charge.get("action") not in ("opened", "synchronize", "reopened"):
        return None
    pr, depot = charge.get("pull_request"), charge.get("repository")
    if not isinstance(pr, dict) or not isinstance(depot, dict) or not isinstance(pr.get("base"), dict) or not isinstance(pr.get("head"), dict):
        return None
    if pr.get("state") != "open" or pr["base"].get("ref") != depot.get("default_branch"):
        return None
    nom, numero, tete = depot.get("full_name"), pr.get("number"), pr["head"].get("sha")
    source = pr["head"].get("repo")  # None : fork supprimé
    if not isinstance(source, dict) or not isinstance(nom, str) or str(source.get("full_name") or "").lower() != nom.lower():
        return None
    if not (isinstance(nom, str) and re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9._-]*", nom)
            and type(numero) is int and 0 < numero < 10**7 and isinstance(tete, str) and re.fullmatch(r"[0-9a-f]{40}", tete)):
        return None
    return nom, numero, tete


def depot_suivi(etat, depot):
    """Les PR de ce dépôt se contrôlent-elles ? Oui pour une app publiée (comme pour les fusions), et pour un
    dépôt d'un compte de DEPOTS_OUVERTS que le serveur sait lire (relevé d'etat.py, depots.json) : une
    nouvelle app, pas encore publiée. Pas pour le dépôt d'une app supprimée (seul un administrateur la
    republie)."""
    d = depot.lower()
    if any(isinstance(a, dict) and str(a.get("depot") or "").lower() == d for a in etat.get("apps") or []):
        return True
    if d in {str(x).lower() for x in etat.get("depots_retires") or []}:
        return False
    return d.split("/", 1)[0] in DEPOTS_OUVERTS and d in {str(x).lower() for x in etat.get("depots") or []}


def refus_version(app, commit, admin, forcer):
    """Mise à jour d'une app publiée : None si ce commit peut partir, sinon la raison du refus.
    Redéployer la version en ligne reste permis. Sinon, seule part la nouvelle version que montre le
    tableau, et seulement si son dernier commit vient d'une PR fusionnée (« valide », surveiller.py) :
    un commit poussé directement après est du travail en cours. Un administrateur
    peut la forcer (forcer), pour ne jamais rester bloqué. Pendant un déploiement de l'app, rien ne
    part, pas même la version en ligne (formulaire « Déployer une app ») : il échouerait derrière."""
    if app.get("deploiement_en_cours"):
        return f"un déploiement de {app['nom']} est déjà en cours : attendre qu'il finisse"
    if commit == app.get("commit"):
        return None
    nouvelle = app.get("nouvelle_version") or {}
    if commit != nouvelle.get("commit"):
        return f"cette version de {app['nom']} n'est pas celle que montre le tableau : recharger la page"
    if nouvelle.get("auto") == "en_cours":
        return f"la mise en ligne automatique de cette version de {app['nom']} est déjà lancée : attendre son issue (5 à 10 minutes)"
    if nouvelle.get("valide") is True or (admin and forcer):
        return None
    # Lu par des non-développeurs : ni commit ni PR, sauf dans la phrase à dire à Claude (comme index.html).
    if nouvelle.get("en_attente"):
        return f"la plateforme vérifie encore si la nouvelle version de {app['nom']} est prête : réessayer dans 5 minutes"
    if nouvelle.get("erreur"):
        return (f"la plateforme n'a pas encore pu vérifier si la nouvelle version de {app['nom']} est prête (détail : "
                f"{nouvelle['erreur']}). Elle réessaie toutes les 5 minutes ; un administrateur peut la mettre en ligne quand même.")
    return (f"la nouvelle version de {app['nom']} n'a pas encore été déclarée prête. Quand elle l'est, il suffit de le dire "
            "à Claude, dans la conversation où l'app est faite : « C'est prêt : fais passer ces changements par une PR et "
            "fusionne-la. » Elle part alors en ligne toute seule. Un administrateur peut aussi la mettre en ligne quand même.")


def comptes():
    """Comptes Keycloak actifs qui ont un e-mail, triés par nom : [{"email", "nom"}]."""
    if time.time() - COMPTES[0] > 60:
        url, realm = ANNUAIRE["KEYCLOAK_URL"].rstrip("/"), ANNUAIRE["KEYCLOAK_REALM"]
        jeton = json.load(urllib.request.urlopen(f"{url}/realms/{realm}/protocol/openid-connect/token", timeout=10, data=urllib.parse.urlencode(
            {"grant_type": "client_credentials", "client_id": ANNUAIRE["KEYCLOAK_CLIENT_ID"],
             "client_secret": ANNUAIRE["KEYCLOAK_CLIENT_SECRET"]}).encode()))["access_token"]
        # shortcut: une seule page de 2000 comptes ; paginer (first=) si le realm en a plus.
        requete = urllib.request.Request(f"{url}/admin/realms/{realm}/users?briefRepresentation=true&max=2000",
                                         headers={"Authorization": f"Bearer {jeton}"})
        liste = [{"email": u["email"].lower(), "nom": " ".join(filter(None, (u.get("firstName"), u.get("lastName")))) or u.get("username") or ""}
                 for u in json.load(urllib.request.urlopen(requete, timeout=10)) if u.get("enabled") and u.get("email")]
        COMPTES[:] = [time.time(), sorted(liste, key=lambda c: (c["nom"].lower(), c["email"]))]
    return COMPTES[1]


def github(chemin):
    requete = urllib.request.Request(f"https://api.github.com/repos/{DEPOT}/{chemin}", headers={
        "Authorization": f"Bearer {JETON}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(requete, timeout=10) as reponse:
        return json.load(reponse)


def statut_app(a):
    """État d'une app pour un superviseur : ok, pause ou panne, et la raison (relevé d'etat.py, chaque minute).
    version : celle du conteneur en service (image local/<app>:<commit>), pas celle de la fiche, qui la
    précède pendant une mise à jour (le bouton « Déployer » attend qu'elles coïncident)."""
    image = a.get("image") or ""
    fiche = {"app": a["nom"], "url": a.get("url"),
             "version": image.rsplit(":", 1)[1] if image.startswith(f"local/{a['nom']}:") else None}
    if not a.get("active"):
        return {**fiche, "statut": "pause", "message": "En pause : date de revue dépassée, à redéployer" if a.get("revue_depassee")
                else "En pause, depuis le tableau de bord"}
    if a.get("etat") != "running":
        return {**fiche, "statut": "panne", "message": f"Arrêtée (conteneur {a.get('etat') or 'absent'})"}
    arretees = [f"{b['moteur']} ({b['etat']})" for b in a.get("bases") or [] if b.get("etat") not in (None, "running")]
    if arretees:
        return {**fiche, "statut": "panne", "message": f"Serveur de base arrêté : {', '.join(arretees)}"}
    if a.get("sante") != "ok":
        return {**fiche, "statut": "panne", "message": f"/healthz {a.get('sante') or 'sans réponse'}"}
    latence = a.get("latence_ms")
    return {**fiche, "statut": "ok", "message": f"En ligne, /healthz en {latence} ms" if latence is not None else "En ligne"}


class SansSuivre(urllib.request.HTTPRedirectHandler):  # le jeton GitHub ne suit pas la redirection
    def redirect_request(self, *args, **kwargs):
        return None


def raison_exacte(job):  # première erreur posée par le workflow (::error::) dans le journal du job
    requete = urllib.request.Request(f"https://api.github.com/repos/{DEPOT}/actions/jobs/{job}/logs",
                                     headers={"Authorization": f"Bearer {JETON}"})
    try:
        urllib.request.build_opener(SansSuivre).open(requete, timeout=10).close()
        return ""
    except urllib.error.HTTPError as e:
        lien = e.headers.get("Location") if 300 <= e.code < 400 else None
    if not lien:
        return ""
    journal = urllib.request.urlopen(lien, timeout=20).read().decode("utf-8", "replace")  # lien signé, sans jeton
    return next((l.split("##[error]", 1)[1].strip() for l in journal.splitlines()
                 if "##[error]" in l and "Process completed with exit code" not in l), "")


def suivre(titre, depuis, workflow="deployer.yml"):
    """Où en est le passage de ce workflow, de ce titre, lancé vers « depuis » : étapes, issue, raison d'un échec."""
    apres = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(depuis - 120))
    runs = github(f"actions/workflows/{workflow}/runs?event=workflow_dispatch&per_page=20&created=%3E%3D{apres}")["workflow_runs"]
    run = next((r for r in runs if r.get("display_title") == titre), None)  # le plus récent
    if not run:
        return {"statut": "en-attente", "etapes": []}
    jobs = github(f"actions/runs/{run['id']}/jobs")["jobs"]
    pas = {s["name"]: s for j in jobs for s in j.get("steps", [])}
    reponse = {"statut": run["status"], "conclusion": run["conclusion"], "url": run["html_url"],
               "etapes": [{"nom": n, **{k: pas.get(n, {}).get(k) for k in ("status", "conclusion", "started_at", "completed_at")}}
                          for n in ETAPES]}
    if run["conclusion"] == "failure":
        if run["id"] not in RAISONS:
            RAISONS[run["id"]] = next((r for j in jobs if (r := raison_exacte(j["id"]))), "")
        reponse["raison"] = RAISONS[run["id"]]
    return reponse


def citer(besoin):  # réponses de « Nouveau projet » dans relier.txt, sans caractère qui agirait sur un terminal
    lignes = []
    for cle, question in QUESTIONS.items():
        reponse = besoin.get(cle, "(pas de réponse)").split("\n")
        lignes += [f"   {question} :", *(f"   > {''.join(c if c.isprintable() else ' ' for c in ligne)}".rstrip() for ligne in reponse)]
    return "\n".join(lignes)


class Tableau(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".webmanifest": "application/manifest+json",
                      ".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".txt": "text/plain; charset=utf-8"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=os.path.dirname(os.path.abspath(__file__)), **kwargs)

    def email(self):
        return (self.headers.get("X-Auth-Request-Email") or "").strip().lower()

    def roles(self):  # posés par oauth2-proxy : en-tête répété ou valeurs séparées par des virgules
        return sorted({r.strip() for v in self.headers.get_all("X-Auth-Request-Groups") or [] for r in v.split(",") if r.strip()})

    def admin(self):
        return f"role:{ROLE_ADMIN}" in self.roles() or self.email() in ADMINS

    def gere(self, app=None):  # administrateur, ou gestionnaire de cette app (de l'une d'elles, sans app précise)
        moi = self.email()
        return self.admin() or bool(moi) and any(a.get("gestionnaire") == moi for a in ([app] if app else lire_etat()["apps"]))

    def json(self, code, corps):
        return self.envoyer(code, "application/json", json.dumps(corps, ensure_ascii=False))

    def envoyer(self, code, type_mime, texte):
        data = texte.encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{type_mime}; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        return True  # « if erreur := self.lancer(…) » : une réponse est déjà partie

    def sante(self):
        """Pour un superviseur (healthchecker) : 200 si l'app, ou toutes, sont en ligne ou en pause, 503 en
        cas de panne ou d'état plus relevé, 404 pour une app inconnue ; le corps dit pourquoi. Hors Keycloak
        (route Traefik à part) : en-tête Authorization: Bearer <JETON_SANTE>, donné aux administrateurs."""
        jeton = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        if not JETON_SANTE or not hmac.compare_digest(jeton.encode(), JETON_SANTE.encode()):
            return self.json(401, {"erreur": "jeton manquant ou invalide : en-tête Authorization: Bearer <jeton> (tableau, page Réglages)"})
        etat = lire_etat()
        apps = [statut_app(a) for a in etat.get("apps", [])]
        nom = urllib.parse.urlsplit(self.path).path.removeprefix("/api/sante").strip("/")
        if nom:
            corps = next((a for a in apps if a["app"] == nom), None)
            if not corps:
                return self.json(404, {"erreur": f"app inconnue de la plateforme : {nom}"})
        else:
            en_panne = [a["app"] for a in apps if a["statut"] == "panne"]
            corps = {"statut": "panne" if en_panne else "ok", "message": f"En panne : {', '.join(en_panne)}" if en_panne
                     else f"{len(apps)} apps, toutes en ligne ou en pause", "en_panne": en_panne, "apps": apps}
        corps = {**corps, "releve": etat.get("genere")}
        age = age_etat(etat)
        if age is None or age > 180:  # jamais « tout va bien » sur un état figé
            return self.json(503, {**corps, "statut": "inconnu", "message": "L'état des apps n'est plus relevé sur le serveur depuis plus de 3 minutes"})
        return self.json(503 if corps["statut"] == "panne" else 200, corps)

    def log_request(self, code="-", size="-"):  # pas une ligne par requête vers une app réservée
        if not self.path.startswith("/autoriser?"):
            super().log_request(code, size)

    def autoriser(self):
        # Traefik, avant chaque requête vers une app réservée (route() de synchro.sh) : le compte connecté,
        # posé par oauth2-proxy (celui envoyé par le navigateur est effacé avant), est-il dans sa liste ?
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        nom, moi = q.get("app", [""])[0], self.email()
        if EMAIL.fullmatch(moi) and moi in q.get("comptes", [""])[0].split(","):
            return self.json(200, {"ok": True})
        nom = nom if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) else "cette app"
        print(f"{moi or 'aucun compte'} : {nom} refusée", flush=True)
        gest, h = (trouver(nom) or {}).get("gestionnaire"), html.escape
        demande = (f"Pour y avoir accès, demande-le à <strong>{h(gest)}</strong>, qui gère cette app." if gest
                   else "Pour y avoir accès, demande-le à un administrateur du tableau de bord.")
        page = REFUS.substitute(nom=h(nom), moi=h(moi or "ce compte"), demande=demande,
                                tableau=h(f"https://tableau.{DOMAINE}/"))
        return self.envoyer(403, "text/html", page)

    def do_GET(self):
        if self.path.startswith("/autoriser?"):
            return self.autoriser()
        if self.path == "/healthz":
            return self.json(200, {"ok": True})
        if urllib.parse.urlsplit(self.path).path.rstrip("/") == "/api/sante" or self.path.startswith("/api/sante/"):
            return self.sante()
        if self.path.startswith("/claude/"):  # le Claude d'une personne, sans Keycloak : code du lien vérifié (relier())
            return self.relier()
        if self.path == "/jeton-sante":  # derrière Keycloak, comme le reste du tableau
            if not self.admin():
                return self.json(403, {"erreur": "réservé aux administrateurs du tableau de bord"})
            if not JETON_SANTE:
                return self.json(503, {"erreur": "aucun jeton posé sur le serveur (JETON_SANTE dans /etc/deployer/secrets/tableau.env)"})
            return self.json(200, {"jeton": JETON_SANTE})
        if self.path == "/etat.json":
            # Les boutons s'affichent pour les administrateurs ; sans jeton, la page indique le chemin par GitHub.
            moi = {"email": self.email(), "roles": self.roles(), "admin": self.admin(), "role_admin": ROLE_ADMIN,
                   "actions_directes": bool(JETON)}
            if self.admin():
                moi["administrateurs"] = sorted(ADMINS)
            etat = lire_etat()
            if not self.admin():
                etat.pop("depots_retires", None)
            etat.pop("noms_pris", None)
            etat["projets"] = sorted(d for d, e in (etat.get("projets") or {}).items() if e == self.email())  # les siens
            for a in etat.get("apps", []):
                a["peut_gerer"], a["restreinte"] = self.gere(a), bool(a.get("acces"))
                a["peut_ouvrir"] = not a["restreinte"] or self.email() in a["acces"]
                if not a["peut_gerer"]:
                    a.pop("acces", None)  # la liste des comptes : pour qui gère l'app seulement
                    if isinstance(a.get("nouvelle_version"), dict):  # titres des PR et commits : idem
                        a["nouvelle_version"] = {k: v for k, v in a["nouvelle_version"].items() if k in ("commit", "quand", "valide", "en_attente", "auto")}
            miens = {a["nom"] for a in etat.get("apps", []) if a["peut_gerer"]} | {d.split("/", 1)[1] for d in etat["projets"]}
            etat["relies"] = {n: quand for n, quand in (etat.get("relies") or {}).items() if n in miens}
            return self.json(200, {**etat, "moi": moi})
        if self.path == "/comptes":  # comptes Keycloak, pour choisir qui ouvre une app
            if not self.gere():
                return self.json(403, {"erreur": "réservé aux personnes qui gèrent une app"})
            if not ANNUAIRE["KEYCLOAK_CLIENT_SECRET"]:
                return self.json(503, {"erreur": "annuaire Keycloak non branché (keycloak-annuaire.env sur le serveur)"})
            try:
                return self.json(200, comptes())
            except (OSError, ValueError, KeyError) as e:
                print(f"annuaire Keycloak illisible : {e}", flush=True)
                return self.json(502, {"erreur": "Keycloak injoignable"})
        if self.path.startswith("/suivi?"):
            return self.suivi()
        if self.path.startswith("/import?"):  # où en est le chargement d'une base (base.py)
            nom = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("nom", [""])[0]
            app = trouver(nom)
            if not app or not self.gere(app):
                return self.json(403, {"erreur": "réservé à qui gère cette app et aux administrateurs du tableau"})
            try:
                return self.json(200, json.load(open(f"/etat/imports/{nom}.json")) if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) else {})
            except (OSError, ValueError):
                return self.json(200, {})
        if self.path == "/":
            self.path = "/index.html"
        if not FICHIERS.fullmatch(self.path):
            return self.json(404, {"erreur": "introuvable"})
        return super().do_GET()

    def importer(self):
        # Base à charger : le fichier arrive tel quel dans le corps de la requête, écrit au fil de l'eau
        # dans /demandes ; demandes.py (root) le fait importer par base.py.
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        nom, moteur, nom_fichier = q.get("nom", [""])[0], q.get("moteur", [""])[0], q.get("fichier", [""])[0]
        app = trouver(nom)
        if app and not self.gere(app):
            return self.json(403, {"erreur": "réservé à qui gère cette app et aux administrateurs du tableau"})
        if not app or moteur not in [b.get("moteur") for b in app.get("bases") or []]:
            return self.json(400, {"erreur": "cette app ne déclare pas cette base de données (champ « base » de deploy.json)"})
        try:
            taille = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            taille = 0
        if not 0 < taille <= MAX_IMPORT:
            return self.json(413 if taille else 400, {"erreur": f"fichier vide ou trop gros ({MAX_IMPORT // 2**20} Mo au plus ; compressé en .gz, il est bien plus petit)"})
        if shutil.disk_usage("/demandes").free < 3 * taille:
            return self.json(507, {"erreur": "plus assez de place sur le serveur pour ce fichier"})
        nom_fichier = re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(nom_fichier))[:120] or "base"
        ident = uuid.uuid4().hex
        chemin, recu = f"/demandes/{ident}.donnees", 0
        try:
            with open(f"{chemin}.tmp", "wb") as f:
                while recu < taille:
                    bloc = self.rfile.read(min(1 << 20, taille - recu))
                    if not bloc:
                        raise OSError("envoi interrompu")
                    f.write(bloc)
                    recu += len(bloc)
            os.replace(f"{chemin}.tmp", chemin)
            self.deposer({"nom": nom, "action": "importer", "moteur": moteur, "fichier": f"{ident}.donnees", "nom_fichier": nom_fichier})
        except OSError as e:
            for p in (f"{chemin}.tmp", chemin):
                try:
                    os.remove(p)
                except OSError:
                    pass
            return self.json(400, {"erreur": f"fichier non reçu ({e})"})
        print(f"{self.email()} charge {nom_fichier} ({taille} octets) dans la base {moteur} de {nom}", flush=True)
        return self.json(202, {"ok": True})

    def suivi(self):  # déploiement ou création de projet lancés depuis la page, suivis en direct
        if not self.email():
            return self.json(403, {"erreur": "connexion Keycloak requise"})
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        depot, projet, depuis = q.get("depot", [""])[0], q.get("projet", [""])[0], q.get("depuis", [""])[0]
        if not (re.fullmatch(r"[a-z][a-z0-9-]{1,40} [0-9a-f]{12}", projet) if projet else re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9._-]*", depot)) or not depuis.isdigit() \
                or not 0 <= time.time() - int(depuis) < 7200:
            return self.json(400, {"erreur": "suivi invalide"})
        if not JETON:
            return self.json(503, {"erreur": "le tableau n'est pas encore relié à GitHub (jeton à poser)"})
        cle = (projet or depot, int(depuis))
        if (deja := SUIVIS.get(cle)) and time.time() - deja[0] < 3:
            return self.json(200, deja[1])
        try:
            reponse = (suivre(f"Nouveau projet {projet}", int(depuis), "nouveau-projet.yml") if projet
                       else suivre(f"Déployer {depot}", int(depuis)))
        except (OSError, ValueError, KeyError) as e:
            print(f"suivi de {projet or depot} impossible : {e}", flush=True)
            return self.json(502, {"erreur": "GitHub injoignable"})
        for vieux in [k for k, (quand, _) in SUIVIS.items() if time.time() - quand > 7200]:
            SUIVIS.pop(vieux, None)
        SUIVIS[cle] = (time.time(), reponse)
        if projet and reponse.get("conclusion") == "success":
            PROJETS_CREES.add(f"claude-murgat/{projet.split()[0]}")
        return self.json(200, reponse)

    def end_headers(self):
        if self.command == "GET" and FICHIERS.fullmatch(self.path):
            self.send_header("Cache-Control", "no-cache")  # le service worker garde ses propres copies
        super().end_headers()

    def deposer(self, demande):  # demandes.py (root, sur le serveur) l'applique aussitôt
        chemin = f"/demandes/{uuid.uuid4().hex}"
        with open(f"{chemin}.tmp", "w") as f:
            json.dump(demande, f)
        os.replace(f"{chemin}.tmp", f"{chemin}.json")

    def lancer(self, workflow, inputs):  # lance un workflow du dépôt de la plateforme ; None si c'est parti
        if not JETON:
            return self.json(503, {"erreur": "le tableau n'est pas encore relié à GitHub (jeton à poser)"})
        requete = urllib.request.Request(
            f"https://api.github.com/repos/{DEPOT}/actions/workflows/{workflow}/dispatches", method="POST",
            data=json.dumps({"ref": "main", "inputs": inputs}).encode(),
            headers={"Authorization": f"Bearer {JETON}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"})
        try:
            urllib.request.urlopen(requete, timeout=15).close()
        except urllib.error.HTTPError as e:
            print(f"GitHub refuse {workflow} {inputs} : {e.code}", flush=True)
            return self.json(502, {"erreur": f"GitHub a refusé la demande (code {e.code})"})
        except OSError as e:
            print(f"GitHub injoignable : {e}", flush=True)
            return self.json(502, {"erreur": "GitHub injoignable"})
        return None

    def github(self):
        """Webhook de la GitHub App : une PR fusionnée dans la branche principale d'une app publiée, ou
        d'un projet, ou une branche « pret/… » poussée, fait vérifier sa nouvelle version tout de suite
        (demandes.py lance surveiller.py), qui part alors en ligne si elle est prête ; une PR ouverte ou mise
        à jour vers elle fait passer les contrôles du socle sur son dernier commit (controler.yml). Rien
        d'autre n'est cru du message, signé par GitHub."""
        try:
            longueur = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            longueur = -1
        if not 0 < longueur <= 5 * 2**20:
            return self.json(413, {"erreur": "taille refusée"})
        corps = self.rfile.read(longueur)
        if not SECRET_WEBHOOK:
            return self.json(503, {"erreur": "webhook pas encore relié (GITHUB_WEBHOOK_SECRET à poser)"})
        if not signature_valide(SECRET_WEBHOOK, corps, self.headers.get("X-Hub-Signature-256")):
            return self.json(401, {"erreur": "signature refusée"})
        evenement = self.headers.get("X-GitHub-Event")
        if evenement == "ping":
            return self.json(200, {"ok": True})
        try:
            charge = json.loads(corps)
        except ValueError:
            return self.json(400, {"erreur": "message illisible"})
        if pr := pr_a_controler(evenement, charge):
            return self.controler_pr(*pr)
        depot = depot_a_verifier(evenement, charge)
        if not depot:
            return self.json(202, {"ok": True, "suite": "rien à faire"})
        try:
            etat = lire_etat()
            app = next((a for a in etat["apps"] if (a.get("depot") or "").lower() == depot.lower()), None)
        except (OSError, ValueError, KeyError, TypeError):
            return self.json(503, {"erreur": "état des apps indisponible"})
        if not app and depot.lower() in (etat.get("projets") or {}):  # « Nouveau projet » : sa première mise en ligne
            app = {"nom": depot.lower().split("/", 1)[1]}
        if not app:
            return self.json(202, {"ok": True, "suite": "pas une app publiée"})
        try:
            self.deposer({"action": "verifier", "nom": app["nom"]})
        except OSError as e:
            print(f"vérification de {app['nom']} non demandée : {e}", flush=True)
            return self.json(500, {"erreur": "demande non enregistrée"})
        print(f"GitHub : du nouveau sur {depot}, vérification de {app['nom']} demandée", flush=True)
        return self.json(202, {"ok": True, "suite": f"vérification de {app['nom']}"})

    def controler_pr(self, depot, numero, commit):
        """Contrôles du socle sur le dernier commit d'une PR (controler.yml), pour un dépôt suivi ; le
        workflow ne fait rien pour une app qui n'est pas faite avec le socle."""
        try:
            suivi = depot_suivi(lire_etat(), depot)
        except (AttributeError, TypeError):
            return self.json(503, {"erreur": "état des apps indisponible"})
        if not suivi:
            return self.json(202, {"ok": True, "suite": "dépôt non suivi"})
        if erreur := self.lancer("controler.yml", {"depot": depot, "pr": str(numero), "commit": commit}):
            return erreur
        print(f"GitHub : PR #{numero} sur {depot} ({commit[:12]}), contrôles du socle demandés", flush=True)
        return self.json(202, {"ok": True, "suite": f"contrôles de la PR #{numero}"})

    def do_POST(self):
        if self.path == "/github":  # GitHub, sans Keycloak : signature vérifiée (github())
            return self.github()
        if self.path.startswith("/claude/"):
            return self.relier(envoi=True)
        if self.path not in ("/action", "/secret", "/acces", "/deployer", "/projet") and not self.path.startswith("/importer?"):
            return self.json(404, {"erreur": "introuvable"})
        # Une page d'un autre site ne peut ni poser cet en-tête sans pré-vérification CORS (jamais
        # acceptée ici) ni se faire passer pour la même origine.
        if self.headers.get("X-Tableau") != "1" or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            return self.json(403, {"erreur": "requête refusée"})
        if self.path.startswith("/importer?"):
            return self.importer()
        try:
            demande = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 32768)))
            assert isinstance(demande, dict)
        except (ValueError, TypeError, AssertionError):
            return self.json(400, {"erreur": "demande illisible"})
        if self.path in ("/deployer", "/projet"):  # tout compte Keycloak, puis selon le dépôt
            if not self.email():
                return self.json(403, {"erreur": "connexion Keycloak requise"})
            return self.deployer(demande) if self.path == "/deployer" else self.projet(demande)
        nom = demande.get("nom")
        app = trouver(nom) if isinstance(nom, str) else None
        if not app:
            return self.json(400, {"erreur": "app inconnue"})
        if not self.gere(app):
            return self.json(403, {"erreur": "réservé à qui gère cette app et aux administrateurs du tableau"})
        if self.path == "/secret":
            return self.secret(app, demande)
        if self.path == "/acces":
            return self.acces(app, demande)
        action = demande.get("action")
        if action not in ACTIONS:
            return self.json(400, {"erreur": "action inconnue"})
        # Sans l'e-mail de la personne : le message du commit et la run sont publics (dépôt public).
        if erreur := self.lancer("gerer.yml", {"nom": nom, "action": action, "demandeur": "le tableau de bord"}):
            return erreur
        print(f"{self.email()} demande : {action} {nom}", flush=True)
        try:  # GitHub garde la trace ; le serveur l'applique sans attendre l'enregistrement
            self.deposer({"nom": nom, "action": action})
        except OSError as e:
            print(f"demande locale impossible pour {nom} : {e}", flush=True)
        return self.json(202, {"ok": True})

    def deployer(self, demande):  # même chemin que le bouton « Déployer » de GitHub
        depot = demande.get("depot")
        if isinstance(depot, str) and "/" not in depot:
            depot = f"claude-murgat/{depot}"
        if not isinstance(depot, str) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9._-]*", depot):
            return self.json(400, {"erreur": "dépôt invalide (attendu : propriétaire/nom)"})
        commit = demande.get("commit")
        if commit is not None and not (isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit)):
            return self.json(400, {"erreur": "commit invalide"})
        etat = lire_etat()
        # Sans relevé récent, une app publiée passerait pour nouvelle : on ne décide rien à l'aveugle.
        age = age_etat(etat)
        if age is None or age > 180 or "depots_retires" not in etat:
            return self.json(503, {"erreur": "état des apps indisponible sur le serveur : réessayer dans une minute"})
        app = next((a for a in etat["apps"] if (a.get("depot") or "").lower() == depot.lower()), None)
        # Une app en ligne (ou en pause) ne se met à jour que par qui la gère : sinon, n'importe quel
        # compte remettait en ligne le dernier commit de l'app d'un autre.
        if app and not self.gere(app):
            qui = f"{app['gestionnaire']}, qui la gère, et " if app.get("gestionnaire") else ""
            return self.json(403, {"erreur": f"{app['nom']} est déjà publiée : seuls {qui}les administrateurs du tableau la mettent à jour"})
        if not app and not self.admin():
            # Dépôt d'une app supprimée : ses données sont gardées sur le serveur, la republier les rouvrirait.
            if depot.lower() in {d.lower() for d in etat.get("depots_retires") or []}:
                return self.json(403, {"erreur": "ce dépôt est celui d'une app supprimée, dont les données sont gardées : seul un administrateur du tableau la republie"})
            if (etat.get("projets") or {}).get(depot.lower(), self.email()) != self.email():
                return self.json(403, {"erreur": "ce projet est celui d'un autre compte : il part en ligne tout seul quand il est prêt"})
            if depot.split("/", 1)[0].lower() not in DEPOTS_OUVERTS:
                return self.json(403, {"erreur": f"seuls les dépôts de {', '.join(sorted(DEPOTS_OUVERTS))} se publient depuis le tableau ; pour un autre, voir un administrateur"})
        if app:
            # Commit épinglé : celui que la page a montré (nouvelle version, sinon celui en ligne). Le
            # workflow refuse si le dépôt a avancé depuis : rien ne part en ligne sans avoir été montré.
            commit = commit or (app.get("nouvelle_version") or {}).get("commit") or app.get("commit")
            if not (isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit)):
                return self.json(409, {"erreur": f"version de {app['nom']} inconnue : réessayer dans une minute"})
            if raison := refus_version(app, commit, self.admin(), demande.get("forcer") is True):
                return self.json(409, {"erreur": raison})
        force = bool(app) and commit != app.get("commit") and (app.get("nouvelle_version") or {}).get("valide") is not True
        if erreur := self.lancer("deployer.yml", {"depot": depot, **({"commit": commit} if commit else {})}):
            return erreur
        print(f"{self.email()} déploie {depot}" + (f"@{commit[:12]}, forcé par un administrateur (hors PR)" if force else ""), flush=True)
        # Nouvelle app (dépôt pas encore en ligne) : qui la déploie la gère (etat.py, d'après le dépôt de sa fiche).
        if not app:
            try:
                self.deposer({"action": "deployeur", "depot": depot, "email": self.email()})
            except OSError as e:
                print(f"gestionnaire de {depot} non enregistré : {e}", flush=True)
        return self.json(202, {"ok": True, "depot": depot, "depuis": int(time.time())})

    def a_moi(self, etat, nom):  # projet que la personne a créé, ou app publiée (du nom de son dépôt) qu'elle gère
        # Gestionnaire désigné seulement : « Déployer » le dépôt d'un autre ne doit pas en ouvrir le code.
        depot = f"claude-murgat/{nom}"
        app = next((a for a in etat["apps"] if a["nom"] == nom and (a.get("depot") or "").lower() == depot), None)
        if app:
            return self.admin() or app.get("designe") is True and self.gere(app)
        cree = depot in PROJETS_CREES and nom not in etat["noms_pris"]  # pas l'app publiée puis supprimée depuis
        return (etat["projets"].get(depot) or cree and PROJETS_LANCES.get(depot)) == self.email()

    def projet(self, demande):
        """Nouveau projet : le workflow crée le dépôt privé claude-murgat/<nom> ; il n'est à la personne qu'une fois
        créé (noter_projet). Pour un projet créé ou une app qu'elle gère : un lien qui y relie son Claude (relier())."""
        nom = demande.get("nom")
        if not isinstance(nom, str) or not PROJET.fullmatch(nom):
            return self.json(400, {"erreur": "nom invalide : minuscules, chiffres et tirets, une lettre au début, 41 caractères au plus"})
        besoin = demande.get("besoin") or {}
        if not isinstance(besoin, dict) or not all(isinstance(r := besoin.get(q, ""), str) and len(r) <= MAX_REPONSE for q in QUESTIONS):
            return self.json(400, {"erreur": f"réponses invalides : {MAX_REPONSE} caractères au plus chacune"})
        besoin = {q: besoin[q].strip() for q in QUESTIONS if besoin.get(q, "").strip()}
        etat, depot = lire_etat(), f"claude-murgat/{nom}"
        age = age_etat(etat)
        if age is None or age > 180 or etat.get("projets") is None or etat.get("noms_pris") is None:  # rien à l'aveugle
            return self.json(503, {"erreur": "état des apps indisponible sur le serveur : réessayer dans une minute"})
        if self.a_moi(etat, nom):
            code, maintenant = secrets.token_urlsafe(24), time.time()
            with VERROU_LIENS:  # un seul lien en cours par projet
                for vieux in [c for c, l in LIENS.items() if l["nom"] == nom or l["fin"] < maintenant]:
                    ancien = LIENS.pop(vieux)
                    if ancien["nom"] == nom and ancien["fin"] >= maintenant:  # redemandé depuis un autre appareil, qui n'a pas les réponses
                        besoin = besoin or ancien["besoin"]
                LIENS[code] = {"nom": nom, "fin": maintenant + DUREE_LIEN, "besoin": besoin}
            print(f"{self.email()} demande un lien pour relier un Claude à {nom}", flush=True)
            return self.json(200, {"ok": True, "nom": nom, "lien": f"https://tableau.{DOMAINE}/claude/{nom}/{code}"})
        # Un dépôt qui existe sans être une app ni un projet : le workflow le voit à l'instant même, et refuse.
        pris, deja = nom in {*etat["noms_pris"], *(a["nom"] for a in etat["apps"])}, depot in PROJETS_LANCES
        # Réservé avant d'appeler GitHub : deux personnes au même instant n'auront pas le même nom.
        if pris or (etat["projets"].get(depot) or PROJETS_LANCES.setdefault(depot, self.email())) != self.email():
            return self.json(409, {"erreur": f"« {nom} » est déjà pris : choisir un autre nom"})
        reference, depuis = uuid.uuid4().hex[:12], int(time.time())
        if erreur := self.lancer("nouveau-projet.yml", {"nom": nom, "reference": reference}):
            if not deja:
                PROJETS_LANCES.pop(depot, None)
            return erreur
        print(f"{self.email()} crée le projet {nom}", flush=True)
        threading.Thread(target=self.noter_projet, args=(nom, self.email(), reference, depuis), daemon=True).start()
        return self.json(202, {"ok": True, "nom": nom, "suivi": f"{nom} {reference}", "depuis": depuis})

    def relier(self, envoi=False):
        """Lien collé à un Claude, sans Keycloak : son code fait foi. GET : la marche à suivre (relier.txt). POST : la
        clé publique qu'il vient de créer, posée sur le dépôt par le workflow « Clés » ; le lien ne sert alors plus."""
        nom, _, code = self.path.removeprefix("/claude/").partition("/")
        with VERROU_LIENS:
            lien = LIENS.get(code)
        if not lien or lien["nom"] != nom or lien["fin"] < time.time():
            return self.envoyer(410, "text/plain", "Lien expiré ou déjà utilisé. Demande à la personne d'ouvrir "
                                f"https://tableau.{DOMAINE}/#/projet, de cliquer « Redonner accès » (« Donner accès » la première fois), et de te coller la nouvelle ligne.\n")
        if not envoi:
            with open(os.path.join(self.directory, "relier.txt"), encoding="utf-8") as f:
                marche = f.read().replace("{{NOM}}", nom).replace("{{LIEN}}", f"https://tableau.{DOMAINE}{self.path}")
            return self.envoyer(200, "text/plain", marche.replace("{{BESOIN}}", citer(lien["besoin"])))
        longueur = self.headers.get("Content-Length") or ""
        corps = self.rfile.read(min(int(longueur), 1024)) if longueur.isdecimal() else b""
        cle = " ".join(corps.decode("ascii", "replace").split()[:2])
        if not CLE.fullmatch(cle):
            return self.envoyer(400, "text/plain", "Clé refusée : envoie le fichier .pub d'une clé ed25519. Le lien reste valable.\n")
        with VERROU_LIENS:
            lien = LIENS.pop(code, None)
        if not lien:  # deux envois en même temps
            return self.envoyer(410, "text/plain", "Lien déjà utilisé.\n")
        reference, depuis = uuid.uuid4().hex[:12], int(time.time())
        if erreur := self.lancer("cles.yml", {"nom": nom, "cle": cle, "reference": reference}):
            LIENS[code] = lien
            return erreur
        print(f"un Claude se relie à {nom}", flush=True)
        # Clé posée : sa date, pour que la page dise quand l'accès a expiré.
        threading.Thread(target=self.noter, args=(f"Clé de {nom} {reference}", "cles.yml", depuis, {"action": "relie", "nom": nom}), daemon=True).start()
        return self.envoyer(202, "text/plain", "Clé reçue : le dépôt s'ouvre dans une minute environ. Passe à l'étape 3.\n")

    def noter(self, titre, workflow, depuis, demande):
        """Attend l'issue de ce passage (sa référence le distingue) et, s'il a réussi, dépose cette demande. Rend
        l'issue, None au bout de 15 minutes."""
        issue = None
        while not issue and time.time() - depuis < 900:
            time.sleep(PAUSE_PROJET)
            try:
                issue = suivre(titre, depuis, workflow).get("conclusion")
                if issue == "success":
                    self.deposer(demande)
            except (OSError, ValueError, KeyError) as e:
                print(f"{titre} : issue pas encore lue ({e})", flush=True)
                issue = None
        print(f"{titre} : {issue or 'pas d’issue en 15 minutes, non noté'}", flush=True)
        return issue

    def noter_projet(self, nom, email, reference, depuis):
        """Le projet n'est noté que si le dépôt a été créé. Noté dès le clic, un nom refusé par GitHub serait pris, et un
        dépôt fait à la main, volé. Tableau relancé entre-temps : redemander le même projet le note."""
        if self.noter(f"Nouveau projet {nom} {reference}", "nouveau-projet.yml", depuis, {"action": "projet", "nom": nom, "email": email}) != "success":
            PROJETS_LANCES.pop(f"claude-murgat/{nom}", None)

    def acces(self, app, demande):
        """Qui peut ouvrir l'app : les comptes Keycloak listés, ou tous (liste vide). Un administrateur
        désigne aussi son gestionnaire ("" : aucun, les administrateurs seulement)."""
        emails = demande.get("acces")
        if not isinstance(emails, list) or len(emails) > 200 or not all(isinstance(e, str) and EMAIL.fullmatch(e) for e in emails):
            return self.json(400, {"erreur": "liste de comptes invalide (200 au plus)"})
        changement = {"acces": emails}
        if "gestionnaire" in demande:
            if not self.admin():
                return self.json(403, {"erreur": "seul un administrateur du tableau désigne qui gère une app"})
            gestionnaire = demande["gestionnaire"]
            if gestionnaire != "" and not (isinstance(gestionnaire, str) and EMAIL.fullmatch(gestionnaire)):
                return self.json(400, {"erreur": "gestionnaire invalide"})
            changement["gestionnaire"] = gestionnaire
        try:
            self.deposer({"nom": app["nom"], "action": "acces", **changement})
        except OSError as e:
            print(f"accès impossible à enregistrer pour {app['nom']} : {e}", flush=True)
            return self.json(500, {"erreur": "le serveur n'a pas pu enregistrer ce choix"})
        print(f"{self.email()} change qui peut ouvrir {app['nom']} : {len(emails) or 'tous les'} comptes"
              + (f", gestionnaire {changement['gestionnaire'] or 'aucun'}" if "gestionnaire" in changement else ""), flush=True)
        return self.json(202, {"ok": True})

    def secret(self, app, demande):
        # Clés et réglages d'une app : gardés sur le serveur seulement, jamais renvoyés au navigateur.
        variable, valeur = demande.get("variable"), demande.get("valeur")
        connues = {v.get("nom") for v in app.get("variables") or []} | set(app.get("renseignees") or [])
        if not isinstance(variable, str) or not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,63}", variable) or variable not in connues:
            return self.json(400, {"erreur": "réglage inconnu pour cette app"})
        if not isinstance(valeur, str) or not valeur or len(valeur) > 4096 or any(c in valeur for c in "\r\n\0"):
            return self.json(400, {"erreur": "valeur refusée : une seule ligne, 4096 caractères au plus"})
        try:
            self.deposer({"nom": app["nom"], "action": "secret", "variable": variable, "valeur": valeur})
        except OSError as e:
            print(f"réglage impossible pour {app['nom']} : {e}", flush=True)
            return self.json(500, {"erreur": "le serveur n'a pas pu enregistrer la valeur"})
        print(f"{self.email()} renseigne {variable} pour {app['nom']} (valeur masquée)", flush=True)
        return self.json(202, {"ok": True})


if __name__ == "__main__":  # importé par les essais (essais/surveiller_prs.py) : pas de serveur
    ThreadingHTTPServer(("0.0.0.0", 8080), Tableau).serve_forever()
