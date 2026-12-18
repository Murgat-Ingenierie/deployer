# Contrôle des apps faites avec le socle, sans GitHub, sans docker ni réseau : python3 -I essais/controler_socle.py.
# 1. controler_socle.sh joué avec un faux socle (cadrage.py et controler.sh qui répondent ce qu'on leur
#    dit) : ordre des étapes, verdict, rapport (texte de l'app seulement dans des blocs de code, taille
#    bornée), commandes de workflow suspendues, refus d'une amorce à la mise en ligne.
# 2. .github/workflows/controler.yml : l'étape « Récupérer l'app à ce commit » jouée avec un faux git ;
#    aucun secret dans le job qui contrôle, aucun ${{ }} dans un script, actions épinglées.
# 3. APP_URL de verifier.sh : l'hôte commence par le nom de l'app (règle du socle, reglages.py). Avec
#    SOCLE_PYTHON_ESSAIS=<interpréteur qui a les dépendances du socle>, aussi par socle.reglages lui-même.
# Sortie 1 s'il y a un écart.
import json, os, re, shutil, subprocess, sys, tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ecarts = []


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


# --- 1. controler_socle.sh avec un faux socle ---------------------------------------------------------

FAUX_CADRAGE = r'''import json, os, sys
scenario = json.load(open(os.environ["FAUX_SCENARIO"]))["porte"]
open(os.environ["FAUX_APPELS"], "a").write(json.dumps({"etape": "porte", "args": sys.argv[1:]}) + "\n")
print(scenario["sortie"])
sys.exit(scenario["code"])
'''
FAUX_CONTROLER = r'''#!/usr/bin/env bash
python3 -I - "$@" <<'PY'
import json, os, sys
etape = sys.argv[1]
scenario = json.load(open(os.environ["FAUX_SCENARIO"])).get(etape, {"code": 0, "sortie": ""})
open(os.environ["FAUX_APPELS"], "a").write(json.dumps({"etape": etape, "args": sys.argv[2:], "format": os.environ.get("SOCLE_FORMAT"),
                                                       "depot": os.environ.get("SOCLE_DEPOT")}) + "\n")
print(scenario["sortie"])
sys.exit(scenario["code"])
PY
'''
VERT = {"porte": {"code": 0, "sortie": "stack=python\nversion=0.1.0\nnom=essai"}}


def jouer(scenario, mode="pr", depot="claude-murgat/essai", github=False, app=True):
    """(code, sortie, rapport, étapes appelées) de controler_socle.sh sur une fausse app."""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/racine/socle/outillage")
        shutil.copy(os.path.join(RACINE, "controler_socle.sh"), f"{d}/racine/")
        open(f"{d}/racine/socle/VERSION", "w").write("0.1.0\n")
        open(f"{d}/racine/socle/outillage/cadrage.py", "w").write(FAUX_CADRAGE)
        open(f"{d}/racine/socle/outillage/controler.sh", "w").write(FAUX_CONTROLER)
        os.makedirs(f"{d}/app/.squelette")
        open(f"{d}/scenario.json", "w").write(json.dumps({**VERT, **scenario}))
        os.makedirs(f"{d}/tmp")
        env = {"PATH": "/usr/bin:/bin", "HOME": d, "TMPDIR": f"{d}/tmp", "FAUX_SCENARIO": f"{d}/scenario.json",
               "FAUX_APPELS": f"{d}/appels", **({"GITHUB_ACTIONS": "true"} if github else {})}
        r = subprocess.run(["bash", f"{d}/racine/controler_socle.sh", mode, f"{d}/app" if app else f"{d}/absente", depot,
                            f"{d}/rapport.md"], env=env, capture_output=True, text=True, timeout=60)
        rapport = open(f"{d}/rapport.md").read() if os.path.exists(f"{d}/rapport.md") else None
        appels = [json.loads(l) for l in open(f"{d}/appels")] if os.path.exists(f"{d}/appels") else []
        verifier(f"{mode} : dossier de travail effacé", os.listdir(f"{d}/tmp"), [])
        return r.returncode, r.stdout, rapport, appels


def hors_blocs(texte):  # lignes du Markdown hors des blocs de code (barrière de 3 accents graves ou plus)
    dehors, barriere = [], None
    for ligne in texte.splitlines():
        m = re.match(r"(`{3,})", ligne)
        if barriere is None and m:
            barriere = m.group(1)
        elif barriere is not None and ligne.strip() == barriere:
            barriere = None
        elif barriere is None:
            dehors.append(ligne)
    return dehors


