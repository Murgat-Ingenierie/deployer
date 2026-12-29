# Relais vers le chat (MurgaChat) : une app listée dans CHAT_APPS (config.env) envoie un message
# privé à un salarié, POST /message {"email", "texte", "lien" facultatif}. L'app n'a aucun secret :
# le relais la reconnaît au réseau Docker par lequel elle arrive (table sous-réseau → app écrite par
# synchro.sh ; il n'a pas accès à Docker), vérifie le message, puis le transmet au chat
# (POST /relais/message) avec son propre jeton. Seul ce conteneur joint le chat, et rien d'autre
# (parefeu.sh, pont br-relais-chat). Lancé par compose.yml (profil « chat »).
import http, http.client, ipaddress, json, os, re, sys, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer

CHAT_URL = os.environ.get("CHAT_URL", "").rstrip("/")
JETON = os.environ.get("RELAIS_CHAT_TOKEN", "")
DOMAINE = os.environ.get("DOMAINE", "")  # adresse des apps : https://<app>.<DOMAINE>
HOTE = os.environ.get("HOTE", "")  # adresse de l'app quand elle a sa propre VM (vm.py)
TABLE = os.environ.get("TABLE", "/table/apps.json")
PORT = int(os.environ.get("PORT", "8080"))
MAX_APP_HEURE = int(os.environ.get("MAX_APP_HEURE", "100"))  # messages par app et par heure
MAX_DESTINATAIRE_HEURE = int(os.environ.get("MAX_DESTINATAIRE_HEURE", "20"))  # par app et destinataire, par heure
# Connexions simultanées : par app (une app trop pressée ne gêne qu'elle) et en tout (pids_limit de compose.yml).
MAX_CONNEXIONS_APP = int(os.environ.get("MAX_CONNEXIONS_APP", "8"))
MAX_CONNEXIONS = int(os.environ.get("MAX_CONNEXIONS", "96"))
TAILLE_MAX, TEXTE_MAX, LIEN_MAX = 4096, 500, 500

NOM = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
# Pas de filtre de domaine : certains salariés n'ont que leur e-mail perso. Le chat ne livre qu'au
# compte qui a exactement cette adresse ; un e-mail inconnu donne 404.
EMAIL = re.compile(r"[a-z0-9]+(?:[._+-][a-z0-9]+)*@[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)+")
# Le seul lien admis est le champ « lien », vers l'app elle-même : rien qui ressemble à une adresse
# dans le texte. Le chat doit de toute façon l'afficher tel quel (ni HTML, ni Markdown, ni lien
# automatique) : ce filtre n'est qu'une seconde barrière.
ADRESSE = re.compile(r"""(?ix)
    [<>]                                              # HTML, liens automatiques <…>
  | \]\(                                              # lien Markdown
  | [a-z]:[/\\]                                       # https:/…, https:\\…
  | \b(?:javascript|vbscript|data|file|https?|mailto)\s*:
  | \bwww\.
  | \b[a-z0-9-]+\.[a-z]{2,}/                          # nom.tld/…
  | \b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|fr|net|org|eu|io|info|biz|xyz|app|dev|link|site|online|top|ly|ru|cn)\b
""")
LIEN = re.compile(r"[A-Za-z0-9\-._~:/?#@!$&()*+,;=%]+")  # RFC 3986, sans ' [ ] (ni " < > espace \)


