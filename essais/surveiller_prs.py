# Contrôle de la règle « prêt = arrivé par une PR fusionnée », sans GitHub ni serveur :
# python3 -I essais/surveiller_prs.py. Un faux GitHub (réponses écrites ici) remplace l'API pour
# plateforme/surveiller.py ; refus_version de plateforme/tableau/tableau.py est appelée directement.
# Sortie 1 s'il y a un écart.
import contextlib, importlib.util, io, json, os, sys, tempfile, threading, time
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
    vrais = (s.RACINE, s.VERROU, s.LANCEMENTS, s.lire_jeton, s.lire_env, s.lire_json, s.suivre, s.suivre_lancement)
    s.RACINE, s.VERROU, s.LANCEMENTS = os.path.join(dossier, "racine"), os.path.join(dossier, "verrou"), os.path.join(dossier, "lancements")
    s.lire_jeton, s.lire_env, s.lire_json = (lambda: "j"), (lambda c: {}), (lambda c: {})
    vus = []
    s.suivre = lambda fiche, jeton, jeton_actions=None, apps=None, insister=False: vus.append((fiche["nom"], insister))
    s.suivre_lancement = lambda *a: None
    s.main(["essai"])
    s.main(["autre"])
    s.main()
    (s.RACINE, s.VERROU, s.LANCEMENTS, s.lire_jeton, s.lire_env, s.lire_json, s.suivre, s.suivre_lancement) = vrais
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
    messages, livrer, runs, image = [], {"ok": True}, {"liste": []}, {"valeur": ("", "")}

    def prevenir(email, texte, lien=None):
        messages.append((email, texte, lien))
        return livrer["ok"] and email is not None
    s.prevenir = prevenir
    s.lien_tableau = lambda nom: f"https://tableau.exemple/#/apps/{nom}"
    s.conteneur = lambda nom: image["valeur"]
    s.api = lambda chemin, jeton, corps=None: (200, {"workflow_runs": runs["liste"]}) if "/runs?" in chemin else (404, None)
    apps = {"essai": {"gestionnaire": "gabin@exemple.fr"}}
    NOUVEAU_EN_LIGNE = "e" * 40

    def lancement(**autres):
        json.dump({"commit": sha(1), "depot": DEPOT, "avant": BASE, "quand": time.time() - 60,
                   "prs": [{"numero": 12, "titre": "Messages du chat"}], **autres}, open(os.path.join(dossier, "essai.json"), "w"))

    def issue(fiche):
        with contextlib.redirect_stdout(io.StringIO()):
            s.suivre_lancement(fiche, "jeton-actions", apps)
        return json.load(open(os.path.join(dossier, "essai.json"))).get("fin")

    lancement()
    verifier("en cours : rien à dire", (issue({"nom": "essai", "commit": BASE}), messages), (None, []))
    image["valeur"] = (f"local/essai:{NOUVEAU_EN_LIGNE[:12]}", "running")
    verifier("en ligne", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), "en ligne")
    verifier("en ligne : gestionnaire prévenu", (messages[0][0], "« Messages du chat »" in messages[0][1], messages[0][2]),
             ("gabin@exemple.fr", True, "https://tableau.exemple/#/apps/essai"))
    verifier("en ligne : une seule fois", (issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), len(messages)), ("en ligne", 1))

    messages.clear()
    lancement()
    image["valeur"] = (f"local/essai:{BASE[:12]}", "running")  # fiche changée, conteneur pas encore remplacé
    verifier("fiche changée, conteneur ancien : en cours", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE}), None)
    verifier("app en pause : en ligne sans conteneur", issue({"nom": "essai", "commit": NOUVEAU_EN_LIGNE, "active": False}), "en ligne")
    verifier("app en pause : dit", "reste en pause" in messages[0][1], True)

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
    verifier("échec : dit", ("a échoué" in messages[0][1], "ancienne version reste en ligne" in messages[0][1]), (True, True))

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
verifier("PR fusionnée dans main", t.depot_fusionne("pull_request", charge()), DEPOT)
verifier("PR fermée sans fusion", t.depot_fusionne("pull_request", charge(merged=False)), None)
verifier("PR fusionnée ailleurs", t.depot_fusionne("pull_request", charge(base={"ref": "dev"})), None)
verifier("PR ouverte", t.depot_fusionne("pull_request", {**charge(), "action": "opened"}), None)
verifier("autre événement", t.depot_fusionne("push", charge()), None)
verifier("dépôt au nom bizarre", t.depot_fusionne("pull_request", {**charge(), "repository": {"full_name": "a/b c", "default_branch": "main"}}), None)
verifier("charge illisible", (t.depot_fusionne("pull_request", None), t.depot_fusionne("pull_request", {"action": "closed", "pull_request": "x"})), (None, None))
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

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("surveiller_prs : tout est conforme")
