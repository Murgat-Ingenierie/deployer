# Contrôle des apps du socle, sans GitHub, sans docker ni réseau : python3 -I essais/controler_socle.py.
# 1. controler_socle.sh joué avec un faux socle (cadrage.py et controler.sh qui répondent ce qu'on leur
#    dit ; le faux controler.sh écrit son résumé SOCLE_RESUME avec le vrai socle/outillage/resume.py) :
#    ordre des étapes, verdict, rapport (texte de l'app seulement dans des blocs de code, taille bornée),
#    commandes de workflow suspendues, technique de l'app en ligne, échecs de la plateforme (code 3).
# 2. .github/workflows/controler.yml et deployer.yml joués en entier, étape par étape, telles qu'elles sont dans le
#    YAML (conditions, « env: », sorties), sur de vrais dépôts git locaux à la place de GitHub, avec un faux gh : vert,
#    rouge, conflit, panne, délai, push pendant les contrôles, app sans code de départ ou à la technique forcée (vrai
#    socle), socle de l'app à mettre à jour, issue de la mise en ligne, app hors du socle. Le journal public (« env: » affichés, sorties, résumé) ne montre rien de l'app.
#    Puis leurs règles fixes : secrets, actions épinglées, socle-ci.yml, titres suivis par alertes.py.
# 3. APP_URL de verifier.sh : l'hôte commence par le nom de l'app (règle du socle, reglages.py). Avec
#    SOCLE_PYTHON_ESSAIS=<interpréteur qui a les dépendances du socle>, aussi par socle.reglages lui-même.
# Sortie 1 s'il y a un écart.
import ast, contextlib, json, os, re, shutil, subprocess, sys, tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ecarts = []


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


# --- 1. controler_socle.sh avec un faux socle ---------------------------------------------------------

FAUX_CADRAGE = r'''import json, os, subprocess, sys
scenario, app = json.load(open(os.environ["FAUX_SCENARIO"]))["porte"], sys.argv[sys.argv.index("--app") + 1]
refs = subprocess.run(["git", "-C", app, "for-each-ref", "--format=%(refname)"], capture_output=True, text=True).stdout.split()
open(os.environ["FAUX_APPELS"], "a").write(json.dumps({"etape": "porte", "args": sys.argv[1:], "fichiers": sorted(os.listdir(app)), "refs": refs}) + "\n")
if os.environ.get("FAUX_PENDANT"):
    subprocess.run(["bash", "-ec", os.environ["FAUX_PENDANT"]], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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


def poser_faux_socle(racine):  # à côté d'un vrai controler_socle.sh
    os.makedirs(f"{racine}/socle/outillage")
    open(f"{racine}/socle/VERSION", "w").write("0.1.0\n")
    open(f"{racine}/socle/outillage/cadrage.py", "w").write(FAUX_CADRAGE)
    open(f"{racine}/socle/outillage/controler.sh", "w").write(FAUX_CONTROLER)
    shutil.copy(os.path.join(RACINE, "socle/outillage/resume.py"), f"{racine}/socle/outillage/")


def jouer(scenario, depot="claude-murgat/essai", github=False, app=True, journal="", avant=""):
    """(code, sortie, rapport, étapes appelées) de controler_socle.sh sur une fausse app ; avant : commandes jouées d'abord."""
    with tempfile.TemporaryDirectory() as d:
        poser_faux_socle(f"{d}/racine")
        shutil.copy(os.path.join(RACINE, "controler_socle.sh"), f"{d}/racine/")
        os.makedirs(f"{d}/app/.squelette")
        open(f"{d}/scenario.json", "w").write(json.dumps({**VERT, **scenario}))
        os.makedirs(f"{d}/tmp")
        subprocess.run(["bash", "-ec", avant], cwd=d, env={"PATH": "/usr/bin:/bin", "HOME": d}, check=True, capture_output=True, timeout=60)
        env = {"PATH": "/usr/bin:/bin", "HOME": d, "TMPDIR": f"{d}/tmp", "FAUX_SCENARIO": f"{d}/scenario.json",
               "FAUX_APPELS": f"{d}/appels", **({"GITHUB_ACTIONS": "true"} if github else {}),
               **({"SOCLE_JOURNAL": journal} if journal else {})}
        r = subprocess.run(["bash", f"{d}/racine/controler_socle.sh", f"{d}/app" if app else f"{d}/absente", depot,
                            f"{d}/rapport.md"], env=env, capture_output=True, text=True, timeout=60)
        rapport = open(f"{d}/rapport.md").read() if os.path.exists(f"{d}/rapport.md") else None
        appels = [json.loads(l) for l in open(f"{d}/appels")] if os.path.exists(f"{d}/appels") else []
        verifier("dossier de travail effacé", os.listdir(f"{d}/tmp"), [])
        resumes = [a["resume"] for a in appels if a["etape"] != "porte"]
        verifier("SOCLE_RESUME vide au départ, un par étape, hors de l'app et du socle",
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

# 1e. App en ligne (fiche du catalogue) : sa technique, lue dans le commit publié et non dans celui à contrôler, va à la porte ;
#     vide si ce commit est illisible (la porte n'a alors rien à comparer). Pas en ligne : rien.
PUBLIER = """git init -q app; cd app; git config user.name x; git config user.email x; echo 'stack = "python"' > .squelette/stack.toml
git add -A; git commit -qm Publié; mkdir ../racine/catalogue; printf '{"commit": "%s"}' "$(git rev-parse HEAD)" > ../racine/catalogue/essai.json
echo 'stack = "nextjs"' > .squelette/stack.toml; git commit -qam Changé"""
for titre, avant, attendu in (("en ligne", PUBLIER, ["--en-ligne", "python"]), ("commit publié illisible", PUBLIER + "; rm -rf .git", ["--en-ligne", ""]),
                              ("une autre app en ligne", PUBLIER + "; mv ../racine/catalogue/essai.json ../racine/catalogue/autre.json", [])):
    code, _, _, appels = jouer({}, avant=avant)
    verifier(f"technique, {titre}", (code, appels[0]["args"][8:]), (0, attendu))

# 1f. Texte de l'app : seulement dans des blocs de code ; commandes de workflow suspendues sous GitHub.
piege = "<img src=x onerror=alert(1)> @quelquun [lien](https://exemple.invalid) ```` fin"
statique = "\n".join([f"app/pages/a.py:2: S11 [bloquant] {piege} — Pour la personne : {piege}", "=== ruff check ===", "::warning::pirate",
                      piege, "ÉCHEC Étape statique : en échec : ruff check"])
journal = "\n".join(["::warning::pirate", piege, "````", "### Étape statique : pirate", "</details>", piege])
code, sortie, rapport, appels = jouer({"statique": {"code": 1, "sortie": statique, "resume": [["ruff check", journal, None]]}}, github=True, journal="complet")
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

# Journal public (GitHub Actions, sans SOCLE_JOURNAL=complet) : rien de l'app, seulement les étapes, leur verdict et les
# noms de contrôles ; le rapport est le même qu'avec la sortie complète.
code, publique, meme_rapport, _ = jouer({"statique": {"code": 1, "sortie": statique, "resume": [["ruff check", journal, None]]}}, github=True)
verifier("journal public : rien de l'app", (code, [l for l in publique.splitlines() if l]),
         (1, ["##### Socle : porte #####", "passé", "##### Socle : cadrage #####", "passé", "##### Socle : statique #####", "en échec (code 1)",
              "ECHEC : contrôles du socle en échec : contrôles statiques (ruff check)"]))
verifier("journal public : rapport entier", meme_rapport, rapport)

# 1g. Rapport borné : Claude le lit en entier.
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
verifier("porte en erreur : la sortie dit pourquoi, pas allés au bout (code 3)", (code, len(appels), "Socle invalide : référentiel" in rapport,
         sortie.strip().splitlines()[-1].startswith("ERREUR : contrôles du socle pas allés au bout")), (3, 1, True, True))

# 1j. Échecs de la plateforme seulement (outils de CI, docker, référentiel) : code 3, « ERREUR », rien à corriger dans
#     l'app ; un échec de l'app à côté (constat, autre contrôle) garde le code 1.
INSTALLATION = {"code": 1, "sortie": "=== Installation des outils de CI ===\npip : réseau coupé\nÉCHEC Étape statique : en échec : installation des outils",
                "resume": [["Installation des outils de CI", "pip : réseau coupé", None]]}
DOCKER = {"code": 1, "sortie": "ÉCHEC Docker : docker est indisponible : cette étape lance l'app dans un conteneur."}
for titre, scenario, attendu in (
        ("outils de CI impossibles à installer", {"statique": INSTALLATION}, 3),
        ("docker absent", {"tests": DOCKER, "execution": DOCKER}, 3),
        ("référentiel du socle impossible à préparer", {"statique": {"code": 1, "sortie": "ÉCHEC Référentiel : scripts/referentiel.py a échoué."}}, 3),
        ("outils de CI et gitleaks", {"statique": {**INSTALLATION, "sortie": INSTALLATION["sortie"] + " ; gitleaks"}}, 1),
        ("outils de CI et un constat", {"statique": {**INSTALLATION, "sortie": "app/x.py:1: S11 [bloquant] Interdit. — Pour la personne : Non.\n"
                                                    + INSTALLATION["sortie"]}}, 1),
        ("docker absent pour les tests, exécution de l'app en échec", {"tests": DOCKER, "execution": {"code": 1, "sortie": "ÉCHEC Étape execution : en échec : boîte noire"}}, 1)):
    code, sortie, rapport, _ = jouer(scenario)
    derniere = sortie.strip().splitlines()[-1]
    verifier(f"{titre} : code, dernière ligne, rapport", (code, derniere.split(" : ")[0], rapport.startswith("Les contrôles n'ont pas pu aller au bout"),
             attendu == 3 and "#### À corriger" in rapport), (attendu, "ERREUR" if attendu == 3 else "ECHEC", attendu == 3, False))

# 1h. Usage : dépôt et dossier vérifiés avant tout.
verifier("usage : dépôt invalide", jouer({}, depot="a b/c")[0], 2)
verifier("usage : app absente", jouer({}, app=False)[0], 2)

# --- 2. controler.yml et deployer.yml, joués en entier --------------------------------------------------

WORKFLOWS = {n: open(os.path.join(RACINE, ".github/workflows", n), encoding="utf-8").read()
             for n in ("controler.yml", "deployer.yml", "socle-ci.yml")}
MARQUE = "Projet créé depuis le tableau de bord (socle)"
APP = "claude-murgat/essai"


def jobs(texte):  # {nom du job : son texte}
    morceaux = re.split(r"^  ([a-z_-]+):\n", texte.split("\njobs:\n", 1)[1], flags=re.M)
    return dict(zip(morceaux[1::2], morceaux[2::2]))


def champs(texte, retrait):
    """{clé : valeur} de ce retrait. Valeur : le texte de sa ligne, sans commentaire, ou les lignes en retrait dessous."""
    valeurs, cle = {}, None
    for ligne in texte.splitlines():
        if m := re.fullmatch(rf" {{{retrait}}}([\w-]+):(?: (.*))?", ligne):
            cle, reste = m[1], re.sub(r"(^|\s+)#.*", "", m[2] or "")
            valeurs[cle] = "" if reste == "|" else reste
        elif cle and (not ligne.strip() or ligne.startswith(" " * (retrait + 1))):
            valeurs[cle] += ligne[retrait + 2:] + "\n"
    return valeurs


def etapes(job):  # [{"name", "id", "if", "env", "run"…}] dans l'ordre
    return [champs("        name: " + e, 8) for e in re.split(r"^      - name: ", job.split("\n    steps:\n", 1)[1], flags=re.M)[1:]]


def evaluer(expression, contexte):  # expression GitHub : contextes à points, failure(), ==, !=, &&, ||
    remplace = {"&&": " and ", "||": " or "}
    return eval(re.sub(r"'[^']*'|&&|\|\||[A-Za-z_][\w.-]*(?:\(\))?",
                       lambda m: remplace.get(m[0]) or (m[0] if m[0][0] == "'" else repr(contexte.get(m[0], ""))), expression))


def remplir(texte, contexte):  # ${{ … }}
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: {True: "true", False: "false"}.get(v := evaluer(m[1].strip(), contexte), v), texte)


FAUX_GH = r'''#!/usr/bin/env python3
import json, os, sys
a, monde = sys.argv[1:], os.environ["FAUX_MONDE"]
if a[0] == "api" and a[1] == "repos/claude-murgat/essai" and a[2] == "--jq":
    if not os.path.exists(f"{monde}/description"):
        print('{"message":"Bad Gateway"}'); sys.exit("gh: Bad Gateway (HTTP 502)")
    print(open(f"{monde}/description").read())
