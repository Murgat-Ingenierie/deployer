# Nouvelles versions : quand le dépôt GitHub d'une app reçoit un nouveau commit sur sa branche
# principale, le note pour le tableau de bord (« Nouvelle version sur GitHub »). Tout commit autre que
# celui de la fiche est une nouvelle version : l'auteur et le message d'un commit se choisissent
# librement, ils ne prouvent rien. Le tableau la cache pendant un déploiement en cours de ce dépôt
# (etat.py), le temps que la fiche arrive. Lancé par synchro.sh à chaque passage, et tout de suite
# pour une app quand GitHub signale la fusion d'une PR (webhook reçu par le tableau, demandes.py :
# surveiller.py <nom>), en root.
#
# « Prêt » = fusion d'une PR : chaque sujet se travaille sur sa branche, et fusionner sa PR dans la
# branche principale veut dire « ce qui est sur la branche principale est prêt ». Une nouvelle version
# n'est proposée à la mise en ligne (« valide ») que si son dernier commit vient d'une PR fusionnée
# dans la branche principale. Un commit poussé directement dessus après la dernière fusion (travail
# en cours) ne l'est pas, jusqu'à la fusion d'une PR suivante (qui l'emporte avec elle) ou un forçage
# par un administrateur du tableau : jamais de blocage sans issue. Une version jugée pas prête se
# relit à chaque passage, sur son seul dernier commit : GitHub relie un commit de fusion à sa PR
# quelques secondes après la fusion, et le webhook arrive avant (il insiste alors, 30 s au plus). La
# liste des PR depuis la version en ligne sert à l'affichage. Lu avec l'API GitHub et le jeton de lecture (permissions « Contents »
# et « Pull requests » en lecture seule). Des changements qui attendent sans être déclarés prêts
# depuis plus d'une heure (pushes directs : un Claude qui suit un ancien CLAUDE.md) sont signalés une
# fois au gestionnaire dans le chat, avec la phrase à dire à Claude : le tableau seul ne se voit pas.
#
# Mise en ligne automatique : une version prête part en ligne sans clic (workflow « Déployer une
# app », commit épinglé, avec le jeton du tableau), une seule fois par commit : après un échec, le
# bouton du tableau la relance. Le gestionnaire de l'app est prévenu dans le chat de l'issue (en
# ligne, échec, ou rien au bout de 45 minutes), en message privé du compte « tableau » (route
# /relais/message du chat, jeton du relais) : le compte GitHub étant partagé, c'est la trace de ce
# qui part en ligne sans lui.
#
# Projets (« Nouveau projet » du tableau, notés « projet » dans deployeurs.json par demandes.py) : pas encore
# d'app, mais la même règle. La première PR fusionnée met l'app en ligne, une fois par commit ; après un
# échec, la PR qui corrige la relance.
#
# Sans compte GitHub, le Claude d'une app ne peut ni ouvrir ni fusionner une PR : il pousse « pret/<sujet> » avec
# la clé du dépôt, et le workflow « Fusionner » le fait pour lui, au nom de claude-murgat. Pour une app du socle (la
# description de son dépôt le dit), le workflow « Contrôler » passe d'abord.
import base64, datetime, fcntl, glob, http.client, json, os, re, subprocess, sys, time, unicodedata, urllib.error, urllib.request
from functools import cache

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS, SUIVI = "/etc/deployer/secrets", "/var/lib/deployer/auto"
DEPLOYEURS, NOMS = "/var/lib/deployer/deployeurs.json", "/var/lib/deployer/noms"  # projets ; noms déjà publiés (synchro.sh)
LANCEMENTS = "/var/lib/deployer/lancements"  # <nom>.json : dernière mise en ligne automatique et son issue
FUSIONS = "/var/lib/deployer/fusions"  # <nom>.json : branches « pret/… » confiées à « Fusionner » ou « Contrôler », rapports « controles/… »
VERROU = "/run/lock/deployer-surveiller.lock"  # synchro.sh et une demande du tableau en même temps
API = "https://api.github.com"
DEPOT_PLATEFORME = "Murgat-Ingenierie/deployer"
PAGES_MAX = 10  # 1 000 commits d'écart au plus : au-delà, un administrateur regarde
FUSION_MAX, FUSION_ESSAIS = 10 * 60, 2  # branche « pret/… » toujours là au-delà : fusion relancée, puis le gestionnaire est prévenu
MARQUE_SOCLE = "Projet créé depuis le tableau de bord (socle)"  # description du dépôt d'une app du socle, posée par nouveau-projet.yml
CONTROLE_MAX = 45 * 60  # la même attente pour une app du socle : ses contrôles, puis la fusion
RAPPORT_MAX = 30 * 60  # rapport « controles/… » toujours là au-delà : le gestionnaire est prévenu
DELAI_MAX = 45 * 60  # mise en ligne automatique sans issue au-delà : le gestionnaire est prévenu
RELECTURES, PAUSE = 3, 10  # webhook : le commit de fusion relu jusqu'à 3 fois, 10 s d'écart
ATTENTE_MAX = 60 * 60  # changements pas déclarés prêts depuis plus longtemps : le gestionnaire est prévenu, une fois
GRACE = 90  # secondes après un lancement : son run n'existe peut-être pas encore sur GitHub, aucun échec n'est jugé
SONDES = 3  # « en ligne » : /healthz de la nouvelle version essayé jusqu'à 3 fois, PAUSE d'écart
# Phrase à dire au Claude de l'app (la même que dans tableau.py et index.html).
PHRASE_PRET = "C'est prêt : fais passer ces changements par une PR et fusionne-la."