def invisible(texte):  # contrôle (sauf saut de ligne), format (sens d'écriture, largeur nulle…), non attribué
    return any(c != "\n" and unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") for c in texte)


class SansSuivre(urllib.request.HTTPRedirectHandler):  # le jeton du chat ne suit pas une redirection
    def redirect_request(self, *args, **kwargs):
        return None


OUVREUR = urllib.request.build_opener(urllib.request.ProxyHandler({}), SansSuivre)
envois, verrou = {}, threading.Lock()


def journal(texte):
    print(f"{time.strftime('%F %T')} {texte}", flush=True)


def app_de(ip):  # app dont le réseau contient cette adresse, d'après la table de synchro.sh
    try:
        table = json.load(open(TABLE))
        adresse = ipaddress.ip_address(ip)
    except (OSError, ValueError):
        return None
    if not isinstance(table, dict):
        return None
    for reseau, app in table.items():
        try:
            if isinstance(app, str) and NOM.fullmatch(app) and adresse in ipaddress.ip_network(reseau):
                return app
        except ValueError:
            continue
    return None


def valider(app, donnees):  # (message pour le chat, None) ou (None, raison du refus)
    if not isinstance(donnees, dict) or not set(donnees) <= {"email", "texte", "lien"}:
        return None, "champs attendus : email, texte, lien (facultatif)"
    email, texte, lien = donnees.get("email"), donnees.get("texte"), donnees.get("lien")
    email = email.strip().lower() if isinstance(email, str) else ""
    if not EMAIL.fullmatch(email):
        return None, "email : adresse e-mail du destinataire attendue (prenom.nom@domaine.fr)"
    texte = texte.strip() if isinstance(texte, str) else ""
    if not texte or len(texte) > TEXTE_MAX:
        return None, f"texte : de 1 à {TEXTE_MAX} caractères"
    if invisible(texte):
        return None, "texte : caractère invisible ou de contrôle refusé"
    if ADRESSE.search(texte):
        return None, "texte : rien qui ressemble à une adresse web ou à du HTML, le lien va dans le champ « lien »"
    message = {"app": app, "email": email, "texte": texte}
    if lien is not None:
        if not isinstance(lien, str) or len(lien) > LIEN_MAX or not LIEN.fullmatch(lien):
            return None, f"lien : adresse de {LIEN_MAX} caractères au plus, caractères d'URL seulement (sans espace ni guillemet)"
        p = urllib.parse.urlsplit(lien)
        if HOTE and p.netloc == HOTE:  # app sur sa propre VM : le chat n'admet que son ancienne adresse, qui y renvoie
            p = p._replace(netloc=f"{app}.{DOMAINE}")
            lien = p.geturl()
        if not DOMAINE or p.scheme != "https" or p.netloc != f"{app}.{DOMAINE}":
            return None, f"lien : seulement vers l'app elle-même (https://{HOTE or f'{app}.{DOMAINE}'}/…)"
        if "oauth2" in urllib.parse.unquote(p.path).lower():  # connexion et déconnexion de la plateforme
            return None, "lien : pas vers /oauth2/ (connexion de la plateforme)"
        message["lien"] = lien
    return message, None


def attente(app, email):  # 0 si l'envoi est admis (et compté), sinon secondes à attendre
    maintenant = time.monotonic()
    with verrou:
        for cle in list(envois):
            d = envois[cle]
            while d and d[0] <= maintenant - 3600:
                d.popleft()
            if not d:
                del envois[cle]
        for cle, plafond in ((("app", app), MAX_APP_HEURE), (("destinataire", app, email), MAX_DESTINATAIRE_HEURE)):
            d = envois.get(cle)
            if d and len(d) >= plafond:
                return int(d[0] + 3600 - maintenant) + 1
        for cle in (("app", app), ("destinataire", app, email)):
            envois.setdefault(cle, deque()).append(maintenant)
    return 0


def rembourser(app, email):  # envoi compté mais pas abouti par la faute du chat : il ne compte pas
    with verrou:
        for cle in (("app", app), ("destinataire", app, email)):
            if envois.get(cle):
                envois[cle].pop()


def envoyer(message):  # code HTTP du chat, None s'il ne répond pas
    requete = urllib.request.Request(f"{CHAT_URL}/relais/message", method="POST", data=json.dumps(message).encode(),
                                     headers={"Authorization": f"Bearer {JETON}", "Content-Type": "application/json"})
    try:
        with OUVREUR.open(requete, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError):  # injoignable, réponse illisible
        return None


class Relais(BaseHTTPRequestHandler):
    server_version, sys_version = "relais-chat", ""
    timeout = 5  # par lecture ; le nombre de connexions par app est plafonné à l'arrivée (Serveur)

    def log_message(self, *args):  # le journal dit qui envoie à qui, jamais le texte
        pass

    def repondre(self, code, corps, entetes=()):
        donnees = json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(donnees)))
        for nom, valeur in entetes:
            self.send_header(nom, valeur)
        self.end_headers()
        self.wfile.write(donnees)

    def refuser(self, app, code, raison, entetes=()):
        journal(f"{app or self.client_address[0]} : refusé {code} ({raison})")
        self.repondre(code, {"erreur": raison}, entetes)

    def do_POST(self):
        app = app_de(self.client_address[0])
        if not app:
            return self.refuser(None, 403, "app non autorisée à écrire dans le chat (CHAT_APPS, config.env du deployer)")
        if self.path != "/message":
            return self.refuser(app, 404, "seule route : POST /message")
        if self.headers.get("Transfer-Encoding"):
            return self.refuser(app, 411, "Content-Length attendu")
        try:
            longueur = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.refuser(app, 411, "Content-Length attendu")
        if not 0 < longueur <= TAILLE_MAX:
            return self.refuser(app, 413, f"corps JSON de {TAILLE_MAX} octets au plus")
        try:
            donnees = json.loads(self.rfile.read(longueur))
        except (ValueError, OSError):
            return self.refuser(app, 400, "corps JSON illisible")
        message, raison = valider(app, donnees)
        if raison:
            return self.refuser(app, 400, raison)
        if not CHAT_URL or not JETON:
            return self.refuser(app, 503, "relais non configuré (jeton du chat absent) : prévenir un administrateur")
        email = message["email"]
        secondes = attente(app, email)
        if secondes:
            return self.refuser(app, 429, "trop de messages : les regrouper, ou réessayer plus tard", [("Retry-After", str(secondes))])
        code = envoyer(message)
        if code is not None and 200 <= code < 300:
            journal(f"{app} → {email} : envoyé")
            return self.repondre(200, {"ok": True})
        if code == 404:  # compté : sonder les comptes du chat coûte autant qu'écrire
            return self.refuser(app, 404, f"{email} : destinataire inconnu du chat")
        if code == 400:
            return self.refuser(app, 400, "le chat refuse ce message")
        rembourser(app, email)
        if code == 429:
            return self.refuser(app, 429, "le chat demande de ralentir : réessayer plus tard", [("Retry-After", "60")])
        if code in (401, 403):
            return self.refuser(app, 503, f"le chat refuse le relais ({code}) : prévenir un administrateur")
        if code is None:
            return self.refuser(app, 503, "chat injoignable : réessayer plus tard")
        return self.refuser(app, 502, f"le chat a répondu {code} : réessayer plus tard")


