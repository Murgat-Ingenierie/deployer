"""L'ordinateur d'une personne : l'app témoin Next.js y passe ses contrôles, et la session de Claude y est contrôlée.
Lancé sous Windows par .github/workflows/poste.yml : python -I essais/poste_windows.py <dossier vide>"""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

RACINE, APP = Path(__file__).resolve().parents[1], Path(sys.argv[1]).resolve()
SOCLE, BASH = RACINE / "socle", shutil.which("bash")  # Git Bash : Claude Code y lance les contrôles de la session
ecarts = []


def verifier(titre, obtenu, attendu):
    print("ok  " if obtenu == attendu else "NON ", titre, "" if obtenu == attendu else f": {obtenu!r} au lieu de {attendu!r}", flush=True)
    if obtenu != attendu:
        ecarts.append(titre)


def bash(commande, **options):
    return subprocess.run([BASH, "-c", commande], capture_output=True, **options)


def git(*arguments):
    subprocess.run(["git", "-c", "user.name=essai", "-c", "user.email=essai@exemple.fr", "-C", str(APP), *arguments], check=True)


def controle(evenement, **entree):
    """Le contrôle de session prévu à cet instant, lancé comme par Claude Code : (code, sorties lues en UTF-8)."""
    (groupe,) = json.loads((APP / ".claude/settings.json").read_text("utf-8"))["hooks"][evenement]
    entree = {"hook_event_name": evenement, "cwd": str(APP), **entree}
    r = bash(groupe["hooks"][0]["command"], input=json.dumps(entree, ensure_ascii=False).encode(), cwd=APP,
             env={**os.environ, "CLAUDE_PROJECT_DIR": str(APP)}, timeout=300)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "backslashreplace")


# Python installé ne répond parfois qu'à « python » : la commande de la consigne lui ajoute « python3 ». La machine de
# GitHub l'a déjà : il y est retiré d'abord.
if os.name == "nt" and os.environ.get("GITHUB_ACTIONS"):
    python3 = Path(sys.executable).with_name("python3.exe")
    python3.unlink(missing_ok=True)
    (ajouter,) = re.findall(r"`(python -c .+)`", (SOCLE / "amorce/CLAUDE.md").read_text("utf-8"))
    verifier("consigne : python3 ajouté", (bash(ajouter).returncode, python3.is_file()), (0, True))
verifier("python3 répond", bash("python3 --version").stdout, bash("python --version").stdout if os.name == "nt" else bash("python3 -V").stdout)

subprocess.run([sys.executable, "-X", "utf8", str(SOCLE / "scripts/assembler.py"), "--stack", "nextjs", "--nom", "temoin",
                "--sortie", str(APP), "--surcouche", str(SOCLE / "temoins/nextjs")], check=True)
git("init", "-q", "-b", "main")
git("add", "-A")
git("commit", "-q", "-m", "Témoin")

verifier("début de session : rien à signaler", controle("SessionStart"), (0, ""))
fautif = APP / "src/metier/services/utils.ts"
ecriture = {"tool_name": "Write", "tool_input": {"file_path": str(fautif), "content": "export const a = 1\n"}}
code, sortie = controle("PreToolUse", **ecriture)
verifier("garde : nom interdit refusé, avec sa raison", (code, "Nom « utils.ts » refusé" in sortie), (2, True))
fautif.write_text("export const a = 1\n", "utf-8")
for titre, evenement, entree in (("après écriture", "PostToolUse", ecriture), ("fin de tour", "Stop", {})):
    code, sortie = controle(evenement, **entree)
    verifier(f"{titre} : le même nom est à corriger", (code, "Nom « utils.ts » refusé" in sortie), (0, True))
fautif.unlink()
verifier("fin de tour : app propre, rien à dire", controle("Stop"), (0, ""))

NPM = shutil.which("npm")
subprocess.run([NPM, "ci"], cwd=APP, check=True)
avant = set(os.listdir(os.environ["TEMP"]))
verifier("npm run verifier : tout est vert", subprocess.run([NPM, "run", "verifier"], cwd=APP).returncode, 0)
restes = [n for n in set(os.listdir(os.environ["TEMP"])) - avant if n.startswith(("socle-", "portee-", "schema-"))]
verifier("npm run verifier : aucun dossier d'essai laissé", restes, [])

if ecarts:
    sys.exit(f"::error::Poste Windows, {len(ecarts)} écart(s) : " + " ; ".join(ecarts))
