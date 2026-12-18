# Contrôle des apps faites avec le socle, sans GitHub, sans docker ni réseau : python3 -I essais/controler_socle.py.
# 1. controler_socle.sh joué avec un faux socle (cadrage.py et controler.sh qui répondent ce qu'on leur
#    dit ; le faux controler.sh écrit son résumé SOCLE_RESUME avec le vrai socle/outillage/resume.py) :
#    ordre des étapes, verdict, rapport (texte de l'app seulement dans des blocs de code, taille bornée),
#    commandes de workflow suspendues, refus d'une amorce à la mise en ligne.
# 2. .github/workflows/controler.yml : « Récupérer l'app à ce commit » (faux git), l'app chiffrée d'un job à
#    l'autre, la publication (faux gh) ; aucun secret dans le job qui contrôle. socle-ci.yml : jobs de la
#    CI du socle recopiés tels quels, témoin par controler_socle.sh. Partout : aucun ${{ }} dans un
#    script, actions épinglées.
# 3. APP_URL de verifier.sh : l'hôte commence par le nom de l'app (règle du socle, reglages.py). Avec
#    SOCLE_PYTHON_ESSAIS=<interpréteur qui a les dépendances du socle>, aussi par socle.reglages lui-même.
# Sortie 1 s'il y a un écart.
import base64, json, os, re, shutil, subprocess, sys, tempfile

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
import json, os, sys, tempfile
etape, socle = sys.argv[1], sys.argv[2]
scenario = json.load(open(os.environ["FAUX_SCENARIO"])).get(etape, {"code": 0, "sortie": ""})
resume = os.environ.get("SOCLE_RESUME")
open(os.environ["FAUX_APPELS"], "a").write(json.dumps({"etape": etape, "args": sys.argv[2:], "format": os.environ.get("SOCLE_FORMAT"),
                                                       "depot": os.environ.get("SOCLE_DEPOT"), "resume": resume,
                                                       "resume_vide": bool(resume) and os.path.getsize(resume) == 0}) + "\n")
print(scenario["sortie"])
sys.path.insert(0, os.path.join(socle, "outillage"))
import resume as module_resume  # le vrai, celui du socle de ce dépôt
for controle, journal, message in scenario.get("resume", []):  # comme resumer et signaler de controler.sh
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write(journal or "")
    module_resume.principal(["--resume", resume, "--etape", etape, "--controle", controle]
                            + (["--journal", f.name] if journal else []) + (["--message", message] if message else []))
    os.unlink(f.name)
if "resume_brut" in scenario:
    open(resume, "a").write(scenario["resume_brut"])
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
        shutil.copy(os.path.join(RACINE, "socle/outillage/resume.py"), f"{d}/racine/socle/outillage/")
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
        resumes = [a["resume"] for a in appels if a["etape"] != "porte"]
        verifier(f"{mode} : SOCLE_RESUME vide au départ, un par étape, hors de l'app et du socle",
                 ([a["resume_vide"] for a in appels if a["etape"] != "porte"], len(set(resumes)),
                  [r for r in resumes if r.startswith((f"{d}/app/", f"{d}/racine/"))]),
                 ([True] * len(resumes), len(resumes), []))
        return r.returncode, r.stdout, rapport, appels


def hors_blocs(texte, fermes=False):
    """Lignes du Markdown hors des blocs de code (barrière de 3 accents graves ou plus, fermée par une ligne
    d'au moins autant d'accents graves) ; avec fermes=True : tous les blocs sont-ils fermés ?"""
    dehors, barriere = [], None
    for ligne in texte.splitlines():
        m = re.match(r"(`{3,})", ligne)
        if barriere is None and m:
            barriere = m.group(1)
        elif barriere is not None and re.fullmatch(f"`{{{len(barriere)},}}", ligne.strip()):
            barriere = None
        elif barriere is None:
            dehors.append(ligne)
    return barriere is None if fermes else dehors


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

# 1c. Statique rouge : ni tests ni exécution ; le résumé du socle (sortie de l'outil en échec) est repris, la
#     sortie des outils passés non.
statique = "\n".join(["=== ruff check ===", "app/x.py:3:1: F401 `os` imported but unused", "=== djlint --lint ===", "tout va bien",
                      "ÉCHEC Étape statique : en échec : ruff check"])
