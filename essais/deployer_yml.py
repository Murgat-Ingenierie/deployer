# Contrôle des étapes « Vérifier la demande » et « Récupérer l'app » de .github/workflows/deployer.yml,
# jouées en local comme sur le runner (bash -e), avec un faux catalogue et un faux git :
# python3 -I essais/deployer_yml.py. Aussi « Reconnaître une app du socle » (faux gh), le choix du chemin (app du socle
# ou non) et « Publier » (faux git) : une app actuelle garde exactement son chemin. Le workflow joué en entier :
# essais/controler_socle.py. Sortie 1 s'il y a un écart.
import json, os, re, shutil, subprocess, sys, tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = open(os.path.join(RACINE, ".github/workflows/deployer.yml"), encoding="utf-8").read()
ecarts = []


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


def etape(nom):
    """Script « run: | » d'une étape, retrait commun ôté (comme GitHub)."""
    lignes = WORKFLOW.splitlines()
    debut = next(i for i, l in enumerate(lignes) if l.strip() == f"- name: {nom}")
    run = next(i for i in range(debut, len(lignes)) if lignes[i].strip() == "run: |")
    retrait = len(lignes[run + 1]) - len(lignes[run + 1].lstrip())
    corps = []
    for l in lignes[run + 1:]:
        if l.strip() and len(l) - len(l.lstrip()) < retrait:
            break
        corps.append(l[retrait:])
    return "\n".join(corps) + "\n"


def jouer(nom, depot, attendu, fiches):
    """(code de sortie, git appelé, résumé) de l'étape, lancée dans un faux espace de travail."""
    with tempfile.TemporaryDirectory() as d:
        for sous in ("ws/catalogue", "bin", "tmp"):
            os.makedirs(f"{d}/{sous}")
        for fichier, contenu in fiches.items():
            open(f"{d}/ws/catalogue/{fichier}.json", "w").write(contenu if isinstance(contenu, str) else json.dumps(contenu))
        # Faux git : « clone » crée un dépôt vide dont HEAD est 'c' * 40 ; le reste est noté.
        open(f"{d}/bin/git", "w").write(
            f'#!/bin/sh\necho "$@" >>{d}/git.log\n'
            'for a; do last=$a; done\n'
            'case " $* " in *" clone "*) mkdir -p "$last/.git"; exit 0 ;; *" rev-parse "*) echo ' + "c" * 40 + '; exit 0 ;; esac\n'
            'exit 1\n')
        os.chmod(f"{d}/bin/git", 0o755)
        open(f"{d}/etape.sh", "w").write(etape(nom))
        env = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": d, "DEPOT": depot, "ATTENDU": attendu, "JETON": "x",
               "GITHUB_STEP_SUMMARY": f"{d}/resume", "GITHUB_ENV": f"{d}/env", "RUNNER_TEMP": f"{d}/tmp"}
        r = subprocess.run(["bash", "--noprofile", "--norc", "-e", f"{d}/etape.sh"], cwd=f"{d}/ws", env=env,
                           capture_output=True, text=True, timeout=60)
        resume = open(f"{d}/resume").read() if os.path.exists(f"{d}/resume") else ""
        return r.returncode, os.path.exists(f"{d}/git.log"), resume


# 1. Lancé à la main sans commit, le workflow ne remet pas en ligne une app déjà publiée (sa mise à
#    jour passe par la règle « prête ») ; une nouvelle app, ou un commit donné, passent.
CATALOGUE = {"factures": {"nom": "factures", "depot": "claude-murgat/factures"}, "casse": "{pas du json", "liste": [1, 2]}
for titre, args, attendu in (
        ("app publiée, sans commit : refus", ("claude-murgat/factures", "", CATALOGUE), (1, True)),
        ("app publiée, autre casse : refus", ("Claude-Murgat/Factures", "", CATALOGUE), (1, True)),
        ("app publiée, avec commit : passe", ("claude-murgat/factures", "a" * 40, CATALOGUE), (0, False)),
        ("nouvelle app : passe", ("claude-murgat/nouvelle", "", CATALOGUE), (0, False)),
        ("catalogue vide : passe", ("claude-murgat/factures", "", {}), (0, False))):
    code, git, resume = jouer("Vérifier la demande", *args)
    verifier(titre, (code, "déjà au catalogue" in resume), attendu)
    verifier(f"{titre} : git jamais appelé", git, False)

