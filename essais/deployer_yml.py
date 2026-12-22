# Contrôle des étapes « Vérifier la demande » et « Récupérer l'app » de .github/workflows/deployer.yml,
# jouées en local comme sur le runner (bash -e), avec un faux catalogue et un faux git :
# python3 -I essais/deployer_yml.py. Aussi « Reconnaître une app du socle », le choix du chemin (app du socle
# ou non), « Dire pourquoi sur la PR » (faux gh) et « Publier » (faux git) : une app actuelle garde exactement
# son chemin. Sortie 1 s'il y a un écart.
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
#    le CLAUDE.md ; aucune IA ; le catalogue envoyé avec plusieurs essais.
noms = re.findall(r"^      - name: (.+)$", WORKFLOW, re.M)
verifier("vérification juste avant la récupération",
         noms.index("Vérifier la demande") + 1 == noms.index("Récupérer l'app") and noms.index("Vérifier la demande") == 1, True)
preparation = etape("Préparer l'app")
verifier("CLAUDE.md et nom de l'app : posés, jamais bloquants",
         [bool(re.search(rf'python3 -I plateforme/{s} .*>>"\$GITHUB_STEP_SUMMARY" \|\| true', preparation)) for s in (r"consigne_claude_md\.py", r"nom_du_depot\.py")], [True, True])
verifier("mise en ligne sans IA : ni crédit ni quota pour la bloquer", re.findall(r"(?i)anthropic|claude-code|\bclaude -p", WORKFLOW), [])
textes = {f: open(os.path.join(RACINE, f), encoding="utf-8").read() for f in ("CONSIGNE.md", "GUIDE-CLAUDE.md", "README.md", "plateforme/CLAUDE-projet.md", "plateforme/tableau/index.html")}
verifier("aucun texte ne promet encore un Claude de la plateforme",
         [f for f, t in textes.items() if re.search(r"Claude\s+du\s+déploiement|Claude\s+(la\s+|l'app\s+)?prépare|Claude\s+en\s+déclare|preparer\.sh|ANTHROPIC", t)], [])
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


# 4. App du socle : reconnue à son dossier .squelette/ (dossier, fichier ou lien) ; une app publiée comme
#    app du socle (« socle » dans sa fiche) qui l'a perdu est refusée, sinon elle sortirait des contrôles.
def reconnaitre(depot, marqueur, fiches):
    """(code, ligne SOCLE= écrite pour les étapes suivantes, résumé) de « Reconnaître une app du socle »."""
    with tempfile.TemporaryDirectory() as d:
        for sous in ("ws/catalogue", "ws/plateforme", "app"):
            os.makedirs(f"{d}/{sous}")
        shutil.copy(os.path.join(RACINE, "plateforme/fiche_socle.py"), f"{d}/ws/plateforme/")
        for fichier, contenu in fiches.items():
            open(f"{d}/ws/catalogue/{fichier}.json", "w").write(json.dumps(contenu))
        if marqueur == "dossier":
            os.makedirs(f"{d}/app/.squelette")
        elif marqueur == "fichier":
            open(f"{d}/app/.squelette", "w").close()
        elif marqueur == "lien":
            os.symlink("/nulle-part", f"{d}/app/.squelette")
        open(f"{d}/etape.sh", "w").write(etape("Reconnaître une app du socle"))
        env = {"PATH": "/usr/bin:/bin", "HOME": d, "DEPOT": depot, "APP": f"{d}/app",
               "GITHUB_STEP_SUMMARY": f"{d}/resume", "GITHUB_ENV": f"{d}/env"}
        r = subprocess.run(["bash", "--noprofile", "--norc", "-e", f"{d}/etape.sh"], cwd=f"{d}/ws", env=env,
                           capture_output=True, text=True, timeout=60)
        lu = lambda f: open(f"{d}/{f}").read() if os.path.exists(f"{d}/{f}") else ""  # noqa: E731
        return r.returncode, lu("env").strip() or None, lu("resume")