class Serveur(HTTPServer):
    # Un fil par connexion, plafonné à l'arrivée par app (et pour l'inconnu) : au-delà, la connexion est
    # fermée sans réponse, sans fil. Une app qui en ouvre trop ne bloque donc pas les autres.
    request_queue_size = 64

    def __init__(self, *args):
        super().__init__(*args)
        self.actives, self.verrou_actives = {}, threading.Lock()

    def process_request(self, requete, adresse):
        app = app_de(adresse[0])  # None : inconnue, refusée (403) par son fil, dans la même limite
        with self.verrou_actives:
            admise = self.actives.get(app, 0) < MAX_CONNEXIONS_APP and sum(self.actives.values()) < MAX_CONNEXIONS
            if admise:
                self.actives[app] = self.actives.get(app, 0) + 1
        if not admise:
            journal(f"{app or adresse[0]} : connexion fermée (plus de {MAX_CONNEXIONS_APP} à la fois)")
            return self.shutdown_request(requete)
        try:
            threading.Thread(target=self.traiter, args=(requete, adresse, app), daemon=True).start()
        except RuntimeError:  # plus de fil possible
            self.liberer(app)
            self.shutdown_request(requete)

    def traiter(self, requete, adresse, app):
        try:
            self.finish_request(requete, adresse)
        except Exception:
            self.handle_error(requete, adresse)
        finally:
            self.shutdown_request(requete)
            self.liberer(app)

    def handle_error(self, requete, adresse):  # client parti avant la réponse : une ligne, pas une trace
        erreur = sys.exc_info()[1]
        if isinstance(erreur, OSError):
            journal(f"{adresse[0]} : connexion interrompue ({type(erreur).__name__})")
        else:
            super().handle_error(requete, adresse)

    def liberer(self, app):
        with self.verrou_actives:
            self.actives[app] -= 1
            if not self.actives[app]:
                del self.actives[app]


if not CHAT_URL or not JETON:
    journal("CHAT_URL ou RELAIS_CHAT_TOKEN absent : chaque message sera refusé (503)")
Serveur(("0.0.0.0", PORT), Relais).serve_forever()