# 2. « Commit attendu » invalide : refus dit dans le résumé ; commit qui n'est plus le dernier : refus.
code, _, resume = jouer("Récupérer l'app", "claude-murgat/factures", "abc123", {})
verifier("commit attendu invalide", (code, "40 caractères" in resume), (1, True))
code, _, resume = jouer("Récupérer l'app", "claude-murgat/factures", "a" * 40, {})
verifier("commit attendu dépassé", (code, "version plus récente" in resume), (1, True))
code, _, resume = jouer("Récupérer l'app", "claude-murgat/factures", "c" * 40, {})
verifier("commit attendu : le dernier passe", (code, resume), (0, ""))

# 3. Ordre des étapes : la vérification avant toute récupération ; la ligne « Mise à jour » posée dans
#    le CLAUDE.md ; la clé de Claude dans sa seule étape ; le catalogue envoyé avec plusieurs essais.
noms = re.findall(r"^      - name: (.+)$", WORKFLOW, re.M)
verifier("vérification juste avant la récupération",
         noms.index("Vérifier la demande") + 1 == noms.index("Récupérer l'app") and noms.index("Vérifier la demande") == 1, True)
preparation = etape("Préparer l'app")
verifier("CLAUDE.md et nom de l'app : posés, jamais bloquants",
         [bool(re.search(rf'python3 -I plateforme/{s} .*>>"\$GITHUB_STEP_SUMMARY" \|\| true', preparation)) for s in (r"consigne_claude_md\.py", r"nom_du_depot\.py")], [True, True])
verifier("Claude expert : une étape, avant la vérification qui tranche (essais/expert.py : elle ne bloque jamais faute de crédit)",
         (WORKFLOW.count("ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}\n        run: ./expert.sh \"$APP\" \"$DEPOT\"\n"), WORKFLOW.count("secrets.ANTHROPIC_API_KEY"),
          noms.index("Vérification indépendante") > noms.index("Préparer l'app") > noms.index("Claude examine l'app")), (1, 1, True))
textes = {f: open(os.path.join(RACINE, f), encoding="utf-8").read() for f in ("CONSIGNE.md", "GUIDE-CLAUDE.md", "README.md", "plateforme/CLAUDE-projet.md", "plateforme/tableau/index.html")}
verifier("aucun texte ne parle encore de l'ancienne préparation par Claude",
         [f for f, t in textes.items() if re.search(r"Claude\s+du\s+déploiement|Claude\s+(la\s+|l'app\s+)?prépare|Claude\s+en\s+déclare|preparer\.sh", t)], [])
tableau, page = (open(os.path.join(RACINE, "plateforme/tableau", f), encoding="utf-8").read() for f in ("tableau.py", "index.html"))
suivies = re.findall(r'"([^"]+)"', re.search(r"^ETAPES = \[(.*?)\]", tableau, re.M | re.S).group(1))
verifier("étapes suivies par le tableau : celles du workflow", [e for e in suivies if e not in noms or not re.search(rf'''\[["']{re.escape(e)}["'],''', page)], [])
with tempfile.TemporaryDirectory() as d:
    for fichiers, attendu in (((), "Dockerfile et deploy.json."), (("Dockerfile",), "deploy.json.")):
        for f in fichiers:
            open(os.path.join(d, f), "w").close()
        r = subprocess.run(["bash", os.path.join(RACINE, "verifier.sh"), d], capture_output=True, text=True)
        verifier(f"fichiers d'installation absents ({attendu}) : lesquels, et où lire comment les écrire", (r.returncode, f": {attendu}" in r.stdout, "/CONSIGNE.md" in r.stdout), (1, True, True))
    # deploy.json mal formé : dit en clair ; réglage oublié : signalé, sans arrêter (faux docker : la suite échoue).
    with open(os.path.join(d, "docker"), "w") as f:
        f.write("#!/bin/sh\nexit 1\n")
    os.chmod(os.path.join(d, "docker"), 0o755)
    with open(os.path.join(d, ".env.example"), "w") as f:
        f.write("# clé\nCLE_API=\nPORT=\nDB_HOST=\n#INUTILE=\n")
    for titre, variables, attendu in (("liste de noms", ["CLE_API"], ("liste d'objets", False)), ("réglage oublié", [], ("la construction de l'image échoue", True)),
                                      ("réglage déclaré", [{"nom": "CLE_API"}], ("la construction de l'image échoue", False))):
        with open(os.path.join(d, "deploy.json"), "w") as f:
            json.dump({"nom": "essai", "donnees": False, "donnees_personnelles": False, "variables": variables, "sorties_reseau": []}, f)
        r = subprocess.run(["bash", os.path.join(RACINE, "verifier.sh"), d], capture_output=True, text=True, env={**os.environ, "PATH": f"{d}:{os.environ['PATH']}", "GITHUB_ACTIONS": "true"})
        verifier(f"deploy.json, {titre}", (attendu[0] in r.stdout + r.stderr, "Traceback" in r.stderr, "::warning::Réglages impossibles à renseigner dans le tableau : CLE_API." in r.stderr), (True, False, attendu[1]))