def lire_jeton():
    chemin = f"{SECRETS}/github-lecture.token"
    return open(chemin).read().strip() if os.path.exists(chemin) else None


def lire_env(chemin):
    try:
        return {k.strip(): v.strip().strip('"') for k, v in (l.split("=", 1) for l in open(chemin)
                                                             if "=" in l and not l.lstrip().startswith("#"))}
    except OSError:
        return {}


def lire_json(chemin):
    try:
        with open(chemin) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


@cache  # une lecture par dépôt et par passage
def references(depot, jeton):  # {"HEAD": dernier commit de la branche principale, "refs/heads/pret/…" et "controles/…"}, {} si illisible
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "0"}
    if jeton:
        entete = "Authorization: Basic " + base64.b64encode(f"x-access-token:{jeton}".encode()).decode()
        env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader", "GIT_CONFIG_VALUE_0": entete})
    r = subprocess.run(["git", "ls-remote", f"https://github.com/{depot}.git", "HEAD", "refs/heads/pret/*", "refs/heads/controles/*"],
                       env=env, capture_output=True, text=True, timeout=30)
    refs = {ref: commit for commit, ref in (l.split("\t", 1) for l in r.stdout.splitlines() if "\t" in l)}
    if not refs:  # jeton expiré ou sans accès, GitHub injoignable : dit à chaque passage, sinon rien ne le montre
        raison = (r.stderr.strip().splitlines() or ["réponse vide"])[-1][:200]
        print(f"{depot} : dernier commit illisible ({raison}) ; nouvelles versions pas suivies"
              + ("" if jeton else " (pas de jeton de lecture)"), flush=True)
    return refs


def tete(depot, jeton):  # dernier commit de la branche principale
    return references(depot, jeton).get("HEAD")


class SansRedirection(urllib.request.HTTPRedirectHandler):  # le jeton ne suit pas une redirection
    def redirect_request(self, *args, **kwargs):
        return None


OUVREUR = urllib.request.build_opener(SansRedirection)


def api(chemin, jeton, corps=None):  # API GitHub (POST si corps) : (code HTTP, JSON ou None), (0, None) si injoignable
    entetes = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "deployer-surveiller"}
    if jeton:
        entetes["Authorization"] = f"Bearer {jeton}"
    donnees = None if corps is None else json.dumps(corps).encode()
    if donnees is not None:
        entetes["Content-Type"] = "application/json"
    try:
        with OUVREUR.open(urllib.request.Request(API + chemin, data=donnees, headers=entetes), timeout=20) as r:
            brut = r.read()
            return r.status, json.loads(brut) if brut else None
    except urllib.error.HTTPError as e:
        return e.code, None
    except (OSError, ValueError, http.client.HTTPException):  # injoignable, coupé, réponse illisible
        return 0, None


def verifier_prs(depot, base, nouveau, jeton):
    """Nouveau est-il prêt, c'est-à-dire issu d'une PR fusionnée dans la branche principale ? Rend
    {"valide", "prs" (PR fusionnées depuis base, la version en ligne), "hors_pr", "nb_hors_pr"
    (commits arrivés sans PR)}, ou {"valide": False, "erreur"} quand GitHub ne permet pas de le
    savoir (réessayé au passage suivant)."""
    code, infos = api(f"/repos/{depot}", jeton)
    if code != 200 or not isinstance(infos, dict) or not infos.get("default_branch"):
        return {"valide": False, "erreur": f"dépôt illisible par l'API GitHub ({code or 'injoignable'})"}
    principale, commits, total = infos["default_branch"], [], None
    for page in range(1, PAGES_MAX + 1):
        code, comp = api(f"/repos/{depot}/compare/{base}...{nouveau}?per_page=100&page={page}", jeton)
        if code != 200 or not isinstance(comp, dict):
            return {"valide": False, "erreur": f"comparaison avec la version en ligne impossible ({code or 'injoignable'})"}
        if comp.get("status") != "ahead":  # version en ligne sortie de l'historique (réécrit), ou en avance
            return {"valide": False, "erreur": "la version en ligne n'est plus dans l'historique de la branche principale (historique réécrit) : un administrateur vérifie"}
        total = comp.get("total_commits") or 0
        commits += [c["sha"] for c in comp.get("commits") or [] if isinstance(c, dict) and c.get("sha")]
        if len(commits) >= total or not comp.get("commits"):
            break
    if total is None or len(commits) < total:
        return {"valide": False, "erreur": f"plus de {PAGES_MAX * 100} commits d'écart avec la version en ligne : un administrateur vérifie"}
    prs, hors_pr, pret = {}, [], False
    for sha in commits:
        code, liste = api(f"/repos/{depot}/commits/{sha}/pulls", jeton)
        if code in (401, 403, 404):
            return {"valide": False, "erreur": "le jeton de lecture de la plateforme ne voit pas les PR de ce dépôt (permission « Pull requests » en lecture à lui donner)"}
        if code != 200 or not isinstance(liste, list):
            return {"valide": False, "erreur": f"PR illisibles sur GitHub ({code or 'injoignable'})"}
        fusionnees = [p for p in liste if isinstance(p, dict) and p.get("merged_at")
                      and (p.get("base") or {}).get("ref") == principale and isinstance(p.get("number"), int)]
        for p in fusionnees:
            prs[p["number"]] = str(p.get("title") or "")[:120]
        if not fusionnees:
            hors_pr.append(sha)
        elif sha == nouveau:  # la dernière chose arrivée est la fusion d'une PR : tout est déclaré prêt
            pret = True
    return {"valide": pret, "prs": [{"numero": n, "titre": t} for n, t in sorted(prs.items())],
            "hors_pr": [s[:12] for s in hors_pr[:20]], "nb_hors_pr": len(hors_pr)}


