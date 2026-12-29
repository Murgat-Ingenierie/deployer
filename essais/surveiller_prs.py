# Contrôle de la règle « prêt = arrivé par une PR fusionnée », sans GitHub ni serveur :
# python3 -I essais/surveiller_prs.py. Un faux GitHub (réponses écrites ici) remplace l'API pour
# plateforme/surveiller.py ; refus_version de plateforme/tableau/tableau.py est appelée directement ;
# plateforme/consigne_claude_md.py est essayé sur des CLAUDE.md écrits ici. Sortie 1 s'il y a un écart.
import base64, contextlib, importlib.util, io, json, os, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ecarts = []
for variable in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):  # les faux serveurs sont locaux
    os.environ.pop(variable, None)
    os.environ.pop(variable.upper(), None)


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
s.prevenir = lambda email, texte, lien=None: False  # jamais de vrai chat ; les sections qui l'observent le remplacent
s.repond = lambda nom: True  # ni Docker ni réseau

DEPOT, BASE = "claude-murgat/essai", "b" * 40
sha = lambda n: f"{n:040x}"  # noqa: E731
appels = []


def github(depot_infos=(200, {"default_branch": "main"}), comparaisons=None, prs=None):
    """Faux GitHub : comparaisons = {page: (code, json)}, prs = {sha: (code, liste)}."""
    def api(chemin, jeton, corps=None):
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
    verifier("journal : pas encore déclarée prête", "pas encore déclarée prête" in journal, True)
    appels.clear()
    relecture = [f"/repos/{DEPOT}", f"/repos/{DEPOT}/commits/{sha(2)}/pulls"]
    verifier("pas prête : seul le dernier commit est relu, sans journal", (lancer(), appels), ("", relecture))
    github(comparaisons={1: comp([sha(1), sha(2)])}, prs={sha(1): (200, [pr(12)]), sha(2): (200, [pr(13, base="dev")])})
    appels.clear()
    verifier("relié à une PR d'une autre branche : toujours pas prête", (lancer(), appels, json.load(open(suivi))["valide"]), ("", relecture, False))
    # GitHub relie le commit de fusion à sa PR après coup (fusion juste avant le passage) : prête ensuite.
    github(comparaisons={1: comp([sha(1), sha(2)])}, prs={sha(1): (200, [pr(12)]), sha(2): (200, [pr(13, "Pontes")])})
    journal = lancer()
    note = json.load(open(suivi))
    verifier("relié après coup : prête", (note["valide"], [p["numero"] for p in note["prs"]], note["quand"]), (True, [12, 13], quand))
    verifier("journal : la PR est citée", "PR #12, #13" in journal, True)
    github(comparaisons={1: comp([sha(1), sha(2)])}, prs={sha(1): (200, [pr(12)])})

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

# 9 bis. Webhook (insister) : juste après la fusion, GitHub ne relie pas encore le commit à sa PR ; la
#        relecture insiste un peu, et la synchro (sans insister) ne fait jamais attendre.
with tempfile.TemporaryDirectory() as dossier:
    s.SUIVI = dossier
    suivi = os.path.join(dossier, "essai.json")
    fiche = {"nom": "essai", "depot": DEPOT, "commit": BASE}
    s.tete = lambda depot, jeton: sha(5)
    relie = {"appels": 0, "apres": 2}

    def api_webhook(chemin, jeton, corps=None):
        if chemin == f"/repos/{DEPOT}":
            return 200, {"default_branch": "main"}
        if "/compare/" in chemin:
            return comp([sha(5)])
        if chemin.endswith(f"/commits/{sha(5)}/pulls"):
            relie["appels"] += 1
            return 200, [pr(2, "Pontes")] if relie["appels"] > relie["apres"] else []
        return 404, None
    s.api = api_webhook
    pauses = []
    s.attendre = lambda: pauses.append(1)
    with contextlib.redirect_stdout(io.StringIO()):
        s.suivre(fiche, "j", insister=True)
    note = json.load(open(suivi))
    verifier("webhook : relié après deux pauses, prête", (note["valide"], [p["numero"] for p in note["prs"]], len(pauses)), (True, [2], 2))

    os.remove(suivi)
    relie.update(appels=0, apres=99)
    pauses.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        s.suivre(fiche, "j", insister=True)
    verifier("webhook : jamais relié, abandon après 3 relectures", (json.load(open(suivi))["valide"], len(pauses)), (False, s.RELECTURES))
    pauses.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        s.suivre(fiche, "j")
    verifier("synchro : une relecture, sans attendre", (len(pauses), relie["appels"]), (0, 1 + s.RELECTURES + 1))
    relie.update(appels=0, apres=1)
    with contextlib.redirect_stdout(io.StringIO()):
        s.suivre(fiche, "j", insister=True)
    verifier("webhook sur un verdict déjà noté : relu, puis prête", (json.load(open(suivi))["valide"], len(pauses)), (True, 1))

    # main() : insiste pour une app nommée (demande du webhook), pas pour la synchro (toutes les apps).
    os.makedirs(os.path.join(dossier, "racine", "catalogue"))
    json.dump(fiche, open(os.path.join(dossier, "racine", "catalogue", "essai.json"), "w"))
    vrais = (s.RACINE, s.VERROU, s.LANCEMENTS, s.FUSIONS, s.references, s.lire_jeton, s.lire_env, s.lire_json, s.suivre, s.suivre_lancement)
    s.RACINE, s.VERROU, s.LANCEMENTS, s.FUSIONS = (os.path.join(dossier, x) for x in ("racine", "verrou", "lancements", "fusions"))
    s.lire_jeton, s.lire_env, s.lire_json = (lambda: "j"), (lambda c: {}), (lambda c: {})
    vus = []
    s.references = lambda depot, jeton: {}
    s.suivre = lambda fiche, jeton, jeton_actions=None, apps=None, insister=False: vus.append((fiche["nom"], insister))
    s.suivre_lancement = lambda *a: None
    s.main(["essai"])
    s.main(["autre"])
    s.main()
    (s.RACINE, s.VERROU, s.LANCEMENTS, s.FUSIONS, s.references, s.lire_jeton, s.lire_env, s.lire_json, s.suivre, s.suivre_lancement) = vrais
    verifier("main : webhook insiste, synchro non", vus, [("essai", True), ("essai", False)])
    s.attendre = lambda: None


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