SOCLE = {"essai": {"nom": "essai", "depot": "claude-murgat/essai", "socle": True}}
for titre, args, attendu in (
        ("nouvelle app sans .squelette : chemin actuel", ("claude-murgat/nouvelle", None, {}), (0, "SOCLE=")),
        ("app actuelle (fiche sans « socle ») : chemin actuel", ("claude-murgat/factures", None, CATALOGUE), (0, "SOCLE=")),
        ("dossier .squelette : app du socle", ("claude-murgat/nouvelle", "dossier", {}), (0, "SOCLE=1")),
        ("fichier .squelette : app du socle (la porte refusera)", ("claude-murgat/nouvelle", "fichier", {}), (0, "SOCLE=1")),
        ("lien .squelette : app du socle (la porte refusera)", ("claude-murgat/nouvelle", "lien", {}), (0, "SOCLE=1")),
        ("app du socle qui garde son marqueur", ("claude-murgat/essai", "dossier", SOCLE), (0, "SOCLE=1")),
        ("app du socle qui a perdu son marqueur : refus", ("claude-murgat/essai", None, SOCLE), (1, None)),
        ("idem, autre casse : refus", ("Claude-Murgat/Essai", None, SOCLE), (1, None)),
        ("app du socle d'un autre dépôt : sans effet", ("claude-murgat/nouvelle", None, SOCLE), (0, "SOCLE="))):
    code, socle, resume = reconnaitre(*args)
    verifier(titre, (code, socle), attendu)
    if code:
        verifier(f"{titre} : raison dite", ".squelette/" in resume, True)

# 5. Chemin : préparation seulement hors socle, porte seulement pour le socle, tout le reste pour
#    toutes ; la porte n'a aucun secret ; la raison d'un échec va sur la PR.
def condition(nom):
    lignes = WORKFLOW.splitlines()
    debut = lignes.index(f"      - name: {nom}")
    suite = next((i for i in range(debut + 1, len(lignes)) if lignes[i].startswith("      - name: ")), len(lignes))
    return next((l.strip()[4:] for l in lignes[debut + 1:suite] if l.startswith("        if: ")), None), "\n".join(lignes[debut:suite])


verifier("étapes et conditions", [(n, condition(n)[0]) for n in noms], [
    ("Récupérer la plateforme", None), ("Vérifier la demande", None), ("Récupérer l'app", None),
    ("Reconnaître une app du socle", None), ("Chercher des secrets dans le code", None),
    ("Préparer l'app", "env.SOCLE != '1'"), ("Installer Python 3.13 (socle)", "env.SOCLE == '1'"),
    ("Contrôles du socle", "env.SOCLE == '1'"),
    ("Dire pourquoi sur la PR", "failure() && (steps.reconnaitre.outcome == 'failure' || steps.porte.outcome == 'failure')"),
    ("Vérification indépendante", None), ("Publier", None), ("Attendre la mise en ligne", "env.APP_URL != ''")])
porte = condition("Contrôles du socle")[1]
verifier("porte : aucun secret, script partagé, socle de ce dépôt",
         ("secrets." in porte, "env:" in porte, './controler_socle.sh porte "$RUNNER_TEMP/porte" "$DEPOT"' in porte), (False, False, True))
verifier("porte : aucun secret au niveau du job",
         re.search(r"    env:\n((?:      .*\n)+)    steps:", WORKFLOW).group(1).count("secrets."), 0)


verifier("porte : code de controler_socle.sh gardé pour dire pourquoi", ("id: porte" in porte, 'echo "code=$code" >>"$GITHUB_OUTPUT"' in porte), (True, True))