elif a[:2] == ["workflow", "run"]:
    open(f"{monde}/lances", "a").write(json.dumps([a[2:], json.load(sys.stdin), os.environ["GH_TOKEN"]]) + "\n")
else:
    sys.exit(f"gh : appel imprévu {a}")
'''
FAUX_JQ = r'''#!/usr/bin/env python3
import json, sys
filtre, donnees = sys.argv[-2], json.load(open(sys.argv[-1]))
if filtre.startswith(".version =="):  # la version attendue répond-elle ?
    sys.exit((donnees["version"], donnees["statut"]) != (sys.argv[sys.argv.index("--arg") + 2], "ok"))
if filtre.startswith('"version en service'):
    sys.exit(print(f'version en service : {donnees["version"] or "aucune"}, {donnees["message"]}'))
if filtre.startswith("(.manquent"):
    sys.exit(print(", ".join(donnees.get("manquent", []))))
if filtre == ".inputs + {controles: $passage}":
    sys.exit(print(json.dumps({**donnees["inputs"], "controles": sys.argv[sys.argv.index("--arg") + 2]})))
print({".inputs.branche": donnees["inputs"].get("branche", "null")}[filtre])
'''
# git du runner : le vrai ; FAUX_AVANT_ENVOI est joué juste avant son premier push (le Claude pousse à cet instant).
# FAUX_RAPPORT_RATE : le premier envoi d'un rapport échoue.
FAUX_GIT = r'''#!/bin/bash
if [ -n "$FAUX_RAPPORT_RATE" ] && [[ " $* " == *" push "*refs/heads/controles/* ]] && [ ! -e "$FAUX_MONDE/envoi" ]; then
  touch "$FAUX_MONDE/envoi"; exit 1
fi
if [ -n "$FAUX_AVANT_ENVOI" ] && [[ " $* " == *" push "* ]] && [ ! -e "$FAUX_MONDE/envoi" ]; then
  touch "$FAUX_MONDE/envoi"; bash -ec "$FAUX_AVANT_ENVOI" >/dev/null 2>&1
fi
exec /usr/bin/git "$@"
'''
# curl : le tableau répond FAUX_SANTE (relevé du serveur) ; sans lui, JETON_SANTE n'est pas posé et l'adresse répond.
FAUX_CURL = r'''#!/bin/bash
[ -z "$FAUX_SANTE" ] || while [ $# -gt 0 ]; do [ "$1" != -o ] || printf '%s' "$FAUX_SANTE" >"$2"; shift; done
echo 200
'''
# verifier.sh et chercher_secrets.sh : ce qu'on leur dit d'écrire ; un échec si ce texte n'est pas vide.
FAUX_SCRIPT = '#!/bin/bash\n[ -z "${%s}" ] || { printf "%%s\\n" "${%s}"; exit 1; }\necho OK\n'
RIEN_DIT = ("budget", "app/", "chiffre", "SECRET")  # de l'app : jamais dans un journal public


class Monde:
    """GitHub en local : le dépôt privé de l'app, celui de la plateforme, l'ordinateur du Claude de la personne."""

    def __init__(self, d, description=MARQUE, vrai_socle=False):
        self.d, self.env_git = d, {"PATH": "/usr/bin:/bin", "HOME": f"{d}/claude-home", "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C.UTF-8"}
        for sous in ("bin", "claude-home", "runner-home"):
            os.makedirs(f"{d}/{sous}")
        adresse = f'[url "file://{d}/github/"]\n\tinsteadOf = https://github.com/\n[init]\n\tdefaultBranch = main\n'
        open(f"{d}/claude-home/.gitconfig", "w").write(adresse + "[user]\n\tname = Claude\n\temail = claude@exemple.invalid\n")
        open(f"{d}/runner-home/.gitconfig", "w").write(adresse + "[user]\n\tuseConfigOnly = true\n")  # aucune identité, comme sur le runner
        for nom, texte in (("gh", FAUX_GH), ("jq", FAUX_JQ), ("git", FAUX_GIT), ("sleep", "#!/bin/sh\n"), ("curl", FAUX_CURL)):
            open(f"{d}/bin/{nom}", "w").write(texte)
            os.chmod(f"{d}/bin/{nom}", 0o755)
        if description is not None:
            open(f"{d}/description", "w").write(description)
        # La plateforme : vrais scripts, faux socle (sauf vrai_socle), faux verifier.sh et chercher_secrets.sh.
        p = f"{d}/plateforme"
        os.makedirs(f"{p}/catalogue")
        os.makedirs(f"{p}/plateforme")
        for f in ("controler_socle.sh", "actualiser_socle.sh", "ecrire_rapport.sh", "CONSIGNE.md", *(f"plateforme/{x}" for x in ("config.env", "detecter_base.py", "consigne_claude_md.py", "nom_du_depot.py"))):
            shutil.copy(os.path.join(RACINE, f), f"{p}/{f}")
        open(f"{p}/catalogue/autre.json", "w").write("{}\n")
        for nom, variable in (("verifier.sh", "FAUX_VERIFIER"), ("chercher_secrets.sh", "FAUX_SECRETS")):
            open(f"{p}/{nom}", "w").write(FAUX_SCRIPT % (variable, variable))
            os.chmod(f"{p}/{nom}", 0o755)
        open(f"{p}/expert.sh", "w").write('#!/bin/bash\neval "$FAUX_EXPERT"\n')  # le vrai : essais/expert.py
        os.chmod(f"{p}/expert.sh", 0o755)
        if vrai_socle == "copie":  # le vrai, sauf ses contrôles : on peut le changer
            shutil.copytree(os.path.join(RACINE, "socle"), f"{p}/socle", ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache", "node_modules", ".next", "pieges", "temoins", "tests"))
            open(f"{p}/socle/outillage/controler.sh", "w").write(FAUX_CONTROLER)
        elif vrai_socle:
            os.symlink(os.path.join(RACINE, "socle"), f"{p}/socle")
        else:
            poser_faux_socle(p)
        self.publier(p, "Murgat-Ingenierie/deployer")
        # L'app, sur main ; le Claude travaille sur sa branche.
        self.ecrire({"app/x.py": "a = 1\n", "deploy.json": json.dumps({"nom": "essai", "donnees": False, "variables": []}), "CLAUDE.md": "# Essai\n",
                     ".squelette/stack": "python\n", ".github/workflows/w.yml": "name: w\n"})
        self.publier(f"{d}/claude", APP)
        self.git("remote", "add", "origin", f"https://github.com/{APP}.git")

    def git(self, *args, depot="claude", code=False):
        r = subprocess.run(["git", "-C", f"{self.d}/{depot}", *args], env=self.env_git, capture_output=True, text=True, timeout=60)
        if code:
            return r.returncode
        if r.returncode:
            raise RuntimeError(f"git {args} : {r.stderr}")
        return r.stdout.strip()

    def ecrire(self, fichiers):
        for nom, texte in fichiers.items():
            os.makedirs(os.path.dirname(f"{self.d}/claude/{nom}"), exist_ok=True)
            open(f"{self.d}/claude/{nom}", "w").write(texte)

    def publier(self, dossier, depot):  # nouveau dépôt GitHub, avec ce dossier pour premier commit
        subprocess.run(["bash", "-ec", 'git init -q "$1"; cd "$1"; git add -A; git commit -qm Départ; mkdir -p "$(dirname "$2")"; git clone -q --bare . "$2"',
                        "_", dossier, f"{self.d}/github/{depot}.git"], env=self.env_git, check=True, capture_output=True, timeout=60)

    def pousser(self, fichiers, vers, base=None):  # un commit du Claude ; rend son SHA
        if base:
            self.git("switch", "-qC", "travail", base)
        self.ecrire(fichiers)
        self.git("add", "-A")
        self.git("commit", "-qm", "Travail")
        self.git("push", "-q", "origin", f"HEAD:{vers}")
        return self.git("rev-parse", "HEAD")

    def branches(self):  # {branche : commit} sur le faux GitHub
        return {r.split()[1].removeprefix("refs/heads/"): r.split()[0] for r in self.git("ls-remote", "--heads", "origin").splitlines()}

    def rapport(self, branche):  # comme le Claude de l'app : par git, avec sa seule clé
        self.git("fetch", "-q", "--prune", "origin")
        return self.git("show", f"origin/{branche}:rapport.md")

    def lances(self):
        return [json.loads(l) for l in open(f"{self.d}/lances")] if os.path.exists(f"{self.d}/lances") else []

    def catalogue(self):
        depot = "github/Murgat-Ingenierie/deployer.git"
        return json.loads(self.git("show", "main:catalogue/essai.json", depot=depot)) if self.git("cat-file", "-e", "main:catalogue/essai.json", depot=depot, code=True) == 0 else None

    def lancer(self, workflow, texte=None, scenario=None, delai_depasse=None, **autres):
        """Joue le workflow : (a réussi, étapes jouées, journal public, contrôles appelés). autres : entrées et FAUX_*."""
        texte, d = texte or WORKFLOWS[workflow], self.d
        entrees = {"depot": APP, **{k: v for k, v in autres.items() if not k.startswith("FAUX_")}}
        for f in ("appels", "lances", "envoi"):
            if os.path.exists(f"{d}/{f}"):
                os.remove(f"{d}/{f}")
        open(f"{d}/evenement.json", "w").write(json.dumps({"inputs": entrees}))
        open(f"{d}/scenario.json", "w").write(json.dumps({**VERT, **(scenario or {})}))
        secrets = {"secrets.APPS_TOKEN": "jeton-des-apps", "github.token": "jeton-du-depot", **({"secrets.JETON_SANTE": "jeton-sante"} if autres.get("FAUX_SANTE") else {})}
        contexte = {**secrets, "always()": True, **{f"inputs.{k}": v for k, v in entrees.items()}}
        journal, jouees, reussi = [remplir(re.search(r"^run-name: (.+)$", texte, re.M)[1], contexte)], [], True
        shell = ["bash", "--noprofile", "--norc", "-eo", "pipefail"] if "\n    shell: bash" in texte else ["bash", "-e"]
        for nom, job in jobs(texte).items():
            tete = champs(job, 4)
            if "needs" in tete and not (reussi and evaluer(tete["if"], contexte)):
                continue
            # Machine neuve à chaque job.
            ws, temp = tempfile.mkdtemp(dir=d), tempfile.mkdtemp(dir=d)
            subprocess.run(["git", "clone", "-q", "https://github.com/Murgat-Ingenierie/deployer.git", ws], env=self.env_git, check=True, timeout=60)
            commun = {"PATH": f"{d}/bin:/usr/bin:/bin", "HOME": f"{d}/runner-home", "LC_ALL": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1", "TMPDIR": temp,
                      "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "Murgat-Ingenierie/deployer", "GITHUB_ACTOR": "moi", "GITHUB_RUN_ID": "4321", "RUNNER_TEMP": temp,
                      "GITHUB_EVENT_PATH": f"{d}/evenement.json", "GITHUB_STEP_SUMMARY": f"{temp}/resume", "GITHUB_ENV": f"{temp}/env",
                      "GITHUB_OUTPUT": f"{temp}/sorties", "FAUX_MONDE": d, "FAUX_SCENARIO": f"{d}/scenario.json", "FAUX_APPELS": f"{d}/appels",
                      **{k: v for k, v in autres.items() if k.startswith("FAUX_")}}
            env_job = {k: remplir(v, contexte) for k, v in champs(tete.get("env", ""), 0).items()}
            contexte["failure()"] = False
            for e in etapes(job):
                condition = e.get("if", "")
                contexte["job.status"] = "failure" if contexte["failure()"] else "success"
                if not (contexte["failure()"] <= ("failure()" in condition or "always()" in condition) and (not condition or evaluer(condition, contexte))):
                    contexte[f"steps.{e.get('id')}.outcome"] = "skipped"
                    continue
                jouees.append(e["name"])
                code = 0
                if "run" in e:
                    env = {**env_job, **{k: remplir(v, contexte) for k, v in champs(e.get("env", ""), 0).items()}}
                    open(f"{temp}/sorties", "w").close()
                    if e["name"] == delai_depasse:
                        code, sortie = 1, "##[error]The action has timed out"
                    else:
                        r = subprocess.run([*shell, "-c", e["run"]], cwd=ws, env={**commun, **env}, capture_output=True, text=True, timeout=120)
                        code, sortie = r.returncode, r.stdout + r.stderr
                    # GitHub affiche les « env: » de l'étape (secrets masqués), puis sa sortie.
                    journal += [e["name"], *(f"  {k}: {v}" for k, v in env.items()), sortie]
                    contexte |= {f"steps.{e.get('id')}.outputs.{l.split('=', 1)[0]}": l.split("=", 1)[1] for l in open(f"{temp}/sorties").read().splitlines()}
                    if os.path.exists(f"{temp}/env"):
                        ajouts = dict(l.split("=", 1) for l in open(f"{temp}/env").read().splitlines())
                        env_job |= ajouts
                        contexte |= {f"env.{k}": v for k, v in ajouts.items()}
                contexte[f"steps.{e.get('id')}.outcome"] = "failure" if code else "success"
                contexte["failure()"] |= bool(code)
            reussi = reussi and not contexte["failure()"]
            contexte |= {f"needs.{nom}.outputs.{k}": remplir(v, contexte) for k, v in champs(tete.get("outputs", ""), 0).items()}
            journal.append(open(f"{temp}/resume").read() if os.path.exists(f"{temp}/resume") else "")
            verifier(f"{workflow}, {nom} : aucun jeton écrit sur le disque",
                     subprocess.run(["grep", "-rlE", "|".join([*secrets.values(), "eC1hY2Nlc3"]), temp], capture_output=True, text=True).stdout, "")
        journal = "\n".join(journal)
        for jeton in secrets.values():
            journal = journal.replace(jeton, "***")
        return reussi, jouees, journal, [json.loads(l) for l in open(f"{d}/appels")] if os.path.exists(f"{d}/appels") else []


@contextlib.contextmanager
def monde(**options):
    with tempfile.TemporaryDirectory() as d:
        yield Monde(d, **options)


def fuites(journal):
    return [m for m in RIEN_DIT if m in journal]


STATIQUE = "app/x.py:3: S11 [bloquant] Le chiffre est faux. — Pour la personne : Le chiffre est faux."
ROUGE = {"statique": {"code": 1, "sortie": f"{STATIQUE}\nÉCHEC Étape statique : en échec : ruff check", "resume": [["ruff check", "app/x.py:3:1: F401", None]]}}
PANNE = {"tests": DOCKER, "execution": DOCKER}
PRET, RAPPORT = "pret/budget", "controles/budget"

# 2a. Vert : contrôlé avec la branche principale, fusion lancée au commit d'origine avec le jeton du dépôt ; rien de
#     repoussé. Rouge : rapport lu par git, branche retirée, rien de lancé, passage réussi. Corrigé : rapport effacé.
with monde() as m:
    commit = m.pousser({"app/budget.py": "b = 1\n"}, PRET, base="main")
    m.git("switch", "-q", "main")
    principale = m.pousser({"nouveau.md": "sur main\n"}, "main")
    avant = m.branches()
    reussi, jouees, journal, appels_socle = m.lancer("controler.yml", branche=PRET, commit=commit)
    verifier("vert : passage réussi, tout joué", (reussi, jouees[-3:]), (True, ["Contrôles du socle", "Rendre le verdict", "Lancer la fusion"]))
    verifier("vert : contrôlé après fusion de la branche principale, sans les autres branches du dépôt",
             ("nouveau.md" in appels_socle[0]["fichiers"], os.path.basename(appels_socle[0]["args"][3]), len(appels_socle), appels_socle[0]["refs"]),
             (True, "app", 5, ["refs/heads/main", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"]))
    FUSION = [[["fusionner.yml", "--repo", "Murgat-Ingenierie/deployer", "--ref", "main", "--json"], {"depot": APP, "branche": PRET, "commit": commit, "controles": "4321"}, "jeton-du-depot"]]
    verifier("vert : fusionner.yml lancé au commit d'origine, avec le jeton du dépôt", m.lances(), FUSION)
    verifier("vert : rien de repoussé", m.branches(), avant)
    verifier("vert : journal public muet", fuites(journal), [])

    reussi, jouees, journal, _ = m.lancer("controler.yml", scenario=ROUGE, branche=PRET, commit=commit)
    apres = m.branches()
    verifier("rouge : passage réussi, aucune fusion", (reussi, jouees[-1], m.lances()), (True, "Rendre le verdict", []))
    verifier("rouge : pret/ retirée, rapport écrit, main intacte", (sorted(apres), apres["main"]), ([RAPPORT, "main"], principale))
    rapport = m.rapport(RAPPORT)
    verifier("rouge : la première ligne nomme le commit d'origine", rapport.splitlines()[0], f"Commit contrôlé : {commit}")
    verifier("rouge : constats et suite", [x for x in ("S11", "Le chiffre est faux.", "F401", "git merge origin/main", f"git push origin HEAD:{PRET}") if x not in rapport], [])
    verifier("rouge : son parent est le commit contrôlé, seul rapport.md s'ajoute",
             (m.git("rev-parse", f"origin/{RAPPORT}^"), m.git("diff", "--name-status", commit, f"origin/{RAPPORT}")), (commit, "A\trapport.md"))
    verifier("rouge : journal public muet, contrôles en échec nommés", (fuites(journal), "contrôles statiques (ruff check)" in journal), ([], True))

    corrige = m.pousser({"app/budget.py": "b = 3\n"}, PRET, base=commit)
    reussi, _, journal, _ = m.lancer("controler.yml", scenario=ROUGE, branche=PRET, commit=corrige)
    verifier("encore rouge : le rapport remplace l'ancien", (reussi, m.rapport(RAPPORT).splitlines()[0]), (True, f"Commit contrôlé : {corrige}"))
    corrige = m.pousser({"app/budget.py": "b = 4\n"}, PRET, base=corrige)
    reussi, _, journal, _ = m.lancer("controler.yml", branche=PRET, commit=corrige)
    verifier("vert après rouge : ancien rapport effacé, fusion lancée", (reussi, m.branches(), m.lances()[0][1]["commit"]), (True, {"main": principale, PRET: corrige}, corrige))

# 2b. Conflit avec la branche principale : rapport, contrôles pas lancés.
with monde() as m:
    commit = m.pousser({"app/x.py": "a = 2\n"}, PRET, base="main")
    m.git("switch", "-q", "main")
    m.pousser({"app/x.py": "a = 3\n"}, "main")
    reussi, _, journal, appels_socle = m.lancer("controler.yml", branche=PRET, commit=commit)
    verifier("conflit : passage réussi, contrôles pas lancés, aucune fusion", (reussi, appels_socle, m.lances(), sorted(m.branches())), (True, [], [], [RAPPORT, "main"]))
    verifier("conflit : le fichier est dit", ("Merge conflict in app/x.py" in m.rapport(RAPPORT), "git merge origin/main" in m.rapport(RAPPORT)), (True, True))
    verifier("conflit : journal public muet", (fuites(journal), "conflit avec la branche principale" in journal), ([], True))

# 2c. Panne de la plateforme : le passage échoue, rien n'est écrit, pret/ reste (surveiller.py relancera).
with monde() as m:
    commit = m.pousser({"app/budget.py": "b = 1\n"}, PRET, base="main")
    avant = m.branches()
    hook = f"{m.d}/github/{APP}.git/hooks/pre-receive"

    def panne(titre, dit, avant_=lambda: None, apres_=lambda: None, **options):
        avant_()
        reussi, _, journal, _ = m.lancer("controler.yml", branche=PRET, commit=commit, **options)
        apres_()
        verifier(f"{titre} : échec dit, rien d'écrit ni lancé, journal muet", (reussi, dit in journal, m.branches() == avant, m.lances(), fuites(journal)), (False, True, True, [], []))

    panne("panne (code 3)", "::error::ERREUR : contrôles du socle pas allés au bout", scenario=PANNE)
    panne("délai dépassé", "timed out", delai_depasse="Contrôles du socle")
    panne("dépôt illisible", "::error::Dépôt illisible", lambda: os.rename(f"{m.d}/github/{APP}.git", f"{m.d}/perdu"), lambda: os.rename(f"{m.d}/perdu", f"{m.d}/github/{APP}.git"))
    for titre, scenario in (("rouge", ROUGE), ("vert, ancien rapport à effacer", {})):
        if not scenario:
            m.git("push", "-q", "origin", f"{commit}:refs/heads/{RAPPORT}")
            avant = m.branches()
        panne(f"envoi refusé par GitHub, {titre}", "::error::Rapport impossible à écrire",
              lambda: (open(hook, "w").write("#!/bin/sh\nexit 1\n"), os.chmod(hook, 0o755)), lambda: os.remove(hook), scenario=scenario)
    os.remove(f"{m.d}/description")
    panne("description illisible", "::error::claude-murgat/essai n'est pas une app du socle, ou sa description est illisible")
    open(f"{m.d}/description", "w").write("Projet créé depuis le tableau de bord")
    panne("app hors du socle, lancé à la main", "n'est pas une app du socle")
for titre, change in (("dépôt d'ailleurs", {"depot": "autre/essai"}), ("branche ordinaire", {"branche": "main"}), ("branche piégée", {"branche": "pret/a b"}), ("commit court", {"commit": "abc"})):
    with monde() as m:
        reussi, _, journal, _ = m.lancer("controler.yml", **{"branche": PRET, "commit": "a" * 40, **change})
        verifier(f"{titre} : refusé", (reussi, "Demande invalide" in journal, sorted(m.branches())), (False, True, ["main"]))

# 2d. Le Claude repousse pret/ avant, pendant les contrôles, ou à l'instant de l'envoi : rien n'est écrit ni fusionné.
for quand in ("avant", "FAUX_PENDANT", "FAUX_AVANT_ENVOI"):
    for titre, scenario in (("vert", {}), ("rouge", ROUGE)):
        if (quand, titre) == ("FAUX_AVANT_ENVOI", "vert"):
            continue  # un vert sans ancien rapport n'envoie rien
        with monde() as m:
            commit = m.pousser({"app/budget.py": "b = 1\n"}, PRET, base="main")
            m.ecrire({"app/budget.py": "b = 2\n"})
            m.git("commit", "-qam", "Encore")
            suivant, geste = m.git("rev-parse", "HEAD"), f"cd '{m.d}/claude'; HOME='{m.d}/claude-home' /usr/bin/git push -q origin HEAD:{PRET}"
            if quand == "avant":
                m.git("push", "-q", "origin", f"HEAD:{PRET}")
            reussi, _, journal, appels_socle = m.lancer("controler.yml", scenario=scenario, branche=PRET, commit=commit, **({quand: geste} if quand != "avant" else {}))
            verifier(f"repoussée ({quand}), {titre} : passage réussi, rien d'écrit ni fusionné, journal muet",
                     (reussi, bool(appels_socle), m.branches(), m.lances(), "La branche a changé" in journal, fuites(journal)),
                     (True, quand != "avant", {"main": m.git("rev-parse", "main"), PRET: suivant}, [], True, []))

# 2e. Vrai socle : besoin seul, code de départ retiré, technique forcée à la main. Refusés avant la fusion comme à la mise en
#     ligne, et le rapport dit quoi faire (rien ne tourne : ni docker, ni réseau).
POSER = f'"{sys.executable}" -I -B "{RACINE}/socle/scripts/poser_socle.py" --stack python --app . --nom essai'
for titre, gestes, code_constat, dit in (
        ("besoin seul", f'git rm -rq .; cp -r "{RACINE}/socle/amorce/." .', "C03", "suis CLAUDE.md"),
        ("code de départ retiré", "git rm -rq .squelette", "C03", "suis CLAUDE.md"),
        ("technique forcée", f"git rm -rq .; {POSER}; sed -i s/python/php/ .squelette/stack.toml", "C01", ".squelette/stack.toml")):
    with monde(vrai_socle=True) as m:
        subprocess.run(["bash", "-ec", gestes], cwd=f"{m.d}/claude", env=m.env_git, check=True, capture_output=True, timeout=60)
        commit = m.pousser({}, PRET, base="main")
        reussi, _, journal, _ = m.lancer("controler.yml", branche=PRET, commit=commit)
        rapport = m.rapport(RAPPORT)
        verifier(f"{titre}, avant la fusion : rapport", (reussi, sorted(m.branches()), code_constat in rapport, dit in rapport, m.lances(), fuites(journal)),
                 (True, [RAPPORT, "main"], True, True, [], []))
        m.git("push", "-q", "origin", f"{commit}:main")
        reussi, jouees, journal, _ = m.lancer("deployer.yml", commit=commit)
        verifier(f"{titre}, à la mise en ligne : la porte refuse, rien de publié",
                 (reussi, jouees[-2:], code_constat in m.rapport("controles/_mise-en-ligne"), m.catalogue(), fuites(journal)), (False, ["Contrôles du socle", "Écrire le rapport"], True, None, []))

# 2e bis. Le socle de ce dépôt a changé depuis la pose. Intact dans l'app : la plateforme l'y met à jour, dans un commit ajouté à
#     pret/, puis contrôle au passage suivant ; un exemple retiré ne revient pas. Changé à la main : rien n'est touché, S03.
CADRAGE = "".join(f'[questions.{q}]\nreponse = "{{0}}"\nmots = "Réponse."\n' for q in ("calcul", "fichiers", "automatique", "liens", "volume"))
for technique, exemple, consigne in (("nextjs", "src/metier/depots/demandes.ts", "nextjs/CLAUDE.md"), ("python", "README.md", "commun/.gitattributes")):
    with monde(vrai_socle="copie") as m:
        poser = f'git rm -rq .; "{sys.executable}" -I -B "{m.d}/plateforme/socle/scripts/poser_socle.py" --stack {technique} --app . --nom essai; rm "{exemple}"'
        subprocess.run(["bash", "-ec", poser], cwd=f"{m.d}/claude", env=m.env_git, check=True, capture_output=True, timeout=60)
        commit = m.pousser({"docs/cadrage.toml": CADRAGE.format("non" if technique == "nextjs" else "oui")}, PRET, base="main")
        reussi, _, _, appels_socle = m.lancer("controler.yml", branche=PRET, commit=commit)
        verifier(f"socle à jour, {technique} : contrôlé tout de suite", (reussi, len(appels_socle), m.branches().get(PRET), len(m.lances())), (True, 4, commit, 1))
        open(f"{m.d}/plateforme/socle/{consigne}", "a").write("\n# Nouveau\n")
        subprocess.run(["bash", "-ec", f'git commit -qam Socle; git push -q "file://{m.d}/github/Murgat-Ingenierie/deployer.git" HEAD:main'], cwd=f"{m.d}/plateforme", env=m.env_git, check=True, timeout=60)
        reussi, _, journal, appels_socle = m.lancer("controler.yml", branche=PRET, commit=commit)
        suivant = m.branches()[PRET]
        m.git("fetch", "-q", "--prune", "origin")
        verifier(f"socle plus ancien, {technique} : mis à jour sur pret/, ni contrôle ni fusion à ce passage", (reussi, appels_socle, m.lances(), sorted(m.branches()), suivant != commit, fuites(journal)),
                 (True, [], [], ["main", PRET], True, []))
        verifier(f"socle plus ancien, {technique} : le socle seul change, à la suite du commit du Claude, sous son titre",
                 (m.git("diff", "--name-only", commit, suivant).splitlines(), m.git("log", "-1", "--format=%P|%s", suivant)),
                 (sorted([consigne.split("/", 1)[1], ".squelette/manifeste.json"]), f"{commit}|Travail"))
        reussi, _, _, appels_socle = m.lancer("controler.yml", branche=PRET, commit=suivant)
        verifier(f"socle mis à jour, {technique} : contrôlé et fusionné au passage suivant", (reussi, len(appels_socle), m.branches().get(PRET), [x[1]["commit"] for x in m.lances()]), (True, 4, suivant, [suivant]))
        # Le Claude repousse sa branche à l'instant de l'envoi : la sienne reste.
        m.ecrire({"docs/note.md": "suite\n"})
        m.git("add", "-A")
        m.git("commit", "-qm", "Encore")
        m.git("push", "-qf", "origin", f"{commit}:refs/heads/{PRET}")
        geste, sien = f"cd '{m.d}/claude'; HOME='{m.d}/claude-home' /usr/bin/git push -q origin HEAD:{PRET}", m.git("rev-parse", "HEAD")
        reussi, _, journal, _ = m.lancer("controler.yml", branche=PRET, commit=commit, FAUX_AVANT_ENVOI=geste)
        verifier(f"socle plus ancien, {technique}, repoussée entre-temps : la sienne reste", (reussi, m.branches()[PRET], "La branche a changé" in journal), (True, sien, True))
        commit = m.pousser({"Dockerfile": "FROM scratch\n"}, PRET, base=sien)
        reussi, _, journal, _ = m.lancer("controler.yml", branche=PRET, commit=commit)
        verifier(f"socle changé à la main, {technique} : S03, rien de mis à jour", (reussi, sorted(m.branches()), "Dockerfile:0 · S03" in m.rapport(RAPPORT), "À régler d'abord" in m.rapport(RAPPORT), m.lances(), fuites(journal)),
                 (True, [RAPPORT, "main"], True, False, [], []))
        # Une autre PR fusionnée depuis, reprise dans la branche : le titre reste celui du Claude. L'app renommée : la pose refuse, le rapport dit pourquoi.
        m.git("switch", "-q", "main")
        subprocess.run(["bash", "-ec", "git commit -q --allow-empty -m 'Autre PR (#4)'; git push -q origin main; git switch -q travail"], cwd=f"{m.d}/claude",
                       env={**m.env_git, "GIT_COMMITTER_DATE": "2040-01-01T00:00:00"}, check=True, timeout=60)
        m.git("reset", "-q", "--hard", sien)
        m.git("merge", "-q", "--no-edit", "main")
        m.git("push", "-qf", "origin", f"HEAD:{PRET}")
        m.lancer("controler.yml", branche=PRET, commit=m.git("rev-parse", "HEAD"))
        m.git("fetch", "-q", "--prune", "origin")
        verifier(f"socle plus ancien, {technique}, autre PR reprise : titre du Claude", m.git("log", "-1", "--format=%P|%s", f"origin/{PRET}"), f"{m.git('rev-parse', 'HEAD')}|Encore")
        deploy = json.load(open(f"{m.d}/claude/deploy.json"))
        m.git("push", "-q", "origin", f":{PRET}")
        commit = m.pousser({"deploy.json": json.dumps({**deploy, "nom": "essais"}, ensure_ascii=False, indent=2) + "\n"}, PRET)
        reussi, _, journal, _ = m.lancer("controler.yml", branche=PRET, commit=commit)
        rapport = m.rapport(RAPPORT)
        verifier(f"socle plus ancien, {technique}, app renommée : le rapport dit pourquoi il n'est pas mis à jour",
                 (reussi, sorted(m.branches()), "À régler d'abord" in rapport, "    poser_socle : refus : deploy.json nomme" in rapport, fuites(journal), "nomme" in journal), (True, [RAPPORT, "main"], True, True, [], False))

# 2f. deployer.yml, app du socle. L'issue va toujours sur controles/_mise-en-ligne. Refus : rien de retiré ni publié, journal
#     muet. Puis tout passe : le commit contrôlé est publié tel quel, et le rapport dit « En ligne ».
MISE_EN_LIGNE = "controles/_mise-en-ligne"
with monde() as m:
    m.pousser({"app/budget.py": "b = 1\n"}, PRET, base="main")
    commit = m.git("rev-parse", "main")
    for titre, options, dits, tait, annonce in (
            ("porte rouge", {"scenario": ROUGE}, ["S11", "Le chiffre est faux.", "HEAD:pret/<sujet>"], "rien à y corriger", "contrôles statiques (ruff check) ; rien n'est publié"),
            ("panne", {"scenario": PANNE}, ["pas allée au bout", "rien à y corriger"], "HEAD:pret/<sujet>", "pas allés au bout"),
            ("délai", {"delai_depasse": "Contrôles du socle"}, ["pas allée au bout", "rien à y corriger"], "HEAD:pret/<sujet>", "timed out"),
            ("secret", {"FAUX_SECRETS": "\x1b[31m::error::SECRET dans app/x.py, ligne 3"}, ["    ::error::SECRET dans app/x.py, ligne 3", "HEAD:pret/<sujet>"], "rien à y corriger", "::error::En échec : recherche de secrets ; rien n'est publié"),
            ("verifier.sh", {"FAUX_VERIFIER": "Traceback app/x.py\nECHEC : /healthz ne répond pas"}, ["    Traceback app/x.py\n    ECHEC : /healthz", "HEAD:pret/<sujet>"], "rien à y corriger", "::error::En échec : vérification ; rien n'est publié")):
        reussi, jouees, journal, _ = m.lancer("deployer.yml", commit=commit, **options)
        rapport = m.rapport(MISE_EN_LIGNE)
        verifier(f"mise en ligne refusée, {titre} : rapport", (reussi, jouees[-1], rapport.splitlines()[0], [x for x in dits if x not in rapport], tait in rapport),
                 (False, "Écrire le rapport", f"Commit contrôlé : {commit}", [], False))
        verifier(f"mise en ligne refusée, {titre} : rien de publié ni de retiré, journal muet", (m.catalogue(), sorted(m.branches()), fuites(journal), annonce in journal),
                 (None, [MISE_EN_LIGNE, "main", PRET], [], True))
    reussi, jouees, journal, appels_socle = m.lancer("deployer.yml", commit=commit)
    verifier("app du socle : étapes", (reussi, jouees), (True, ["Récupérer la plateforme", "Vérifier la demande", "Récupérer l'app", "Reconnaître une app du socle",
             "Chercher des secrets dans le code", "Installer Python 3.13 (socle)", "Contrôles du socle", "Vérification indépendante", "Publier", "Attendre la mise en ligne", "Écrire le rapport"]))
    verifier("app du socle : la porte ne voit que l'historique du commit publié", appels_socle[0]["refs"], ["refs/heads/main"])
    verifier("app du socle : commit contrôlé publié, dépôt intact", (m.catalogue()["commit"], "socle" in m.catalogue(), m.branches()["main"], sorted(m.branches())), (commit, False, commit, [MISE_EN_LIGNE, "main", PRET]))
    verifier("app du socle : « En ligne », ce commit et l'adresse, à la place de l'ancien rapport", m.rapport(MISE_EN_LIGNE),
             f"Commit contrôlé : {commit}\n\n# En ligne\n\nL'app tourne avec ce commit : https://essai.apps.charlesmurgat.com")
    verifier("app du socle en ligne : journal muet", fuites(journal), [])
    # Publiée, mais le serveur ne la montre pas en ligne : la version installée ne répond pas (à corriger), il lui manque des
    # valeurs, elle n'est pas encore installée, ou l'attente est coupée. Le rapport n'est pas refait : il dit que cela a pu changer.
    for titre, version, message, options, dits, tait in (
            ("ne répond pas", commit[:12], "/healthz 500", {}, ["/healthz 500", "HEAD:pret/<sujet>"], "rien à y corriger"),
            ("valeurs manquantes", commit[:12], "Arrêtée (conteneur restarting)", {}, ["des valeurs : CLE_API, CLE_B. ", "rien à corriger dans l'app"], "HEAD:pret/<sujet>"),
            ("pas installée", "0" * 12, "En ligne", {}, ["rien à y corriger", f"version en service : {'0' * 12}, En ligne"], "HEAD:pret/<sujet>"),
            ("attente coupée", "0" * 12, "En ligne", {"delai_depasse": "Attendre la mise en ligne"}, [" : aucun. ", "rien à y corriger"], "HEAD:pret/<sujet>")):
        sante = json.dumps({"version": version, "statut": "ok" if message == "En ligne" else "panne", "message": message, "manquent": ["CLE_API", "CLE_B"] if "manquantes" in titre else []})
        reussi, jouees, journal, _ = m.lancer("deployer.yml", commit=commit, FAUX_SANTE=sante, **options)
        rapport = m.rapport(MISE_EN_LIGNE)
        dits = ["# Mise en ligne pas confirmée", "Si la personne y voit le changement, elle est en ligne", *dits]
        verifier(f"publiée, {titre} : rapport", (reussi, jouees[-2:], rapport.splitlines()[0], [x for x in dits if x not in rapport], tait in rapport, fuites(journal)),
                 (False, ["Attendre la mise en ligne", "Écrire le rapport"], f"Commit contrôlé : {commit}", [], False, []))
    reussi, _, _, _ = m.lancer("deployer.yml", commit=commit, FAUX_RAPPORT_RATE="1", FAUX_SANTE=json.dumps({"version": commit[:12], "statut": "ok", "message": "En ligne"}))
    verifier("en ligne d'après le serveur, premier envoi du rapport raté", (reussi, "# En ligne\n" in m.rapport(MISE_EN_LIGNE)), (True, True))
    # App en pause : la fiche avance, l'app non ; le rapport est daté, car « Remettre en ligne » ne le refait pas.
    deployer = f'cd "$(mktemp -d -p "{m.d}")"; git clone -q "file://{m.d}/github/Murgat-Ingenierie/deployer.git" .; '
    pause = 'sed -i \'s/"nom": "essai",/&"active": %s,/\' catalogue/essai.json; git commit -qam Pause; git push -q origin HEAD:main'
    subprocess.run(["bash", "-ec", deployer + pause % "false"], env=m.env_git, check=True, timeout=60)
    reussi, jouees, _, _ = m.lancer("deployer.yml", commit=commit)
    verifier("app en pause : rapport", (reussi, jouees[-2:], re.sub(r"\d\d/\d\d/\d{4} à \d\d:\d\d", "DATE", m.rapport(MISE_EN_LIGNE))),
             (True, ["Publier", "Écrire le rapport"], f"Commit contrôlé : {commit}\n\n# App en pause\n\nCe commit est enregistré, mais l'app était en pause le DATE : elle repart avec lui par « Remettre en ligne », sur sa page du tableau de bord. Rien à corriger."))
    # Un fichier laissé dans le dossier de l'app, et main qui avance pendant la porte : le commit contrôlé part, lui seul.
    m.ecrire({"app/budget.py": "b = 9\n"})
    m.git("commit", "-qam", "Encore")
    reussi, _, _, _ = m.lancer("deployer.yml", commit=commit, FAUX_PENDANT=f"touch $RUNNER_TEMP/apps/essai/laisse.txt; cd '{m.d}/claude'; HOME='{m.d}/claude-home' /usr/bin/git push -q origin HEAD:main")
    verifier("app du socle : rien de préparé ni de repoussé", (reussi, m.catalogue()["commit"], m.branches()["main"]), (True, commit, m.git("rev-parse", "HEAD")))

# 2g. App hors du socle : le chemin d'avant, même avec un dossier .squelette/ ; description illisible : on s'arrête.
for description in ("Projet créé depuis le tableau de bord", "", f"{MARQUE}."):
    with monde(description=description) as m:
        reussi, jouees, journal, appels_socle = m.lancer("deployer.yml")
        verifier(f"hors du socle ({description!r}) : étapes d'avant", (reussi, jouees, appels_socle), (True, ["Récupérer la plateforme", "Vérifier la demande", "Récupérer l'app",
                 "Reconnaître une app du socle", "Chercher des secrets dans le code", "Claude examine l'app", "Préparer l'app", "Vérification indépendante", "Publier", "Attendre la mise en ligne"], []))
        m.git("fetch", "-q", "origin")
        verifier("hors du socle : préparée, publiée à ce commit, aucun rapport", (m.git("log", "-1", "--format=%s", "origin/main"), m.catalogue()["commit"], sorted(m.branches())),
                 ("Préparation pour la plateforme", m.branches()["main"], ["main"]))
with monde(description="Projet créé depuis le tableau de bord") as m:
    reussi, jouees, journal, _ = m.lancer("deployer.yml", FAUX_VERIFIER="Traceback app/x.py\nECHEC : /healthz ne répond pas")
    verifier("hors du socle, verifier.sh en échec : l'annonce contient la fin de sa sortie", (reussi, jouees[-1], sorted(m.branches()),
             "::error::ECHEC : /healthz ne répond pas%0A%0ATraceback app/x.py%0AECHEC : /healthz ne répond pas" in journal), (False, "Vérification indépendante", ["main"], True))
with monde(description="Projet créé depuis le tableau de bord") as m:
    reussi, jouees, _, _ = m.lancer("deployer.yml", FAUX_EXPERT="echo ::error::raison; exit 1")
    verifier("hors du socle, bloquée par Claude : rien de publié", (reussi, jouees[-1], m.catalogue(), sorted(m.branches())), (False, "Claude examine l'app", None, ["main"]))
    _, _, journal, _ = m.lancer("deployer.yml", FAUX_EXPERT='echo "EXPERT_ABSENT=plus de crédit" >>"$GITHUB_ENV"', FAUX_VERIFIER="ECHEC : x")
    verifier("hors du socle, vérification en échec sans Claude : l'annonce le dit", "::error::ECHEC : x (Claude n'a pas pu l'examiner : plus de crédit)%0A" in journal, True)
    reussi, _, journal, _ = m.lancer("deployer.yml", FAUX_EXPERT='echo x >"$1/ajout"; echo "Corrige budget." >"$RUNNER_TEMP/changements.txt"')
    m.git("fetch", "-q", "origin")
    verifier("hors du socle, corrigée par Claude : expliquée dans le dépôt de l'app, pas dans ce journal public",
             (reussi, m.git("log", "-1", "--format=%B", "origin/main"), m.git("show", "origin/main:ajout"), "budget" in journal), (True, "Préparation pour la plateforme\n\nCorrige budget.", "x", False))
with monde(description=None) as m:
    reussi, jouees, journal, _ = m.lancer("deployer.yml")
    verifier("description illisible : arrêt, rien de publié", (reussi, jouees[-1], "::error::Description du dépôt" in journal, m.catalogue(), sorted(m.branches())),
             (False, "Reconnaître une app du socle", True, None, ["main"]))

# 2h. Règles fixes. Aucun secret dans une étape où le code de l'app est lu par un outil ou tourne ; PROJETS_TOKEN nulle part ;
#     le second job n'a que le droit de lancer un workflow. Ni artefact (public), ni nom de branche dans un « env: ».
CONTROLER = jobs(WORKFLOWS["controler.yml"])
verifier("controler.yml : jobs et droits", {n: re.findall(r"^      ([a-z]+: \w+)", champs(j, 4)["permissions"], re.M) or champs(j, 4)["permissions"].split(" #")[0].strip() for n, j in CONTROLER.items()},
         {"controler": "contents: read", "fusionner": "actions: write"})
verifier("controler.yml : secrets, étape par étape", {e["name"]: re.findall(r"secrets\.\w+", e.get("env", "")) for j in CONTROLER.values() for e in etapes(j) if "secrets." in str(e.get("env"))},
         {"Récupérer l'app": ["secrets.APPS_TOKEN"] * 2, "Rendre le verdict": ["secrets.APPS_TOKEN"]})
verifier("deployer.yml : secrets, étape par étape", sorted(e["name"] for e in etapes(jobs(WORKFLOWS["deployer.yml"])["deployer"]) if "secrets." in str(e.get("env"))),
         sorted(["Récupérer l'app", "Reconnaître une app du socle", "Claude examine l'app", "Écrire le rapport", "Publier", "Attendre la mise en ligne"]))
for nom in ("controler.yml", "deployer.yml"):
    texte = WORKFLOWS[nom]
    verifier(f"{nom} : aucun secret pour tout un job, jamais PROJETS_TOKEN", ([n for n, j in jobs(texte).items() if "secrets." in j.split("\n    steps:\n")[0]], "secrets.PROJETS_TOKEN" in texte), ([], False))
    verifier(f"{nom} : aucun artefact", re.findall(r"uses: actions/(?:upload|download)-artifact\S*", texte), [])
verifier("controler.yml : la branche ne sort que de l'événement", re.findall(r"(\S+)inputs\.branche (\S+)", WORKFLOWS["controler.yml"]), [(".", '"$GITHUB_EVENT_PATH")')] * 2)
delais = [int(x) for x in re.findall(r"timeout-minutes: (\d+)", WORKFLOWS["controler.yml"])]
relance = int(re.search(r"^CONTROLE_MAX = (\d+) \* 60", open(os.path.join(RACINE, "plateforme/surveiller.py"), encoding="utf-8").read(), re.M)[1])
porte = next(int(e["timeout-minutes"]) for e in etapes(jobs(WORKFLOWS["deployer.yml"])["deployer"]) if e["name"] == "Contrôles du socle")
verifier("délais : comme la porte, et fini avant la relance de surveiller.py", (delais[1] == porte, delais[1] < delais[0] < relance), (True, True))
verifier("la même marque partout", [f for f in (".github/workflows/controler.yml", ".github/workflows/deployer.yml", "plateforme/surveiller.py")
                                    if open(os.path.join(RACINE, f), encoding="utf-8").read().count(f'"{MARQUE}"') != 1], [])
for nom, texte in WORKFLOWS.items():
    scripts = re.findall(r"run: \|\n((?:(?: {10,}.*)?\n)+)", texte)
    verifier(f"{nom} : aucun ${{{{ }}}} dans un script", [s for s in scripts if "${{" in s], [])
    verifier(f"{nom} : actions épinglées par SHA", [u for u in re.findall(r"uses: (\S+)", texte) if not re.search(r"@[0-9a-f]{40}$", u)], [])


# CI du socle : unitaires, pièges et verdict recopiés de la CI du socle (sans commentaires), lancés depuis socle/ ;
# le témoin passe par controler_socle.sh. Sortie complète pour lui seulement.
def sans_commentaires(texte):
    return [l for l in texte.splitlines() if l.strip() and not l.strip().startswith("#")]


SOCLE_CI, CI_SOCLE = jobs(WORKFLOWS["socle-ci.yml"]), jobs(open(os.path.join(RACINE, "socle/.github/workflows/ci-socle.yml"), encoding="utf-8").read())
verifier("socle-ci.yml : mêmes jobs que la CI du socle", sorted(SOCLE_CI), sorted(CI_SOCLE))
for nom in ("unitaires", "pieges", "pieges-nextjs", "verdict"):
    verifier(f"socle-ci.yml : job {nom} recopié tel quel", sans_commentaires(SOCLE_CI.get(nom, "")), sans_commentaires(CI_SOCLE[nom]))
verifier("socle-ci.yml : lancée depuis socle/, aussi quand controler_socle.sh change",
         ("defaults:\n  run:\n    shell: bash\n    working-directory: socle\n" in WORKFLOWS["socle-ci.yml"],
          '      - "controler_socle.sh"\n' in WORKFLOWS["socle-ci.yml"]), (True, True))
verifier("socle-ci.yml : témoin de chaque technique contrôlé par controler_socle.sh",
         ('../controler_socle.sh "$app" claude-murgat/temoin ' in SOCLE_CI.get("temoin", ""),
          "        stack: [python, nextjs]\n" in SOCLE_CI.get("temoin", ""), "secrets." in WORKFLOWS["socle-ci.yml"]), (True, True, False))
verifier("SOCLE_JOURNAL=complet : socle-ci.yml seulement", [n for n, x in sorted(WORKFLOWS.items()) if "SOCLE_JOURNAL" in x], ["socle-ci.yml"])

# alertes.py prévient support-dev des passages en échec de deployer.yml et de controler.yml, reconnus à leur titre.
ALERTES = open(os.path.join(RACINE, "plateforme/alertes.py"), encoding="utf-8").read()
suivis = next(ast.literal_eval(n.value) for n in ast.walk(ast.parse(ALERTES)) if isinstance(n, ast.Assign)
              and any(isinstance(c, ast.Name) and c.id == "WORKFLOWS_SUIVIS" for c in n.targets))
verifier("alertes.py : titres suivis", {w: re.search(r"^run-name: (.+)$", WORKFLOWS[w], re.M)[1] for w in suivis},
         {w: verbe + " ${{ inputs.depot }}" for w, (verbe, _) in suivis.items()})
verifier("alertes.py : workflows suivis", sorted(suivis), ["controler.yml", "deployer.yml"])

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