# 10 bis. statut_app (tableau.py) : les réglages obligatoires sans valeur, que le rapport de la mise en ligne nomme.
REGLAGES = [{"nom": "CLE_API", "obligatoire": True}, {"nom": "CLE_B", "obligatoire": True}, {"nom": "TITRE"}]
for app, manquent in (({}, []), ({"variables": REGLAGES}, ["CLE_API", "CLE_B"]), ({"variables": REGLAGES, "renseignees": ["CLE_B"]}, ["CLE_API"])):
    dit = t.statut_app({"nom": "essai", "active": True, "etat": "restarting", "image": "local/essai:abc", **app})
    verifier(f"réglages manquants : {manquent}", (dit["manquent"], dit["statut"], dit["version"]), (manquent, "panne", "abc"))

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

# 12. Mise en ligne automatique (lancer_auto) : une seule fois par commit, jamais sans jeton ni pour
#     une app en cours de suppression ; un refus de GitHub se retente.
with tempfile.TemporaryDirectory() as dossier:
    s.LANCEMENTS = dossier
    lancements = []
    reponse_lancement = {"code": 204}

    def api_lancement(chemin, jeton, corps=None):
        if chemin.endswith("/actions/workflows/deployer.yml/dispatches"):
            lancements.append((jeton, corps))
            return reponse_lancement["code"], None
        return 404, None
    s.api = api_lancement
    fiche = {"nom": "essai", "depot": DEPOT, "commit": BASE}
    pret = {"valide": True, "prs": [{"numero": 12, "titre": "Messages du chat"}]}
    with contextlib.redirect_stdout(io.StringIO()):
        s.lancer_auto(fiche, sha(1), pret, "jeton-actions", {})
        s.lancer_auto(fiche, sha(1), pret, "jeton-actions", {})
    verifier("lancée une fois", lancements, [("jeton-actions", {"ref": "main", "inputs": {"depot": DEPOT, "commit": sha(1)}})])
    note = json.load(open(os.path.join(dossier, "essai.json")))
    verifier("lancement noté", (note["commit"], note["avant"], note["prs"], "fin" in note), (sha(1), BASE, pret["prs"], False))
    lancements.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        s.lancer_auto(fiche, sha(2), pret, None, {})
        s.lancer_auto(fiche, sha(2), pret, "jeton-actions", {"essai": {"forcage": "supprimer"}})
    verifier("sans jeton ni pendant une suppression", lancements, [])
    reponse_lancement["code"] = 403
    with contextlib.redirect_stdout(io.StringIO()):
        s.lancer_auto(fiche, sha(2), pret, "jeton-actions", {})
    verifier("refus de GitHub : rien de noté", json.load(open(os.path.join(dossier, "essai.json")))["commit"], sha(1))
    reponse_lancement["code"] = 204
    with contextlib.redirect_stdout(io.StringIO()):
        s.lancer_auto(fiche, sha(2), pret, "jeton-actions", {})
    verifier("refus de GitHub : retenté ensuite", (len(lancements), json.load(open(os.path.join(dossier, "essai.json")))["commit"]), (2, sha(2)))

    # Par suivre() : une version pas prête ne part pas ; une version prête déjà notée (cache) part.
    s.SUIVI = dossier
    os.remove(os.path.join(dossier, "essai.json"))
    lancements.clear()
    s.tete = lambda depot, jeton: sha(3)

    def api_suivre(chemin, jeton, corps=None):
        if chemin.endswith("/dispatches"):
            return api_lancement(chemin, jeton, corps)
        if chemin == f"/repos/{DEPOT}":
            return 200, {"default_branch": "main"}
        if "/compare/" in chemin:
            return comp([sha(3)])
        return 200, []  # sha(3) poussé sans PR
    s.api = api_suivre
    os.makedirs(os.path.join(dossier, "suivi"), exist_ok=True)
    s.SUIVI = os.path.join(dossier, "suivi")
    with contextlib.redirect_stdout(io.StringIO()):
        s.suivre(fiche, "j", "jeton-actions", {})
    verifier("pas prête : rien de lancé", lancements, [])
    json.dump({"commit": sha(3), "quand": 1.0, "valide": True, "prs": [{"numero": 4, "titre": "x"}]}, open(os.path.join(s.SUIVI, "essai.json"), "w"))
    with contextlib.redirect_stdout(io.StringIO()):
        s.suivre(fiche, "j", "jeton-actions", {})
    verifier("prête (déjà vérifiée) : lancée", [c["inputs"]["commit"] for _, c in lancements], [sha(3)])