resume = [["ruff check", "app/x.py:3:1: F401 `os` imported but unused", None], ["Étape statique", None, "en échec : ruff check"]]
code, sortie, rapport, appels = jouer({"statique": {"code": 1, "sortie": statique, "resume": resume}})
verifier("statique rouge : étapes", [a["etape"] for a in appels], ["porte", "cadrage", "statique"])
verifier("statique rouge : raison", sortie.strip().splitlines()[-1], "ECHEC : contrôles du socle en échec : contrôles statiques (ruff check)")
verifier("statique rouge : résumé du socle repris, sortie de djlint absente",
         ("### Étape statique : ruff check" in rapport, "F401" in rapport, "### Étape statique : bilan" in rapport, "tout va bien" in rapport),
         (True, True, True, False))

# 1d. Tests rouges : l'exécution tourne quand même (comme les deux jobs de la CI du socle).
code, sortie, rapport, appels = jouer({"tests": {"code": 1, "sortie": "=== mypy ===\nerreur\nÉCHEC Étape tests : en échec : mypy",
                                                 "resume": [["mypy (dans le conteneur, sans réseau)", "app/x.py:1: error: erreur", None]]}})
verifier("tests rouges : exécution lancée", (code, [a["etape"] for a in appels][-1]), (1, "execution"))
verifier("tests rouges : raison", sortie.strip().splitlines()[-1], "ECHEC : contrôles du socle en échec : tests (mypy)")
verifier("tests rouges : détail de mypy", ("<summary>Détail : tests</summary>" in rapport, "app/x.py:1: error" in rapport), (True, True))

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
journal = "\n".join(["::warning::pirate", piege, "````", "### Étape statique : pirate", "</details>", piege])
code, sortie, rapport, appels = jouer({"statique": {"code": 1, "sortie": statique, "resume": [["ruff check", journal, None]]}}, github=True)
dehors = hors_blocs(rapport)
verifier("injection : rien de l'app hors des blocs de code",
         ([l for l in dehors if any(m in l for m in ("<img", "@quelquun", "](https", "pirate"))], dehors.count("</details>")),
         ([], sum("<details>" in l for l in dehors)))
verifier("injection : texte bien cité", (rapport.count("onerror") >= 3, "### Étape statique : pirate" in rapport), (True, True))
verifier("injection : blocs fermés", hors_blocs(rapport, fermes=True), True)
lignes = sortie.splitlines()
pirate = lignes.index("::warning::pirate")
arret = max(i for i, l in enumerate(lignes[:pirate]) if l.startswith("::stop-commands::"))
jeton = lignes[arret].split("::")[2]
verifier("injection : commandes suspendues autour de la sortie du socle", (bool(re.fullmatch(r"[0-9a-f]{32}", jeton)),
         f"::{jeton}::" in lignes[pirate:]), (True, True))

# 1g. Rapport borné (commentaire GitHub : 65 536 caractères au plus).
beaucoup = "\n".join(f"app/x{i}.py:{i}: S20 [bloquant] {'message ' * 60} — Pour la personne : phrase" for i in range(2000))
resume = [[f"outil {i}", "\n".join("y" * 500 for _ in range(100)), None] for i in range(20)]
liste = " ; ".join(f"outil {i}" for i in range(20))
code, _, rapport, _ = jouer({"statique": {"code": 1, "sortie": f"{beaucoup}\nÉCHEC Étape statique : en échec : {liste}", "resume": resume}})
verifier("rapport borné", (len(rapport) <= 56000, "autre(s)" in rapport, "coupée(s)" in rapport, "### Étape statique : outil 0" in rapport),
         (True, True, True, True))
verifier("rapport borné : blocs fermés", hors_blocs(rapport, fermes=True), True)

# 1i. Résumé resté ouvert (bloc non fermé) : refermé ; porte en erreur (socle invalide, code 2) sans constat ni
#     résumé : la fin de sa sortie dit pourquoi.
code, _, rapport, _ = jouer({"statique": {"code": 1, "sortie": "ÉCHEC Étape statique : en échec : x", "resume_brut": "### Étape statique : x\n\n```text\nouvert"}})
verifier("résumé ouvert : refermé", (code, "ouvert" in rapport, hors_blocs(rapport, fermes=True)), (1, True, True))
code, sortie, rapport, appels = jouer({"porte": {"code": 2, "sortie": "Socle invalide : référentiel du socle : illisible"}})
verifier("porte en erreur : la sortie dit pourquoi", (code, len(appels), "Socle invalide : référentiel" in rapport), (1, 1, True))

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
verifier("controler.yml : publication sauf annulation (un contrôle sauté ou en échec laisse « erreur »)",
         "if: ${{ !cancelled() && needs.recuperer.outputs.socle == '1' }}" in par_job["publier"], True)
