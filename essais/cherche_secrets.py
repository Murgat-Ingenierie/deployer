# Recherche de secrets (chercher_secrets.sh) avec le vrai gitleaks, qu'elle télécharge : python3 -I essais/cherche_secrets.py.
# Une exception de gitleaks.toml ne laisse passer que ce qu'elle nomme : mal écrite, elle tait tout un fichier. Sortie 1 s'il
# y a un écart.
import concurrent.futures, hashlib, os, subprocess, sys, tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UN, DEUX = (hashlib.md5(x).hexdigest() for x in (b"symfony", b"messagerie"))  # deux clés inventées, jamais écrites ici
CAS = (("projet Symfony neuf : passe", ".env.dev", f"###> symfony/framework-bundle ###\nAPP_SECRET={UN}\n", 0),
       ("une autre clé dans le même fichier : refusée", ".env.dev", f"APP_SECRET={UN}\nMAILER_API_KEY={DEUX}\n", 1),
       ("le même réglage, pour l'app en ligne : refusé", ".env.prod", f"APP_SECRET={UN}\n", 1),
       ("le même réglage, dans le fichier commun : refusé", ".env", f"APP_SECRET={UN}\n", 1))


def chercher(cas):
    titre, fichier, texte, attendu = cas
    with tempfile.TemporaryDirectory() as d:
        open(f"{d}/{fichier}", "w").write(texte)
        r = subprocess.run([f"{RACINE}/chercher_secrets.sh", d], capture_output=True, text=True, timeout=120)
    trouve = "::error::Secret écrit dans le code" in r.stdout
    return "" if (r.returncode, trouve) == (attendu, bool(attendu)) else f"{titre} : code {r.returncode}, attendu {attendu} : {r.stdout[-300:]}"


with concurrent.futures.ThreadPoolExecutor() as fils:
    if ecarts := [e for e in fils.map(chercher, CAS) if e]:
        print("\n".join(ecarts))
        sys.exit(1)
print("cherche_secrets : tout est conforme")