# 13. Issue d'une mise en ligne automatique (suivre_lancement) : dite une fois au gestionnaire.
with tempfile.TemporaryDirectory() as dossier:
    s.LANCEMENTS = dossier
    messages, livrer, runs, image, sonde = [], {"ok": True}, {"liste": []}, {"valeur": ("", "")}, {"ok": True}

    def prevenir(email, texte, lien=None):
        messages.append((email, texte, lien))
        return livrer["ok"] and email is not None
    s.prevenir = prevenir
    s.lien_tableau = lambda nom: f"https://tableau.exemple/#/apps/{nom}"
    s.conteneur = lambda nom: image["valeur"]
    s.repond = lambda nom: sonde["ok"]
    s.SUIVI = os.path.join(dossier, "suivi")
    os.makedirs(s.SUIVI)
    s.api = lambda chemin, jeton, corps=None: (200, {"workflow_runs": runs["liste"]}) if "/runs?" in chemin else (404, None)
    apps = {"essai": {"gestionnaire": "gabin@exemple.fr"}}
    NOUVEAU_EN_LIGNE = "e" * 40

    def lancement(**autres):
        json.dump({"commit": sha(1), "depot": DEPOT, "avant": BASE, "quand": time.time() - s.GRACE - 30,
                   "prs": [{"numero": 12, "titre": "Messages du chat"}], **autres}, open(os.path.join(dossier, "essai.json"), "w"))

    def issue(fiche):
        with contextlib.redirect_stdout(io.StringIO()):
            s.suivre_lancement(fiche, "jeton-actions", apps)
        return json.load(open(os.path.join(dossier, "essai.json"))).get("fin")

    def dit():  # texte du premier message ("" s'il n'y en a pas : l'écart est dit, la suite continue)
        return messages[0][1] if messages else ""

    lancement()
    verifier("en cours : rien à dire", (issue({"nom": "essai", "commit": BASE}), messages), (None, []))
    image["valeur"] = (f"local/essai:{NOUVEAU_EN_LIGNE[:12]}", "running")
    verifier("en ligne", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), "en ligne")
    verifier("en ligne : gestionnaire prévenu", (messages[0][0], "« Messages du chat »" in dit(), messages[0][2]),
             ("gabin@exemple.fr", True, "https://tableau.exemple/#/apps/essai"))
    verifier("en ligne : une seule fois", (issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), len(messages)), ("en ligne", 1))

    messages.clear()
    lancement()
    image["valeur"] = (f"local/essai:{BASE[:12]}", "running")  # fiche changée, conteneur pas encore remplacé
    verifier("fiche changée, conteneur ancien : en cours", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), None)
    verifier("app en pause : en ligne sans conteneur", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE, "active": False}), "en ligne")
    verifier("app en pause : dit", "reste en pause" in dit(), True)

    messages.clear()
    lancement()
    import datetime as _dt
    iso = lambda t: _dt.datetime.fromtimestamp(t, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    runs["liste"] = [{"display_title": f"Déployer {DEPOT}", "created_at": iso(time.time() - 3600), "status": "completed", "conclusion": "failure"},
                     {"display_title": "Déployer claude-murgat/autre", "created_at": iso(time.time()), "status": "completed", "conclusion": "failure"}]
    verifier("échec ancien ou d'une autre app : ignoré", issue({"nom": "essai", "commit": BASE}), None)
    runs["liste"].append({"display_title": f"Déployer {DEPOT}", "created_at": iso(time.time() - 30), "status": "in_progress", "conclusion": None})
    verifier("déploiement encore en cours : pas un échec", issue({"nom": "essai", "commit": BASE}), None)
    runs["liste"].pop()
    runs["liste"].append({"display_title": f"Déployer {DEPOT}", "created_at": iso(time.time() - 30), "status": "completed", "conclusion": "failure"})
    verifier("échec", issue({"nom": "essai", "commit": BASE}), "echec")
    verifier("échec : dit", ("a échoué" in dit(), "ancienne version reste en ligne" in dit()), (True, True))

    messages.clear()
    runs["liste"] = []
    lancement(quand=time.time() - 46 * 60)
    verifier("sans issue au bout de 45 minutes", issue({"nom": "essai", "commit": BASE}), "sans issue")

    messages.clear()
    lancement()
    image["valeur"] = (f"local/essai:{NOUVEAU_EN_LIGNE[:12]}", "running")
    livrer["ok"] = False  # titre de PR refusé par le chat : message renvoyé sans titres
    issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE})
    verifier("titre refusé : renvoyé sans titre", (len(messages), "«" in messages[1][1]), (2, False))
    livrer["ok"] = True
    messages.clear()
    lancement()
    apps["essai"] = {}
    verifier("sans gestionnaire : issue notée quand même", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), "en ligne")

    # « En ligne » seulement si la nouvelle version répond (/healthz) : un conteneur qui démarre encore,
    # ou plante en boucle, n'est pas annoncé ; un échec après publication ne dit pas « l'ancienne reste ».
    apps["essai"] = {"gestionnaire": "gabin@exemple.fr"}
    messages.clear()
    lancement()
    image["valeur"] = (f"local/essai:{NOUVEAU_EN_LIGNE[:12]}", "running")
    sonde["ok"] = False
    runs["liste"] = []
    verifier("publiée, ne répond pas encore : rien de dit", (issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), messages), (None, []))
    runs["liste"] = [{"id": 9, "display_title": f"Déployer {DEPOT}", "created_at": iso(time.time() - 100), "status": "completed", "conclusion": "failure"}]
    verifier("publiée, ne répond pas, run en échec", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), "echec")
    verifier("publiée en échec : ne dit pas que l'ancienne reste", ("ne répond pas" in dit(), "ancienne version reste" in dit()), (True, False))
    verifier("ne répond pas : ne promet pas d'alerte (le serveur n'en envoie pas)",
             ("Prévenir un administrateur" in dit(), "administrateurs sont prévenus" in dit()), (True, False))
    messages.clear()
    lancement()
    image["valeur"] = (f"local/essai:{NOUVEAU_EN_LIGNE[:12]}", "restarting")  # redémarre en boucle
    verifier("publiée, redémarre en boucle : échec", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), "echec")
    verifier("publiée, redémarre en boucle : message", ("ne répond pas" in dit(), "ancienne version reste" in dit()), (True, False))
    sonde["ok"] = True
    for conteneur_vu, attendu in (((f"local/essai:{BASE[:12]}", "running"), "ancienne version reste en ligne"),  # construction ratée sur la VM
                                  (("", ""), "hors service")):  # ancien conteneur retiré, le nouveau ne démarre pas
        messages.clear()
        lancement()
        image["valeur"] = conteneur_vu
        verifier(f"publiée, conteneur {conteneur_vu[0] or 'absent'} : échec", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), "echec")
        verifier(f"publiée, conteneur {conteneur_vu[0] or 'absent'} : message", (attendu in dit(), "pas pu" in dit()), (True, True))
    # App sur sa propre VM (vm.py) : d'après le relevé, jamais d'après un conteneur d'ici.
    for releve, attendu, mot in (({"image": f"local/essai:{NOUVEAU_EN_LIGNE[:12]}", "etat": "running", "sante": "ok"}, "en ligne", "en ligne"),
                                 ({"etat": "injoignable", "sante": "VM injoignable"}, "echec", "ne répond plus")):
        messages.clear()
        lancement()
        apps["essai"] = {"gestionnaire": "gabin@exemple.fr", "vm": {"en_service": True}, **releve}
        verifier(f"sur sa VM, {releve['sante']}", (issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), mot in dit()), (attendu, True))
    apps["essai"] = {"gestionnaire": "gabin@exemple.fr"}
    messages.clear()
    lancement(quand=time.time() - 46 * 60)
    runs["liste"] = []
    verifier("publiée, 45 minutes sans issue", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), "sans issue")
    verifier("publiée, 45 minutes : ne dit pas que l'ancienne reste", "ancienne version" in dit(), False)

    # Échec avant publication : le bouton n'est promis que si le tableau l'affiche.
    suivi_essai = os.path.join(s.SUIVI, "essai.json")
    for note, attendu in (({"commit": sha(1), "valide": True}, "la relance"),
                          ({"commit": sha(2), "valide": False, "nb_hors_pr": 1}, "pas encore déclarés prêts"),
                          ({"commit": sha(2), "valide": True}, "part en ligne toute seule"),
                          ({}, "dit quoi faire")):
        messages.clear()
        lancement()
        runs["liste"] = [{"id": 9, "display_title": f"Déployer {DEPOT}", "created_at": iso(time.time() - 100), "status": "completed", "conclusion": "failure"}]
        if note:
            json.dump(note, open(suivi_essai, "w"))
        elif os.path.exists(suivi_essai):
            os.remove(suivi_essai)
        verifier(f"échec, tableau {note or 'vide'} : issue", issue({"nom": "essai", "commit": BASE}), "echec")
        verifier(f"échec, tableau {note or 'vide'} : message", (attendu in dit(), "ancienne version reste en ligne" in dit()), (True, True))
        verifier(f"échec, tableau {note or 'vide'} : bouton promis seulement s'il est là",
                 "« Mettre en ligne la nouvelle version »" in dit(), note.get("commit") == sha(1))
        verifier(f"échec, tableau {note or 'vide'} : phrase à dire à Claude quand c'est à corriger",
                 "regarde pourquoi et corrige" in dit(), note.get("commit") == sha(1))
        verifier(f"échec, tableau {note or 'vide'} : sans jargon", [m for m in (" PR", "commit", "push", "main") if m in dit()], [])

    # Le dernier run du dépôt fait foi : un run plus ancien en échec (fusion précédente arrêtée, clic sur
    # « Redéployer » juste avant) n'est pas pris pour celui-ci ; rien n'est jugé pendant le délai de grâce.
    messages.clear()
    lancement()
    runs["liste"] = [{"id": 2, "display_title": f"Déployer {DEPOT}", "created_at": iso(time.time() - 110), "status": "queued", "conclusion": None},
                     {"id": 1, "display_title": f"Déployer {DEPOT}", "created_at": iso(time.time() - 140), "status": "completed", "conclusion": "failure"}]
    verifier("run précédent en échec, le nôtre en file : pas un échec", (issue({"nom": "essai", "commit": BASE}), messages), (None, []))
    lancement(quand=time.time() - 30)
    runs["liste"] = [{"id": 3, "display_title": f"Déployer {DEPOT}", "created_at": iso(time.time() - 40), "status": "completed", "conclusion": "failure"}]
    verifier("délai de grâce : rien de jugé", issue({"nom": "essai", "commit": BASE}), None)
    # Marge d'horloge : un run créé jusqu'à 30 s avant le lancement est le sien ; bien avant, non.
    quand = time.time() - s.GRACE - 30
    for ecart, attendu in ((10, "echec"), (60, None)):
        lancement(quand=quand)
        runs["liste"] = [{"id": 4, "display_title": f"Déployer {DEPOT}", "created_at": iso(quand - ecart), "status": "completed", "conclusion": "failure"}]
        verifier(f"run créé {ecart} s avant le lancement", issue({"nom": "essai", "commit": BASE}), attendu)
    runs["liste"] = []
    # Beaucoup de titres longs : le message tient dans les 500 caractères du chat, fin comprise.
    messages.clear()
    lancement(prs=[{"numero": n, "titre": "T" * 118} for n in range(5)])
    image["valeur"] = (f"local/essai:{NOUVEAU_EN_LIGNE[:12]}", "running")
    verifier("titres longs : en ligne", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE, "active": False}), "en ligne")
    verifier("titres longs : message entier", (len(dit()) <= 500, "autres" in dit(), dit().endswith("L'app reste en pause.")), (True, True, True))