verifier("catalogue : envoi réessayé", bool(re.search(r"for essai in 1 2 3; do\n\s*git .*pull -q --rebase origin main &&\n\s*git .*push -q origin HEAD && break",
                                                       WORKFLOW)), True)


# 4. App du socle : reconnue à la description exacte de son dépôt. Illisible : 3 essais, puis arrêt.
def reconnaitre(description, echecs=0):
    """(code, lignes écrites pour les étapes suivantes, raison dite, lectures) de « Reconnaître une app du socle »."""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/bin")
        open(f"{d}/bin/sleep", "w").write("#!/bin/sh\n")
        open(f"{d}/bin/gh", "w").write(f'#!/bin/sh\necho "$@" >>{d}/lectures\n[ "$(wc -l <{d}/lectures)" -gt {echecs} ] || {{ echo "{{}}"; exit 1; }}\ncat {d}/description\n')
        for nom in ("sleep", "gh"):
            os.chmod(f"{d}/bin/{nom}", 0o755)
        open(f"{d}/description", "w").write(description + "\n")
        env = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": d, "DEPOT": "claude-murgat/essai", "GH_TOKEN": "x", "GITHUB_STEP_SUMMARY": f"{d}/resume", "GITHUB_ENV": f"{d}/env"}
        r = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-c", etape("Reconnaître une app du socle")], env=env, capture_output=True, text=True, timeout=60)
        lu = lambda f: open(f"{d}/{f}").read() if os.path.exists(f"{d}/{f}") else ""  # noqa: E731
        return r.returncode, lu("env"), "illisible" in lu("resume"), len(lu("lectures").splitlines())


SOCLE = "Projet créé depuis le tableau de bord (socle)"
for titre, args, attendu in (
        ("app du socle", (SOCLE,), (0, "SOCLE=1\n", False, 1)),
        ("projet sans socle : chemin actuel", ("Projet créé depuis le tableau de bord",), (0, "", False, 1)),
        ("sans description : chemin actuel", ("",), (0, "", False, 1)),
        ("description qui la cite seulement : chemin actuel", (f"Copie de : {SOCLE}",), (0, "", False, 1)),
        ("lue au troisième essai", (SOCLE, 2), (0, "SOCLE=1\n", False, 3)),
        ("illisible : arrêt, jamais « pas du socle »", (SOCLE, 3), (1, "", True, 3))):
    verifier(titre, reconnaitre(*args), attendu)

# 5. Chemin : préparation seulement hors socle, porte et rapport seulement pour le socle, tout le reste pour
#    toutes ; la porte n'a aucun secret.
def condition(nom):
    lignes = WORKFLOW.splitlines()
    debut = lignes.index(f"      - name: {nom}")
    suite = next((i for i in range(debut + 1, len(lignes)) if lignes[i].startswith("      - name: ")), len(lignes))
    return next((l.strip()[4:] for l in lignes[debut + 1:suite] if l.startswith("        if: ")), None), "\n".join(lignes[debut:suite])


