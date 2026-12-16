# Nouvelles versions : quand le dépôt GitHub d'une app reçoit un nouveau commit sur sa branche
# principale, le note pour le tableau de bord (« Nouvelle version sur GitHub »), où la personne qui gère
# l'app la met en ligne d'un clic (bouton « Déployer » : secrets cherchés, préparation, vérification,
# fiche mise à jour). Plus rien ne part en production tout seul : un envoi sur le dépôt d'une app ne la
# redéploie plus. Tout commit autre que celui de la fiche est une nouvelle version : l'auteur et le
# message d'un commit se choisissent librement, ils ne prouvent rien. Le tableau la cache pendant un
# déploiement en cours de ce dépôt (etat.py), le temps que la fiche arrive. Lancé par synchro.sh à
# chaque passage, en root.
#
# « Prêt » = fusion d'une PR : chaque sujet se travaille sur sa branche, et fusionner sa PR dans la
# branche principale veut dire « ce qui est sur la branche principale est prêt ». Une nouvelle version
# n'est proposée à la mise en ligne (« valide ») que si son dernier commit vient d'une PR fusionnée
# dans la branche principale. Un commit poussé directement dessus après la dernière fusion (travail
# en cours) ne l'est pas, jusqu'à la fusion d'une PR suivante (qui l'emporte avec elle) ou un forçage
# par un administrateur du tableau : jamais de blocage sans issue. La liste des PR depuis la version
# en ligne sert à l'affichage. Lu avec l'API GitHub et le jeton de lecture (permissions « Contents »
# et « Pull requests » en lecture seule).
import base64, glob, http.client, json, os, re, subprocess, time, urllib.error, urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS, SUIVI = "/etc/deployer/secrets", "/var/lib/deployer/auto"
API = "https://api.github.com"
PAGES_MAX = 10  # 1 000 commits d'écart au plus : au-delà, un administrateur regarde


def lire_jeton():
    chemin = f"{SECRETS}/github-lecture.token"
    return open(chemin).read().strip() if os.path.exists(chemin) else None


def tete(depot, jeton):  # dernier commit de la branche principale
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "0"}
    if jeton:
        entete = "Authorization: Basic " + base64.b64encode(f"x-access-token:{jeton}".encode()).decode()
        env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader", "GIT_CONFIG_VALUE_0": entete})
    sortie = subprocess.run(["git", "ls-remote", f"https://github.com/{depot}.git", "HEAD"],
                            env=env, capture_output=True, text=True, timeout=30).stdout.split()
    return sortie[0] if sortie else None


class SansRedirection(urllib.request.HTTPRedirectHandler):  # le jeton ne suit pas une redirection
    def redirect_request(self, *args, **kwargs):
        return None


OUVREUR = urllib.request.build_opener(SansRedirection)


def api(chemin, jeton):  # GET sur l'API GitHub : (code HTTP, JSON), (0, None) si injoignable
    entetes = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "deployer-surveiller"}
    if jeton:
        entetes["Authorization"] = f"Bearer {jeton}"
    try:
        with OUVREUR.open(urllib.request.Request(API + chemin, headers=entetes), timeout=20) as r:
            return r.status, json.load(r)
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


def ecrire(chemin, contenu):
    with open(f"{chemin}.tmp", "w") as f:
        json.dump(contenu, f)
    os.replace(f"{chemin}.tmp", chemin)


def suivre(fiche, jeton):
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
    # Déjà notée et vérifiée : rien à refaire. Un commit hors PR le reste ; une erreur se retente.
    if deja.get("commit") == commit and "valide" in deja and not deja.get("erreur"):
        return
    en_ligne = fiche.get("commit")
    if isinstance(en_ligne, str) and re.fullmatch(r"[0-9a-f]{40}", en_ligne):
        verif = verifier_prs(depot, en_ligne, commit, jeton)
    else:
        verif = {"valide": False, "erreur": "version en ligne inconnue dans la fiche du catalogue"}
    quand = deja["quand"] if deja.get("commit") == commit and isinstance(deja.get("quand"), (int, float)) else time.time()
    ecrire(suivi, {"commit": commit, "quand": quand, **verif})
    if deja.get("commit") == commit and deja.get("erreur") == verif.get("erreur") and "valide" in deja:
        return  # même erreur qu'au passage précédent : pas de ligne en plus dans le journal
    if verif.get("erreur"):
        detail = f"pas encore vérifiée ({verif['erreur']})"
    elif verif["valide"]:
        detail = "PR " + ", ".join(f"#{p['numero']}" for p in verif["prs"]) + ", à mettre en ligne depuis le tableau"
    else:
        detail = f"{verif['nb_hors_pr']} commit(s) poussé(s) sans PR fusionnée : pas proposée à la mise en ligne"
    print(f"{nom} : nouvelle version {commit[:12]} sur {depot}, {detail}", flush=True)


def main():
    os.makedirs(SUIVI, mode=0o755, exist_ok=True)
    jeton = lire_jeton()
    for chemin in sorted(glob.glob(f"{RACINE}/catalogue/*.json")):
        try:
            suivre(json.load(open(chemin)), jeton)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
            print(f"{os.path.basename(chemin)} : nouvelle version illisible ({e})", flush=True)


if __name__ == "__main__":
    main()