# 14. prevenir() : message privé du compte « tableau », par la route du relais du chat.
recus_chat = []


class FauxChat(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        recus_chat.append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(201)
        self.send_header("Content-Length", "0")
        self.end_headers()


chat = ThreadingHTTPServer(("127.0.0.1", 0), FauxChat)
threading.Thread(target=chat.serve_forever, daemon=True).start()
vrai = charger("surveiller_chat", "plateforme/surveiller.py")
vrai.lire_env = lambda chemin: ({"RELAIS_CHAT_IP": "127.0.0.1", "RELAIS_CHAT_PORT": str(chat.server_address[1]), "DOMAINE_INTERNE": "apps.exemple"}
                                if chemin.endswith("config.env") else {"RELAIS_CHAT_TOKEN": "jeton-relais"})
verifier("prevenir : livré", vrai.prevenir("gabin@exemple.fr", "En ligne​ : « A »\x07", vrai.lien_tableau("essai")), True)
verifier("prevenir : contenu", recus_chat, [("/relais/message", "Bearer jeton-relais",
         {"app": "tableau", "email": "gabin@exemple.fr", "texte": "En ligne : « A »", "lien": "https://tableau.apps.exemple/#/apps/essai"})])
verifier("prevenir : sans destinataire", vrai.prevenir(None, "x"), False)
chat.shutdown()

# 15. Webhook GitHub (tableau.py) : signature, et seule une PR fusionnée dans la branche principale compte.
import hashlib, hmac  # noqa: E402
corps = b'{"action":"closed"}'
bonne = "sha256=" + hmac.new(b"secret", corps, hashlib.sha256).hexdigest()
verifier("signature valide", t.signature_valide("secret", corps, bonne), True)
verifier("signature fausse, absente, ou sans secret", (t.signature_valide("secret", corps + b" ", bonne), t.signature_valide("secret", corps, None),
         t.signature_valide("", corps, bonne), t.signature_valide("secret", corps, bonne.replace("sha256=", "sha1="))), (False, False, False, False))
charge = lambda **pr: {"action": "closed", "pull_request": {"merged": True, "base": {"ref": "main"}, **pr},  # noqa: E731
                       "repository": {"full_name": DEPOT, "default_branch": "main"}}
verifier("PR fusionnée dans main", t.depot_a_verifier("pull_request", charge()), DEPOT)
verifier("PR fermée sans fusion", t.depot_a_verifier("pull_request", charge(merged=False)), None)
verifier("PR fusionnée ailleurs", t.depot_a_verifier("pull_request", charge(base={"ref": "dev"})), None)
verifier("PR ouverte", t.depot_a_verifier("pull_request", {**charge(), "action": "opened"}), None)
verifier("autre événement", t.depot_a_verifier("push", charge()), None)
verifier("dépôt au nom bizarre", t.depot_a_verifier("pull_request", {**charge(), "repository": {"full_name": "a/b c", "default_branch": "main"}}), None)
verifier("charge illisible", (t.depot_a_verifier("pull_request", None), t.depot_a_verifier("pull_request", {"action": "closed", "pull_request": "x"})), (None, None))
verifier("lancement auto déjà parti : clic refusé", "déjà lancée" in (t.refus_version({"nom": "essai", "commit": "a" * 40,
         "nouvelle_version": {"commit": "c" * 40, "valide": True, "auto": "en_cours"}}, "c" * 40, True, True) or ""), True)

# 16. POST /github de bout en bout (serveur du tableau sur un port local) : rien ne se dépose sans
#     signature, ni pour un dépôt qui n'est pas une app publiée.
deposes = []
t.lire_etat = lambda: {"apps": [{"nom": "essai", "depot": DEPOT}]}
t.Tableau.deposer = lambda self, demande: deposes.append(demande)
t.Tableau.log_message = lambda self, *args: None
serveur = ThreadingHTTPServer(("127.0.0.1", 0), t.Tableau)
threading.Thread(target=serveur.serve_forever, daemon=True).start()


def envoyer_webhook(evenement, donnees, signature=None):
    import http.client
    corps = json.dumps(donnees).encode()
    connexion = http.client.HTTPConnection("127.0.0.1", serveur.server_address[1], timeout=10)
    connexion.request("POST", "/github", body=corps, headers={"X-GitHub-Event": evenement, "Content-Type": "application/json",
                      "X-Hub-Signature-256": signature or "sha256=" + hmac.new(b"secret", corps, hashlib.sha256).hexdigest()})
    code = connexion.getresponse().status
    connexion.close()
    return code


t.SECRET_WEBHOOK = ""
verifier("webhook sans secret posé", envoyer_webhook("pull_request", charge()), 503)
t.SECRET_WEBHOOK = "secret"
verifier("webhook mal signé", (envoyer_webhook("pull_request", charge(), "sha256=" + "0" * 64), deposes), (401, []))
verifier("webhook ping", envoyer_webhook("ping", {"zen": "x"}), 200)
verifier("webhook PR non fusionnée", (envoyer_webhook("pull_request", charge(merged=False)), deposes), (202, []))
verifier("webhook autre dépôt", (envoyer_webhook("pull_request", {**charge(), "repository": {"full_name": "claude-murgat/inconnue", "default_branch": "main"}}), deposes), (202, []))
verifier("webhook PR fusionnée", (envoyer_webhook("pull_request", charge()), deposes), (202, [{"action": "verifier", "nom": "essai"}]))
serveur.shutdown()

# 17. Changements pas déclarés prêts qui attendent : le gestionnaire est prévenu une fois, au bout
#     d'une heure, avec la phrase à dire à Claude. L'attente court à travers les pushes suivants et
#     s'arrête à une version prête ou en ligne ; une erreur de vérification n'en est pas une.
with tempfile.TemporaryDirectory() as dossier:
    s.SUIVI, s.LANCEMENTS = dossier, os.path.join(dossier, "lancements")
    os.makedirs(s.LANCEMENTS)
    suivi = os.path.join(dossier, "essai.json")
    fiche = {"nom": "essai", "depot": DEPOT, "commit": BASE}
    apps = {"essai": {"gestionnaire": "gabin@exemple.fr"}}
    tete = {"valeur": sha(1)}
    s.tete = lambda depot, jeton: tete["valeur"]
    dits = []
    s.prevenir = lambda email, texte, lien=None: dits.append((email, texte)) or True
    s.lien_tableau = lambda nom: None
    historique, prs_par_commit = [], {}

    def api_attente(chemin, jeton, corps=None):
        if chemin == f"/repos/{DEPOT}":
            return 200, {"default_branch": "main"}
        if "/compare/" in chemin:
            return comp(historique)
        if chemin.endswith("/pulls"):
            return 200, prs_par_commit.get(chemin.split("/")[-2], [])
        return 404, None
    s.api = api_attente

    def passage():
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            s.suivre(fiche, "j", None, apps)
        return sortie.getvalue()

    def pousser(n, *prs):
        historique.append(sha(n))
        tete["valeur"] = sha(n)
        if prs:
            prs_par_commit[sha(n)] = list(prs)

    pousser(1)
    passage()
    note = json.load(open(suivi))
    verifier("attente : notée dès le premier push", (note["valide"], isinstance(note.get("attente_depuis"), float), dits), (False, True, []))
    passage()
    verifier("attente de moins d'une heure : rien de dit", dits, [])
    note = json.load(open(suivi))
    note["attente_depuis"] = time.time() - s.ATTENTE_MAX - 1
    json.dump(note, open(suivi, "w"))
    journal = passage()
    verifier("plus d'une heure : gestionnaire prévenu", [d[0] for d in dits], ["gabin@exemple.fr"])
    verifier("message : la phrase à dire à Claude", bool(dits) and s.PHRASE_PRET in dits[0][1], True)
    verifier("message : pour un non-développeur", bool(dits) and any(m in dits[0][1].replace(s.PHRASE_PRET, "") for m in ("commit", "PR", "push", "main")), False)
    verifier("message : assez court pour le chat", bool(dits) and len(dits[0][1]) <= 500, True)
    verifier("journal : dit", "prévenu dans le chat" in journal, True)
    passage()
    verifier("dit une seule fois", len(dits), 1)
    pousser(2)  # autre push direct : même attente, déjà dite
    passage()
    note = json.load(open(suivi))
    verifier("nouveau push : attente gardée, pas redite", (note["commit"], note["attente_depuis"] < time.time() - s.ATTENTE_MAX, len(dits)), (sha(2), True, 1))
    pousser(3, pr(5, "Prêt"))  # une PR fusionnée : la version est prête
    passage()
    note = json.load(open(suivi))
    verifier("version prête : attente close", (note["valide"], "attente_depuis" in note, "attente_prevenue" in note), (True, False, False))
    pousser(4)  # push direct après une version prête : nouvelle attente, qui repart de zéro
    passage()
    note = json.load(open(suivi))
    verifier("après une version prête : nouvelle attente", (note["valide"], time.time() - note["attente_depuis"] < 60, "attente_prevenue" in note), (False, True, False))
    tete["valeur"] = BASE  # tout est en ligne : suivi effacé, attente oubliée
    passage()
    verifier("en ligne : attente oubliée", os.path.exists(suivi), False)
    json.dump({"commit": sha(5), "quand": 1.0}, open(suivi, "w"))  # suivi d'avant cette règle, pas prête
    pousser(5)
    passage()
    verifier("suivi ancien sans « attente_depuis » : compte depuis son repérage", len(dits), 2)
    tete["valeur"] = sha(6)  # vérification impossible : pas une attente, rien de dit
    json.dump({"commit": sha(5), "quand": 1.0, "valide": False, "attente_depuis": 1.0}, open(suivi, "w"))
    s.api = lambda chemin, jeton, corps=None: (0, None)
    passage()
    note = json.load(open(suivi))
    verifier("erreur de vérification : rien de dit", (bool(note.get("erreur")), len(dits)), (True, 2))

    # Version pas prête notée, en attente depuis plus d'une heure, pas encore dite.
    s.api, s.attendre = api_attente, (lambda: None)
    pousser(7)

    def attente_vieille():
        json.dump({"commit": tete["valeur"], "quand": 1.0, "valide": False, "nb_hors_pr": 1, "attente_depuis": time.time() - s.ATTENTE_MAX - 1},
                  open(suivi, "w"))

    def passer(fiche_=fiche, apps_=apps, insister=False):
        with contextlib.redirect_stdout(io.StringIO()):
            s.suivre(fiche_, "j", None, apps_, insister=insister)
        return json.load(open(suivi))

    dits.clear()
    attente_vieille()
    note = passer(insister=True)
    verifier("webhook (une PR vient d'être fusionnée) : rien de dit", (dits, "attente_prevenue" in note), ([], False))
    for titre, autre in (("déploiement en cours", {"deploiement_en_cours": True}), ("suppression demandée", {"forcage": "supprimer"})):
        note = passer(apps_={"essai": {"gestionnaire": "gabin@exemple.fr", **autre}})
        verifier(f"{titre} : rien de dit, rien de noté", (dits, "attente_prevenue" in note), ([], False))
    note = passer(fiche_={**fiche, "active": False})
    verifier("app en pause : dit qu'elle reste en pause", (len(dits), bool(dits) and "reste en pause" in dits[0][1],
                                                          bool(dits) and "partent alors en ligne" in dits[0][1]), (1, True, False))
    tentatives = []
    s.prevenir = lambda email, texte, lien=None: tentatives.append(email) and False
    attente_vieille()
    passer()
    pousser(8)  # un autre push direct entre deux tentatives : le compte des tentatives suit
    for _ in range(4):
        note = passer()
    verifier("chat injoignable : 3 tentatives, puis plus rien", (len(tentatives), "attente_prevenue" in note), (3, True))
    tentatives.clear()
    attente_vieille()
    for _ in range(3):
        note = passer(apps_={"essai": {}})
    verifier("sans gestionnaire : une seule tentative", (tentatives, "attente_prevenue" in note), ([None], True))
    s.prevenir = lambda email, texte, lien=None: False

# 18. Pendant un déploiement de l'app, le serveur refuse tout, la version en ligne comprise (formulaire
#     « Déployer une app ») : le run échouerait derrière celui en cours.
verifier("déploiement en cours : version en ligne refusée aussi", "déjà en cours" in (t.refus_version(
    {"nom": "essai", "commit": "a" * 40, "deploiement_en_cours": True}, "a" * 40, True, True) or ""), True)

# 19. CLAUDE.md : la ligne « Mise à jour : une branche et une PR par sujet » posée sans dépendre de Claude.
c = charger("consigne", "plateforme/consigne_claude_md.py")
CONSIGNE = os.path.join(RACINE, "CONSIGNE.md")
LIGNE = c.ligne_consigne(open(CONSIGNE, encoding="utf-8").read())
verifier("ligne lue dans CONSIGNE.md", (LIGNE or "").startswith("- Mise à jour : une branche et une PR par sujet"), True)
verifier("déjà là : rien", c.poser("# App\n\n- Mise à jour : une branche et une PR par sujet, etc.\n", LIGNE), None)
ancien = ("# App\n\nIntro.\n\n## Plateforme Charles Murgat\n\nCette app est mise en ligne par la plateforme.\n- Connexion : fournie.\n"
          "- Mise à jour : pousser sur ce dépôt suffit, la plateforme redéploie seule.\n- Base : rien.\n\n## Historique\n\n"
          "- Mise à jour : 2026-12-01, nouvelles couleurs.\n")
nouveau = c.poser(ancien, LIGNE) or ""
verifier("ancienne ligne remplacée", ("pousser sur ce dépôt suffit" in nouveau, LIGNE in nouveau, "- Base : rien." in nouveau), (False, True, True))
verifier("autre section intacte", "- Mise à jour : 2026-12-01, nouvelles couleurs." in nouveau, True)
verifier("section sans ligne : ajoutée à sa fin", c.poser("## Plateforme Charles Murgat\n\n- Connexion : fournie.\n\n## Autre\n\nTexte.\n", LIGNE),
         f"## Plateforme Charles Murgat\n\n- Connexion : fournie.\n{LIGNE}\n\n## Autre\n\nTexte.\n")
verifier("sans section : ajoutée", c.poser("# App\n", LIGNE), f"# App\n\n## Plateforme Charles Murgat\n\n{LIGNE}\n")
verifier("pas de CLAUDE.md : créé", c.poser("", LIGNE), f"## Plateforme Charles Murgat\n\n{LIGNE}\n")
verifier("ligne absente de la consigne : rien", c.poser("# App\n", None), None)
for titre, texte, garde, parti in (
        ("ancienne et nouvelle ligne", f"## Plateforme Charles Murgat\n\n- Mise à jour : pousser suffit.\n{LIGNE}\n", [], "pousser suffit"),
        ("marque ailleurs dans le fichier", "Note : une branche et une PR par sujet.\n\n## Plateforme Charles Murgat\n\n- Mise à jour : pousser suffit.\n",
         ["Note : une branche et une PR par sujet."], "pousser suffit"),
        ("ligne d'avant, déjà « une branche et une PR »",
         "## Plateforme Charles Murgat\n\n- Mise à jour : une branche et une PR par sujet ; mise en ligne d'un clic.\n", [], "d'un clic"),
        ("titre à un autre niveau", "### Plateforme Charles Murgat (deployer)\n\n- Mise à jour : pousser suffit.\n", [], "pousser suffit"),
        ("bloc de code dans la section", "## Plateforme Charles Murgat\n\n```bash\n# lancer en local\n- Mise à jour : exemple\n```\n\n"
         "- Mise à jour : pousser suffit.\n\n## Autre\n", ["# lancer en local\n- Mise à jour : exemple\n```", "\n## Autre\n"], "pousser suffit"),
        ("puce sur deux lignes", "## Plateforme Charles Murgat\n\n- Mise à jour : pousser suffit,\n  la plateforme redéploie seule.\n- Base : rien.\n",
         ["- Base : rien."], "redéploie seule"),
        ("historique avant la section", "## Historique\n\n- Mise à jour : 2026-12-01.\n\n## Plateforme Charles Murgat\n\n- Connexion.\n",
         ["## Historique\n\n- Mise à jour : 2026-12-01.\n"], None),
        ("section sans ligne, historique après", "## Plateforme Charles Murgat\n\n- Connexion.\n\n## Historique\n\n- Mise à jour : 2026-12-01.\n",
         ["- Mise à jour : 2026-12-01."], None),
        ("caractère U+2028 gardé", "## Plateforme Charles Murgat\n\nTexte\u2028suite\n", ["Texte\u2028suite"], None)):
    nouveau = c.poser(texte, LIGNE) or ""
    verifier(f"CLAUDE.md, {titre}", (nouveau.count(LIGNE), all(g in nouveau for g in garde), bool(parti) and parti in nouveau,
                                     nouveau.count("Plateforme Charles Murgat")), (1, True, False, 1))
crlf = "# App\r\n\r\n## Plateforme Charles Murgat\r\n\r\n- Mise à jour : pousser suffit.\r\n- Base : rien."
nouveau = c.poser(crlf, LIGNE) or ""
verifier("CLAUDE.md en CRLF : fins de ligne gardées", (LIGNE in nouveau, nouveau.count("\n"), nouveau.count("\r\n")), (True, 5, 5))
nouveau = c.poser("## Plateforme Charles Murgat\r\n\r\n- Base : rien.", LIGNE) or ""
verifier("CRLF, sans saut de ligne final : ligne ajoutée en CRLF", nouveau, f"## Plateforme Charles Murgat\r\n\r\n- Base : rien.\r\n{LIGNE}\r\n")
with tempfile.TemporaryDirectory() as dossier:
    chemin, cible = os.path.join(dossier, "CLAUDE.md"), os.path.join(dossier, "verifier.sh")
    open(cible, "w").write("#!/bin/sh\n")
    os.symlink(cible, chemin)
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie):
        c.main(chemin, CONSIGNE)
    verifier("lien : rien écrit à travers", (open(cible).read(), "lien" in sortie.getvalue()), ("#!/bin/sh\n", True))
    os.remove(chemin)
    open(chemin, "w").write(ancien)
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie):
        c.main(chemin, CONSIGNE)
    verifier("fichier corrigé, résumé écrit", (LIGNE in open(chemin).read(), "posé la ligne" in sortie.getvalue()), (True, True))
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie):
        c.main(chemin, CONSIGNE)
    verifier("second passage : rien", sortie.getvalue(), "")
    open(chemin, "w", newline="").write(crlf)
    with contextlib.redirect_stdout(io.StringIO()):
        c.main(chemin, CONSIGNE)
    corrige = open(chemin, newline="").read()
    verifier("fichier CRLF corrigé en CRLF", (LIGNE in corrige, corrige.count("\n") == corrige.count("\r\n")), (True, True))

