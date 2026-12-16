# Contrôle de la règle « prêt = arrivé par une PR fusionnée », sans GitHub ni serveur :
# python3 -I essais/surveiller_prs.py. Un faux GitHub (réponses écrites ici) remplace l'API pour
# plateforme/surveiller.py ; refus_version de plateforme/tableau/tableau.py est appelée directement.
# Sortie 1 s'il y a un écart.
import contextlib, importlib.util, io, json, os, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ecarts = []


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(RACINE, chemin))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


s = charger("surveiller", "plateforme/surveiller.py")
t = charger("tableau", "plateforme/tableau/tableau.py")

DEPOT, BASE = "claude-murgat/essai", "b" * 40
sha = lambda n: f"{n:040x}"  # noqa: E731
appels = []


def github(depot_infos=(200, {"default_branch": "main"}), comparaisons=None, prs=None):
    """Faux GitHub : comparaisons = {page: (code, json)}, prs = {sha: (code, liste)}."""
    def api(chemin, jeton):
        appels.append(chemin)
        if chemin == f"/repos/{DEPOT}":
            return depot_infos
        if chemin.startswith(f"/repos/{DEPOT}/compare/"):
            page = int(chemin.rsplit("page=", 1)[1])
            return (comparaisons or {}).get(page, (200, {"status": "ahead", "total_commits": 0, "commits": []}))
        if chemin.startswith(f"/repos/{DEPOT}/commits/") and chemin.endswith("/pulls"):
            return (prs or {}).get(chemin.split("/")[-2], (200, []))
        return 404, None
    s.api = api


def comp(shas, total=None, status="ahead"):
    return 200, {"status": status, "total_commits": len(shas) if total is None else total, "commits": [{"sha": x} for x in shas]}


def pr(numero, titre="Sujet", merged=True, base="main"):
    return {"number": numero, "title": titre, "merged_at": "2026-12-16T10:00:00Z" if merged else None, "base": {"ref": base}}


# 1. Tout vient de PR fusionnées : branche + commit de fusion (PR 7), squash (PR 8).
github(comparaisons={1: comp([sha(1), sha(2), sha(3), sha(4)])},
       prs={sha(1): (200, [pr(7, "Relances")]), sha(2): (200, [pr(7, "Relances")]), sha(3): (200, [pr(7, "Relances")]), sha(4): (200, [pr(8, "Correctif")])})
r = s.verifier_prs(DEPOT, BASE, sha(4), "jeton")
verifier("PR fusionnées : valide", r["valide"], True)
verifier("PR fusionnées : liste", r["prs"], [{"numero": 7, "titre": "Relances"}, {"numero": 8, "titre": "Correctif"}])
verifier("PR fusionnées : rien hors PR", (r["hors_pr"], r["nb_hors_pr"]), ([], 0))

# 2. Un commit poussé directement sur main après la dernière PR fusionnée : pas prêt.
github(comparaisons={1: comp([sha(1), sha(2)])}, prs={sha(1): (200, [pr(7)])})
r = s.verifier_prs(DEPOT, BASE, sha(2), "jeton")
verifier("push direct : refusée", (r["valide"], r["hors_pr"], r["nb_hors_pr"]), (False, [sha(2)[:12]], 1))
verifier("push direct : PR quand même listée", r["prs"], [{"numero": 7, "titre": "Sujet"}])

# 2 bis. Push direct, puis une PR fusionnée : la fusion déclare tout prêt (pas de blocage sans issue).
github(comparaisons={1: comp([sha(1), sha(2)])}, prs={sha(2): (200, [pr(9, "Prêt : messages du chat")])})
r = s.verifier_prs(DEPOT, BASE, sha(2), "jeton")
verifier("push direct puis PR fusionnée : prête", (r["valide"], r["nb_hors_pr"], r["prs"]), (True, 1, [{"numero": 9, "titre": "Prêt : messages du chat"}]))

# 3. PR ouverte (pas fusionnée), et PR fusionnée dans une autre branche : hors PR.
github(comparaisons={1: comp([sha(1), sha(2)])}, prs={sha(1): (200, [pr(9, merged=False)]), sha(2): (200, [pr(10, base="dev")])})
r = s.verifier_prs(DEPOT, BASE, sha(2), "jeton")
verifier("PR ouverte ou vers une autre branche", (r["valide"], r["nb_hors_pr"]), (False, 2))

# 4. Branche principale nommée autrement que main.
github(depot_infos=(200, {"default_branch": "master"}), comparaisons={1: comp([sha(1)])}, prs={sha(1): (200, [pr(3, base="master")])})
verifier("branche principale master", s.verifier_prs(DEPOT, BASE, sha(1), "jeton")["valide"], True)

