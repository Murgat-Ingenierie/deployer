# Contrôle des étapes « Vérifier la demande » et « Récupérer l'app » de .github/workflows/deployer.yml,
# jouées en local comme sur le runner (bash -e), avec un faux catalogue et un faux git :
# python3 -I essais/deployer_yml.py. Sortie 1 s'il y a un écart.
import json, os, re, subprocess, sys, tempfile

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

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("deployer_yml : tout est conforme")