# 20. Dernier commit illisible (jeton expiré, sans accès, GitHub injoignable) : dit dans le journal, sans
#     jamais y écrire le jeton.
import types  # noqa: E402
v = charger("surveiller_tete", "plateforme/surveiller.py")
v.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout="", stderr="fatal: could not read Username\n", returncode=128))
sortie = io.StringIO()
with contextlib.redirect_stdout(sortie):
    r = v.tete(DEPOT, "SECRET-123")
verifier("dépôt illisible : dit", (r, "dernier commit illisible" in sortie.getvalue(), "could not read Username" in sortie.getvalue()), (None, True, True))
verifier("dépôt illisible : jeton jamais écrit", ("SECRET-123" in sortie.getvalue(),
         base64.b64encode(b"x-access-token:SECRET-123").decode() in sortie.getvalue()), (False, False))

# 21. Sonde de la nouvelle version (repond) : /healthz de l'IP du conteneur, port 8080, 3 essais.
v = charger("surveiller_sonde", "plateforme/surveiller.py")
v.attendre = lambda: None
urls, reponses = [], []


class Reponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *erreur):
        return False


def ouvrir(url, timeout=None):
    urls.append(url)
    if not reponses:
        raise OSError("connexion refusée")
    return Reponse(reponses.pop(0))