# 5. Le jeton ne voit pas les PR (403) : erreur qui dit quoi faire.
github(comparaisons={1: comp([sha(1)])}, prs={sha(1): (403, None)})
r = s.verifier_prs(DEPOT, BASE, sha(1), "jeton")
verifier("403 sur les PR", (r["valide"], "Pull requests" in r.get("erreur", "")), (False, True))

# 6. Historique réécrit (la version en ligne n'est plus un ancêtre), comparaison ou dépôt illisibles.
github(comparaisons={1: comp([sha(1)], status="diverged")})
verifier("historique réécrit", "historique réécrit" in s.verifier_prs(DEPOT, BASE, sha(1), "j").get("erreur", ""), True)
github(comparaisons={1: (404, None)})
verifier("comparaison 404", "comparaison" in s.verifier_prs(DEPOT, BASE, sha(1), "j").get("erreur", ""), True)
github(depot_infos=(0, None))
verifier("GitHub injoignable", "injoignable" in s.verifier_prs(DEPOT, BASE, sha(1), "j").get("erreur", ""), True)
github(comparaisons={1: (200, {"status": "ahead", "total_commits": 1, "commits": [{"sha": sha(1)}]})}, prs={sha(1): (502, None)})
verifier("PR en panne (502)", s.verifier_prs(DEPOT, BASE, sha(1), "j").get("erreur", "").startswith("PR illisibles"), True)

# 7. Pagination : 150 commits sur deux pages, tous vérifiés ; au-delà de 1 000, un administrateur regarde.
tous = [sha(1000 + i) for i in range(150)]
github(comparaisons={1: comp(tous[:100], total=150), 2: comp(tous[100:], total=150)}, prs={x: (200, [pr(1)]) for x in tous})
appels.clear()
r = s.verifier_prs(DEPOT, BASE, tous[-1], "j")
verifier("150 commits : valide", r["valide"], True)
verifier("150 commits : tous lus", sum(c.endswith("/pulls") for c in appels), 150)
github(comparaisons={p: comp([sha(5000 + p * 100 + i) for i in range(100)], total=1500) for p in range(1, 11)})
verifier("plus de 1 000 commits", "plus de 1000" in s.verifier_prs(DEPOT, BASE, sha(1), "j").get("erreur", ""), True)

# 8. Hors PR : 25 commits directs, 20 montrés, le nombre exact gardé ; titre coupé à 120 caractères.
directs = [sha(2000 + i) for i in range(25)]
github(comparaisons={1: comp(directs + [sha(3000)])}, prs={sha(3000): (200, [pr(4, "x" * 300)])})
r = s.verifier_prs(DEPOT, BASE, sha(3000), "j")
verifier("25 hors PR puis une PR fusionnée", (len(r["hors_pr"]), r["nb_hors_pr"], r["valide"]), (20, 25, True))
verifier("titre coupé", len(r["prs"][0]["titre"]), 120)

# 9. suivre() : fichier de suivi, cache, erreur retentée, journal sans répétition.
with tempfile.TemporaryDirectory() as dossier:
    s.SUIVI = dossier
    suivi = os.path.join(dossier, "essai.json")
    fiche = {"nom": "essai", "depot": DEPOT, "commit": BASE}
    tete = {"valeur": sha(1)}
    s.tete = lambda depot, jeton: tete["valeur"]

    def lancer():
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            s.suivre(fiche, "j")
        return sortie.getvalue()

    github(comparaisons={1: comp([sha(1)])}, prs={sha(1): (200, [pr(12, "Messages du chat")])})
    journal = lancer()
    note = json.load(open(suivi))
    verifier("suivi : valide et PR", (note["commit"], note["valide"], note["prs"]), (sha(1), True, [{"numero": 12, "titre": "Messages du chat"}]))
    verifier("journal : PR citée", "PR #12" in journal, True)
    appels.clear()
    verifier("suivi vérifié : rien à refaire", (lancer(), appels), ("", []))

    tete["valeur"] = sha(2)  # nouveau commit, le jeton perd l'accès aux PR
    github(comparaisons={1: comp([sha(1), sha(2)])}, prs={sha(1): (403, None)})
    premier = lancer()
    quand = json.load(open(suivi))["quand"]
    verifier("erreur notée", json.load(open(suivi))["valide"], False)
    appels.clear()
    second = lancer()
    verifier("erreur retentée au passage suivant", any(c.endswith("/pulls") for c in appels), True)
    verifier("même erreur : une seule ligne de journal", (bool(premier), second), (True, ""))
    verifier("heure de repérage gardée", json.load(open(suivi))["quand"], quand)

    github(comparaisons={1: comp([sha(1), sha(2)])}, prs={sha(1): (200, [pr(12)])})  # accès rendu ; sha(2) direct
    journal = lancer()
    verifier("push direct noté", (json.load(open(suivi))["valide"], json.load(open(suivi))["nb_hors_pr"]), (False, 1))
    verifier("journal : pas proposée", "pas proposée" in journal, True)
    appels.clear()
    verifier("hors PR : pas revérifié", (lancer(), appels), ("", []))

    json.dump({"commit": sha(2), "quand": 1.0}, open(suivi, "w"))  # noté avant cette règle : revérifié
    lancer()
    verifier("ancien suivi revérifié", ("valide" in json.load(open(suivi)), json.load(open(suivi))["quand"]), (True, 1.0))

    tete["valeur"] = BASE  # la version en ligne est la dernière : plus rien à signaler
    lancer()
    verifier("version en ligne : suivi effacé", os.path.exists(suivi), False)

    tete["valeur"] = sha(3)
    fiche["commit"] = "pas-un-commit"
    lancer()
    verifier("fiche sans commit lisible", json.load(open(suivi)).get("erreur", "").startswith("version en ligne inconnue"), True)