def issu_de_pr(depot, sha, jeton):
    """sha vient-il d'une PR fusionnée dans la branche principale ? Relecture d'une version jugée pas
    prête (deux appels) : juste après une fusion, GitHub répond encore « aucune PR » pour son commit."""
    code, infos = api(f"/repos/{depot}", jeton)
    if code != 200 or not isinstance(infos, dict) or not infos.get("default_branch"):
        return False
    code, liste = api(f"/repos/{depot}/commits/{sha}/pulls", jeton)
    return code == 200 and isinstance(liste, list) and any(
        isinstance(p, dict) and p.get("merged_at") and (p.get("base") or {}).get("ref") == infos["default_branch"]
        for p in liste)


def attendre():
    time.sleep(PAUSE)


def ecrire(chemin, contenu):
    with open(f"{chemin}.tmp", "w") as f:
        json.dump(contenu, f)
    os.replace(f"{chemin}.tmp", chemin)


def prevenir(email, texte, lien=None):  # message privé dans le chat, du compte « tableau » ; True si livré
    conf, env = lire_env(f"{RACINE}/plateforme/config.env"), lire_env(f"{SECRETS}/relais-chat.env")
    ip, port, jeton = conf.get("RELAIS_CHAT_IP"), conf.get("RELAIS_CHAT_PORT"), env.get("RELAIS_CHAT_TOKEN")
    if not (ip and port and jeton and isinstance(email, str) and "@" in email):
        return False
    texte = "".join(c for c in texte if c == "\n" or unicodedata.category(c)[0] != "C")[:500]
    message = {"app": "tableau", "email": email, "texte": texte, **({"lien": lien} if lien else {})}
    requete = urllib.request.Request(f"http://{ip}:{port}/relais/message", method="POST", data=json.dumps(message).encode(),
                                     headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"})
    try:
        with OUVREUR.open(requete, timeout=10) as r:
            return 200 <= r.status < 300
    except urllib.error.HTTPError as e:
        print(f"chat : message pour {email} refusé ({e.code})", flush=True)
    except (OSError, ValueError, http.client.HTTPException) as e:
        print(f"chat injoignable ({e})", flush=True)
    return False


def lien_tableau(nom, page=None):  # page de l'app, ou une autre tant qu'elle n'en a pas
    domaine = lire_env(f"{RACINE}/plateforme/config.env").get("DOMAINE_INTERNE")
    return f"https://tableau.{domaine}/#/{page or f'apps/{nom}'}" if domaine else None


def titres(prs):  # « Titre 1 », « Titre 2 » : ce qui part en ligne, dit avec les mots de la PR
    liste, texte = [f"« {p.get('titre')} »" for p in (prs or [])[:5] if p.get("titre")], ""
    for i, titre in enumerate(liste):  # 250 caractères au plus : le chat coupe le message à 500
        if texte and len(texte) + len(titre) > 248:
            reste = len(liste) - i
            return f"{texte} et {reste} autre{'s' if reste > 1 else ''}"
        texte += (", " if texte else "") + titre
    return texte


def conteneur(nom):  # (image, état) du conteneur de l'app, ("", "") s'il n'existe pas
    r = subprocess.run(["docker", "inspect", "-f", "{{.Config.Image}} {{.State.Status}}", f"app-{nom}"],
                       capture_output=True, text=True, timeout=30)
    return tuple(r.stdout.split()) if r.returncode == 0 and len(r.stdout.split()) == 2 else ("", "")


def repond(nom):
    """/healthz de l'app répond-il 2xx ? Même sonde que le tableau (etat.py) : un conteneur qui tourne
    peut encore démarrer, ou planter en boucle. Essayé SONDES fois, PAUSE d'écart."""
    for essai in range(SONDES):
        if essai:
            attendre()
        r = subprocess.run(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}", f"app-{nom}"],
                           capture_output=True, text=True, timeout=30)
        ip = next(iter(r.stdout.split()), None) if r.returncode == 0 else None
        if not ip:
            continue
        try:
            with OUVREUR.open(f"http://{ip}:8080/healthz", timeout=3) as reponse:
                if 200 <= reponse.status < 300:
                    return True
        except (OSError, ValueError, http.client.HTTPException):
            pass
    return False