# 1a. Tout est vert : les cinq étapes dans l'ordre, en texte, avec le dépôt ; « OK » en dernière ligne.
code, sortie, rapport, appels = jouer({})
verifier("vert : code", code, 0)
verifier("vert : étapes dans l'ordre", [a["etape"] for a in appels], ["porte", "cadrage", "statique", "tests", "execution"])
verifier("vert : dernière ligne", sortie.strip().splitlines()[-1], "OK")
verifier("vert : rapport", (rapport or "").startswith("Tous les contrôles du socle sont passés"), True)
verifier("vert : format texte et dépôt", {(a.get("format"), a.get("depot")) for a in appels[1:]}, {("texte", "claude-murgat/essai")})
verifier("vert : cadrage --porte --deploy du socle de ce dépôt",
         (appels[0]["args"][4:], appels[0]["args"][0] == "--socle", appels[0]["args"][1].endswith("/racine/socle")),
         (["--porte", "--deploy", "--format", "texte"], True, True))

# 1b. Porte refusée (cadrage.py --porte) : rien d'autre ne tourne, le constat est dans le rapport.
code, sortie, rapport, appels = jouer({"porte": {"code": 1, "sortie": ".github/workflows/controles.yml:1: C05 [bloquant] "
                                                  "Le fichier diffère. — Pour la personne : Un dev le remet en état."}})
verifier("porte rouge : code et étapes", (code, [a["etape"] for a in appels]), (1, ["porte"]))
verifier("porte rouge : raison", sortie.strip().splitlines()[-1], "ECHEC : contrôles du socle en échec : cadrage pour la mise en ligne")
verifier("porte rouge : constat cité", ("C05" in rapport, "Pour la personne : Un dev le remet en état." in rapport), (True, True))

# 1c. Statique rouge : ni tests ni exécution ; la sortie de l'outil en échec est citée, celle des autres non.
statique = "\n".join(["=== ruff check ===", "app/x.py:3:1: F401 `os` imported but unused", "=== djlint --lint ===", "tout va bien",
                      "ÉCHEC Étape statique : en échec : ruff check"])
code, sortie, rapport, appels = jouer({"statique": {"code": 1, "sortie": statique}})
verifier("statique rouge : étapes", [a["etape"] for a in appels], ["porte", "cadrage", "statique"])
verifier("statique rouge : raison", sortie.strip().splitlines()[-1], "ECHEC : contrôles du socle en échec : contrôles statiques (ruff check)")
verifier("statique rouge : sortie de ruff citée, pas celle de djlint", ("F401" in rapport, "tout va bien" in rapport), (True, False))

# 1d. Tests rouges : l'exécution tourne quand même (comme les deux jobs de la CI du socle).
code, sortie, rapport, appels = jouer({"tests": {"code": 1, "sortie": "=== mypy ===\nerreur\nÉCHEC Étape tests : en échec : mypy"}})
verifier("tests rouges : exécution lancée", (code, [a["etape"] for a in appels][-1]), (1, "execution"))
verifier("tests rouges : raison", sortie.strip().splitlines()[-1], "ECHEC : contrôles du socle en échec : tests (mypy)")

# 1e. Amorce : refusée à la mise en ligne (rien à publier), contrôlée sur une PR.
amorce = {"porte": {"code": 0, "sortie": "stack=amorce\nversion=0.1.0"}}
code, sortie, rapport, appels = jouer(amorce, mode="porte")
verifier("amorce à la mise en ligne : refus", (code, [a["etape"] for a in appels], "amorce" in rapport), (1, ["porte"], True))
code, _, _, appels = jouer(amorce, mode="pr")
verifier("amorce sur une PR : contrôlée", (code, len(appels)), (0, 5))

# 1f. Texte de l'app : seulement dans des blocs de code ; commandes de workflow suspendues sous GitHub.
piege = "<img src=x onerror=alert(1)> @quelquun [lien](https://exemple.invalid) ```` fin"
statique = "\n".join([f"app/pages/a.py:2: S11 [bloquant] {piege} — Pour la personne : {piege}", "=== ruff check ===", "::warning::pirate",
                      piege, "ÉCHEC Étape statique : en échec : ruff check"])
code, sortie, rapport, appels = jouer({"statique": {"code": 1, "sortie": statique}}, github=True)
verifier("injection : rien de l'app hors des blocs de code",
         [l for l in hors_blocs(rapport) if any(m in l for m in ("<img", "@quelquun", "](https", "pirate"))], [])
