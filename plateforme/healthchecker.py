#!/usr/bin/env python3
# Ajoute au healthchecker (hcsup, sur sa propre machine) chaque nouvelle app du deployer : une appli
# <nom> (étiquette deployer) avec le check « État sur la plateforme » sur /api/sante/<nom>. N'en retire
# aucune : une app supprimée du deployer reste dans le healthchecker, en 404, jusqu'à ce qu'on l'y retire.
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
# shortcut: une app est « présente » si son slug existe déjà, même pour une autre appli du même nom ; à revoir si ça arrive.
presentes = {a.get("slug") for a in (yaml.safe_load(texte) or {}).get("apps") or []}
nouvelles = [n for n in apps if n not in presentes and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", n)]
if not nouvelles:
    sys.exit(0)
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
    sys.exit(f"configuration refusée par hcsup, rien ajouté : {(r.stdout + r.stderr).strip()[-400:]}")
subprocess.run(["systemctl", "--user", "reload", "hcsup"], check=True)
print("ajoutées au healthchecker :", ", ".join(nouvelles))