def lancer_auto(fiche, commit, verif, jeton_actions, apps):
    """Version prête (dernier commit issu d'une PR fusionnée) : la met en ligne sans clic, une fois."""
    nom, depot = fiche["nom"], fiche["depot"]
    chemin = f"{LANCEMENTS}/{nom}.json"
    if lire_json(chemin).get("commit") == commit:
        return  # déjà lancée (en cours, en ligne ou en échec : le bouton du tableau la relance)
    if (apps.get(nom) or {}).get("forcage") == "supprimer":
        return  # suppression demandée depuis le tableau
    if not jeton_actions:
        return  # tableau pas encore relié à GitHub : son bouton reste le seul moyen
    code, _ = api(f"/repos/{DEPOT_PLATEFORME}/actions/workflows/deployer.yml/dispatches", jeton_actions,
                  {"ref": "main", "inputs": {"depot": depot, "commit": commit}})
    if code != 204:
        return print(f"{nom} : mise en ligne automatique refusée par GitHub ({code or 'injoignable'}), réessayée au passage suivant", flush=True)
    ecrire(chemin, {"commit": commit, "depot": depot, "avant": fiche.get("commit"), "quand": time.time(), "prs": verif.get("prs") or []})
    print(f"{nom} : {commit[:12]} prête (PR {', '.join('#' + str(p['numero']) for p in verif.get('prs') or []) or 'fusionnée'}), "
          "mise en ligne automatique lancée", flush=True)


def echec_github(lancement, jeton_actions):
    """True si le workflow lancé pour cette version a échoué. Le titre d'un run ne dit que le dépôt : on
    juge le DERNIER run de ce dépôt créé depuis le lancement (30 s de marge d'horloge), pas n'importe
    lequel. Un run plus ancien qui échoue (fusion précédente arrêtée par celle-ci, clic sur
    « Redéployer » juste avant) n'est donc pas pris pour celui-ci, qui est créé après lui. Rien n'est
    jugé dans les GRACE premières secondes : le run lancé peut ne pas encore exister."""
    if time.time() - lancement.get("quand", 0) < GRACE:
        return False
    code, runs = api(f"/repos/{DEPOT_PLATEFORME}/actions/workflows/deployer.yml/runs?event=workflow_dispatch&per_page=30", jeton_actions)
    liste = (runs or {}).get("workflow_runs") if code == 200 and isinstance(runs, dict) else None
    candidats = []
    for run in liste if isinstance(liste, list) else []:
        try:
            cree = datetime.datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError, AttributeError):
            continue
        if run.get("display_title") == f"Déployer {lancement['depot']}" and cree >= lancement["quand"] - 30:
            candidats.append((cree, run.get("id") or 0, run))
    if not candidats:
        return False
    dernier = max(candidats, key=lambda c: (c[0], c[1]))[2]
    return dernier.get("status") == "completed" and dernier.get("conclusion") not in ("success", "skipped", "neutral")


def apres_echec(nom, lancement):
    """Ce que le gestionnaire peut faire après l'échec d'une mise en ligne automatique pas publiée,
    d'après ce que montre le tableau (suivi de surveiller.py) : le bouton n'est là que si la version
    lancée est toujours la dernière, et prête."""
    note = lire_json(f"{SUIVI}/{nom}.json")
    if note.get("commit") == lancement.get("commit") and note.get("valide") is True:
        return ("pour la faire corriger, il suffit de dire à Claude, dans la conversation où l'app est faite : « La mise en "
                "ligne a échoué, regarde pourquoi et corrige. » Si ce n'était qu'une panne passagère, le bouton « Mettre en "
                "ligne la nouvelle version » de sa page du tableau la relance.")
    if note.get("commit") and note.get("valide") is True:
        return "une version plus récente, déclarée prête, est arrivée entre-temps : elle part en ligne toute seule."
    if note.get("commit") and note.get("valide") is False and not note.get("erreur"):
        return ("des changements pas encore déclarés prêts sont arrivés entre-temps : tout repartira en ligne quand ils "
                "le seront (sa page du tableau dit quoi faire).")
    return "sa page du tableau dit quoi faire."