inspection = {"r": types.SimpleNamespace(stdout="172.18.0.5 \n", stderr="", returncode=0)}
v.OUVREUR = types.SimpleNamespace(open=ouvrir)
v.subprocess = types.SimpleNamespace(run=lambda *a, **k: inspection["r"])
for titre, suite, attendu, nb in (("200", [200], True, 1), ("503 puis 204", [503, 204], True, 2), ("injoignable", [], False, v.SONDES)):
    urls.clear()
    reponses[:] = suite
    verifier(f"sonde {titre}", (v.repond("essai"), len(urls)), (attendu, nb))
verifier("sonde : adresse", urls[0], "http://172.18.0.5:8080/healthz")
urls.clear()
inspection["r"] = types.SimpleNamespace(stdout="", stderr="No such object", returncode=1)
verifier("sonde sans conteneur : faux, sans appel", (v.repond("essai"), urls), (False, []))

# 22. Branches « pret/… » et rapports « controles/… » lus dans un vrai dépôt git local. App du socle : confiée aux
#     contrôles, relancée au bout de 45 minutes ; autre app : confiée à la fusion, relancée au bout de 10. La description
#     du dépôt est lue une fois par commit ; illisible, rien ne part et elle est relue au passage suivant. Un rapport
#     encore là, le même, 30 minutes après est dit une fois.
MARQUE = "Projet créé depuis le tableau de bord (socle)"
with tempfile.TemporaryDirectory() as d:
    os.environ.update(HOME=d, GIT_CONFIG_NOSYSTEM="1")
    with open(f"{d}/.gitconfig", "w") as f:
        f.write(f'[url "file://{d}/github/"]\n\tinsteadOf = https://github.com/\n[user]\n\tname = Claude\n\temail = claude@exemple.invalid\n')
    git = lambda *a: subprocess.run(["git", "-C", f"{d}/app", *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", f"{d}/github/{DEPOT}.git"], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", f"{d}/app"], check=True)
    git("remote", "add", "origin", f"https://github.com/{DEPOT}.git")

    def pousser(*branches):  # un nouveau commit sur ces branches ; rend son SHA
        git("commit", "-q", "--allow-empty", "-m", "Travail")
        git("push", "-qf", "origin", *(f"HEAD:refs/heads/{b}" for b in branches))
        return git("rev-parse", "HEAD")

    v = charger("surveiller_pret", "plateforme/surveiller.py")
    heure, description, lectures, lances, dits, livre = [1e9], [None], [], [], [], [True]
    v.time = types.SimpleNamespace(time=lambda: heure[0])
    v.FUSIONS = d
    v.lien_tableau = lambda nom, page=None: page or nom
    v.prevenir = lambda email, texte, lien=None: dits.append((email, texte, lien)) or livre[0]

    def api_pret(chemin, jeton, corps=None):
        if chemin == f"/repos/{DEPOT}":
            lectures.append(jeton)
            return (0, None) if description[0] is None else (200, {"default_branch": "main", "description": description[0]})
        lances.append((chemin.split("/")[-2], corps["inputs"]))
        return 204, None
    v.api = api_pret

    def passer(minutes=5, publiee=BASE):  # (workflows lancés, lectures de la description, messages) de ce passage
        heure[0] += minutes * 60
        lectures.clear(), lances.clear(), dits.clear(), v.references.cache_clear()
        with contextlib.redirect_stdout(io.StringIO()) as journal:
            v.fusionner({"nom": "essai", "depot": DEPOT, "commit": publiee}, "lecture", "actions", {"essai": {"gestionnaire": "gabin@exemple.fr"}})
        passer.journal = journal.getvalue()
        return [w for w, _ in lances], len(lectures), len(dits)

    def attendu_jusqu_a(minutes, pas=5):  # rien ne se passe à aucun de ces passages
        return all([passer(pas) == ([], 0, 0) for _ in range(minutes // pas)])

    pousser("main")
    commit = pousser("pret/budget")
    verifier("description illisible : rien ne part, relue au passage suivant", (passer(), passer(), "illisible" in passer.journal), (([], 1, 0), ([], 1, 0), True))
    for texte, workflow, delai in ((MARQUE, "controler.yml", 45), ("Projet créé depuis le tableau de bord", "fusionner.yml", 10), ("", "fusionner.yml", 10)):
        description[0] = texte
        verifier(f"{workflow} : lancé, description lue une fois", passer(), ([workflow], 1, 0))
        verifier(f"{workflow} : dépôt, branche et commit", lances, [(workflow, {"depot": DEPOT, "branche": "pret/budget", "commit": commit})])
        verifier(f"{workflow} : rien pendant {delai} minutes", attendu_jusqu_a(delai), True)
        verifier(f"{workflow} : relancé une fois", (passer(), attendu_jusqu_a(delai)), (([workflow], 0, 0), True))
        phrase = "« L'envoi budget est bloqué : renvoie-le. »" if texte == MARQUE else "« La branche pret/budget n'a pas été fusionnée : mets-la à jour"
        verifier(f"{workflow} : puis dit une fois, avec la phrase", (passer(), [(m[0], phrase in m[1], m[2]) for m in dits],
                 attendu_jusqu_a(120, 10)), (([], 0, 1), [("gabin@exemple.fr", True, "essai")], True))
        commit = pousser("pret/budget")

    # Deux sujets prêts ensemble : le premier fusionné, le second se recontrôle au bout de 10 minutes, une fois.
    description[0] = MARQUE
    passer()
    pousser("main")
    verifier("autre branche fusionnée : recontrôlée au bout de 10 minutes, puis 45", (passer(), passer(), passer(), attendu_jusqu_a(45), passer()[2]),
             (([], 0, 0), ([], 0, 0), (["controler.yml"], 0, 0), True, 1))

    # Rapport : 30 minutes, puis une fois ; oublié s'il est effacé ; un autre rapport repart de zéro.
    git("push", "-q", "origin", ":pret/budget")
    pousser("controles/budget")
    verifier("rapport : rien avant 30 minutes", (passer(), attendu_jusqu_a(30)), (([], 1, 0), True))
    verifier("rapport encore là : dit une fois, avec la phrase", (passer(), dits[0][1].endswith("« Ça en est où ? Corrige ce qui bloque. »"), dits[0][2],
             len(dits[0][1]) <= 500, attendu_jusqu_a(120, 10)), (([], 0, 1), True, "essai", True, True))
    pousser("controles/budget")
    verifier("autre rapport : 30 minutes de nouveau, puis dit", (passer(), attendu_jusqu_a(30), passer(publiee=None), dits[0][2]), (([], 1, 0), True, ([], 0, 1), "projet"))
    pousser("controles/budget")
    passer()
    pousser("pret/budget")
    verifier("correction renvoyée : contrôlée, le rapport d'avant n'est pas redit", (passer(), attendu_jusqu_a(45)), ((["controler.yml"], 1, 0), True))
    git("push", "-q", "origin", ":pret/budget", ":controles/budget")
    verifier("fusionnée, rapport effacé : oubliés", (passer(), json.load(open(f"{d}/essai.json"))), (([], 0, 0), {}))
    livre[0] = False
    pousser("controles/budget")
    passer()
    verifier("rapport, chat injoignable : 3 essais au plus", [passer(31)[2] for _ in range(5)], [1, 1, 1, 0, 0])
    livre[0] = True
    git("push", "-q", "origin", ":controles/budget")
    pousser("controles/_mise-en-ligne")
    verifier("rapport de la mise en ligne : déjà dit par suivre_lancement", (passer(), passer(60)), (([], 0, 0), ([], 0, 0)))
    description[0] = "App d'avant"
    pousser("controles/budget")
    verifier("app hors du socle avec une branche controles/ à elle : rien", (passer(), passer(60)), (([], 1, 0), ([], 0, 0)))

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("surveiller_prs : tout est conforme")