verifier("étapes et conditions", [(n, condition(n)[0]) for n in noms], [
    ("Récupérer la plateforme", None), ("Vérifier la demande", None), ("Récupérer l'app", None),
    ("Reconnaître une app du socle", None), ("Chercher des secrets dans le code", None),
    ("Claude examine l'app", "env.SOCLE != '1'"), ("Préparer l'app", "env.SOCLE != '1'"), ("Installer Python 3.13 (socle)", "env.SOCLE == '1'"),
    ("Contrôles du socle", "env.SOCLE == '1'"),
    ("Vérification indépendante", None), ("Publier", None),
    ("Attendre la mise en ligne", "env.APP_URL != ''"), ("Écrire le rapport", "always() && env.SOCLE == '1'")])
porte = condition("Contrôles du socle")[1]
verifier("porte : aucun secret, script partagé, socle de ce dépôt",
         ("secrets." in porte, "env:" in porte, './controler_socle.sh "$porte" "$DEPOT"' in porte), (False, False, True))
verifier("porte : aucun secret au niveau du job",
         re.search(r"    env:\n((?:      .*\n)+)    steps:", WORKFLOW).group(1).count("secrets."), 0)


# 6. « Publier » : une app actuelle est préparée, une app du socle part telle quelle.
def publier(socle):
    """(code, appels à git, fiche écrite) de l'étape « Publier », avec un faux git (app et catalogue)."""
    with tempfile.TemporaryDirectory() as d:
        for sous in ("ws/catalogue", "ws/plateforme", "bin", "tmp/app.git", "app"):
            os.makedirs(f"{d}/{sous}")
        shutil.copy(os.path.join(RACINE, "plateforme/config.env"), f"{d}/ws/plateforme/")
        open(f"{d}/app/deploy.json", "w").write(json.dumps({"nom": "essai", "donnees": False, "variables": [], "base": None}))
        open(f"{d}/bin/git", "w").write(
            f'#!/bin/sh\necho "$@" >>{d}/git.log\n'
            'case " $* " in *" rev-parse "*) echo ' + "e" * 40 + '; exit 0 ;; *" diff --cached --quiet "*) exit 1 ;; esac\nexit 0\n')
        os.chmod(f"{d}/bin/git", 0o755)
        open(f"{d}/etape.sh", "w").write(etape("Publier"))
        env = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": d, "DEPOT": "claude-murgat/essai", "APP": f"{d}/app", "SOCLE": socle,
               "RUNNER_TEMP": f"{d}/tmp", "JETON_APP": "x", "JETON_DEPLOYER": "y", "GITHUB_ACTOR": "moi",
               "GITHUB_STEP_SUMMARY": f"{d}/resume", "GITHUB_ENV": f"{d}/env"}
        r = subprocess.run(["bash", "--noprofile", "--norc", "-e", f"{d}/etape.sh"], cwd=f"{d}/ws", env=env,
                           capture_output=True, text=True, timeout=60)
        git = open(f"{d}/git.log").read().splitlines() if os.path.exists(f"{d}/git.log") else []
        fiche = json.load(open(f"{d}/ws/catalogue/essai.json")) if os.path.exists(f"{d}/ws/catalogue/essai.json") else None
        return r.returncode, git, fiche


def resume_git(git):  # (préparation enregistrée dans l'app, envoi vers l'app, envoi du catalogue)
    return (any("Préparation pour la plateforme" in l for l in git),
            any("--git-dir=" in l and " push " in l for l in git),
            any("--git-dir=" not in l and " push -q origin HEAD" in l for l in git))


code, git, fiche = publier("")
verifier("app actuelle : préparation enregistrée et envoyée, puis catalogue", (code, resume_git(git)), (0, (True, True, True)))
verifier("app actuelle : fiche", sorted(fiche), sorted(["nom", "depot", "commit", "voie", "donnees", "proprietaire", "variables",
                                                        "memoire", "base", "base_initiale", "recharger_base", "revue_avant"]))
cles = sorted(fiche)
code, git, fiche = publier("1")
verifier("app du socle : rien écrit dans son dépôt, catalogue envoyé", (code, resume_git(git), any("add -A" in l for l in git)),
         (0, (False, False, True), False))
verifier("app du socle : même fiche, commit contrôlé", (sorted(fiche), fiche["commit"]), (cles, "e" * 40))

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("deployer_yml : tout est conforme")
