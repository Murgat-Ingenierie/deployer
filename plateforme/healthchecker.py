#!/usr/bin/env python3
# Tient le healthchecker (hcsup, sur sa propre machine) à jour des apps du deployer : ajoute une appli
# <nom> (étiquette deployer) avec le check « État sur la plateforme » sur /api/sante/<nom> pour chaque
# nouvelle app, et retire les applis étiquetées deployer dont l'app a quitté le deployer (leur
# historique reste dans la base de hcsup). Les autres applis ne sont jamais touchées.
# Installé dans ~/.config/hcsup/deployer-synchro.py du compte qui fait tourner hcsup, lancé toutes les
# 5 minutes par hcsup-deployer.timer (systemd --user, voir README) ; jeton dans ~/.config/hcsup/deployer.jeton.
import json, os, re, shutil, subprocess, sys, urllib.error, urllib.request
import yaml  # celui du venv de hcsup

DOSSIER = os.path.expanduser("~/.config/hcsup")
APPS, SAUVEGARDE = f"{DOSSIER}/applis/apps.yaml", f"{DOSSIER}/apps.yaml.avant-synchro"
HCSUP = os.path.expanduser("~/.local/share/hcsup/current/bin/hcsup")
SANTE = "https://tableau.apps.charlesmurgat.com/api/sante"


def bloc(nom, jeton):
    return (f"\n\n  - name: {nom}\n    slug: {nom}\n    description: App de la plateforme apps.charlesmurgat.com (deployer)\n"
            f"    url: https://{nom}.apps.charlesmurgat.com/\n    tags:\n      - deployer\n    checks:\n"
            f"      - name: État sur la plateforme\n        slug: etat-plateforme\n        type: http\n"
            f"        description: 'Relevé du deployer chaque minute : conteneur, /healthz, base. 503 = en panne, raison dans la réponse ; en pause = OK'\n"
            f"        url: {SANTE}/{nom}\n        headers:\n          Authorization: Bearer {jeton}\n        expect_status:\n          - 200\n")


jeton = open(f"{DOSSIER}/deployer.jeton").read().strip()
requete = urllib.request.Request(SANTE, headers={"Authorization": f"Bearer {jeton}", "User-Agent": "hcsup-deployer"})
try:
    with urllib.request.urlopen(requete, timeout=20) as r:
        corps = json.load(r)
except urllib.error.HTTPError as e:  # 503 : une app en panne, la liste y est quand même
    corps = json.load(e) if e.code == 503 else {}
apps = [a["app"] for a in corps.get("apps") or []]
if not apps:
    sys.exit(f"liste des apps du deployer illisible ({corps.get('erreur') or 'réponse vide'})")
texte = open(APPS).read()
actuelles = (yaml.safe_load(texte) or {}).get("apps") or []
# shortcut: une app est « présente » si son slug existe déjà, même pour une autre appli du même nom ; à revoir si ça arrive.
nouvelles = [n for n in apps if n not in {a.get("slug") for a in actuelles} and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", n)]
parties = [i for i, a in enumerate(actuelles) if "deployer" in (a.get("tags") or []) and a.get("slug") not in apps]
if not nouvelles and not parties:
    sys.exit(0)
# Une appli par élément de la liste « apps: », chacun commençant par « - » au retrait écrit par hcsup :
# sinon on ne touche à rien plutôt que de couper au mauvais endroit.
lignes = texte.splitlines(keepends=True)
debuts = [i for i, l in enumerate(lignes) if l.startswith("  - ")]
if len(debuts) != len(actuelles):
    sys.exit("apps.yaml n'a pas la forme attendue (une appli par « - » en début de ligne) : rien changé")
garder = [i for i in range(len(actuelles)) if i not in parties]
texte = "".join(lignes[:debuts[0]] + [l for i in garder for l in lignes[debuts[i]:(debuts + [len(lignes)])[i + 1]]])
if [a.get("slug") for a in (yaml.safe_load(texte) or {}).get("apps") or []] != [actuelles[i].get("slug") for i in garder]:
    sys.exit("découpage d'apps.yaml incohérent : rien changé")
shutil.copy2(APPS, SAUVEGARDE)
for nom in nouvelles:
    texte = texte.rstrip("\n") + bloc(nom, jeton)
with open(f"{APPS}.tmp", "w", opener=lambda p, f: os.open(p, f, 0o600)) as f:
    f.write(texte)
os.replace(f"{APPS}.tmp", APPS)
env = dict(os.environ, **dict(l.split("=", 1) for l in open(f"{DOSSIER}/env").read().splitlines() if "=" in l and not l.startswith("#")))
r = subprocess.run([HCSUP, "validate", "-c", f"{DOSSIER}/config.yaml"], env=env, capture_output=True, text=True)
if r.returncode:
    shutil.copy2(SAUVEGARDE, APPS)
    sys.exit(f"configuration refusée par hcsup, rien changé : {(r.stdout + r.stderr).strip()[-400:]}")
subprocess.run(["systemctl", "--user", "reload", "hcsup"], check=True)
print("healthchecker : " + " ; ".join(filter(None, [nouvelles and f"ajoutées {', '.join(nouvelles)}",
                                                    parties and f"retirées {', '.join(actuelles[i]['slug'] for i in parties)}"])))
