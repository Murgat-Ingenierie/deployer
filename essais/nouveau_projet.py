# « Nouveau projet », sans GitHub ni serveur : python3 -I essais/nouveau_projet.py.
# 1. Les scripts des workflows, joués avec un faux gh : nouveau-projet.yml (dépôt absent, déjà créé, déjà pris, renommé,
#    jeton sans les droits ; app du socle, poussée par le vrai git vers un dépôt local, ou non), cles.yml (clé posée,
#    remplacée, expirée) et fusionner.yml (PR ouverte, reprise, pas prête à fusionner, conflit) ; aucun ${{ }} dedans,
#    actions épinglées. Puis le parcours d'une app du socle, commandes de relier.txt et de socle/amorce/CLAUDE.md suivies
#    à la lettre : liaison, verrou des données, besoin, choix de la technique, code de départ, « c'est prêt », porte,
#    version suivante.
# 2. tableau.py : POST /projet (nom, app déjà faite ou non, noms pris, lien pour un projet à soi), projet noté une fois le
#    dépôt créé, lien d'un Claude (/claude/… : marche à suivre, clé posée une seule fois), PR fusionnée d'un projet à
#    vérifier, PR ouverte sans effet, « Déployer » réservé à son créateur, /etat.json ne montre que ses propres projets.
# 3. demandes.py, etat.py et surveiller.py : à qui est le projet, qui peut ouvrir l'app, première PR fusionnée
#    mise en ligne une seule fois, app supprimée jamais republiée.
# 4. nom_du_depot.py : une nouvelle app porte le nom de son dépôt.
# Sortie 1 s'il y a un écart.
import ast, base64, contextlib, datetime, hashlib, hmac, http.client, importlib.util, io, itertools, json, os, queue, re, shutil, subprocess, sys, tempfile, threading, time, urllib.error
from http.server import ThreadingHTTPServer

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ecarts = []


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


# --- 1. Le workflow ------------------------------------------------------------------------------------

def lire(chemin):
    return open(os.path.join(RACINE, chemin), encoding="utf-8").read()


WORKFLOWS = {n: lire(f".github/workflows/{n}.yml") for n in ("nouveau-projet", "fusionner", "cles")}
RESERVE = {n: (t.count("secrets.PROJETS_TOKEN"), len(re.findall(r"^    environment: \{ name: projets, deployment: false \}", t, re.M))) for n, t in WORKFLOWS.items()}
SCRIPTS = {}  # nom de l'étape -> son script
for w in WORKFLOWS.values():
    for etape in re.split(r"^      - ", w, flags=re.M)[1:]:
        if "        run: |\n" in etape:
            corps = etape.split("        run: |\n", 1)[1].splitlines()
            SCRIPTS[re.match(r"name: (.+)", etape)[1]] = "\n".join(l[10:] for l in itertools.takewhile(lambda l: not l or l.startswith(" " * 10), corps))
verifier("les scripts, sans ${{ }}", (list(SCRIPTS), any("${{" in x for x in SCRIPTS.values())), (["Créer le dépôt", "Ouvrir la PR et la fusionner", "Poser la clé", "Retirer les clés expirées"], False))
verifier("durée d'un accès : la même partout", {*re.findall(r"DUREE_CLE = (\d+)", lire("plateforme/tableau/index.html")), *re.findall(r"DUREE_JOURS: (\d+)", WORKFLOWS["cles"]),
         *re.findall(r"(\d+) jours", "".join(map(lire, ("plateforme/tableau/relier.txt", "plateforme/CLAUDE-projet.md", "socle/amorce/CLAUDE.md"))))}, {"30"})
verifier("actions épinglées par SHA", [u for u in re.findall(r"uses: (\S+)", "".join(WORKFLOWS.values())) if not re.search(r"@[0-9a-f]{40}$", u)], [])

# Faux gh : note ses appels ; GH_SCENARIO = {"depot": "nom complet description" ou null (404), "cles": [id], "consignes": CLAUDE.md déjà là, "pr": numéro,
# "essais": nombre de refus de fusion avant qu'elle passe, "refus": "texte"}.
FAUX_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = [x for x in sys.argv[2:] if x not in ("--silent", "--paginate")]
s = json.loads(os.environ["GH_SCENARIO"])
ligne = " ".join(a)
open(os.environ["GH_APPELS"], "a").write(ligne.replace("\n", " ") + "\n")
if s.get("refus") and s["refus"] in ligne:
    print("gh: Resource not accessible (HTTP 403)", file=sys.stderr); sys.exit(1)
if a[0].startswith("user/repos?"): print("claude-murgat/mon-app\nclaude-murgat/budget-secret")
elif a[0].endswith("/keys") and "--jq" in a: print("\n".join(s.get("cles", [])))
elif a[0].endswith("/contents/CLAUDE.md") and len(a) == 1: sys.exit(0 if s.get("consignes") else 1)
elif a[0].endswith("/pulls") and "--jq" in a: print(12)
elif "/pulls?" in a[0]: print(s.get("pr", ""))
elif "/compare/" in a[0]: print(s.get("titre", "Ajoute le budget"))
elif ligne.endswith(".default_branch"): print("main")
elif "/merge " in ligne:
    if open(os.environ["GH_APPELS"]).read().count("/merge ") <= s.get("essais", 0): print("gh: Pull Request is not mergeable (HTTP 405)", file=sys.stderr); sys.exit(1)
elif a[0] == "user": print(s.get("moi", "claude-murgat"))
elif a[0].startswith("repos/") and "--jq" in a:
    if s.get("panne"): print("gh: Bad Gateway (HTTP 502)", file=sys.stderr); sys.exit(1)
    if not s.get("depot"): print('{"message":"Not Found"}'); print("gh: Not Found (HTTP 404)", file=sys.stderr); sys.exit(1)
    print(s["depot"])
'''


# Le vrai git, qui trouve https://github.com/ dans un dossier local (.gitconfig) ; note ses push et refuse les GIT_REFUS premiers.
FAUX_GIT = r'''#!/bin/bash
for a in "$@"; do
  [ "$a" = push ] || continue
  echo "$GIT_CONFIG_KEY_0: $GIT_CONFIG_VALUE_0 | $*" >>"$GIT_PUSH"
  [ "$(wc -l <"$GIT_PUSH")" -gt "${GIT_REFUS:-0}" ] || { echo "remote: Repository not found." >&2; exit 128; }
