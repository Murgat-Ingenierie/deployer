# Contrôle d'expert.sh (Claude expert, avant une mise en ligne) sans compte Claude, ni GitHub, ni docker : faux claude,
# faux verifier.sh et chercher_secrets.sh. Ce qui compte : une app en ordre part même sans lui, rien de ce qu'il laisse à
# moitié n'est publié, les données d'une app en ligne restent où elles sont, et Sonnet (dix fois plus cher) n'est appelé que
# si Haiku n'a pas suffi. python3 -I essais/expert.py. Sortie 1 s'il y a un écart. Pour juger ses avis, avec un vrai
# Claude : essais/lancer.sh.
import json, os, shutil, subprocess, sys, tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ecarts = []


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


# Faux claude : note son appel (modèle, arguments, consigne, fichiers trouvés), écrit ses fichiers, donne sa réponse.
FAUX_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
modele = sys.argv[sys.argv.index("--model") + 1].split("-")[1]
with open(os.environ["FAUX_APPELS"], "a") as f:
    f.write(json.dumps([modele, sys.argv[1:], sys.stdin.read(), sorted(os.listdir("."))]) + "\n")
reponse, ecrit = json.loads(os.environ["FAUX_CLAUDE"])[modele]
for nom, texte in ecrit.items():
    open(nom, "w").write(texte)
