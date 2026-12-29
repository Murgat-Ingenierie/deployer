# Contrôle du relais vers le chat (plateforme/relais-chat/relais.py), sans Docker ni vrai chat :
# python3 -I essais/relais_chat.py. Un faux chat local reçoit ce que le relais transmet ; la table
# donne 127.0.0.1 à l'app « factures » et 127.0.0.2 à « gmao ». Sortie 1 s'il y a un écart.
import http.client, json, os, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JETON = "jeton-essai"
recus, detournes = [], []


class FauxChat(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        corps = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/vol":  # cible d'une redirection : le jeton ne doit jamais y arriver
            detournes.append(self.headers.get("Authorization"))
        message = json.loads(corps)
        recus.append((self.path, self.headers.get("Authorization"), message))
        local = message["email"].split("@")[0]
        if local == "coupe":  # connexion coupée sans réponse
            self.close_connection = True
            return self.connection.shutdown(socket.SHUT_RDWR)
        code = {"inconnu": 404, "jeton": 401, "redirige": 307, "panne": 500, "refuse": 400, "lent": 429}.get(local, 201)
        self.send_response(code)
        if code == 307:
            self.send_header("Location", "/vol")
        self.send_header("Content-Length", "0")
        self.end_headers()


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


chat = ThreadingHTTPServer(("127.0.0.1", 0), FauxChat)
threading.Thread(target=chat.serve_forever, daemon=True).start()
dossier = tempfile.mkdtemp()
table = os.path.join(dossier, "apps.json")
TABLE_ESSAI = {"127.0.0.1/32": "factures", "127.0.0.2/32": "gmao"}
json.dump(TABLE_ESSAI, open(table, "w"))
journal = open(os.path.join(dossier, "journal"), "w+")


def lancer(**autres):
    port = port_libre()
    relais = subprocess.Popen([sys.executable, "-I", os.path.join(RACINE, "plateforme/relais-chat/relais.py")], stdout=journal,
                              stderr=subprocess.STDOUT, env={"CHAT_URL": f"http://127.0.0.1:{chat.server_port}",
                              "RELAIS_CHAT_TOKEN": JETON, "DOMAINE": "apps.charlesmurgat.com",
                              "TABLE": table, "PORT": str(port), "MAX_DESTINATAIRE_HEURE": "3", "MAX_APP_HEURE": "100", **autres})
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            time.sleep(0.1)
    return port, relais


port, relais = lancer()

ecarts = []


def poster(corps, chemin="/message", entetes=None, source="127.0.0.1"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15, source_address=(source, 0))
    donnees = corps if isinstance(corps, bytes) else json.dumps(corps).encode()
    c.request("POST", chemin, body=donnees, headers=entetes or {"Content-Type": "application/json"})
    r = c.getresponse()
    reponse = (r.status, json.loads(r.read() or b"{}"), r.getheader("Retry-After"))
    c.close()
    return reponse


def attendu(nom, code, corps, **kwargs):
    statut, reponse, _ = poster(corps, **kwargs)
    print(f"{'ok    ' if statut == code else 'ÉCART '} {nom} : {statut}{' ' + reponse.get('erreur', '') if statut != 200 else ''}")
    if statut != code:
        ecarts.append(nom)


bon = {"email": "Alice.Martin@charlesmurgat.com", "texte": "Facture Dupont, 1 240 €, à valider",
       "lien": "https://factures.apps.charlesmurgat.com/factures/12?vue=1"}
try:
    attendu("message valide", 200, bon)
    chemin, autorisation, message = recus[-1]
    if (chemin, autorisation) != ("/relais/message", f"Bearer {JETON}") or message != {**bon, "app": "factures", "email": "alice.martin@charlesmurgat.com"}:
        ecarts.append(f"transmis au chat : {recus[-1]}")
    attendu("sans lien", 200, {"email": "bob@charlesmurgat.com", "texte": "Deux lignes\nde texte"})
    attendu("e-mail perso", 200, {**bon, "email": "Jean.Dupont+factures@GMail.com"})
    if recus[-1][2].get("email") != "jean.dupont+factures@gmail.com":
        ecarts.append(f"e-mail perso transmis au chat : {recus[-1][2].get('email')}")
    attendu("e-mail sous un sous-domaine", 200, {**bon, "email": "x@mail.charlesmurgat.com"})
    attendu("e-mail sans point dans le domaine", 400, {**bon, "email": "x@localhost"})
    attendu("e-mail au domaine qui commence par un tiret", 400, {**bon, "email": "x@-gmail.com"})
    attendu("e-mail au domaine avec ..", 400, {**bon, "email": "x@gmail..com"})
    attendu("e-mail au domaine terminé par un point", 400, {**bon, "email": "x@gmail.com."})
    attendu("e-mail avec deux @", 400, {**bon, "email": "x@y@gmail.com"})
    attendu("e-mail absent", 400, {"texte": "t"})
    attendu("champ en trop", 400, {**bon, "piece_jointe": "JVBERi0"})
    attendu("corps qui n'est pas un objet", 400, ["x"])
    attendu("texte vide", 400, {**bon, "texte": "   "})
    attendu("texte trop long", 400, {**bon, "texte": "a" * 501})
    attendu("adresse dans le texte", 400, {**bon, "texte": "Voir https://exemple.fr"})
    attendu("www dans le texte", 400, {**bon, "texte": "Voir www.exemple.fr"})
    attendu("lien Markdown dans le texte", 400, {**bon, "texte": "[ici](javascript:alert(1))"})
    attendu("caractère de sens d'écriture", 400, {**bon, "texte": "Facture ‮exe.fdp"})
    attendu("caractère de contrôle", 400, {**bon, "texte": "a\x1b[31mb"})
    for nom, car in (("U+061C", "\u061c"), ("C1 U+009B", "\u009b"), ("U+0085", "\u0085"), ("U+00AD", "\u00ad"),
                     ("U+2060", "\u2060"), ("étiquette U+E0041", "\U000e0041"), ("demi-caractère", "\ud800"), ("U+2028", "\u2028")):
        attendu(f"invisible {nom}", 400, {**bon, "texte": f"Facture{car}12"})
    attendu("domaine nu", 400, {**bon, "texte": "reconnectez-vous sur charlesmurgat-login.com"})
    attendu("nom.tld/chemin", 400, {**bon, "texte": "voir evil.example/sso"})
    attendu("javascript: dans le texte", 400, {**bon, "texte": "javascript:alert(1)"})
    attendu("https:/ à une barre", 400, {**bon, "texte": "https:/evil.com"})
    attendu("https:\\ antislash", 400, {**bon, "texte": "https:\\evil"})
    attendu("HTML", 400, {**bon, "texte": "<a href=x>clic</a>"})
    attendu("lien automatique <…>", 400, {**bon, "texte": "<javascript:alert(1)>"})
    attendu("texte ordinaire avec deux-points et chiffres", 200, {**bon, "email": "dora@charlesmurgat.com", "texte": "Facture n°12 : 1 240,50 € (fichier facture_12.pdf), échéance 12/01. Merci !"})
    attendu("e-mail avec %", 400, {**bon, "email": "%@charlesmurgat.com"})
    attendu("e-mail avec ..", 400, {**bon, "email": "a..b@charlesmurgat.com"})
    attendu("lien vers un autre site", 400, {**bon, "lien": "https://exemple.fr/"})
    attendu("lien vers une autre app", 400, {**bon, "lien": "https://gmao.apps.charlesmurgat.com/"})
    attendu("lien avec identifiants", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com@exemple.fr/"})
    attendu("lien avec port", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com:8443/"})
    attendu("lien en http", 400, {**bon, "lien": "http://factures.apps.charlesmurgat.com/"})
    attendu("lien avec espace", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com/a b"})
    attendu("lien avec antislash", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com\\@exemple.fr/"})
    attendu("lien javascript", 400, {**bon, "lien": "javascript:alert(1)"})
    attendu("lien avec guillemet", 400, {**bon, "lien": 'https://factures.apps.charlesmurgat.com/"onfocus="alert(1)'})
    attendu("lien avec chevron", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com/<x>"})
    attendu("lien avec U+202E", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com/\u202efdp"})
    attendu("lien vers /oauth2/sign_out", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com/oauth2/sign_out"})
    attendu("lien vers /%6Fauth2/ encodé", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com/%6Fauth2/start?rd=x"})
    attendu("lien vers //oauth2/", 400, {**bon, "lien": "https://factures.apps.charlesmurgat.com//oauth2/start"})
    attendu("JSON illisible", 400, b"{pas du json")
    attendu("corps trop gros", 413, b"x" * 5000)
    attendu("mauvaise route", 404, bon, chemin="/autre")
    attendu("destinataire inconnu du chat", 404, {**bon, "email": "inconnu@charlesmurgat.com"})
    attendu("jeton refusé par le chat", 503, {**bon, "email": "jeton@charlesmurgat.com"})
    attendu("chat en erreur", 502, {**bon, "email": "panne@charlesmurgat.com"})
    attendu("message refusé par le chat", 400, {**bon, "email": "refuse@charlesmurgat.com"})
    attendu("chat qui demande de ralentir", 429, {**bon, "email": "lent@charlesmurgat.com"})
    attendu("connexion coupée par le chat", 503, {**bon, "email": "coupe@charlesmurgat.com"})
    attendu("redirection du chat non suivie", 502, {**bon, "email": "redirige@charlesmurgat.com"})
    if detournes:
        ecarts.append("le jeton a suivi une redirection")
    # Plafond par destinataire : 3 par heure ici ; alice a déjà reçu 1 message.
    attendu("2e message à alice", 200, bon)
    attendu("3e message à alice", 200, bon)
    statut, _, attente = poster(bon)
    print(f"{'ok    ' if statut == 429 and attente and int(attente) > 0 else 'ÉCART '} 4e message à alice : {statut}, Retry-After {attente}")
    if statut != 429 or not attente:
        ecarts.append("plafond par destinataire")
    attendu("autre destinataire malgré le plafond d'alice", 200, {**bon, "email": "carole@charlesmurgat.com"})
    # Envois que le chat n'a pas reçus : non comptés. Destinataire inconnu (404) : compté.
    for i in range(4):
        attendu(f"chat coupé, essai {i + 1} (non compté)", 503, {**bon, "email": "coupe@charlesmurgat.com"})
    for i in range(2):  # le 1er est parti plus haut (« destinataire inconnu du chat »)
        attendu(f"destinataire inconnu, essai {i + 2}", 404, {**bon, "email": "inconnu@charlesmurgat.com"})
    attendu("destinataire inconnu, 4e essai (les 404 comptent)", 429, {**bon, "email": "inconnu@charlesmurgat.com"})
    # Connexions à la fois : 8 par app. factures en ouvre 8 qui traînent ; la 9e est fermée sans
    # réponse, et gmao (autre réseau) n'est pas gênée.
    lentes = []
    for _ in range(8):
        lentes.append(socket.create_connection(("127.0.0.1", port), timeout=5, source_address=("127.0.0.1", 0)))
        lentes[-1].send(b"POST /message HTTP/1.1\r\n")
    time.sleep(0.5)
    neuvieme = socket.create_connection(("127.0.0.1", port), timeout=5, source_address=("127.0.0.1", 0))
    try:
        neuvieme.sendall(b"POST /message HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}")
        fermee = neuvieme.recv(100) == b""
    except OSError:
        fermee = True
    neuvieme.close()
    print(f"{'ok    ' if fermee else 'ÉCART '} 9e connexion simultanée de factures : {'fermée sans réponse' if fermee else 'servie'}")
    if not fermee:
        ecarts.append("plafond de connexions par app")
    statut, reponse, _ = poster({"email": "eve@charlesmurgat.com", "texte": "Bon de travail à signer",
                                 "lien": "https://gmao.apps.charlesmurgat.com/bt/4"}, source="127.0.0.2")
    print(f"{'ok    ' if statut == 200 else 'ÉCART '} gmao pendant que factures sature : {statut}")
    if statut != 200 or recus[-1][2].get("app") != "gmao":
        ecarts.append("une app saturée gêne les autres")
    for s_ in lentes:
        s_.close()
    time.sleep(0.5)
    attendu("factures de nouveau servie une fois ses connexions fermées", 200, {**bon, "email": "fred@charlesmurgat.com"})
    # App inconnue : la table ne contient plus le réseau d'où vient la requête.
    json.dump({"10.213.9.0/24": "factures"}, open(table, "w"))
    attendu("réseau absent de la table", 403, bon)
    open(table, "w").write("{illisible")
    attendu("table illisible", 403, bon)
    json.dump({"127.0.0.1/32": "../x"}, open(table, "w"))
    attendu("nom d'app invalide dans la table", 403, bon)
    json.dump(TABLE_ESSAI, open(table, "w"))
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    c.putrequest("POST", "/message")
    c.putheader("Transfer-Encoding", "chunked")
    c.endheaders()
    c.send(b"0\r\n\r\n")
    statut = c.getresponse().status
    print(f"{'ok    ' if statut == 411 else 'ÉCART '} corps en morceaux (chunked) : {statut}")
    if statut != 411:
        ecarts.append("chunked")
    c.close()
    relais.terminate()
    relais.wait()
    port, relais = lancer(HOTE="factures.charlesmurgat.com")  # app sur sa propre VM (vm.py)
    attendu("app sortie : lien vers sa nouvelle adresse", 200, {**bon, "lien": "https://factures.charlesmurgat.com/factures/12?vue=1"})
    if recus[-1][2].get("lien") != bon["lien"]:
        ecarts.append("app sortie : le chat reçoit l'ancienne adresse, la seule qu'il admet")
    attendu("app sortie : lien vers son ancienne adresse", 200, bon)
    attendu("app sortie : lien vers une autre app sortie", 400, {**bon, "lien": "https://gmao.charlesmurgat.com/"})
    attendu("app sortie : lien vers /oauth2/", 400, {**bon, "lien": "https://factures.charlesmurgat.com/oauth2/sign_out"})
finally:
    relais.terminate()
    relais.wait()
journal.seek(0)
lignes = journal.read()
if "Dupont" in lignes or "Traceback" in lignes or "Exception" in lignes:
    ecarts.append("le journal contient le texte d'un message ou une erreur Python")
print("--- journal du relais (erreurs)\n" + "\n".join(l for l in lignes.splitlines() if not l[:2].isdigit()))
print("ÉCARTS : " + ", ".join(ecarts) if ecarts else "tout est conforme")
sys.exit(1 if ecarts else 0)