done
exec /usr/bin/git "$@"
'''
CLE = "ssh-ed25519 " + "A" * 68
JETON = "jeton-secret"
JETON_GIT = base64.b64encode(f"x-access-token:{JETON}".encode()).decode()


def creer(nom="mon-app", catalogue=(), etape="Créer le dépôt", autres={}, github="/absent", **scenario):
    """(code, appels qui écrivent, sortie) du script du workflow. github : dossier des dépôts où git pousse."""
    with tempfile.TemporaryDirectory() as d:
        for sous in ("bin", "ws/catalogue", "tmp"):
            os.makedirs(f"{d}/{sous}")
        for source in ("plateforme", "CONSIGNE.md", "socle"):
            os.symlink(os.path.join(RACINE, source), f"{d}/ws/{source}")
        for app in catalogue:
            open(f"{d}/ws/catalogue/{app}.json", "w").write("{}")
        for outil, texte in (("gh", FAUX_GH), ("git", FAUX_GIT)):
            open(f"{d}/bin/{outil}", "w").write(texte)
            os.chmod(f"{d}/bin/{outil}", 0o755)
        open(f"{d}/.gitconfig", "w").write(f'[url "file://{github}/"]\n\tinsteadOf = https://github.com/\n')
        env = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": d, "RUNNER_TEMP": f"{d}/tmp", "GITHUB_STEP_SUMMARY": f"{d}/resume", "LC_ALL": "C.UTF-8",
               "NOM": nom, "SOCLE": "non", "PAUSE": "0", "GIT_PUSH": f"{github}/push", **autres, "GH_TOKEN": JETON, "GH_SCENARIO": json.dumps(scenario), "GH_APPELS": f"{d}/appels"}
        r = subprocess.run(["bash", "-e", "-c", SCRIPTS[etape]], cwd=f"{d}/ws", env=env, capture_output=True, text=True, timeout=60)
        appels = open(f"{d}/appels", encoding="utf-8").read().splitlines() if os.path.exists(f"{d}/appels") else []
        restes = [c for dossier, _, fichiers in os.walk(d) for c in (f"{dossier}/{f}" for f in fichiers) if any(x.encode() in open(c, "rb").read() for x in (JETON, JETON_GIT))]
        verifier(f"{etape} : le jeton n'est ni sur le disque ni dans le journal", (restes, JETON in r.stdout + r.stderr, JETON_GIT in r.stdout + r.stderr), ([], False, False))
        return r.returncode, [a for a in appels if a.startswith(("user/repos ", "-X")) or " -f " in a], r.stdout + r.stderr


MARQUE = "Projet créé depuis le tableau de bord"
CREE = f"user/repos -f name=mon-app -f description={MARQUE} -F private=true"
code, ecritures, _ = creer()
verifier("app déjà faite : dépôt privé créé", (code, ecritures[0], len(ecritures)), (0, CREE, 2))
ecrit = re.fullmatch(r"-X PUT repos/claude-murgat/mon-app/contents/CLAUDE\.md -f message=.+ -f content=(\S+)", ecritures[1])
consignes = base64.b64decode(ecrit[1]).decode() if ecrit else ""
verifier("premier commit : les consignes, au nom du projet, avec la ligne « Mise à jour » de CONSIGNE.md",
         (consignes.startswith("# mon-app\n"), "{{" in consignes, "https://mon-app.apps.charlesmurgat.com" in consignes, consignes.count("- Mise à jour : une branche et une PR par sujet")), (True, False, True, 1))
verifier("déjà créé depuis le tableau : rien à refaire", creer(depot=f"claude-murgat/mon-app {MARQUE}", consignes=True)[:2], (0, []))
verifier("déjà créé, resté vide : consignes posées", creer(depot=f"claude-murgat/mon-app {MARQUE}")[:2], (0, ecritures[1:]))
for titre, scenario in (("dépôt fait à la main", {"depot": "claude-murgat/mon-app "}), ("dépôt d'une app", {"depot": "claude-murgat/mon-app Budget"}),
                        ("dépôt renommé", {"depot": f"claude-murgat/nouveau-nom {MARQUE}"}), ("nom d'une app publiée", {"catalogue": ["mon-app"]}),
                        ("GitHub en panne", {"panne": True}), ("jeton d'un autre compte", {"moi": "quelquun"}), ("nom réservé", {"nom": "tableau"}),
                        ("nom invalide", {"nom": "Mon App"}), ("nom qui finit par un tiret", {"nom": "mon-app-"})):
    code, ecritures, sortie = creer(**scenario)
    verifier(f"{titre} : refusé, rien d'écrit, raison dite", (code, ecritures, "::error::" in sortie), (1, [], True))

# App du socle : un seul commit, poussé par git, qui contient de quoi recueillir le besoin et rien d'autre.
MARQUE_SOCLE = f"{MARQUE} (socle)"
CREE_SOCLE = CREE.replace(MARQUE, MARQUE_SOCLE)
ENTETE = f"http.https://github.com/.extraheader: AUTHORIZATION: basic {JETON_GIT} | "


def git(*args):
    return subprocess.run(["/usr/bin/git", *args], capture_output=True, text=True, timeout=60).stdout.splitlines()


def lire_arbre(dossier):  # {chemin: (exécutable, contenu)} de tous les fichiers, hors .git
    fichiers = [os.path.join(d, f) for d, _, noms in os.walk(dossier) if ".git" not in os.path.relpath(d, dossier).split("/") for f in noms]
    return {os.path.relpath(f, dossier): (os.access(f, os.X_OK), open(f, "rb").read()) for f in fichiers}


with tempfile.TemporaryDirectory() as g:
    AMORCE = {c: (x, contenu.replace(b"{{NOM}}", b"mon-app")) for c, (x, contenu) in lire_arbre(os.path.join(RACINE, "socle/amorce")).items()}

    def avec_socle(titre, refus=0, neuf=True, **scenario):
        """(code, appels gh qui écrivent, push de git, commits par branche du dépôt, sortie) ; neuf : dépôt encore vide."""
        depot = f"{g}/claude-murgat/mon-app.git"
        if neuf:
            shutil.rmtree(depot, ignore_errors=True)
            git("init", "-q", "--bare", "-b", "main", depot)
        open(f"{g}/push", "w").close()
        code, ecritures, sortie = creer(github=g, autres={"SOCLE": "oui", "GIT_REFUS": str(refus)}, **scenario)
        pushs = open(f"{g}/push").read().splitlines()
        verifier(f"socle, {titre} : jeton donné à git par l'environnement, main seule, jamais forcée",
                 [p for p in pushs if not (p.startswith(ENTETE) and p.endswith("/app push -q https://github.com/claude-murgat/mon-app.git main"))], [])
        return code, ecritures, len(pushs), {b: len(git("-C", depot, "rev-list", b)) for b in git("-C", depot, "for-each-ref", "--format=%(refname)")}, sortie

    def pousse():  # ce que contient main
        shutil.rmtree(f"{g}/copie", ignore_errors=True)
        git("clone", "-q", f"{g}/claude-murgat/mon-app.git", f"{g}/copie")
        return lire_arbre(f"{g}/copie")

    UN_COMMIT = {"refs/heads/main": 1}
    verifier("socle, nouveau : dépôt privé marqué « (socle) », un seul commit sur main", avec_socle("nouveau")[:4], (0, [CREE_SOCLE], 1, UN_COMMIT))
    verifier("socle, nouveau : le recueil du besoin, au nom du projet, sans code ni technique", (pousse() == AMORCE, sorted(AMORCE)), (True, ["CLAUDE.md", "docs/besoin.md", "docs/cadrage.toml"]))
    verifier("socle, commit au nom de claude-murgat", git("-C", f"{g}/copie", "log", "--format=%an %cn %s"), ["claude-murgat claude-murgat Recueil du besoin"])
    DEJA = {"depot": f"claude-murgat/mon-app {MARQUE_SOCLE}"}
    verifier("socle, déjà créé : rien à refaire", avec_socle("déjà créé", neuf=False, consignes=True, **DEJA)[:4], (0, [], 0, UN_COMMIT))
    verifier("socle, dépôt pas encore visible : poussé au second essai", avec_socle("second essai", refus=1)[:4], (0, [CREE_SOCLE], 2, UN_COMMIT))
    code, ecritures, pushs, branches, sortie = avec_socle("push refusé", refus=9)
    verifier("socle, push refusé : dit, avec le droit qui manque", (code, ecritures, pushs, branches, "::error::Dépôt claude-murgat/mon-app créé" in sortie, "Contents" in sortie), (1, [CREE_SOCLE], 2, {}, True, True))
    verifier("socle, relancé après cette panne : terminé", (avec_socle("reprise", neuf=False, **DEJA)[:4], pousse() == AMORCE), ((0, [], 1, UN_COMMIT), True))

    # Le parcours entier, commandes suivies à la lettre sur un ordinateur neuf, sous la garde de l'app dès qu'elle est là. Le
    # dépôt public deployer est celui-ci, à son état présent ; make et uv sont faux, pas encore installés ; curl, faux, rend le verrou.
    git("init", "-q", "-b", "main", f"{g}/plateforme")
    shutil.copytree(os.path.join(RACINE, "socle"), f"{g}/plateforme/socle", ignore=shutil.ignore_patterns("__pycache__", ".*_cache"))
    git("-C", f"{g}/plateforme", "add", "-A"), git("-C", f"{g}/plateforme", "-c", "user.name=x", "-c", "user.email=x@exemple.fr", "commit", "-qm", "Plateforme")
    git("clone", "-q", "--bare", f"{g}/plateforme", f"{g}/Murgat-Ingenierie/deployer.git")
    RELIER, BESOIN, DEPOT = lire("plateforme/tableau/relier.txt").replace("{{NOM}}", "mon-app"), AMORCE["CLAUDE.md"][1].decode(), f"{g}/claude-murgat/mon-app.git"
    poste = f"{g}/poste"
    os.makedirs(f"{poste}/bin"), os.makedirs(f"{poste}/tmp")
    open(f"{poste}/.gitconfig", "w").write(f'[url "file://{g}/"]\n\tinsteadOf = ssh://git@ssh.github.com:443/\n\tinsteadOf = https://github.com/\n')

    def faux_curl(suite):
        open(f"{poste}/bin/curl", "w").write(f"#!/bin/sh\n{suite}\n")
        os.chmod(f"{poste}/bin/curl", 0o755)

    def suivre(texte, commande, dossier="mon-app", **remplace):
        """(code, sortie) d'une commande écrite dans texte, si la garde de l'app, une fois là, l'admet ; remplace : ses <mots>."""
        if commande not in texte:
            return None, "absente du texte"
        for mot, valeur in remplace.items():
            commande = commande.replace(f"<{mot.replace('_', ' ')}>", valeur)
        os.makedirs(cwd := f"{poste}/{dossier}", exist_ok=True)
        env = {"PATH": f"{poste}/bin:/usr/bin:/bin", "HOME": poste, "TMPDIR": f"{poste}/tmp", "LC_ALL": "C.UTF-8"}
        lancer = lambda args, entree="": subprocess.run(args, cwd=cwd, input=entree, env=env, capture_output=True, text=True, timeout=60)  # noqa: E731
        appel = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": commande}, "cwd": cwd}
        if os.path.exists(f"{cwd}/.claude") and (refus := lancer([sys.executable, "-I", "-B", ".claude/hooks/garde.py"], json.dumps(appel))).returncode:
            return "refusée", refus.stderr
        fait = lancer(["bash", "-c", commande.replace("sleep 60", "sleep 0")])
        return fait.returncode, (fait.stdout + fait.stderr).strip()

    def porte(ref):  # ce que dit la porte de la plateforme de cette branche : (code, codes des constats)
        shutil.rmtree(f"{g}/porte", ignore_errors=True)
        git("clone", "-q", "-b", ref, DEPOT, f"{g}/porte")
        r = subprocess.run([sys.executable, "-I", "-B", f"{RACINE}/socle/outillage/cadrage.py", "--socle", f"{RACINE}/socle", "--app", f"{g}/porte", "--porte", "--deploy"], capture_output=True, text=True, timeout=60)
        return r.returncode, re.findall(r": ([CS]\d\d) \[bloquant\]", r.stdout)

    INIT = re.search(r"\n\n(   git init .*?)\n\n", RELIER, re.S)[1]
    COMMENCE = "git ls-tree --name-only origin/main docs/cadrage.toml .squelette"
    PRET = "git push origin HEAD:pret/<sujet>"
    CHOISIR = re.search(r"```\n +(d=.*)\n", BESOIN)[1]
    POSER = re.search(r'^ +(verrou=.*\n.*echo "Verrou posé")$', RELIER, re.M)[1]
    faux_curl(f'cat "{RACINE}/plateforme/pre-push"')
    suivre(RELIER, INIT)
    verifier("parcours : verrou des données posé avant tout envoi", suivre(RELIER, POSER), (0, "Verrou posé"))
    verifier("parcours : app du socle reconnue avant de poser ses fichiers, technique pas encore choisie", (suivre(RELIER, COMMENCE), os.listdir(f"{poste}/mon-app")), ((0, "docs/cadrage.toml"), [".git"]))
    verifier("parcours : placé sur une branche neuve", ([suivre(RELIER, c)[0] for c in ("git switch main", "git switch -c premiere-version")], git("-C", f"{poste}/mon-app", "branch", "--show-current")), ([0, 0], ["premiere-version"]))
    verifier("parcours : « c'est prêt » trop tôt, refusé par la porte", (suivre(RELIER, PRET, sujet="trop-tot")[0], porte("pret/trop-tot")), (0, (1, ["C03"])))
    cadrage = f"{poste}/mon-app/docs/cadrage.toml"
    code, sortie = suivre(BESOIN, CHOISIR)
    verifier("parcours : besoin pas recueilli, rien de posé", ("Rien n'est posé" in sortie and "volume" in sortie, sorted(os.listdir(f"{poste}/mon-app"))), (True, [".git", "CLAUDE.md", "docs"]))
    vides = open(cadrage, encoding="utf-8").read()
    open(cadrage, "w", encoding="utf-8").write(vides.replace('reponse = "a-poser"', 'reponse = "oui"', 1).replace('reponse = "a-poser"', 'reponse = "non"'))
    open(f"{poste}/mon-app/docs/besoin.md", "a", encoding="utf-8").write("Primes au prorata.\n")
    verifier("parcours : besoin envoyé", suivre(BESOIN, 'git add docs && git commit -m "Besoin" && git push -u origin <ta branche>', ta_branche="premiere-version")[0], 0)
    verifier("parcours : outils de la technique manquants, rien de posé", ("cet ordinateur : make, uv." in suivre(BESOIN, CHOISIR)[1], os.path.exists(f"{poste}/mon-app/.squelette")), (True, False))
    for outil in ("make", "uv"):
        os.symlink("/bin/true", f"{poste}/bin/{outil}")
    code, sortie = suivre(BESOIN, CHOISIR)
    verifier("parcours : technique choisie, dite en une phrase, posée ; rien ne reste du dépôt deployer",
             (code, sortie.splitlines()[0], os.path.exists(f"{poste}/mon-app/app/principal.py"), os.listdir(f"{poste}/tmp")),
             (0, "À dire à la personne : « Ton app sera faite en Python : il lui faut des calculs poussés. »", True, []))
    verifier("parcours : code de départ envoyé, sous la garde de l'app", suivre(BESOIN, 'git add -A && git commit -m "Code de départ" && git push -u origin <ta branche>', ta_branche="premiere-version")[0], 0)
    verifier("parcours : la porte est verte, besoin gardé", (suivre(RELIER, PRET, sujet="premiere-version")[0], porte("pret/premiere-version"), "Primes au prorata." in open(f"{g}/porte/docs/besoin.md", encoding="utf-8").read()), (0, (0, []), True))
    verifier("parcours : la commande ne passe plus la garde, ni l'étape 3, d'où « saute-les »", [suivre(BESOIN, CHOISIR)[0], suivre(RELIER, "git init -b main")[0]], ["refusée"] * 2)

    # L'app change de technique avant d'être en ligne : dossier neuf, besoin repris sans le code.
    suivre(RELIER, INIT, "autre")
    verifier("parcours, autre technique : repart du besoin seul", (suivre(RELIER, "MSYS_NO_PATHCONV=1 git show origin/<branche>:.squelette/stack.toml", "autre", branche="premiere-version")[0],
             suivre(RELIER, "git switch main && git switch -c <autre sujet> && git checkout origin/<ancienne branche> -- docs", "autre", autre_sujet="version-deux", ancienne_branche="premiere-version")[0],
             sorted(os.listdir(f"{poste}/autre")), open(f"{poste}/autre/docs/cadrage.toml", encoding="utf-8").read().count('= "oui"')), (0, 0, [".git", "CLAUDE.md", "docs"], 1))
    cadrage = f"{poste}/autre/docs/cadrage.toml"
    reponses = open(cadrage, encoding="utf-8").read().replace('= "oui"', '= "non"')
    open(cadrage, "w", encoding="utf-8").write(reponses)
    verifier("parcours Next.js : cinq « non », ses outils demandés", "cet ordinateur : node, npm." in suivre(BESOIN, CHOISIR, "autre")[1], True)
    os.symlink("/bin/true", f"{poste}/bin/npm")
    with open(os.open(f"{poste}/bin/node", os.O_CREAT | os.O_WRONLY, 0o755), "w") as node:
        node.write("#!/bin/sh\necho v26.15.1\n")
    code, sortie = suivre(BESOIN, CHOISIR, "autre")
    verifier("parcours Next.js : choisie et posée", (code, "« Ton app sera faite en Next.js : elle est simple" in sortie, os.path.exists(f"{poste}/autre/src/socle/base.ts"), os.path.exists(f"{poste}/autre/Makefile")), (0, True, True, False))
    verifier("parcours Next.js : envoyée sous la garde de l'app, la porte est verte",
             (suivre(BESOIN, 'git add -A && git commit -m "Code de départ" && git push -u origin <ta branche>', "autre", ta_branche="version-deux")[0],
              suivre(RELIER, PRET, "autre", sujet="version-deux")[0], porte("pret/version-deux")), (0, 0, (0, [])))

    # Première version fusionnée : la même session repart de main, qui a le code et sa garde ; accès redonné, un an après.
    git("-C", DEPOT, "update-ref", "refs/heads/main", "refs/heads/pret/premiere-version")
    verifier("parcours : sujet suivant, dossier déjà relié", [suivre(RELIER, c)[0] for c in ("sleep 60 && git fetch --prune origin", "git branch -r", "git switch main", "git pull")], [0] * 4)
    faux_curl("exit 22")
    verifier("parcours : verrou reposé sous la garde, d'après la copie de l'app", suivre(RELIER, POSER), (0, "Verrou posé"))

    # La personne a mis un classeur dans le dossier : le verrou refuse ; la garde admet sa recette, pas --no-verify.
    def jouer(commande):
        return suivre(commande, commande)

    for nom in ("clients.xlsx", "docs/notes.md"):
        open(f"{poste}/mon-app/{nom}", "w").write("x\n")
    jouer("git switch -c suite && git add -A && git commit -q -m Suite")
    code, sortie = jouer("git push -u origin suite")
    verifier("parcours : classeur refusé par le verrou", (code, "clients.xlsx" in sortie), (1, True))
    code, sortie = jouer("git push --no-verify -u origin suite")
    verifier("parcours : --no-verify refusé par la garde, qui dit quoi faire", (code, "un fichier de données n'a pas sa place" in sortie), ("refusée", True))
    recette = [re.split(r"  +\(", li.strip())[0] for li in jouer("git push -u origin suite")[1].splitlines() if li.startswith("   git ")]
    verifier("parcours : la recette du verrou passe la garde, puis l'envoi", (len(recette), [jouer(c.replace("<ces fichiers>", "clients.xlsx").replace("<ce qui change>", "Suite"))[0] for c in recette],
             jouer("git push -u origin suite")[0], git("-C", DEPOT, "ls-tree", "--name-only", "suite", "clients.xlsx", "docs/notes.md")), (4, [0] * 4, 0, ["docs/notes.md"]))
    git("-C", DEPOT, "branch", "-D", "suite")
    outils = importlib.util.spec_from_file_location("choisir", f"{RACINE}/socle/scripts/choisir.py")
    outils.loader.exec_module(module := sys.modules.setdefault("choisir", importlib.util.module_from_spec(outils)))
    verifier("relier.txt : les outils de chaque technique, comme choisir.py", [s for s, o in module.OUTILS.items() if f"{' et '.join(o)} pour {s}" not in re.sub(r"\s+", " ", RELIER)], [])
    git("-C", DEPOT, "update-ref", "refs/heads/main", git("-C", f"{g}/copie", "rev-parse", "HEAD")[0])
    for b in ("premiere-version", "version-deux", "pret/premiere-version", "pret/trop-tot", "pret/version-deux"):
        git("-C", DEPOT, "branch", "-D", b)

    git("-C", f"{g}/copie", "-c", "user.name=x", "-c", "user.email=x@exemple.fr", "commit", "-q", "--allow-empty", "-m", "Travail")
    git("-C", f"{g}/copie", "push", "-q", "origin", "main")
    verifier("socle, main déjà avancée mais GitHub la dit vide : jamais écrasée", avec_socle("main avancée", neuf=False, **DEJA)[:4], (1, [], 2, {"refs/heads/main": 2}))
    for titre, depot, passer in (("dépôt sans socle, demandé avec", MARQUE, lambda **s: avec_socle("autre choix", **s)), ("dépôt du socle, demandé sans", MARQUE_SOCLE, creer)):
        code, ecritures, *_, sortie = passer(depot=f"claude-murgat/mon-app {depot}")
        verifier(f"{titre} : refusé, rien d'écrit, raison dite", (code, ecritures, "J'ai déjà une app" in sortie), (1, [], True))
    for titre, scenario in (("dépôt fait à la main", {"depot": "claude-murgat/mon-app "}), ("dépôt qui imite la marque", {"depot": f"claude-murgat/mon-app {MARQUE_SOCLE}."}),
                            ("dépôt renommé", {"depot": f"claude-murgat/nouveau-nom {MARQUE_SOCLE}"}), ("GitHub en panne", {"panne": True})):
        verifier(f"socle, {titre} : refusé, rien d'écrit", avec_socle(titre, **scenario)[:4], (1, [], 0, {}))
verifier("marque « (socle) » : la même partout", [f for f in (".github/workflows/nouveau-projet.yml", ".github/workflows/controler.yml", ".github/workflows/deployer.yml", "plateforme/surveiller.py") if f'"{MARQUE_SOCLE}"' not in lire(f)], [])
verifier("workflow : le socle par défaut", re.search(r"^      socle:\n.*\n        type: choice\n        options: \[oui, non\]\n        default: oui$", WORKFLOWS["nouveau-projet"], re.M) is not None, True)
verifier("chaque job qui lit le jeton passe par l'environnement « projets »", RESERVE, {"nouveau-projet": (1, 1), "fusionner": (1, 1), "cles": (2, 2)})
verifier("jeton sans les droits : lequel, et quel droit", ("PROJETS_TOKEN" in creer(refus="user/repos")[2], "Administration" in creer(refus="user/repos")[2]), (True, True))

POSEE = f"repos/claude-murgat/mon-app/keys -f title=Claude du projet -f key={CLE} -F read_only=false"
RETIREE = "-X DELETE repos/claude-murgat/mon-app/keys/7"


def poser(cle=CLE, depot="claude-murgat/mon-app", **scenario):
    return creer(etape="Poser la clé", autres={"CLE": cle}, depot=depot, **scenario)


verifier("clé posée en écriture sur ce seul dépôt", poser()[:2], (0, [POSEE]))
verifier("nouvelle clé : l'ancienne retirée", poser(cles=["7"])[:2], (0, [POSEE, RETIREE]))
verifier("clé refusée par GitHub : l'ancienne reste", poser(cles=["7"], refus="keys -f")[:2], (1, [POSEE]))
for titre, scenario in (("clé d'un autre type", {"cle": "ssh-rsa AAAA"}), ("dépôt absent", {"depot": None}), ("dépôt renommé", {"depot": "claude-murgat/nouveau-nom"})):
    verifier(f"{titre} : aucune clé posée", poser(**scenario)[:2], (1, []))


def fusion(branche="pret/budget", depot="claude-murgat/mon-app", controles="", **scenario):
    return creer(etape="Ouvrir la PR et la fusionner", autres={"DEPOT": depot, "BRANCHE": branche, "COMMIT": "a" * 40, "PAUSE": "0",
                                                                       "CONTROLES": controles, "GITHUB_REPOSITORY": "Murgat-Ingenierie/deployer"}, **scenario)


OUVRE = "repos/claude-murgat/mon-app/pulls -f title=Ajoute le budget -f head=pret/budget -f base=main --jq .number"
FUSION = lambda n: f"-X PUT repos/claude-murgat/mon-app/pulls/{n}/merge -f merge_method=squash -f sha={'a' * 40}"  # noqa: E731
SUPPRIME = "-X DELETE repos/claude-murgat/mon-app/git/refs/heads/pret/budget"
verifier("branche prête : PR ouverte, fusionnée au commit vu, branche supprimée", fusion()[:2], (0, [OUVRE, FUSION(12), SUPPRIME]))
verifier("PR déjà ouverte : reprise ; pas encore fusionnable : réessayée", fusion(pr=9, essais=2)[:2], (0, [FUSION(9)] * 3 + [SUPPRIME]))
code, ecritures, _ = fusion(controles="4321")
verifier("app du socle : la PR dit ses contrôles, avec leur passage, avant la fusion", (code, len(ecritures), ecritures[1].startswith("-X PATCH repos/claude-murgat/mon-app/pulls/12 -f body=**Contrôles réussis"),
         "https://github.com/Murgat-Ingenierie/deployer/actions/runs/4321)" in ecritures[1], ecritures[2]), (0, 4, True, True, FUSION(12)))
verifier("contrôles impossibles à écrire dans la PR : fusionnée quand même", fusion(controles="4321", refus="-X PATCH")[0], 0)
code, ecritures, sortie = fusion(essais=99)
verifier("conflit : PR et branche gardées, raison dite", (code, SUPPRIME in ecritures, "git merge origin/main" in sortie), (1, False, True))
verifier("le journal public ne montre pas le titre", "Ajoute le budget" in fusion()[2] + sortie, False)
for titre, change in (("branche ordinaire", {"branche": "main"}), ("branche piégée", {"branche": "pret/a b"}), ("dépôt d'ailleurs", {"depot": "autre/mon-app"})):
    verifier(f"fusion, {titre} : refusée, rien d'écrit", fusion(**change)[:2], (1, []))
verifier("fusion sans les droits : dit", "Pull requests" in fusion(refus="pulls -f")[2], True)

CLES_ENV = {"etape": "Retirer les clés expirées", "autres": {"DUREE_JOURS": "7"}}
verifier("clés expirées : retirées de chaque dépôt", creer(cles=["7"], **CLES_ENV)[:2], (0, [RETIREE, RETIREE.replace("mon-app", "budget-secret")]))
code, _, sortie = creer(cles=["7"], refus="-X DELETE", **CLES_ENV)
verifier("clés expirées, jeton sans les droits : dit, sans nom de dépôt", (code, "PROJETS_TOKEN" in sortie, "budget-secret" in sortie), (1, True, False))

# --- 2. Le tableau -------------------------------------------------------------------------------------

spec = importlib.util.spec_from_file_location("tableau", os.path.join(RACINE, "plateforme/tableau/tableau.py"))
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)
MOI, AUTRE = "gabin@exemple.fr", "lea@exemple.fr"
etat = {"genere": datetime.datetime.now().astimezone().isoformat(), "apps": [{"nom": "enligne", "depot": "claude-murgat/enligne", "gestionnaire": AUTRE}, {"nom": "geree", "depot": "claude-murgat/geree", "gestionnaire": MOI, "designe": True},
                 {"nom": "deployee", "depot": "claude-murgat/deployee", "gestionnaire": MOI, "designe": False}],
        "depots": ["claude-murgat/enligne", "claude-murgat/Chantier", "claude-murgat/a-moi", "claude-murgat/a-lea"], "depots_retires": [], "noms_pris": ["enligne", "retiree"],
        "projets": {"claude-murgat/a-moi": MOI, "claude-murgat/a-lea": AUTRE}}
courant, deposes, lances, notes, suivis = {}, [], [], [], queue.Queue()
t.lire_etat = lambda: json.loads(json.dumps(courant))
t.Tableau.deposer = lambda self, demande: deposes.append(demande)
t.Tableau.lancer_vrai = t.Tableau.lancer
t.Tableau.lancer = lambda self, workflow, inputs: lances.append((workflow, inputs))
vrais = t.Tableau.noter_projet, t.Tableau.lancer_vrai, t.Tableau.noter
t.Tableau.noter_projet = lambda self, *args: notes.append(args)
t.Tableau.noter = lambda self, *args: suivis.put(args)
t.Tableau.log_message = lambda self, *args: None
t.JETON, t.SECRET_WEBHOOK, t.DOMAINE = "x", "secret", "exemple.fr"
serveur = ThreadingHTTPServer(("127.0.0.1", 0), t.Tableau)
threading.Thread(target=serveur.serve_forever, daemon=True).start()


def appeler(methode, chemin, corps=None, entetes=None):
    connexion = http.client.HTTPConnection("127.0.0.1", serveur.server_address[1], timeout=10)
    connexion.request(methode, chemin, body=corps, headers=entetes or {})
    reponse = connexion.getresponse()
    code, texte = reponse.status, reponse.read()
    connexion.close()
    return code, json.loads(texte) if "json" in reponse.getheader("Content-Type") else texte.decode()


def demander(corps, email=MOI, lances_ici=(), crees=(), **change):
    """(code, workflows lancés, demandes déposées) de POST /projet."""
    courant.clear(), courant.update({**etat, **change}), deposes.clear(), lances.clear(), notes.clear()
    t.PROJETS_LANCES.clear(), t.PROJETS_LANCES.update(lances_ici), t.PROJETS_CREES.clear(), t.PROJETS_CREES.update(crees), t.LIENS.clear()
    code, reponse[0] = appeler("POST", "/projet", json.dumps({"deja_faite": False, **corps}), {"X-Tableau": "1", **({"X-Auth-Request-Email": email} if email else {})})
    return code, list(lances), list(deposes)


reponse = [None]
for titre, nom, change in (("lancé", "mon-app", {}), ("dépôt fait à la main : au workflow de refuser", "chantier", {}), ("redemandé avant la fin", "neuf", {"lances_ici": {"claude-murgat/neuf": MOI}})):
    code, lancements, demandes = demander({"nom": nom}, **change)
    reference = lancements[0][1].pop("reference") if lancements else ""
    verifier(f"projet, {titre}", (code, lancements, demandes, "lien" in reponse[0], t.LIENS), (202, [("nouveau-projet.yml", {"nom": nom, "socle": "oui"})], [], False, {}))
    verifier(f"projet, {titre} : suivi par sa référence", (reponse[0].get("suivi"), [n[:3] for n in notes]), (f"{nom} {reference}", [(nom, MOI, reference)]))
for titre, nom, change in (("son projet", "a-moi", {}), ("une app qu'elle gère", "geree", {}), ("projet créé à l'instant", "neuf", {"lances_ici": {"claude-murgat/neuf": MOI}, "crees": ["claude-murgat/neuf"]})):
    verifier(f"lien, {titre} : donné tout de suite", (demander({"nom": nom}, **change), bool(re.fullmatch(rf"https://tableau\.exemple\.fr/claude/{nom}/[\w-]{{32}}", reponse[0].get("lien", "")))), ((200, [], []), True))
verifier("app déjà faite : dépôt sans le socle", (demander({"nom": "mon-app", "deja_faite": True})[0], lances[0][1]["socle"]), (202, "non"))
for faux in (None, "oui", "false", 0, 1, []):
    verifier(f"app déjà faite, réponse {faux!r} : refusée, ni dépôt ni lien", [(demander({"nom": n, "deja_faite": faux}), t.LIENS) for n in ("mon-app", "a-moi")], [((400, [], []), {})] * 2)
verifier("sans dire si l'app est déjà faite (page d'avant) : dit de recharger", (appeler("POST", "/projet", '{"nom": "mon-app"}', {"X-Tableau": "1", "X-Auth-Request-Email": MOI}), lances),
         ((400, {"erreur": "demande incomplète : recharger la page"}), []))
t.ADMINS.add("admin@exemple.fr")
verifier("lien, app de quelqu'un, demandé par un administrateur : donné", (demander({"nom": "deployee"}, email="admin@exemple.fr"), "lien" in reponse[0]), ((200, [], []), True))
for titre, code, corps, change in (
        ("sans connexion", 403, {"nom": "mon-app"}, {"email": None}), ("projet d'un autre", 409, {"nom": "a-lea"}, {}),
        ("projet qu'un autre vient de lancer", 409, {"nom": "neuf"}, {"lances_ici": {"claude-murgat/neuf": AUTRE}}),
        ("app en ligne", 409, {"nom": "enligne"}, {}), ("app déployée sans en être le gestionnaire désigné", 409, {"nom": "deployee"}, {}),
        ("app supprimée", 409, {"nom": "retiree"}, {}), ("app supprimée, créée d'ici", 409, {"nom": "retiree"}, {"lances_ici": {"claude-murgat/retiree": MOI}, "crees": ["claude-murgat/retiree"]}), ("nom réservé", 400, {"nom": "auth"}, {}),
        ("nom invalide", 400, {"nom": "Mon App"}, {}), ("nom absent", 400, {}, {}),
        ("projet qu'un autre vient de créer", 409, {"nom": "neuf"}, {"lances_ici": {"claude-murgat/neuf": AUTRE}, "crees": ["claude-murgat/neuf"]}),
        ("noms pas relevés", 503, {"nom": "mon-app"}, {"noms_pris": None}),
        ("relevé trop vieux", 503, {"nom": "mon-app"}, {"genere": "2026-01-01T00:00:00+01:00"})):
    verifier(f"projet, {titre} : refusé", demander(corps, **change), (code, [], []))


# Deux personnes, le même nom, au même instant : une seule l'obtient.
courant.clear(), courant.update(etat), t.PROJETS_LANCES.clear()
vrai_lancer, t.Tableau.lancer = t.Tableau.lancer, lambda self, workflow, inputs: time.sleep(.3)
codes = []
fils = [threading.Thread(target=lambda e=e: codes.append(appeler("POST", "/projet", '{"nom": "test", "deja_faite": false}', {"X-Tableau": "1", "X-Auth-Request-Email": e})[0])) for e in (MOI, AUTRE)]
[f.start() for f in fils], [f.join() for f in fils]
verifier("même nom au même instant : une seule personne l'obtient", sorted(codes), [202, 409])
t.Tableau.lancer = vrai_lancer


# Le lien, tel que Claude s'en sert : sans connexion, la marche à suivre, puis une clé, une seule fois.
def lien(nom="a-moi"):
    demander({"nom": nom})
    return reponse[0]["lien"].removeprefix("https://tableau.exemple.fr")


# Réponses de « Nouveau projet » : au Claude de la personne, par le lien ; jamais à GitHub, dont les journaux sont publics.
page = lire("plateforme/tableau/index.html")
verifier("questions : les mêmes dans la page et le tableau, même longueur", (re.findall(r"\['(\w+)', '(?:Que|Qui|Avec) ", page), re.findall(r"MAX_REPONSE = (\d+)", page)),
         (list(t.QUESTIONS), [str(t.MAX_REPONSE)]))
BESOIN = {"but": "Suivre l'aliment\n{{LIEN}} \x1b[31mrouge\r\n\nstock bas", "qui": "", "donnees": "é" * t.MAX_REPONSE}
code, lancements, _ = demander({"nom": "mon-app", "besoin": BESOIN})
verifier("besoin, projet à créer : pas envoyé à GitHub", (code, sorted(lancements[0][1])), (202, ["nom", "reference", "socle"]))
demander({"nom": "a-moi", "besoin": BESOIN})
marche = appeler("GET", reponse[0]["lien"].removeprefix("https://tableau.exemple.fr"))[1]
CITE = "   Ce que doit faire l'app :\n   > Suivre l'aliment\n   > {{LIEN}}  [31mrouge\n   >\n   > stock bas\n   Qui s'en sert, et qui a des droits en plus :\n   > (pas de réponse)\n   Les données :\n   > é"
verifier("besoin : cité tel quel, sans caractère de contrôle, question sans réponse dite", (CITE in marche, "\x1b" in marche, "\r" in marche), (True, False, False))
redemander = lambda corps: appeler("GET", appeler("POST", "/projet", json.dumps({"deja_faite": False, **corps}), {"X-Tableau": "1", "X-Auth-Request-Email": MOI})[1]["lien"].removeprefix("https://tableau.exemple.fr"))[1]  # noqa: E731
verifier("lien redemandé d'un autre appareil, sans les réponses : elles suivent ; d'autres réponses les remplacent ; pas celles d'un autre projet",
         (CITE in redemander({"nom": "a-moi"}), CITE in redemander({"nom": "geree"}), CITE in redemander({"nom": "a-moi", "besoin": {"but": "Autre"}})), (True, False, False))
for titre, faux in (("trop long", {"but": "a" * (t.MAX_REPONSE + 1)}), ("pas un texte", {"qui": ["x"]}), ("pas un objet", "texte")):
    verifier(f"besoin {titre} : refusé, aucun lien", (demander({"nom": "a-moi", "besoin": faux}), t.LIENS), ((400, [], []), {}))
chemin = lien()
code, marche = appeler("GET", chemin)
verifier("sans réponse : dit", marche.count("> (pas de réponse)"), 3)
verifier("lien : la marche à suivre, au nom du projet, avec le lien où envoyer la clé", (code, "{{" in marche, "claude-murgat/a-moi" in marche, f"https://tableau.exemple.fr{chemin}\n" in marche), (200, False, True, True))
verifier("lien : la relire ne l'use pas", appeler("GET", chemin)[0], 200)
verifier("clé privée envoyée par erreur : refusée, le lien reste", (appeler("POST", chemin, "-----BEGIN OPENSSH PRIVATE KEY-----")[0], appeler("POST", chemin, "")[0], lances, appeler("GET", chemin)[0]), (400, 400, [], 200))
code = appeler("POST", chemin, f"{CLE} claude\n")[0]
reference = lances[0][1].pop("reference")
verifier("clé publique : posée sur ce dépôt", (code, lances), (202, [("cles.yml", {"nom": "a-moi", "cle": CLE})]))
titre, workflow, _, demande = suivis.get(timeout=5)
verifier("accès daté une fois la clé posée, pas avant", (titre, workflow, demande, deposes), (f"Clé de a-moi {reference}", "cles.yml", {"action": "relie", "nom": "a-moi"}, []))
verifier("lien déjà utilisé : dit, sans rien lancer", [appeler(m, chemin, CLE if m == "POST" else None)[0] for m in ("GET", "POST")] + [len(lances)], [410, 410, 1])
chemin = lien()
autre_nom, faux = chemin.replace("a-moi", "geree"), chemin[:-4] + "AAAA"
verifier("lien d'un autre projet, code faux ou absent : refusés", [appeler("POST", c, CLE)[0] for c in (autre_nom, faux, "/claude/a-moi/", "/claude/a-moi", "/claude/")] + [lances], [410] * 5 + [[]])
ancien, chemin = chemin, (appeler("POST", "/projet", json.dumps({"nom": "a-moi", "deja_faite": False}), {"X-Tableau": "1", "X-Auth-Request-Email": MOI})[1]["lien"]).removeprefix("https://tableau.exemple.fr")
verifier("nouveau lien : l'ancien ne sert plus", (appeler("GET", ancien)[0], appeler("GET", chemin)[0]), (410, 200))
next(iter(t.LIENS.values()))["fin"] = time.time() - 1
verifier("lien d'il y a plus d'une heure : expiré", (appeler("GET", chemin)[0], appeler("POST", chemin, CLE)[0], lances), (410, 410, []))


# noter_projet : rien tant que le passage n'est pas fini, puis noté seulement si le dépôt a été créé.
t.PAUSE_PROJET = 0
for titre, issues, attendu in (("créé", [None, OSError("coupé"), "success"], [{"action": "projet", "nom": "neuf", "email": MOI}]), ("refusé", [None, "failure"], [])):
    def suivre(titre_run, depuis, workflow, restent=issues):
        verifier("noter_projet : son passage", (titre_run, workflow), ("Nouveau projet neuf abc", "nouveau-projet.yml"))
        issue = restent.pop(0)
        if isinstance(issue, OSError):
            raise issue
        return {"conclusion": issue}
    vrai_suivre, t.suivre = t.suivre, suivre
    deposes.clear(), t.PROJETS_LANCES.update({"claude-murgat/neuf": MOI})
    faux = type("Faux", (), {"deposer": lambda self, demande: deposes.append(demande), "noter": vrais[2]})()
    with contextlib.redirect_stdout(io.StringIO()):
        vrais[0](faux, "neuf", MOI, "abc", int(time.time()))
    t.suivre = vrai_suivre
    verifier(f"projet {titre} : noté, ou nom rendu", (deposes, issues, "claude-murgat/neuf" in t.PROJETS_LANCES), (attendu, [], bool(attendu)))


def refuser(requete, timeout=None):
    raise urllib.error.HTTPError(requete.full_url, 502, "", {}, None)


def bientot(lire_etat, attendu):  # le tableau répond un instant avant d'avoir tout remis en place
    fin = time.time() + 2
    while (vu := lire_etat()) != attendu and time.time() < fin:
        time.sleep(.01)
    return vu


# GitHub refuse le lancement : une seule réponse, rien de noté ; le lien d'un Claude reste valable.
chemin = lien()
faux_lancer, t.Tableau.lancer, vrai_urlopen = t.Tableau.lancer, vrais[1], t.urllib.request.urlopen
t.urllib.request.urlopen = refuser
with contextlib.redirect_stdout(io.StringIO()):
    verifier("GitHub refuse la clé : le lien reste valable", (appeler("POST", chemin, CLE)[0], bientot(lambda: appeler("GET", chemin)[0], 200)), (502, 200))
    verifier("GitHub refuse le lancement : rien de réservé", (demander({"nom": "mon-app"})[0], notes, bientot(lambda: dict(t.PROJETS_LANCES), {})), (502, [], {}))
t.Tableau.lancer, t.urllib.request.urlopen = faux_lancer, vrai_urlopen


def deployer(depot, email):
    courant.clear(), courant.update(etat), deposes.clear(), lances.clear()
    return appeler("POST", "/deployer", json.dumps({"depot": depot}), {"X-Tableau": "1", "X-Auth-Request-Email": email})[0], len(lances)


verifier("« Déployer » le projet d'un autre : refusé", deployer("claude-murgat/A-lea", MOI), (403, 0))
verifier("« Déployer » son projet, ou un dépôt ordinaire", (deployer("claude-murgat/a-moi", MOI), deployer("claude-murgat/Chantier", MOI)), ((202, 1), (202, 1)))


def fusionner(depot, action="closed"):
    """(code, workflows lancés, demandes déposées) d'une PR fusionnée (ou ouverte, mise à jour), reçue par le webhook."""
    courant.clear(), courant.update(etat), deposes.clear(), lances.clear()
    pr = {"number": 7, "state": "open", "merged": action == "closed", "base": {"ref": "main"}, "head": {"sha": "f" * 40, "repo": {"full_name": depot}}}
    corps = json.dumps({"action": action, "pull_request": pr, "repository": {"full_name": depot, "default_branch": "main"}}).encode()
    code, _ = appeler("POST", "/github", corps, {"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": "sha256=" + hmac.new(b"secret", corps, hashlib.sha256).hexdigest()})
    return code, list(lances), list(deposes)


verifier("PR fusionnée d'un projet : vérifiée", fusionner("claude-murgat/A-moi"), (202, [], [{"action": "verifier", "nom": "a-moi"}]))
verifier("PR fusionnée d'une app publiée : vérifiée, comme avant", fusionner("claude-murgat/enligne"), (202, [], [{"action": "verifier", "nom": "enligne"}]))
verifier("webhook : branche « pret/… » poussée, autre branche, branche supprimée", [t.depot_a_verifier("push", {"ref": f"refs/heads/{b}", "deleted": d, "repository": {"full_name": "claude-murgat/a-moi"}})
         for b, d in (("pret/budget", False), ("main", False), ("pret/budget", True))], ["claude-murgat/a-moi", None, None])
verifier("PR fusionnée d'un autre dépôt : rien", fusionner("claude-murgat/Chantier"), (202, [], []))
verifier("PR ouverte ou mise à jour : rien ne part, ni pour une app ni pour un projet", [fusionner(f"claude-murgat/{d}", a) for d in ("enligne", "a-moi") for a in ("opened", "synchronize", "reopened")], [(202, [], [])] * 6)
courant.clear(), courant.update(etat)
verifier("/etat.json : ses propres projets, sans l'e-mail des autres", appeler("GET", "/etat.json", None, {"X-Auth-Request-Email": MOI})[1]["projets"], ["claude-murgat/a-moi"])
courant["relies"] = {"a-moi": 1, "geree": 2, "a-lea": 3, "enligne": 4}
verifier("/etat.json : date des accès, de ses projets et de ses apps seulement", appeler("GET", "/etat.json", None, {"X-Auth-Request-Email": MOI})[1]["relies"], {"a-moi": 1, "geree": 2})
verifier("/etat.json : les noms pris restent sur le serveur", "noms_pris" in appeler("GET", "/etat.json", None, {"X-Auth-Request-Email": MOI})[1], False)
courant.clear(), courant.update(etat), t.PROJETS_CREES.clear()
vrai_suivre, t.suivre = t.suivre, lambda titre, depuis, workflow="": {"conclusion": "success" if "neuf" in titre else "failure"}
for nom in ("neuf", "rate"):
    appeler("GET", f"/suivi?projet={nom}%20{'a' * 12}&depuis={int(time.time())}", None, {"X-Auth-Request-Email": MOI})
t.suivre = vrai_suivre
verifier("/suivi : un projet créé donne droit à son lien, pas un échec", t.PROJETS_CREES, {"claude-murgat/neuf"})
verifier("/suivi : projet au nom invalide", appeler("GET", "/suivi?projet=..&depuis=1", None, {"X-Auth-Request-Email": MOI})[0], 400)
serveur.shutdown()

# --- 3. Le serveur -------------------------------------------------------------------------------------

DEMANDES = open(os.path.join(RACINE, "plateforme/demandes.py"), encoding="utf-8").read()
with tempfile.TemporaryDirectory() as d:
    for sous in ("bin", "demandes", "depot/plateforme", "depot/catalogue", "noms", "acces"):
        os.makedirs(f"{d}/{sous}")
    open(f"{d}/depot/plateforme/demandes.py", "w", encoding="utf-8").write(DEMANDES.replace("/var/lib/deployer", d).replace("/etc/deployer/secrets", f"{d}/secrets"))
    open(f"{d}/bin/systemctl", "w").write("#!/bin/sh\n")
    os.chmod(f"{d}/bin/systemctl", 0o755)
    open(f"{d}/depot/catalogue/enligne.json", "w").write("{}")
    open(f"{d}/noms/retiree", "w").write("ancienne app, données gardées")
    open(f"{d}/depot/plateforme/surveiller.py", "w").write(f"import sys; open('{d}/verifiees', 'a').write(sys.argv[1] + ' ')")
    open(f"{d}/acces/mon-app.json", "w").write(json.dumps({"acces": [], "gestionnaire": AUTRE}))  # reste d'une ancienne app

    def appliquer(**demande):
        open(f"{d}/demandes/x.json", "w").write(json.dumps(demande))
        r = subprocess.run([sys.executable, "-I", f"{d}/depot/plateforme/demandes.py"], env={"PATH": f"{d}/bin:/usr/bin:/bin"}, capture_output=True, text=True, timeout=60)
        verifier(f"demandes.py : {demande}", (r.returncode, r.stderr), (0, ""))
        return "ignorée" not in r.stdout

    lire_json = lambda chemin: json.load(open(f"{d}/{chemin}")) if os.path.exists(f"{d}/{chemin}") else None  # noqa: E731
    verifier("projet : accepté", appliquer(action="projet", nom="mon-app", email=MOI), True)
    verifier("projet : lui seul peut ouvrir l'app, et il la gère", lire_json("acces/mon-app.json"), {"acces": [MOI], "gestionnaire": MOI})
    table = lire_json("deployeurs.json")
    table["claude-murgat/mon-app"]["quand"] = 0  # même des semaines plus tard
    open(f"{d}/deployeurs.json", "w").write(json.dumps(table))
    verifier("projet d'un autre : ni repris, ni par « Déployer »", (appliquer(action="projet", nom="mon-app", email=AUTRE),
             appliquer(action="deployeur", depot="claude-murgat/mon-app", email=AUTRE)), (False, False))
    open(f"{d}/acces/mon-app.json", "w").write(json.dumps({"acces": [], "gestionnaire": MOI}))
    verifier("« Déployer » par son créateur : reste un projet, accès choisis gardés",
             (appliquer(action="deployeur", depot="claude-murgat/mon-app", email=MOI), appliquer(action="projet", nom="mon-app", email=MOI),
              lire_json("deployeurs.json")["claude-murgat/mon-app"].get("projet"), lire_json("acces/mon-app.json")["acces"]), (True, True, True, []))
    verifier("app publiée ou nom invalide : refusés", (appliquer(action="projet", nom="enligne", email=MOI), appliquer(action="projet", nom="../x", email=MOI),
             appliquer(action="projet", nom="retiree", email=MOI), lire_json("acces/enligne.json")), (False, False, False, None))
    verifier("« Déployer » un dépôt ordinaire : pas un projet, repris au bout de 24 h", (appliquer(action="deployeur", depot="claude-murgat/autre", email=MOI),
             lire_json("deployeurs.json")["claude-murgat/autre"].get("projet"), appliquer(action="deployeur", depot="claude-murgat/autre", email=AUTRE)), (True, None, False))

    verifier("accès donné à un Claude : daté, pour une app ou un projet", (appliquer(action="relie", nom="mon-app"), appliquer(action="relie", nom="enligne"), appliquer(action="relie", nom="autre"),
             {n: time.time() - q < 60 for n, q in lire_json("relies.json").items()}), (True, True, False, {"mon-app": True, "enligne": True}))
    for abime in ("", "[1]", "null"):
        open(f"{d}/relies.json", "w").write(abime)
        verifier(f"dates abîmées ({abime!r}) : refaites", (appliquer(action="relie", nom="mon-app"), list(lire_json("relies.json"))), (True, ["mon-app"]))
    verifier("PR fusionnée : projet ou app vérifiés, dépôt ordinaire non", (appliquer(action="verifier", nom="mon-app"), appliquer(action="verifier", nom="enligne"),
             appliquer(action="verifier", nom="autre"), open(f"{d}/verifiees").read()), (True, True, False, "mon-app enligne "))

# surveiller.py : la première PR fusionnée d'un projet part en ligne, une fois par commit, au webhook comme à la synchro.
spec = importlib.util.spec_from_file_location("surveiller", os.path.join(RACINE, "plateforme/surveiller.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)
with tempfile.TemporaryDirectory() as d:
    for sous in ("catalogue", "noms", "lancements", "suivi"):
        os.makedirs(f"{d}/{sous}")
    s.RACINE, s.NOMS, s.LANCEMENTS, s.SUIVI, s.FUSIONS, s.DEPLOYEURS, s.VERROU = d, f"{d}/noms", f"{d}/lancements", f"{d}/suivi", f"{d}/fusions", f"{d}/deployeurs.json", f"{d}/verrou"
    json.dump({f"claude-murgat/{n}": {"email": MOI, "projet": True} for n in ("neuf", "publiee", "retiree")} | {"claude-murgat/simple": {"email": MOI}, "claude-murgat/ancien": MOI},
              open(f"{d}/deployeurs.json", "w"))
    open(f"{d}/catalogue/publiee.json", "w").write("{}"), open(f"{d}/noms/retiree", "w").write("x")
    verifier("surveiller.py : ni app publiée, ni app supprimée, ni simple « Déployer »", s.projets(), {"neuf": MOI})
    github, partis, messages, pauses = {"tete": "a" * 40, "parents": [], "pr": False, "echec": False}, [], [], []
    s.lire_jeton, s.lire_env, s.references = lambda: "lecture", lambda chemin: {"GITHUB_TOKEN": "actions", "DOMAINE_INTERNE": "exemple.fr"}, lambda depot, jeton: {"HEAD": github["tete"], **github.get("pret", {})}
    s.attendre, s.conteneur, s.repond = lambda: pauses.append(1), lambda nom: github.get("conteneur", ("", "")), lambda nom: True
    s.prevenir = lambda email, texte, lien=None: messages.append((email, texte, lien)) or True
    s.suivre, vrai_suivre = lambda *args, **kwargs: None, s.suivre

    def api(chemin, jeton, corps=None):
        if chemin.endswith("/dispatches"):
            partis.append(corps["inputs"])
            return 204, None
        if "/runs?" in chemin:
            maintenant = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return 200, {"workflow_runs": [{"display_title": "Déployer claude-murgat/neuf", "created_at": maintenant, "status": "completed", "conclusion": "failure"}] if github["echec"] else []}
        if chemin.endswith(github["tete"]):
            return 200, {"parents": github["parents"]}
        if chemin.endswith("/pulls"):
            return 200, [{"merged_at": "2026-12-22T10:00:00Z", "base": {"ref": "main"}}] if github["pr"] else []
        return 200, {"default_branch": "main"}

    s.api = api

    def passer(*noms):
        partis.clear(), messages.clear(), pauses.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            s.main(noms)
        return len(partis)

    verifier("projet sans PR fusionnée : rien ne part", (passer(), passer("neuf"), len(pauses)), (0, 0, s.RELECTURES - 1))
    github["pret"] = {"refs/heads/pret/budget": "7" * 40, "refs/heads/pret/$(x)": "6" * 40}
    verifier("branche « pret/… » : confiée à claude-murgat au commit vu", (passer("neuf"), list(partis)), (1, [{"depot": "claude-murgat/neuf", "branche": "pret/budget", "commit": "7" * 40}]))
    verifier("pas relancée tout de suite ; nom refusé : dit une fois", ([m[1].count("nom sans accent") for m in messages], passer(), messages), ([1], 0, []))
    vraie_fusion, s.FUSION_MAX = s.FUSION_MAX, -1
    verifier("toujours là : relancée une fois, puis dit une fois, avec la phrase à dire",
             (passer(), len(messages), passer(), [(m[0], "« La branche pret/budget n'a pas été fusionnée" in m[1]) for m in messages], passer(), messages), (1, 0, 0, [(MOI, True)], 0, []))
    github["pret"] = {"refs/heads/pret/budget": "4" * 40}
    vrai_chat, s.prevenir = s.prevenir, lambda *a: messages.append(a) and False
    verifier("chat injoignable : réessayé, 3 fois au plus", (passer(), passer(), [passer() or len(messages) for _ in range(4)]), (1, 1, [1, 1, 1, 0]))
    s.prevenir, s.FUSION_MAX, github["pret"] = vrai_chat, vraie_fusion, {"refs/heads/pret/budget": "5" * 40}
    verifier("repoussée : relancée", passer(), 1)
    del github["pret"]
    verifier("fusionnée : oubliée", (passer(), json.load(open(f"{d}/fusions/neuf.json"))), (0, {}))
    vraie_attente, s.ATTENTE_MAX = s.ATTENTE_MAX, 0
    verifier("dépôt tout juste créé : rien à signaler", (passer(), messages), (0, []))
    github.update(tete="9" * 40, parents=[{"sha": "a" * 40}])
    verifier("app poussée sans PR : signalée une fois, avec la phrase à dire", (passer(), [(m[0], s.PHRASE_PRET in m[1], m[2]) for m in messages]),
             (0, [(MOI, True, "https://tableau.exemple.fr/#/projet")]))
    github["tete"] = "8" * 40
    verifier("un autre commit sans PR : pas resignalé", (passer(), messages), (0, []))
    s.ATTENTE_MAX = vraie_attente
    github.update(tete="a" * 40, pr=True)
    verifier("PR d'une autre app : ce projet n'est pas touché", passer("autre"), 0)
    verifier("première PR fusionnée : lancée au commit fusionné", (passer("neuf"), list(partis)), (1, [{"depot": "claude-murgat/neuf", "commit": "a" * 40}]))
    verifier("une seule fois par commit", (passer(), messages), (0, []))
    s.GRACE, github["echec"] = -1, True
    verifier("échec : dit une fois à qui a créé le projet, avec la liste des déploiements",
             (passer(), [(m[0], "première mise en ligne de neuf a échoué" in m[1], m[2]) for m in messages], passer(), messages),
             (0, [(MOI, True, "https://tableau.exemple.fr/#/deployer")], 0, []))
    github.update(tete="c" * 40, echec=False)
    verifier("la PR qui corrige la relance", passer(), 1)
    # Publiée : la fiche arrive au catalogue, puis etat.json dit qui la gère.
    json.dump({"nom": "neuf", "depot": "claude-murgat/neuf", "commit": "d" * 40}, open(f"{d}/catalogue/neuf.json", "w"))
    open(f"{d}/noms/neuf", "w").write("claude-murgat/neuf")
    github["conteneur"] = (f"local/neuf:{'d' * 12}", "running")
    vrai_lire, relevees = s.lire_json, []
    s.lire_json = lambda chemin: {"apps": relevees} if chemin.endswith("etat.json") else vrai_lire(chemin)
    verifier("publiée, gestionnaire pas encore relevé : attend", (passer(), messages), (0, []))
    relevees.append({"nom": "neuf", "gestionnaire": MOI, "variables": [{"nom": "CLE_API", "obligatoire": True}, {"nom": "OPTION"}], "renseignees": []})
    avant = open(f"{d}/lancements/neuf.json").read()
    s.repond, github["echec"] = lambda nom: False, True
    verifier("installée sans sa clé : dit laquelle", (passer(), ["il lui manque : CLE_API." in m[1] for m in messages]), (0, [True]))
    s.repond, github["echec"] = lambda nom: True, False
    open(f"{d}/lancements/neuf.json", "w").write(avant)
    verifier("en ligne : dit à qui a créé le projet", (passer(), [(m[0], m[1].startswith("neuf est en ligne"), m[2]) for m in messages]),
             (0, [(MOI, True, "https://tableau.exemple.fr/#/apps/neuf")]))

# projets() et relies() d'etat.py, seules (le reste du script lit le serveur).
arbre = ast.parse(open(os.path.join(RACINE, "plateforme/etat.py"), encoding="utf-8").read())
espace = {"apps": [{"nom": "publiee"}], "noms_pris": lambda: ["retiree"],
          "deployeurs": {f"claude-murgat/{n}": {"email": MOI, "projet": True} for n in ("neuf", "publiee", "retiree")} | {"claude-murgat/simple": {"email": MOI}, "claude-murgat/ancien": MOI}}
exec(compile(ast.Module([n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name in ("projets", "relies")], []), "etat.py", "exec"), espace)
verifier("etat.py : ni app publiée, ni app supprimée, ni simple « Déployer »", espace["projets"](), {"claude-murgat/neuf": MOI})
for contenu, attendu in (('{"a": 5, "b": "x"}', {"a": 5}), ("", {}), ('["x"]', {}), (None, {})):  # le tableau entier ne doit pas tomber pour ça
    espace["json"], espace["open"] = json, (lambda chemin, c=contenu: io.StringIO(c) if c is not None else open("/absent"))
    verifier(f"etat.py : dates des accès, fichier {contenu!r}", espace["relies"](), attendu)

# --- 4. Le nom d'une nouvelle app ----------------------------------------------------------------------

with tempfile.TemporaryDirectory() as d:
    os.makedirs(f"{d}/catalogue")
    json.dump({"nom": "enligne", "depot": "claude-murgat/ancien-depot"}, open(f"{d}/catalogue/enligne.json", "w"))

    def nommer(depot, contenu):
        open(f"{d}/deploy.json", "w").write(contenu)
        r = subprocess.run([sys.executable, "-I", os.path.join(RACINE, "plateforme/nom_du_depot.py"), f"{d}/deploy.json", depot], cwd=d, capture_output=True, text=True, timeout=60)
        return open(f"{d}/deploy.json").read(), bool(r.stdout)

    neuf, dit = nommer("claude-murgat/budget-tb", '{"nom": "budget", "donnees": true}')
    verifier("nouvelle app : le nom de son dépôt, et c'est dit", (json.loads(neuf), dit), ({"nom": "budget-tb", "donnees": True}, True))
    for titre, depot, contenu in (("déjà le bon nom", "claude-murgat/budget-tb", '{"nom":"budget-tb"}'), ("app publiée sous un autre nom", "claude-murgat/Ancien-depot", '{"nom":"enligne"}'),
                                  ("nom déjà au catalogue", "claude-murgat/enligne", '{"nom":"autre"}'), ("dépôt au nom impossible", "claude-murgat/Mon_App", '{"nom":"mon-app"}'),
                                  ("deploy.json illisible", "claude-murgat/budget-tb", "{pas du json")):
        verifier(f"{titre} : rien ne change", nommer(depot, contenu), (contenu, False))

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("nouveau_projet : tout est conforme")