# 10. Le jeton ne suit pas une redirection de l'API vers un autre serveur.
recus = []


class Faux(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        recus.append((self.server.server_address[1], self.path, self.headers.get("Authorization")))
        if self.path == "/repos/x/y":
            self.send_response(301)
            self.send_header("Location", f"http://127.0.0.1:{autre.server_address[1]}/vol")
        else:
            self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


api_serveur, autre = ThreadingHTTPServer(("127.0.0.1", 0), Faux), ThreadingHTTPServer(("127.0.0.1", 0), Faux)
for serveur in (api_serveur, autre):
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
vraie_api = charger("surveiller_api", "plateforme/surveiller.py")
vraie_api.API = f"http://127.0.0.1:{api_serveur.server_address[1]}"
verifier("redirection : code rendu", vraie_api.api("/repos/x/y", "secret")[0], 301)
verifier("redirection : jeton jamais envoyé ailleurs", [r for r in recus if r[0] == autre.server_address[1]], [])
verifier("jeton envoyé à l'API", recus[0][2], "Bearer secret")
for serveur in (api_serveur, autre):
    serveur.shutdown()

# 11. refus_version (tableau.py) : ce que le serveur du tableau laisse partir.
EN_LIGNE, NOUVEAU = "a" * 40, "c" * 40
app = lambda **nv: {"nom": "essai", "commit": EN_LIGNE, **({"nouvelle_version": {"commit": NOUVEAU, **nv}} if nv else {})}  # noqa: E731
verifier("redéployer la version en ligne", t.refus_version(app(valide=False), EN_LIGNE, False, False), None)
verifier("nouvelle version valide", t.refus_version(app(valide=True), NOUVEAU, False, False), None)
refus = t.refus_version(app(valide=False, nb_hors_pr=1), NOUVEAU, False, False) or ""
verifier("hors PR refusée au gestionnaire", ("déclarée prête" in refus, "fusionne-la" in refus, "commit" in refus), (True, True, False))
verifier("vérification en cours", "vérifie encore" in (t.refus_version(app(valide=False, en_attente=True), NOUVEAU, False, False) or ""), True)
verifier("vérification en cours : un administrateur peut forcer", t.refus_version(app(valide=False, en_attente=True), NOUVEAU, True, True), None)
verifier("hors PR : forcer ne suffit pas sans être administrateur", bool(t.refus_version(app(valide=False), NOUVEAU, False, True)), True)
verifier("hors PR : administrateur sans forcer", bool(t.refus_version(app(valide=False), NOUVEAU, True, False)), True)
verifier("hors PR : administrateur qui force", t.refus_version(app(valide=False), NOUVEAU, True, True), None)
verifier("valide absent = pas valide", bool(t.refus_version(app(quand=1), NOUVEAU, False, False)), True)
verifier("erreur citée", "Pull requests" in (t.refus_version(app(valide=False, erreur="permission « Pull requests »"), NOUVEAU, False, False) or ""), True)
verifier("autre commit que celui montré", "recharger la page" in (t.refus_version(app(valide=True), "d" * 40, True, True) or ""), True)
verifier("sans nouvelle version", "recharger la page" in (t.refus_version(app(), NOUVEAU, True, True) or ""), True)
verifier("déploiement en cours", "déjà en cours" in (t.refus_version({**app(valide=True), "deploiement_en_cours": True}, NOUVEAU, True, True) or ""), True)

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("surveiller_prs : tout est conforme")
