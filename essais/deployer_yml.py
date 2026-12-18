# Contrôle des étapes « Vérifier la demande » et « Récupérer l'app » de .github/workflows/deployer.yml,
# jouées en local comme sur le runner (bash -e), avec un faux catalogue et un faux git :
# python3 -I essais/deployer_yml.py. Aussi « Reconnaître une app du socle », le choix du chemin (app du socle
# ou non) et « Publier » (faux git) : une app actuelle garde exactement son chemin. Sortie 1 s'il y a un écart.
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
#    le CLAUDE.md juste après Claude ; le catalogue envoyé avec plusieurs essais.
noms = re.findall(r"^      - name: (.+)$", WORKFLOW, re.M)
verifier("vérification juste avant la récupération",
         noms.index("Vérifier la demande") + 1 == noms.index("Récupérer l'app") and noms.index("Vérifier la demande") == 1, True)
claude = etape("Claude prépare l'app")
verifier("CLAUDE.md : ligne posée après la préparation, jamais bloquante",
         bool(re.search(r'\./preparer\.sh .*\n(?:.*\n)*?\s*python3 -I plateforme/consigne_claude_md\.py "\$APP/CLAUDE\.md" CONSIGNE\.md'
                        r' >>"\$GITHUB_STEP_SUMMARY" \|\| true', claude)), True)
verifier("catalogue : envoi réessayé", bool(re.search(r"for essai in 1 2 3; do\n\s*git .*pull -q --rebase origin main &&\n\s*git .*push -q origin HEAD && break",
                                                       WORKFLOW)), True)


# 4. App du socle : reconnue à son dossier .squelette/ (dossier, fichier ou lien) ; une app publiée comme
#    app du socle (« socle » dans sa fiche) qui l'a perdu est refusée, sinon elle sortirait des contrôles.
def reconnaitre(depot, marqueur, fiches):
    """(code, ligne SOCLE= écrite pour les étapes suivantes, résumé) de « Reconnaître une app du socle »."""
    with tempfile.TemporaryDirectory() as d:
        for sous in ("ws/catalogue", "app"):
            os.makedirs(f"{d}/{sous}")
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

# 5. Chemin : préparation par Claude seulement hors socle, porte seulement pour le socle, tout le reste pour
#    toutes ; la porte n'a aucun secret ; la raison d'un échec va sur la PR.
def condition(nom):
    lignes = WORKFLOW.splitlines()
    debut = lignes.index(f"      - name: {nom}")
    suite = next((i for i in range(debut + 1, len(lignes)) if lignes[i].startswith("      - name: ")), len(lignes))
    return next((l.strip()[4:] for l in lignes[debut + 1:suite] if l.startswith("        if: ")), None), "\n".join(lignes[debut:suite])


verifier("étapes et conditions", [(n, condition(n)[0]) for n in noms], [
    ("Récupérer la plateforme", None), ("Vérifier la demande", None), ("Récupérer l'app", None),
    ("Reconnaître une app du socle", None), ("Chercher des secrets dans le code", None),
    ("Claude prépare l'app", "env.SOCLE != '1'"), ("Installer Python 3.13 (socle)", "env.SOCLE == '1'"),
    ("Contrôles du socle", "env.SOCLE == '1'"), ("Dire pourquoi sur la PR", "failure() && steps.porte.outcome == 'failure'"),
    ("Vérification indépendante", None), ("Publier", None), ("Attendre la mise en ligne", "env.APP_URL != ''")])
porte = condition("Contrôles du socle")[1]
verifier("porte : aucun secret, script partagé, socle de ce dépôt",
         ("secrets." in porte, "env:" in porte, './controler_socle.sh porte "$RUNNER_TEMP/porte" "$DEPOT"' in porte), (False, False, True))
verifier("porte : aucun secret au niveau du job",
         re.search(r"    env:\n((?:      .*\n)+)    steps:", WORKFLOW).group(1).count("secrets."), 0)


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