def suivre_lancement(fiche, jeton_actions, apps):
    """Issue d'une mise en ligne automatique, dite une fois au gestionnaire de l'app."""
    nom = fiche["nom"]
    chemin = f"{LANCEMENTS}/{nom}.json"
    lancement = lire_json(chemin)
    if not lancement.get("commit") or lancement.get("fin"):
        return
    en_ligne, pause = fiche.get("commit"), fiche.get("active") is False
    # Publiée = sa fiche est au catalogue : la VM a remplacé l'ancien conteneur, ou va le faire.
    publiee = isinstance(en_ligne, str) and en_ligne != lancement.get("avant")
    premiere, lien = lancement.get("avant") is None, lien_tableau(nom)
    app = apps.get(nom) or {}
    ailleurs = (app.get("vm") or {}).get("en_service")  # sur sa propre VM (vm.py) : d'après le relevé d'une minute
    image, etat_conteneur = (app.get("image"), app.get("etat")) if ailleurs else conteneur(nom)
    if publiee and (pause or (image == f"local/{nom}:{en_ligne[:12]}" and etat_conteneur == "running"
                              and (app.get("sante") == "ok" if ailleurs else repond(nom)))):
        fin, texte = "en ligne", f"Nouvelle version de {nom} en ligne" + (f", avec {titres(lancement.get('prs'))}" if titres(lancement.get("prs")) else "") \
            + ". Elle est partie automatiquement après la fusion de la PR." + (" L'app reste en pause." if pause else "")
        if premiere:
            texte = f"{nom} est en ligne. Pour choisir qui peut l'ouvrir : sa page du tableau, « Gérer »."
    elif echec_github(lancement, jeton_actions):
        # Publiée, la version a quitté GitHub : c'est le serveur qui a échoué. synchro.sh ne retire
        # l'ancien conteneur qu'une fois la nouvelle image construite et sa base lancée.
        if not publiee and premiere:  # pas encore d'app, donc pas de page : la liste des déploiements dit la raison
            texte = (f"La première mise en ligne de {nom} a échoué. Il suffit de dire à Claude, dans la conversation où l'app est faite : "
                     "« La mise en ligne a échoué, regarde pourquoi et corrige. » Elle repart ensuite toute seule.")
            lien = lien_tableau(nom, "deployer")
        elif not publiee:
            texte = (f"La mise en ligne automatique de {nom} a échoué : l'ancienne version reste en ligne. "
                     f"Les administrateurs sont prévenus ; {apres_echec(nom, lancement)}")
        elif etat_conteneur == "injoignable":
            texte = f"La machine de {nom} ne répond plus : la nouvelle version s'y installera à son retour. Prévenir un administrateur."
        elif image == f"local/{nom}:{en_ligne[:12]}":
            # (pas d'alerte aux administrateurs ici : le serveur n'a rien vu d'anormal)
            manquent = [v["nom"] for v in app.get("variables") or [] if v.get("obligatoire") and v["nom"] not in (app.get("renseignees") or [])]
            texte = (f"{nom} est installée, mais il lui manque : {', '.join(manquent)}. À renseigner dans sa page du tableau, "
                     "« Clés et réglages » : elle redémarre ensuite toute seule."
                     if manquent else
                     f"La nouvelle version de {nom} a été installée, mais elle ne répond pas : l'app est peut-être hors service. Prévenir un administrateur.")
        elif image:
            texte = f"La nouvelle version de {nom} n'a pas pu être installée sur le serveur : l'ancienne version reste en ligne. Les administrateurs sont prévenus."
        else:
            texte = f"La nouvelle version de {nom} n'a pas pu démarrer sur le serveur : l'app est hors service. Les administrateurs sont prévenus."
        fin = "echec"
    elif time.time() - lancement.get("quand", 0) > DELAI_MAX:
        fin, texte = "sans issue", (f"La nouvelle version de {nom} n'est toujours pas en service au bout de 45 minutes. "
                                    "Voir le tableau de bord, ou prévenir un administrateur."
                                    if publiee else
                                    f"La première mise en ligne de {nom} n'a pas abouti en 45 minutes : prévenir un administrateur."
                                    if premiere else
                                    f"La mise en ligne automatique de {nom} n'a pas abouti en 45 minutes : l'ancienne version "
                                    "est peut-être encore en ligne. Voir le tableau de bord, ou prévenir un administrateur.")
    else:
        return
    if premiere and nom not in apps:
        return  # publiée à l'instant : etat.json, refait chaque minute, dira qui la gère
    gestionnaire = (apps.get(nom) or {}).get("gestionnaire")
    livre = prevenir(gestionnaire, texte, lien)
    if not livre and fin == "en ligne" and titres(lancement.get("prs")):  # un titre de PR refusé par le chat (adresse…)
        livre = prevenir(gestionnaire, f"Nouvelle version de {nom} en ligne, partie automatiquement après la fusion de la PR.", lien_tableau(nom))
    ecrire(chemin, {**lancement, "fin": fin, "fini": time.time(), "prevenu": gestionnaire if livre else None})
    print(f"{nom} : mise en ligne automatique de {lancement['commit'][:12]} : {fin}"
          + (f", {gestionnaire} prévenu dans le chat" if livre else ", personne prévenu (pas de gestionnaire ou chat injoignable)"), flush=True)