verifier("injection : texte bien cité", rapport.count("onerror") >= 2, True)
lignes = sortie.splitlines()
pirate = lignes.index("::warning::pirate")
arret = max(i for i, l in enumerate(lignes[:pirate]) if l.startswith("::stop-commands::"))
jeton = lignes[arret].split("::")[2]
verifier("injection : commandes suspendues autour de la sortie du socle", (bool(re.fullmatch(r"[0-9a-f]{32}", jeton)),
         f"::{jeton}::" in lignes[pirate:]), (True, True))

# 1g. Rapport borné (commentaire GitHub : 65 536 caractères au plus).
beaucoup = "\n".join(f"app/x{i}.py:{i}: S20 [bloquant] {'message ' * 60} — Pour la personne : phrase" for i in range(2000))
sorties = "\n".join(f"=== outil {i} ===\n" + "\n".join("y" * 500 for _ in range(100)) for i in range(20))
liste = " ; ".join(f"outil {i}" for i in range(20))
code, _, rapport, _ = jouer({"statique": {"code": 1, "sortie": f"{beaucoup}\n{sorties}\nÉCHEC Étape statique : en échec : {liste}"}})
verifier("rapport borné", (len(rapport) <= 56000, "autre(s)" in rapport, "coupées" in rapport), (True, True, True))
verifier("rapport borné : blocs fermés", len(re.findall(r"^`{3,}", rapport, re.M)) % 2, 0)

# 1h. Usage : mode, dépôt et dossier vérifiés avant tout.
verifier("usage : mode inconnu", jouer({}, mode="tout")[0], 2)
verifier("usage : dépôt invalide", jouer({}, depot="a b/c")[0], 2)
verifier("usage : app absente", jouer({}, app=False)[0], 2)

# --- 2. controler.yml -----------------------------------------------------------------------------------

WORKFLOWS = {n: open(os.path.join(RACINE, ".github/workflows", n), encoding="utf-8").read()
             for n in ("controler.yml", "deployer.yml", "socle-ci.yml")}
CONTROLER = WORKFLOWS["controler.yml"]


def etape(texte, nom):
    """Script « run: | » d'une étape, retrait commun ôté (comme GitHub)."""
    lignes = texte.splitlines()
    debut = next(i for i, l in enumerate(lignes) if l.strip() == f"- name: {nom}")
    run = next(i for i in range(debut, len(lignes)) if lignes[i].strip() == "run: |")
    retrait = len(lignes[run + 1]) - len(lignes[run + 1].lstrip())
    corps = []
    for l in lignes[run + 1:]:
        if l.strip() and len(l) - len(l.lstrip()) < retrait:
            break
        corps.append(l[retrait:])
    return "\n".join(corps) + "\n"


def jobs(texte):  # {nom du job : son texte}
    morceaux = re.split(r"^  ([a-z_]+):\n", texte.split("\njobs:\n", 1)[1], flags=re.M)
    return dict(zip(morceaux[1::2], morceaux[2::2]))


def recuperer(depot, pr, commit, tete, squelette):
    """(code, git appelé, sorties) de « Récupérer l'app à ce commit », avec un faux git."""
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/bin")
        open(f"{d}/bin/git", "w").write(
            f'#!/bin/sh\necho "$@" >>{d}/git.log\n'
            'for a; do last=$a; done\n'
            'case " $* " in\n'
            '  *" clone "*) mkdir -p "$last/.git"; exit 0 ;;\n'
            '  *" fetch "*) exit 0 ;;\n'
            f'  *" rev-parse "*) echo {tete}; exit 0 ;;\n'
            f'  *" checkout "*) [ "{squelette}" = 1 ] && mkdir -p "$2/.squelette"; exit 0 ;;\n'
            'esac\nexit 1\n')
        os.chmod(f"{d}/bin/git", 0o755)
        open(f"{d}/etape.sh", "w").write(etape(CONTROLER, "Récupérer l'app à ce commit"))
        env = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": d, "DEPOT": depot, "PR": pr, "COMMIT": commit, "JETON": "x",
               "GITHUB_STEP_SUMMARY": f"{d}/resume", "GITHUB_OUTPUT": f"{d}/sorties", "RUNNER_TEMP": d}
        r = subprocess.run(["bash", "--noprofile", "--norc", "-e", f"{d}/etape.sh"], env=env, capture_output=True, text=True, timeout=60)
        git = open(f"{d}/git.log").read() if os.path.exists(f"{d}/git.log") else ""
        return r.returncode, git, open(f"{d}/sorties").read() if os.path.exists(f"{d}/sorties") else ""