publier = etape(CONTROLER, "Commentaire et statut sur la PR")
verifier("controler.yml : commentaire avant statut", publier.index("issues/$PR/comments") < publier.index("statuses/$COMMIT"), True)
verifier("controler.yml : un seul commentaire mis à jour", "-X PATCH \"repos/$DEPOT/issues/comments/$id\"" in publier, True)
verifier("controler.yml : une poussée annule les contrôles d'avant",
         bool(re.search(r"group: controler-\$\{\{ inputs\.depot \}\}-\$\{\{ inputs\.pr \}\}\n  cancel-in-progress: true", CONTROLER)), True)
# CI du socle : unitaires, pièges et verdict recopiés de la CI du socle (sans commentaires), lancés depuis socle/ ;
# le témoin passe par controler_socle.sh.
def sans_commentaires(texte):
    return [l for l in texte.splitlines() if l.strip() and not l.strip().startswith("#")]


SOCLE_CI, CI_SOCLE = jobs(WORKFLOWS["socle-ci.yml"]), jobs(open(os.path.join(RACINE, "socle/.github/workflows/ci-socle.yml"), encoding="utf-8").read())
verifier("socle-ci.yml : mêmes jobs que la CI du socle", sorted(SOCLE_CI), sorted(CI_SOCLE))
for nom in ("unitaires", "pieges", "verdict"):
    verifier(f"socle-ci.yml : job {nom} recopié tel quel", sans_commentaires(SOCLE_CI.get(nom, "")), sans_commentaires(CI_SOCLE[nom]))
verifier("socle-ci.yml : lancée depuis socle/, aussi quand controler_socle.sh change",
         ("defaults:\n  run:\n    shell: bash\n    working-directory: socle\n" in WORKFLOWS["socle-ci.yml"],
          '      - "controler_socle.sh"\n' in WORKFLOWS["socle-ci.yml"]), (True, True))
verifier("socle-ci.yml : témoin contrôlé par controler_socle.sh",
         ('../controler_socle.sh pr "$app" claude-murgat/temoin ' in SOCLE_CI.get("temoin", ""),
          "--preparer-temoin" in SOCLE_CI.get("temoin", ""), "secrets." in WORKFLOWS["socle-ci.yml"]), (True, True, False))

for nom, texte in WORKFLOWS.items():
    scripts = re.findall(r"run: \|\n((?:(?: {10,}.*)?\n)+)", texte)
    verifier(f"{nom} : aucun ${{{{ }}}} dans un script", [s for s in scripts if "${{" in s], [])
    verifier(f"{nom} : actions épinglées par SHA", [u for u in re.findall(r"uses: (\S+)", texte) if not re.search(r"@[0-9a-f]{40}$", u)], [])

# Passage de l'app chiffrée d'un job à l'autre : aller-retour exact, rien de lisible dans l'artefact.
with tempfile.TemporaryDirectory() as d:
    os.makedirs(f"{d}/app/.squelette")
    open(f"{d}/app/secret-metier.txt", "w").write("texte-de-l-app-en-clair\n")
    env = {"PATH": "/usr/bin:/bin", "HOME": d, "RUNNER_TEMP": d, "GITHUB_OUTPUT": f"{d}/sorties"}
    subprocess.run(["bash", "-e", "-c", etape(CONTROLER, "Chiffrer l'app pour le contrôle")], env=env, check=True, timeout=60)
    cle = open(f"{d}/sorties").read().strip().removeprefix("cle=")
    verifier("chiffrement : clé tirée au hasard", bool(re.fullmatch(r"[0-9a-f]{64}", cle)), True)
    verifier("chiffrement : rien de lisible", b"texte-de-l-app" in open(f"{d}/app.chiffre", "rb").read(), False)
    shutil.rmtree(f"{d}/app")
    subprocess.run(["bash", "-e", "-c", etape(CONTROLER, "Déchiffrer l'app")], env={**env, "CLE": cle}, check=True, timeout=60)
    verifier("chiffrement : aller-retour", (open(f"{d}/app/secret-metier.txt").read(), os.path.isdir(f"{d}/app/.squelette"),
                                           os.path.exists(f"{d}/app.chiffre")), ("texte-de-l-app-en-clair\n", True, False))