def suivre(fiche, jeton, jeton_actions=None, apps=None, insister=False):
    """insister : appel du webhook, juste après la fusion d'une PR ; une version pas prête est relue
    jusqu'à RELECTURES fois, le temps que GitHub relie le commit de fusion à sa PR."""
    apps = apps or {}
    nom, depot = fiche["nom"], fiche.get("depot")
    # Apps en pause comprises : leur nouvelle version s'affiche aussi.
    if not depot or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", depot) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom):
        return
    commit = tete(depot, jeton)
    suivi = f"{SUIVI}/{nom}.json"
    if not commit:
        return
    if commit == fiche.get("commit"):
        if os.path.exists(suivi):  # version en ligne : plus rien à signaler au tableau
            os.remove(suivi)
        return
    deja = json.load(open(suivi)) if os.path.exists(suivi) else {}

    def relu_pret(tout_de_suite):  # le dernier commit est-il maintenant relié à une PR fusionnée ?
        for essai in range(RELECTURES if insister else 1):
            if essai or not tout_de_suite:
                attendre()
            if issu_de_pr(depot, commit, jeton):
                return True
        return False

    # Déjà notée et vérifiée : une version prête part (une fois) ; une version pas prête se relit, sur
    # son dernier commit seulement, et se revérifie en entier s'il est désormais relié à une PR
    # fusionnée ; une erreur se retente en entier.
    if deja.get("commit") == commit and "valide" in deja and not deja.get("erreur"):
        if deja.get("valide") is True:
            lancer_auto(fiche, commit, deja, jeton_actions, apps)
            return
        if not relu_pret(True):
            if not insister:  # appel du webhook : une PR vient d'être fusionnée, la synchro suivante jugera
                signaler_attente(fiche, suivi, deja, apps)
            return
    en_ligne = fiche.get("commit")
    if isinstance(en_ligne, str) and re.fullmatch(r"[0-9a-f]{40}", en_ligne):
        verif = verifier_prs(depot, en_ligne, commit, jeton)
        if insister and verif.get("valide") is False and not verif.get("erreur") and relu_pret(False):
            verif = verifier_prs(depot, en_ligne, commit, jeton)
    else:
        verif = {"valide": False, "erreur": "version en ligne inconnue dans la fiche du catalogue"}
    quand = deja["quand"] if deja.get("commit") == commit and isinstance(deja.get("quand"), (int, float)) else time.time()
    # Attente de changements pas déclarés prêts : depuis quand, à travers les commits qui s'ajoutent tant
    # que rien n'est prêt ni en ligne (le suivi est effacé à la mise en ligne), et si c'est déjà dit.
    attente = {}
    if verif.get("valide") is not True and deja.get("valide") is not True:
        attente = {k: deja[k] for k in ("attente_depuis", "attente_prevenue", "attente_essais") if isinstance(deja.get(k), (int, float))}
    if verif.get("valide") is False and not verif.get("erreur"):
        attente.setdefault("attente_depuis", quand)
    note = {"commit": commit, "quand": quand, **verif, **attente}
    ecrire(suivi, note)
    if not (deja.get("commit") == commit and deja.get("erreur") == verif.get("erreur") and deja.get("valide") == verif.get("valide")):
        # (même verdict qu'au passage précédent : pas de ligne en plus dans le journal)
        if verif.get("erreur"):
            detail = f"pas encore vérifiée ({verif['erreur']})"
        elif verif["valide"]:
            detail = "PR " + ", ".join(f"#{p['numero']}" for p in verif["prs"])
        else:
            detail = f"{verif['nb_hors_pr']} commit(s) poussé(s) après la dernière PR fusionnée : pas encore déclarée prête"
        print(f"{nom} : nouvelle version {commit[:12]} sur {depot}, {detail}", flush=True)
    if verif.get("valide") is True:
        lancer_auto(fiche, commit, verif, jeton_actions, apps)
    elif not insister:  # appel du webhook : une PR vient d'être fusionnée, la synchro suivante jugera
        signaler_attente(fiche, suivi, note, apps)


def app_du_socle(depot, jeton):  # d'après la description de son dépôt ; None si elle est illisible
    code, infos = api(f"/repos/{depot}", jeton)
    return infos.get("description") == MARQUE_SOCLE if code == 200 and isinstance(infos, dict) else None