C = "c" * 40
for titre, args in (("dépôt invalide", ("a b/c", "3", C)), ("PR invalide", ("claude-murgat/essai", "3;x", C)),
                    ("PR zéro", ("claude-murgat/essai", "0", C)), ("commit court", ("claude-murgat/essai", "3", "abc"))):
    code, git, _ = recuperer(*args, tete=C, squelette=1)
    verifier(f"controler.yml, {titre} : refus avant git", (code, git), (1, ""))
code, git, sorties = recuperer("claude-murgat/essai", "3", C, tete="d" * 40, squelette=1)
verifier("controler.yml, PR avancée : rien à contrôler", (code, sorties, " checkout -q" in git), (0, "socle=\n", False))
code, git, sorties = recuperer("claude-murgat/essai", "3", C, tete=C, squelette=0)
verifier("controler.yml, app sans .squelette : rien à poster", (code, sorties), (0, "socle=\n"))
code, git, sorties = recuperer("claude-murgat/essai", "3", C, tete=C, squelette=1)
verifier("controler.yml, app du socle", (code, sorties, "refs/pull/3/head" in git), (0, "socle=1\n", True))

par_job = jobs(CONTROLER)
verifier("controler.yml : trois jobs", sorted(par_job), ["controler", "publier", "recuperer"])
verifier("controler.yml : aucun secret dans le job qui contrôle", "secrets." in par_job["controler"], False)
verifier("controler.yml : contrôles par le script partagé", "./controler_socle.sh pr " in par_job["controler"], True)
verifier("controler.yml : publication seulement après un vrai verdict (pas après une annulation)",
         "needs.controler.result == 'success' || needs.controler.result == 'failure'" in par_job["publier"], True)
publier = etape(CONTROLER, "Commentaire et statut sur la PR")
verifier("controler.yml : commentaire avant statut", publier.index("issues/$PR/comments") < publier.index("statuses/$COMMIT"), True)
verifier("controler.yml : un seul commentaire mis à jour", "-X PATCH \"repos/$DEPOT/issues/comments/$id\"" in publier, True)
verifier("controler.yml : une poussée annule les contrôles d'avant",
         bool(re.search(r"group: controler-\$\{\{ inputs\.depot \}\}-\$\{\{ inputs\.pr \}\}\n  cancel-in-progress: true", CONTROLER)), True)
for nom, texte in WORKFLOWS.items():
    scripts = re.findall(r"run: \|\n((?:(?: {10,}.*)?\n)+)", texte)
    verifier(f"{nom} : aucun ${{{{ }}}} dans un script", [s for s in scripts if "${{" in s], [])
    verifier(f"{nom} : actions épinglées par SHA", [u for u in re.findall(r"uses: (\S+)", texte) if not re.search(r"@[0-9a-f]{40}$", u)], [])

# --- 3. APP_URL de verifier.sh --------------------------------------------------------------------------

VERIFIER = open(os.path.join(RACINE, "verifier.sh"), encoding="utf-8").read()
REGLAGES = open(os.path.join(RACINE, "socle/python/socle/reglages.py"), encoding="utf-8").read()
modele = re.search(r'-e "APP_URL=(https://\$nom\.[a-z.]+)"', VERIFIER)
verifier("APP_URL : forme https://<nom>.<domaine>", bool(modele), True)
verifier("APP_URL : règle du socle toujours celle-ci (premier mot de l'hôte = nom)",
         ('nom_app = hote.split(".", 1)[0]' in REGLAGES, "if nom_app != nom:" in REGLAGES), (True, True))
if modele:
    from urllib.parse import urlsplit
    for nom in ("temoin", "suivi-projets-pisciculture", "a1"):
        verifier(f"APP_URL pour {nom}", urlsplit(modele.group(1).replace("$nom", nom)).hostname.split(".", 1)[0], nom)
    python = os.environ.get("SOCLE_PYTHON_ESSAIS")
    if python:  # socle.reglages lui-même, sur le squelette (deploy.json : « nouvelle-app »)
        code = ("import sys; sys.path.insert(0, '.'); from pathlib import Path; from socle import reglages\n"
                "for url in sys.argv[1:]:\n"
                "    try: reglages.charger(Path('.'), {'APP_URL': url, 'DATA_DIR': '/tmp/x'}); print('accepte')\n"
                "    except RuntimeError: print('refuse')\n")
        r = subprocess.run([python, "-I", "-B", "-c", code, modele.group(1).replace("$nom", "nouvelle-app"),
                            "https://verification.apps.exemple.invalid"], cwd=os.path.join(RACINE, "socle/python"),
                           capture_output=True, text=True, timeout=120)
        verifier("APP_URL acceptée par socle.reglages (et l'ancienne refusée)", r.stdout.split(), ["accepte", "refuse"])

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("controler_socle : tout est conforme")