# 6. « Dire pourquoi sur la PR » (faux gh, faux jq) : la raison écrite sur la PR fusionnée dépend de la cause. Marqueur
#    .squelette/ perdu : un dev le remet. Code 1 avec rapport : l'app est à corriger. Autre code, ou rien (délai dépassé),
#    ou rapport absent : les contrôles ne sont pas allés au bout, rien à corriger dans l'app.
def dire_pourquoi(sans_marqueur, code, rapport):
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/bin")
        os.makedirs(f"{d}/tmp/app.git")
        open(f"{d}/bin/git", "w").write("#!/bin/sh\necho " + "e" * 40 + "\n")
        open(f"{d}/bin/gh", "w").write(f'#!/bin/sh\ncase "$*" in *"/pulls"*) echo 12 ;; *) cat >{d}/corps.json ;; esac\n')
        open(f"{d}/bin/jq", "w").write("#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps({'body': open(sys.argv[sys.argv.index('--rawfile') + 2]).read()}))\n")
        for nom in ("git", "gh", "jq"):
            os.chmod(f"{d}/bin/{nom}", 0o755)
        if rapport is not None:
            open(f"{d}/tmp/rapport.md", "w").write(rapport)
        env = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": d, "DEPOT": "claude-murgat/essai", "RUNNER_TEMP": f"{d}/tmp", "GH_TOKEN": "x",
               "SANS_MARQUEUR": sans_marqueur, "CODE": code, "GITHUB_STEP_SUMMARY": f"{d}/resume", "GITHUB_SERVER_URL": "https://github.com",
               "GITHUB_REPOSITORY": "Murgat-Ingenierie/deployer", "GITHUB_RUN_ID": "42"}
        r = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-c", etape("Dire pourquoi sur la PR")], env=env, capture_output=True,
                           text=True, timeout=60)
        corps = json.load(open(f"{d}/corps.json"))["body"] if os.path.exists(f"{d}/corps.json") else ""
        return r.returncode, corps


for titre, args, attendus, absents in (
        ("marqueur perdu", ("true", "", None), ["le dossier .squelette/ manque", "un dev doit remettre"], ["Corrige"]),
        ("app à corriger", ("false", "1", "- **statique** : en échec\n"), ["contrôles du socle en échec", "**statique**", "1. Corrige"], ["pas allés au bout"]),
        ("délai dépassé (aucun code)", ("false", "", None), ["pas allés au bout", "rien à y corriger", "Rien dans l'app"], ["Corrige"]),
        ("plateforme (code 3)", ("false", "3", "Les contrôles n'ont pas pu aller au bout\n"), ["pas allés au bout", "Les contrôles n'ont pas pu"], ["Corrige"]),
        ("code 1 sans rapport", ("false", "1", None), ["pas allés au bout"], ["Corrige"])):
    code, corps = dire_pourquoi(*args)
    verifier(f"dire pourquoi, {titre}", (code, corps.startswith("<!-- socle-mise-en-ligne -->"), [a for a in attendus if a not in corps],
                                         [a for a in absents if a in corps]), (0, True, [], []))


def publier(socle, fiches=None):
    """(code, appels à git, fiche écrite) de l'étape « Publier », avec un faux git (app et catalogue)."""
    with tempfile.TemporaryDirectory() as d:
        for sous in ("ws/catalogue", "ws/plateforme", "bin", "tmp/app.git", "app"):
            os.makedirs(f"{d}/{sous}")
        shutil.copy(os.path.join(RACINE, "plateforme/config.env"), f"{d}/ws/plateforme/")
        for fichier, contenu in (fiches or {}).items():
            open(f"{d}/ws/catalogue/{fichier}.json", "w").write(json.dumps(contenu))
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
verifier("app actuelle : fiche sans « socle »", sorted(fiche), sorted(["nom", "depot", "commit", "voie", "donnees", "proprietaire", "variables",
                                                                   "memoire", "base", "base_initiale", "recharger_base", "revue_avant"]))
code, git, fiche = publier("1")
verifier("app du socle : rien écrit dans son dépôt, catalogue envoyé", (code, resume_git(git), any("add -A" in l for l in git)),
         (0, (False, False, True), False))
verifier("app du socle : fiche marquée, commit contrôlé", (fiche.get("socle"), fiche.get("commit")), (True, "e" * 40))
code, git, fiche = publier("", {"essai": {"nom": "essai", "depot": "claude-murgat/essai", "socle": True}})
verifier("fiche « socle » sans le marqueur : refus à la publication", (code, resume_git(git)[1:]), (1, (False, False)))

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("deployer_yml : tout est conforme")
