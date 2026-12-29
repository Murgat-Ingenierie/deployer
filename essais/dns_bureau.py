# Contrôle de plateforme/vm-dediees/dns-bureau.py, sans Meraki ni réseau du bureau : python3 -I essais/dns_bureau.py. Un faux
# Meraki (mêmes chemins et mêmes réponses que sa documentation) tient l'état du routeur ; ce qui compte ici : rien d'écrit sans
# accord ni ailleurs que sur le routeur du bureau, l'app jamais sans sa connexion, et le retour en arrière. Sortie 1 s'il y a un écart.
import contextlib, importlib.util, io, json, os, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ecarts = []
for variable in ("http_proxy", "https_proxy", "all_proxy"):  # le faux Meraki est local
    os.environ.pop(variable, None)
    os.environ.pop(variable.upper(), None)
spec = importlib.util.spec_from_file_location("dns_bureau", f"{RACINE}/plateforme/vm-dediees/dns-bureau.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)
RELAIS, PUBLIQUE, APP, AUTRE = d.RELAIS, "51.77.222.190", "essai.charlesmurgat.com", "autre.apps.charlesmurgat.com"
CONNEXION = ["auth.charlesmurgat.com", "auth.apps.charlesmurgat.com"]
DNS = "/organizations/2/appliance/dns"


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


class Meraki(BaseHTTPRequestHandler):
    def do_GET(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"] or 0)) or "null")
        chemin, e = self.path.split("?")[0], etat
        if self.headers["Authorization"] != "Bearer cle-essai":
            return self.rendre(401, {"errors": ["Invalid API key"]})
        if self.command != "GET":
            ecrits.append((self.command, chemin.removeprefix(DNS), corps))
        if (self.command, chemin.removeprefix(DNS)) == e["refus"]:
            return self.rendre(400, {"errors": ["refus d'essai"]})
        lus = {"/organizations": [{"id": "1", "name": "Autre"}, {"id": "2", "name": "Bureau"}],
               "/organizations/1/devices": [{"mac": "00:00:00:00:00:01", "networkId": "N_ailleurs", "model": "MX67"}],
               "/organizations/2/devices": [{"mac": "00:00:00:00:00:02", "networkId": "N_depot", "model": "MX67"},
                                            {"mac": e["mac"], "networkId": "N_bureau", "model": "MX85", "name": "Siège"}],
               f"{DNS}/split/profiles/assignments": {"items": e["split"]}, f"{DNS}/local/profiles": e["profils"],
               f"{DNS}/local/profiles/assignments": {"items": e["affectes"]}, f"{DNS}/local/records": e["noms"]}
        if self.command == "GET":
            return self.rendre(200, lus[chemin])
        if chemin == f"{DNS}/local/profiles":
            e["profils"].append({"profileId": "9", **corps})
            return self.rendre(201, e["profils"][-1])
        if chemin == f"{DNS}/local/profiles/assignments/bulkCreate":
            e["affectes"] += [{"assignmentId": "7", **a} for a in corps["items"]]
        elif chemin == f"{DNS}/local/profiles/assignments/bulkDelete":
            e["affectes"] = [a for a in e["affectes"] if {"assignmentId": a["assignmentId"]} not in corps["items"]]
        elif self.command == "PUT":
            next(n for n in e["noms"] if n["recordId"] == chemin.rsplit("/", 1)[1]).update(corps)
        else:
            e["noms"].append({"recordId": str(len(e["noms"])), **corps})
        self.rendre(200, {})

    do_POST = do_PUT = do_DELETE = do_GET

    def rendre(self, code, corps):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(corps).encode())

    def log_message(self, *_):
        pass


def routeur(nom):  # ce que répond le DNS du bureau, d'après l'état chez Meraki
    profils = [a["profile"]["id"] for a in etat["affectes"] if a["network"]["id"] == "N_bureau" and not etat["fige"]]
    return next((n["address"] for n in etat["noms"] if n["hostname"] == nom and n["profile"]["id"] in profils), PUBLIQUE)


def lancer(*args, accord="o"):
    """Dernière ligne affichée, ou raison de l'arrêt ; ce qui a été écrit chez Meraki ; la clé a-t-elle été demandée."""
    ecrits.clear()
    cles = []
    d.getpass.getpass = lambda invite: cles.append(1) or etat["cle"]
    d.input = lambda invite: accord
    with contextlib.redirect_stdout(io.StringIO()) as affiche:
        try:
            d.principal(list(args))
            fin = affiche.getvalue().splitlines()[-1].strip()
        except SystemExit as e:
            fin = f"arrêt : {e}"
    etat["ecran"] = affiche.getvalue()
    return fin, list(ecrits), bool(cles)


def neuf(**champs):
    etat.clear()
    etat.update({"mac": "aa:bb:cc:11:22:33", "cle": "cle-essai", "split": [], "profils": [{"profileId": "1", "name": "Dépôt"}], "refus": None, "fige": False,
                 "affectes": [{"assignmentId": "3", "network": {"id": "N_depot"}, "profile": {"id": "1"}}],
                 "noms": [{"recordId": "0", "hostname": APP, "address": "10.0.0.1", "profile": {"id": "1"}}], **champs})


serveur = HTTPServer(("127.0.0.1", 0), Meraki)
threading.Thread(target=serveur.serve_forever, daemon=True).start()
d.API, d.adresse, d.time.sleep, etat, ecrits = f"http://127.0.0.1:{serveur.server_port}", routeur, lambda s: None, {}, []
d.curl = lambda champ, *options: ("https://aabbcc112233.devices.meraki.direct:8092/index.html" if champ == "redirect_url" else
                                  "302" if options[-1][8:-1] in (APP, AUTRE, *CONNEXION) else "404")
nom = lambda n: {"hostname": n, "address": RELAIS, "profile": {"id": "9"}}  # noqa: E731
AFFECTER = ("POST", "/local/profiles/assignments/bulkCreate", {"items": [{"network": {"id": "N_bureau"}, "profile": {"id": "9"}}]})

neuf()
verifier("sans accord, rien d'écrit", lancer(APP, accord="")[:2], ("arrêt : Rien n'est changé", []))
fin, faits, _ = lancer(APP)
verifier("première app : la connexion et elle, activées à la fin", faits, [
    ("POST", "/local/profiles", {"name": "deployer"}), *(("POST", "/local/records", nom(n)) for n in (*CONNEXION, APP)), AFFECTER])
verifier("première app : attendue du routeur", (fin[:5], [routeur(n) for n in (*CONNEXION, APP, AUTRE)]), ("Fait ", [RELAIS] * 3 + [PUBLIQUE]))
verifier("relancé, rien à écrire", lancer(APP)[1], [])
verifier("une app de plus : elle seule", lancer(AUTRE)[1], [("POST", "/local/records", nom(AUTRE))])
etat["noms"][3]["address"] = "172.16.9.9"
verifier("relais changé d'adresse", lancer(APP)[1], [("PUT", "/local/records/3", nom(APP))])
verifier("retirer : noms gardés, routeur du bureau seul", (lancer("--retirer")[1], routeur(APP), len(etat["affectes"]), len(etat["noms"])),
         ([("POST", "/local/profiles/assignments/bulkDelete", {"items": [{"assignmentId": "7"}]})], PUBLIQUE, 1, 5))
verifier("déjà retiré", lancer("--retirer")[:2], ("aucun nom local, rien à retirer", []))
verifier("remis, et tout ce qui revient est annoncé", (lancer(APP)[1], routeur(AUTRE), AUTRE in etat["ecran"]), ([AFFECTER], RELAIS, True))

neuf(refus=("POST", "/local/records"))
fin, faits, _ = lancer(APP)
verifier("nom refusé en route : rien d'activé", (fin[:21], AFFECTER in faits, routeur(CONNEXION[0])), ("arrêt : Meraki refuse", False, PUBLIQUE))
verifier("adresse que le relais ne sert pas : arrêt avant la clé", lancer("www.charlesmurgat.com")[1:], ([], False))
verifier("sans app, ou option inconnue", [lancer(*a)[0][:13] for a in ((), ("--aide",), (APP, "--retirer"))], ["arrêt : usage"] * 3)
for titre, champs, raison in (
        ("clé refusée", {"cle": "fausse"}, "Meraki refuse GET /organizations (401)"),
        ("routeur d'une autre entreprise", {"mac": "00:00:00:00:00:09"}, "cette clé ne donne pas accès"),
        ("noms déjà renvoyés ailleurs", {"split": [{"assignmentId": "5", "network": {"id": "N_bureau"}, "profile": {"id": "4"}}]}, "ce routeur renvoie déjà"),
        ("noms locaux d'un autre profil", {"affectes": [{"assignmentId": "5", "network": {"id": "N_bureau"}, "profile": {"id": "1"}}]}, "ce routeur a déjà")):
    neuf(**champs)
    fin, faits, _ = lancer(APP)
    verifier(titre, (fin[8:8 + len(raison)], faits), (raison, []))
neuf(profils=[{"profileId": "9", "name": "deployer"}], fige=True)
verifier("routeur qui ne suit pas", lancer(APP)[0][:40], "arrêt : Le routeur n'a pas encore changé")

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("dns_bureau : tout est conforme")