def fusionner(fiche, jeton, jeton_actions, apps):
    """Branches « pret/<sujet> » du dépôt : confiées au workflow « Fusionner », FUSION_ESSAIS fois par commit au plus
    (GitHub en panne, jeton pas encore posé). Une branche qui reste (conflit avec la branche principale, souvent) ou au
    nom refusé est dite une fois au gestionnaire (chat injoignable : réessayé, 3 fois au plus).
    App du socle : confiées au workflow « Contrôler », qui fusionne si c'est vert. Sinon il les retire et laisse un
    rapport, « controles/<sujet> », que Claude lit et corrige seul : il n'est dit au gestionnaire que s'il est encore là,
    le même, RAPPORT_MAX après. Celui de la mise en ligne n'est jamais redit : suivre_lancement a déjà prévenu."""
    nom, refs = fiche["nom"], references(fiche["depot"], jeton)
    if not refs or not jeton_actions:
        return
    chemin, notes = f"{FUSIONS}/{nom}.json", {}
    deja = lire_json(chemin)
    for ref, commit in refs.items():
        branche = ref.removeprefix("refs/heads/")
        if not branche.startswith(("pret/", "controles/")) or branche == "controles/_mise-en-ligne":
            continue
        note = deja.get(branche) or {}
        if note.get("commit") != commit:
            note = {"commit": commit, "vu": time.time()}
        notes[branche] = note
        permis = re.fullmatch(r"(pret|controles)/[A-Za-z0-9._/-]{1,100}", branche)
        if permis and "socle" not in note:  # lu une fois par commit
            socle = app_du_socle(fiche["depot"], jeton)
            if socle is None:
                print(f"{nom} : description du dépôt illisible, {branche} attend le passage suivant", flush=True)
                continue
            note = notes[branche] = {**note, "socle": socle}
        rapport = branche.startswith("controles/")
        if rapport:
            corrigee = f"refs/heads/pret/{branche.removeprefix('controles/')}" in refs  # repoussée : contrôles en cours
            if not permis or not note["socle"] or corrigee or time.time() - note["vu"] <= RAPPORT_MAX:
                continue
        essais = note.get("essais", 0)
        # App du socle, et une autre branche fusionnée depuis le lancement : conflit probable, recontrôlée sans attendre
        # (Claude n'en a la raison que par un rapport). Contrôles encore en cours : la relance attend leur fin.
        depassee = essais == 1 and note.get("principale") != refs.get("HEAD")
        if permis and not rapport and time.time() - note.get("quand", 0) <= (CONTROLE_MAX if note["socle"] and not depassee else FUSION_MAX):
            continue
        if permis and not rapport and essais < FUSION_ESSAIS:
            workflow, suite = ("controler.yml", "contrôles lancés") if note["socle"] else ("fusionner.yml", "fusion lancée")
            code, _ = api(f"/repos/{DEPOT_PLATEFORME}/actions/workflows/{workflow}/dispatches", jeton_actions,
                          {"ref": "main", "inputs": {"depot": fiche["depot"], "branche": branche, "commit": commit}})
            if code == 204:
                notes[branche] = {**note, "essais": essais + 1, "quand": time.time(), "principale": refs.get("HEAD")}
                print(f"{nom} : {branche} prête, {suite}{' de nouveau' if essais else ''}", flush=True)
            else:
                print(f"{nom} : fusion de {branche} refusée par GitHub ({code or 'injoignable'}), réessayée au passage suivant", flush=True)
        elif not note.get("prevenu"):
            gestionnaire = (apps.get(nom) or {}).get("gestionnaire")
            phrase = ("Ça en est où ? Corrige ce qui bloque." if rapport else
                      f"L'envoi {branche.removeprefix('pret/')} est bloqué : renvoie-le." if permis and note["socle"] else
                      f"La branche {branche} n'a pas été fusionnée : mets-la à jour avec main (ajoute un commit vide s'il n'y a rien à reprendre) et renvoie-la."
                      if permis else f"Le nom de la branche {branche} est refusé : renvoie-la sous un nom sans accent ni signe spécial, et supprime l'ancienne.")
            envois = note.get("envois", 0) + 1
            livre = prevenir(gestionnaire, f"Les derniers changements de {nom} n'ont pas pu être pris. Il suffit de dire à Claude, dans la "
                             f"conversation où l'app est faite : « {phrase} »", lien_tableau(nom) if fiche.get("commit") else lien_tableau(nom, "projet"))
            notes[branche] = {**note, "envois": envois, "prevenu": livre or not gestionnaire or envois >= 3}
            print(f"{nom} : {branche} pas fusionnée, {gestionnaire if livre else 'personne'} prévenu", flush=True)
    if notes != deja:
        ecrire(chemin, notes)


def projets():  # nom -> e-mail de qui l'a créé, tant que l'app n'a jamais été publiée (même règle qu'etat.py)
    return {d.split("/", 1)[1]: q["email"] for d, q in lire_json(DEPLOYEURS).items()
            if isinstance(q, dict) and q.get("projet") and re.fullmatch(r"claude-murgat/[a-z0-9][a-z0-9-]{0,40}", d)
            and not any(os.path.exists(c) for c in (f"{RACINE}/catalogue/{d.split('/', 1)[1]}.json", f"{NOMS}/{d.split('/', 1)[1]}"))}