# Publication : commentaire (créé, ou mis à jour s'il existe) puis statut ; aucun commentaire pour un
# premier vert. Faux gh (appels notés) et faux jq (les seules formes employées ici).
FAUX_JQ = r"""#!/usr/bin/env python3
import json, re, sys
a, valeurs, i = sys.argv[1:], {}, 0
while i < len(a) - 1:
    if a[i] == "--arg":
        valeurs[a[i + 1]] = a[i + 2]; i += 3
    elif a[i] == "--rawfile":
        valeurs[a[i + 1]] = open(a[i + 2]).read(); i += 3
    else:
        i += 1
filtre = re.sub(r"\$(\w+)", lambda m: json.dumps(valeurs[m.group(1)]), a[-1])
print(json.dumps(json.loads(re.sub(r"([{,]\s*)(\w+):", r'\1"\2":', filtre)), ensure_ascii=False))
"""
FAUX_GH = r"""#!/bin/sh
corps=""
for x; do [ "$prec" = "--input" ] && corps=$x; prec=$x; done
[ "$corps" = - ] && corps=$(cat) || { [ -n "$corps" ] && corps=$(cat "$corps"); }
printf '%s\t%s\n' "$*" "$corps" >>"$FAUX_GH_APPELS"
case "$*" in *"--paginate"*) [ -n "$FAUX_ID" ] && echo "$FAUX_ID" ;; esac
exit 0
"""


def publier_pr(verdict, rapport, existant=""):
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/bin")
        for nom, texte in (("gh", FAUX_GH), ("jq", FAUX_JQ)):
            open(f"{d}/bin/{nom}", "w").write(texte)
            os.chmod(f"{d}/bin/{nom}", 0o755)
        env = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": d, "RUNNER_TEMP": d, "GITHUB_STEP_SUMMARY": f"{d}/resume",
               "DEPOT": "claude-murgat/essai", "PR": "7", "COMMIT": C, "GH_TOKEN": "x", "VERDICT": verdict,
               "RAPPORT": base64.b64encode(rapport.encode()).decode(), "FAUX_GH_APPELS": f"{d}/appels", "FAUX_ID": existant,
               "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "Murgat-Ingenierie/deployer", "GITHUB_RUN_ID": "42"}
        r = subprocess.run(["bash", "-e", "-c", etape(CONTROLER, "Commentaire et statut sur la PR")], env=env, capture_output=True,
                           text=True, timeout=60)
        appels = [l.split("\t", 1) for l in open(f"{d}/appels").read().split("\n") if "\t" in l] if os.path.exists(f"{d}/appels") else []
        return r.returncode, [(a.split()[1] if a.split()[1] != "-X" else "PATCH " + a.split()[3]) for a, _ in appels if "--paginate" not in a], \
            [json.loads(c) for a, c in appels if c.startswith("{")]


code, appels, corps = publier_pr("rouge", "- **tests** : en échec\n")
verifier("publication rouge : commentaire puis statut", (code, appels), (0, ["repos/claude-murgat/essai/issues/7/comments", f"repos/claude-murgat/essai/statuses/{C}"]))
verifier("publication rouge : marqueur, rapport, statut en échec", (corps[0]["body"].startswith("<!-- socle-controles -->"), "**tests**" in corps[0]["body"],
         "Quoi faire" in corps[0]["body"], corps[1]["state"], corps[1]["context"], corps[1]["target_url"]),
         (True, True, True, "failure", "socle / contrôles", "https://github.com/Murgat-Ingenierie/deployer/actions/runs/42"))
verifier("publication rouge : statut court", len(corps[1]["description"]) <= 140, True)
code, appels, corps = publier_pr("vert", "Tous passés.\n")
verifier("premier vert : statut seul", (code, appels, corps[-1]["state"]), (0, [f"repos/claude-murgat/essai/statuses/{C}"], "success"))
code, appels, corps = publier_pr("vert", "Tous passés.\n", existant="123")
verifier("vert après rouge : commentaire mis à jour", (appels[0], corps[0]["body"].count("gh pr merge --squash --delete-branch")), ("PATCH repos/claude-murgat/essai/issues/comments/123", 1))
code, appels, corps = publier_pr("", "")
verifier("contrôles pas allés au bout : erreur dite", (code, corps[-1]["state"], "pas pu aller au bout" in corps[0]["body"]), (0, "error", True))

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