print(reponse if isinstance(reponse, str) else json.dumps(reponse))
'''
DEPLOY = {"nom": "essai", "donnees": True, "base": "mysql", "variables": []}
INTACTE = {"app.py": "a = 1\n", "deploy.json": json.dumps(DEPLOY)}
OK = {"ok": ""}  # fichier qui fait passer le faux verifier.sh


def avis(decision, raison="", changements=""):
    return {"is_error": False, "num_turns": 3, "structured_output": {"decision": decision, "raison": raison, "changements": changements}}


def jouer(haiku, sonnet=None, en_ligne=False, app=INTACTE, cle="x", npm=0):
    """expert.sh sur l'app « essai » ; haiku, sonnet : (réponse, fichiers écrits), Sonnet comme Haiku par défaut.
    Rend le code, le journal, l'app ensuite, la note pour la suite, l'explication pour le commit, les appels."""
    with tempfile.TemporaryDirectory() as d:
        p, dossier_app = f"{d}/deployer", f"{d}/apps/essai"
        for dossier in (f"{d}/bin", dossier_app, f"{p}/catalogue"):
            os.makedirs(dossier)
        for f in ("expert.sh", "EXPERT.md", "CONSIGNE.md", "GUIDE-CLAUDE.md", "README.md", "parefeu-exceptions"):
            shutil.copy(os.path.join(RACINE, f), f"{p}/{f}")
        for chemin, texte in ((f"{d}/bin/claude", FAUX_CLAUDE), (f"{d}/bin/npm", f"#!/bin/sh\nexit {npm}\n"),
                              (f"{p}/verifier.sh", '#!/bin/sh\n[ -e "$1/ok" ] || { echo "ECHEC : /healthz muet"; exit 1; }\n'),
                              (f"{p}/chercher_secrets.sh", '#!/bin/sh\n! grep -rq SECRET "$1" || { echo "::error::Secret écrit dans le code"; exit 1; }\n')):
            open(chemin, "w").write(texte)
            os.chmod(chemin, 0o755)
        nom = "essai" if en_ligne else "essai-2"
        json.dump({**DEPLOY, "depot": f"claude-murgat/{nom}"}, open(f"{p}/catalogue/{nom}.json", "w"), indent=2)
        for f, texte in app.items():
            open(f"{dossier_app}/{f}", "w").write(texte)
        env = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": d, "TMPDIR": d, "RUNNER_TEMP": d, "GITHUB_ENV": f"{d}/env", "GITHUB_ACTIONS": "true", "ANTHROPIC_API_KEY": cle,
               "FAUX_APPELS": f"{d}/appels", "FAUX_CLAUDE": json.dumps({"haiku": haiku, "sonnet": sonnet or haiku})}
        r = subprocess.run([f"{p}/expert.sh", dossier_app, "Claude-Murgat/essai"], env=env, capture_output=True, text=True, timeout=60)
        lu = lambda f: open(f"{d}/{f}").read() if os.path.exists(f"{d}/{f}") else ""  # noqa: E731
        return (r.returncode, r.stdout, {f: open(f"{dossier_app}/{f}").read() for f in sorted(os.listdir(dossier_app))}, lu("env"), lu("changements.txt"),
                [json.loads(l) for l in lu("appels").splitlines()])


# 1. Quand il est appelé : nouvelle app toujours ; app en ligne (dépôt reconnu, casse ignorée) seulement si elle ne passe pas.
#    Sonnet seulement si Haiku bloque, ne répond pas ou ne la fait pas passer ; il repart de l'app telle qu'envoyée.
PRETE, PASSE, BLOQUE, MUET = (avis("deployable"), OK), {**INTACTE, **OK}, (avis("bloque", "x"), {}), ("", {})
for titre, args, options, modeles in (
        ("nouvelle app en ordre", [PRETE], {"app": PASSE}, ["haiku"]), ("nouvelle app, corrigée par Haiku", [PRETE], {}, ["haiku"]),
        ("mise à jour en ordre", [PRETE], {"en_ligne": True, "app": PASSE}, []), ("mise à jour en échec", [PRETE], {"en_ligne": True}, ["haiku"]),
        ("Haiku la croit prête, à tort", [(avis("deployable"), {"x": ""}), PRETE], {}, ["haiku", "sonnet"]),
        ("Haiku la bloque, à tort", [BLOQUE, PRETE], {}, ["haiku", "sonnet"]), ("Haiku ne répond pas", [MUET, PRETE], {}, ["haiku", "sonnet"])):
    code, _, app, note, _, appels = jouer(*args, **options)
    verifier(titre, (code, app, note, [a[0] for a in appels], {tuple(a[3]) for a in appels} <= {tuple(sorted(options.get("app", INTACTE)))}), (0, PASSE, "", modeles, True))
    for _, _, consigne, _ in appels:
        verifier(f"{titre} : consigne", ("{{" in consigne, "déjà en ligne\n" in consigne, "/healthz muet" in consigne, "# Consigne : préparer une app" in consigne),
                 (False, options.get("en_ligne", False), options.get("en_ligne", False), True))
args = " ".join(appels[-1][1])
verifier("enfermé : ses outils, verifier.sh seulement, aucun réglage du dépôt, une dépense limitée",
         [x for x in ("--restricted", "--setting-sources  --strict-mcp-config", "--permission-prompts none", "--tools Bash,Read,Edit,Write --", "/deployer/verifier.sh *) --", "--max-budget-usd 1 ") if x not in args], [])

# 2. Ses corrections remplacent l'app, avec l'explication du modèle retenu pour le commit ; un secret arrête tout.
code, _, app, _, changements, _ = jouer((avis("deployable", "", "Essai de Haiku."), {"Dockerfile": "FROM x\n"}), (avis("deployable", "", "Ajoute ok."), OK))
verifier("corrigée par Sonnet", (code, app, changements), (0, PASSE, "Ajoute ok.\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n"))
verifier("un secret dans ce qu'il écrit", jouer((avis("deployable"), {**OK, "x": "SECRET"}))[0], 1)

# 3. Bloquée par les deux : la raison sur une seule ligne, sans commande glissée dans le journal ; rien de leurs essais n'est gardé.
code, journal, app, _, changements, _ = jouer(BLOQUE, (avis("bloque", "app.py ligne 1 :\n::set-env::x à 100 %", "essai"), {"app.py": "b"}), app=PASSE)
verifier("bloquée", (code, [l for l in journal.splitlines() if "::" in l], app, changements), (1, ["::error::app.py ligne 1 : ::set-env::x à 100 %25"], PASSE, ""))

# 4. Sans lui : on continue avec l'app telle qu'envoyée, sans l'explication d'un essai jeté, et la suite dit pourquoi il manquait.
MOITIE, CREDIT = {"app.py": "à moitié"}, {"is_error": True, "result": "Credit balance is too low"}
for titre, args, options, raison in (
        ("crédit épuisé", [(CREDIT, MOITIE)], {}, "Credit balance is too low"), ("crédit épuisé après Haiku", [(avis("deployable", "", "x"), MOITIE), (CREDIT, {})], {}, "Credit balance is too low"),
        ("budget atteint", [({"is_error": True, "errors": ["Reached maximum budget ($1)"]}, MOITIE)], {}, "maximum budget"), ("aucune réponse", [("", MOITIE)], {}, "pas de réponse"),
        ("avis suivi d'une erreur", [({**avis("bloque", "x"), "is_error": True, "result": "coupé"}, MOITIE)], {}, "coupé"), ("réponse coupée", [('{"is_er', MOITIE)], {}, "pas de réponse"),
        ("sans avis", [({"is_error": False, "result": "ok"}, MOITIE)], {}, "avis incomplet"),
        ("avis d'une autre forme", [({"is_error": False, "structured_output": ["ok"]}, MOITIE)], {}, "réponse illisible"), ("bloquée sans raison", [(avis("bloque"), MOITIE)], {}, "avis incomplet"),
        ("sans clé", [BLOQUE], {"cle": ""}, "ANTHROPIC_API_KEY manque"), ("installation en échec", [BLOQUE], {"npm": 1}, "installation")):
    code, journal, app, note, changements, _ = jouer(*args, **options)
    verifier(titre, (code, app, changements, journal.count("::warning::"), note.startswith("EXPERT_ABSENT=") and raison in note, note.count("\n")), (0, INTACTE, "", 1, True, 1))

# 5. App en ligne : ce qui désigne ses données reste celui de la personne ou de la version en service.
for titre, change, garde in (("autre base", {"base": "postgres"}, False), ("base rechargée", {"recharger_base": "2026"}, False), ("sans /data", {"donnees": False}, False),
                             ("autre nom", {"nom": "x"}, False), ("mémoire", {"memoire": 1024}, True)):
    _, _, app, note, changements, _ = jouer((avis("deployable", "", "x"), {**OK, "deploy.json": json.dumps({**DEPLOY, **change})}), en_ligne=True)
    verifier(f"en ligne, {titre}", (app != INTACTE, changements != "", "elle est écartée" in note), (garde, garde, not garde))
code, _, app, _, _, _ = jouer((avis("deployable"), {**OK, "deploy.json": json.dumps(DEPLOY)}), en_ligne=True, app={**INTACTE, "deploy.json": "{pas du json"})
verifier("en ligne, deploy.json illisible réparé d'après sa fiche", (code, app), (0, PASSE))

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("expert : tout est conforme")