def suivre_projet(nom, jeton, jeton_actions, apps, insister=False):
    """Projet jamais publié : sa première PR fusionnée met l'app en ligne, comme toute version prête. Une app
    poussée sans PR est signalée comme les autres (le commit de départ du dépôt, seul, n'en est pas une)."""
    fiche, suivi = {"nom": nom, "depot": f"claude-murgat/{nom}"}, f"{SUIVI}/{nom}.json"
    commit = tete(fiche["depot"], jeton)
    if commit and lire_json(f"{LANCEMENTS}/{nom}.json").get("commit") != commit:
        for essai in range(RELECTURES if insister else 1):
            if essai:
                attendre()
            if issu_de_pr(fiche["depot"], commit, jeton):
                lancer_auto(fiche, commit, {}, jeton_actions, apps)
                break
        else:
            note = lire_json(suivi)
            if note.get("commit") != commit and (api(f"/repos/{fiche['depot']}/commits/{commit}", jeton)[1] or {}).get("parents"):
                note = {"attente_depuis": time.time(), **note, "commit": commit, "quand": time.time(), "valide": False}
                ecrire(suivi, note)
            if not insister and note.get("commit") == commit:
                signaler_attente(fiche, suivi, note, apps)
    suivre_lancement(fiche, jeton_actions, apps)


def signaler_attente(fiche, chemin, note, apps):
    """Changements pas déclarés prêts depuis plus d'ATTENTE_MAX (le Claude de l'app a poussé sans PR,
    souvent parce que son CLAUDE.md date d'avant la règle) : rien ne part, et seul le tableau le montre.
    Le gestionnaire est prévenu une fois dans le chat, avec la phrase à dire à Claude (chat injoignable :
    réessayé aux passages suivants, 3 fois au plus) ; plus rien ensuite jusqu'à la mise en ligne
    suivante (ou une version prête). Rien pendant un déploiement de l'app ou sa suppression."""
    depuis = note.get("attente_depuis", note.get("quand"))  # suivi noté avant cette règle : depuis son repérage
    if note.get("valide") is not False or note.get("erreur") or note.get("attente_prevenue") \
            or not isinstance(depuis, (int, float)) or time.time() - depuis < ATTENTE_MAX:
        return
    nom = fiche["nom"]
    app = apps.get(nom) or {}
    if app.get("deploiement_en_cours") or app.get("forcage") == "supprimer":
        return  # mise en ligne forcée par un administrateur, ou app retirée : ce serait faux
    gestionnaire = app.get("gestionnaire")
    texte = (f"Des changements de {nom} attendent depuis plus d'une heure sans avoir été déclarés prêts : ils ne sont pas "
             "en ligne. Si le travail est fini, il suffit de dire à Claude, dans la conversation où l'app est faite : "
             f"« {PHRASE_PRET} » "
             + ("Ils sont alors enregistrés tout seuls (l'app reste en pause)." if fiche.get("active") is False
                else "Ils partent alors en ligne tout seuls.") + " Sinon, rien à faire.")
    livre = prevenir(gestionnaire, texte, lien_tableau(nom) if fiche.get("commit") else lien_tableau(nom, "projet"))
    essais = (note.get("attente_essais") or 0) + 1
    fini = livre or not gestionnaire or essais >= 3
    ecrire(chemin, {**note, "attente_depuis": depuis, **({"attente_prevenue": time.time()} if fini else {"attente_essais": essais})})
    print(f"{nom} : changements pas déclarés prêts depuis plus d'une heure, "
          + (f"{gestionnaire} prévenu dans le chat" if livre else
             "personne prévenu (pas de gestionnaire ou chat injoignable)" + ("" if fini else ", réessayé au passage suivant")), flush=True)


def main(noms=()):
    os.makedirs(SUIVI, mode=0o755, exist_ok=True)
    os.makedirs(LANCEMENTS, mode=0o755, exist_ok=True)
    os.makedirs(FUSIONS, mode=0o755, exist_ok=True)
    jeton = lire_jeton()
    jeton_actions = lire_env(f"{SECRETS}/tableau.env").get("GITHUB_TOKEN")  # Actions en écriture sur la plateforme
    apps = {a.get("nom"): a for a in lire_json("/var/lib/deployer/etat/etat.json").get("apps") or [] if isinstance(a, dict)}
    with open(VERROU, "w") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        for chemin in sorted(glob.glob(f"{RACINE}/catalogue/*.json")):
            if noms and os.path.basename(chemin)[:-5] not in noms:
                continue
            try:
                fiche = json.load(open(chemin))
                suivre(fiche, jeton, jeton_actions, apps, insister=bool(noms))
                if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", fiche.get("nom") or ""):
                    suivre_lancement(fiche, jeton_actions, apps)
                    if str(fiche.get("depot") or "").startswith("claude-murgat/"):
                        fusionner(fiche, jeton, jeton_actions, apps)
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
                print(f"{os.path.basename(chemin)} : nouvelle version illisible ({e})", flush=True)
        for nom, email in projets().items():
            if noms and nom not in noms:
                continue
            try:
                createur = {nom: {"gestionnaire": email}}
                fusionner({"nom": nom, "depot": f"claude-murgat/{nom}"}, jeton, jeton_actions, createur)
                suivre_projet(nom, jeton, jeton_actions, createur, insister=bool(noms))
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
                print(f"projet {nom} : illisible ({e})", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
