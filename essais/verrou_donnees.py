# Verrou des données (plateforme/pre-push), avec de vrais dépôts git et sans GitHub : python3 -I essais/verrou_donnees.py.
# Chaque cas a son « GitHub » (dépôt nu) et son dossier d'app, relié par les commandes mêmes de relier.txt ; un faux curl rend
# le crochet de ce dépôt-ci. Sortie 1 s'il y a un écart. Tourne aussi sous Windows (Git Bash) et macOS : verrou.yml.
import concurrent.futures, gzip, io, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, zipfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/")
WINDOWS = os.name == "nt"
BASH = shutil.which("bash")  # sous Windows, « bash » tout court serait celui de WSL, pas Git Bash
ecarts = []


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


def lire(chemin):
    return open(os.path.join(RACINE, chemin), encoding="utf-8").read()


RELIER = lire("plateforme/tableau/relier.txt")
POSER = re.search(r'^ +(verrou=.*\n.*echo "Verrou posé")$', RELIER, re.M)[1]
FAUX_CURL = f'''#!/bin/sh
[ -z "$PANNE" ] || exit 22
for adresse; do :; done
cat "{RACINE}/${{adresse##*/deployer/main/}}"
'''


def zip_de(*noms):
    sortie = io.BytesIO()
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as z:
        for nom in noms:
            z.writestr(nom, "contenu " * 50)
    return sortie.getvalue()


def base_sqlite():
    with tempfile.TemporaryDirectory() as d:
        b = sqlite3.connect(f"{d}/b")
        b.execute("create table clients (nom text)"), b.execute("insert into clients values ('Exemple')"), b.commit(), b.close()
        return open(f"{d}/b", "rb").read()


BASE, EXCEL, CODE = base_sqlite(), zip_de("[Content_Types].xml", "xl/workbook.xml"), "print('app')\n"
ODS = zip_de("content.xml") + b"mimetypeapplication/vnd.oasis.opendocument.spreadsheet"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 400
GROS_CSV = "nom;montant\n" + "Exemple;12\n" * 6000


class Projet:
    """Un dépôt sur « GitHub », dont main contient ces fichiers, et un dossier d'app relié à lui."""

    def __init__(self, d, sur_main=None, avant=None):
        self.d, self.app, self.distant = d, f"{d}/app", f"{d}/github.git"
        os.makedirs(f"{d}/bin"), os.makedirs(self.app)
        with open(f"{d}/bin/curl", "w") as f:
            f.write(FAUX_CURL)
        os.chmod(f"{d}/bin/curl", 0o755)
        git = {"core.autocrlf": "true", "core.safecrlf": "false"} if WINDOWS else {}  # comme Git pour Windows, sans ses avertissements
        self.env = {**(os.environ if WINDOWS else {}), "PATH": os.pathsep.join([f"{d}/bin", os.environ["PATH"]]), "HOME": d, "GIT_CONFIG_COUNT": str(len(git)),
                    **{f"GIT_CONFIG_{q}_{n}": v for n, reglage in enumerate(git.items()) for q, v in zip(("KEY", "VALUE"), reglage)}, "LC_ALL": "C.UTF-8", **{f"GIT_{q}_{c}": v for q in ("AUTHOR", "COMMITTER") for c, v in (("NAME", "x"), ("EMAIL", "x@exemple.fr"))}}
        self.sh(f"git init -q --bare -b main {self.distant}; git init -q -b main ../amorce")
        for nom, contenu in {"CLAUDE.md": "# app\n", **(sur_main or {})}.items():
            self.ecrire(f"../amorce/{nom}", contenu)
        self.sh(f"cd ../amorce && git add -A && git commit -qm Amorce && git push -q {self.distant} main")
        if avant:
            avant(self)
        self.sh(f"git init -q -b main; git remote add origin {self.distant}; git fetch -q --prune origin")
        self.pose = self.sh(POSER)[1]

    def sh(self, commande, **env):
        r = subprocess.run([BASH, "-c", commande], cwd=self.app, env={**self.env, **env}, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=300)
        return r.returncode, r.stdout + r.stderr

    def ecrire(self, nom, contenu):
        chemin = os.path.join(self.app, nom)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "wb") as f:
            f.write(contenu if isinstance(contenu, bytes) else contenu.encode())

    def commit(self, **fichiers):
        for nom, contenu in fichiers.items():
            self.ecrire(nom, contenu)
        verifier("commit", self.sh("git add -A && git commit -qm Sujet"), (0, ""))

    def envoyer(self, commande="git push -q origin HEAD:pret/sujet"):
        """(envoyé ?, fichiers refusés, message)"""
        avant = self.sur_github()
        code, texte = self.sh(commande)
        if code:
            verifier("refus : GitHub n'a rien reçu", (self.sur_github(), "ENVOI REFUSÉ" in texte), (avant, True))
        return code == 0, re.findall(r"^  - (.+?) \(", texte, re.M), texte

    def sur_github(self):
        return self.sh(f"git -C {self.distant} for-each-ref; git -C {self.distant} cat-file --batch-all-objects --batch-check")[1]


def suivre(p, texte, fichiers):
    """Les commandes de l'étape 2 du message, à la lettre."""
    commandes = [re.split(r"  +\(", li.strip())[0] for li in texte.split("puis renvoie :\n")[1].splitlines() if li.startswith("   git ")]
    return len(commandes), p.sh(" && ".join(commandes).replace("<ces fichiers>", fichiers).replace("<ce qui change>", "Sujet").replace("git commit", "git commit -q"))


def neuf(d, **options):
    p = Projet(d, **options)
    p.sh("git switch -q main && git switch -q -c premiere-version")
    return p


# --- Les cas : chacun reçoit un dossier vide -------------------------------------------------------------

def pousse_tout(d):
    p = neuf(d)
    p.commit(**{"main.py": CODE, "base/stock.db": BASE, "Clients 2026.xlsx": EXCEL, "exports/clients.csv": "nom\nExemple\n"})
    envoye, fichiers, texte = p.envoyer()
    verifier("« pousse tout » : refusé, base et classeur nommés", (envoye, sorted(fichiers)), (False, ["Clients 2026.xlsx", "base/stock.db"]))
    verifier("message : pourquoi, « Charger une base », et l'issue avec l'accord de la personne", [m in texte for m in ("pousse\ntout", "Charger une base", "Avec son accord", "--no-verify")], [True] * 4)
    p.ecrire(".gitignore", "*.db\n*.xlsx\nexports/\n")  # le petit CSV, pas vu par le verrou, ne doit pas partir non plus
    verifier("message suivi", suivre(p, texte, "'base/stock.db' 'Clients 2026.xlsx'"), (4, (0, "A  .gitignore\nA  main.py\n")))
    verifier("message suivi : envoyé, sans les données, toujours sur l'ordinateur",
             (p.envoyer()[:2], p.sh("git ls-tree -r --name-only origin/pret/sujet")[1].split(), os.path.exists(f"{p.app}/base/stock.db")), ((True, []), [".gitignore", "CLAUDE.md", "main.py"], True))


def historique(d):
    p = neuf(d)
    p.commit(**{"main.py": CODE, "clients.xlsx": EXCEL})
    p.sh("git rm -q clients.xlsx && git commit -qm 'Retire les données'")
    envoye, fichiers, texte = p.envoyer()
    verifier("ajouté puis retiré : refusé", (envoye, fichiers), (False, ["clients.xlsx"]))
    verifier("message suivi, fichier déjà retiré", suivre(p, texte, "clients.xlsx"), (4, (0, "A  main.py\n")))
    verifier("message suivi, fichier déjà retiré : envoyé", p.envoyer(), (True, [], ""))
    p = neuf(f"{d}/2")
    p.commit(**{"ventes.csv": GROS_CSV})
    p.sh("git mv ventes.csv ventes.dat && git commit -qm Renomme")
    verifier("gros CSV renommé dans un commit suivant : refusé sous son premier nom", p.envoyer()[:2], (False, ["ventes.csv"]))
    p = neuf(f"{d}/3")
    p.commit(**{"main.py": CODE})
    p.sh("git switch -q -c autre main")
    p.commit(**{"page.py": CODE})
    p.ecrire("clients.db", BASE)
    verifier("ajouté pendant une fusion : refusé", (p.sh("git merge -q --no-commit premiere-version && git add -A && git commit -qm Fusion")[0], p.envoyer()[:2]), (0, (False, ["clients.db"])))


def nom_qui_ment(d):
    p = neuf(d)
    faux = {"a.txt": BASE, "b.bin": EXCEL, "c.dat": ODS, "d": b"%PDF-1.7\n", "e.js": gzip.compress(b"x"), "f.data": b"\xd0\xcf\x11\xe0" + bytes(600), "g.css": b"PGDMP\x01", "h.png": b"REDIS0011"}
    p.commit(**faux)
    envoye, fichiers, texte = p.envoyer()
    verifier("nom qui ment : le contenu tranche", (envoye, sorted(fichiers)), (False, sorted(faux)))
    verifier("nom qui ment : la nature est dite", ("a.txt (base de données)" in texte, "b.bin (classeur)" in texte, "c.dat (classeur)" in texte), (True, True, True))


def par_le_nom(d):
    p = neuf(d)
    refuses = {"gros.csv": GROS_CSV, "gros.json": json.dumps(["x" * 60000]), "gros.sql": "-- x\n" * 11000, "x.sql.gz.00": b"x", "x.sql.gz.01": b"x", "b.sqlite3-wal": b"x", "Relevé d'août.XLS": b"x",
               "facture.pdf": b"x", "Budget.pptx": b"x", **({} if WINDOWS else {'gui"llemet.db': b"x", "a\\c.db": b"x"})}  # noms impossibles sous Windows
    p.commit(**refuses)
    envoye, fichiers, _ = p.envoyer()
    verifier("gros textes, morceaux, journal SQLite, accents et guillemets : refusés", (envoye, sorted(re.sub(r"\\(.)", r"\1", f.strip('"')) for f in fichiers)), (False, sorted(refuses)))
    p = neuf(f"{d}/2")
    p.commit(**{f"{n:02}.db": f"x{n}" for n in range(23)})
    _, fichiers, texte = p.envoyer()
    verifier("longue liste : 20 fichiers, puis combien d'autres", (len(fichiers), "  - et 3 autres" in texte), (20, True))


def ordinaire(d):
    p = neuf(d)
    p.commit(**{"main.py": CODE, "essais/clients.csv": "nom\nExemple\n", "base/schema.sql": "create table a (b int);\n", "static/logo.png": PNG, "package-lock.json": json.dumps(["x" * 60000]), "requirements-dev.txt": "a==1 --hash=sha256:0\n" * 3000,
                "xlsx.js": "var p='xl/workbook.xml';" * 3000, "outil.jar": zip_de("META-INF/MANIFEST.MF"), "vide.db": "", "données/lisez moi.md": "PK\n"})
    verifier("petit CSV, schéma, image, dépendances, code qui parle d'Excel, .jar : envoyés", p.envoyer("git push -q -u origin HEAD"), (True, [], ""))
    verifier("rien de neuf : rien à dire", p.envoyer(), (True, [], ""))
    p.commit(**{"base.db": BASE})
    verifier("branche supprimée sur GitHub : passe", (p.envoyer("git push -q origin --delete premiere-version")), (True, [], ""))
    verifier("étiquette : regardée aussi", p.envoyer("git tag -a v1 -m v1 && git push -q origin v1")[:2], (False, ["base.db"]))


def deja_sur_main(d):
    p = neuf(d, sur_main={"base/stock.sql.gz": gzip.compress(b"insert"), "main.py": CODE})
    p.commit(**{"page.py": CODE + "#"})
    verifier("base déjà sur main : l'app se met à jour comme avant", p.envoyer(), (True, [], ""))
    p.sh("git mv base/stock.sql.gz base/depart.sql.gz && git commit -qm Range")
    verifier("base déjà sur main, déplacée : passe", p.envoyer(), (True, [], ""))
    # Un autre sujet est arrivé sur main avec une base ; la branche se met à jour.
    p.ecrire("../amorce/autre.db", BASE)
    p.sh(f"cd ../amorce && git add -A && git commit -qm Autre && git push -q {p.distant} main")
    verifier("fusion de main dans la branche", p.sh("git fetch -q && git merge -q --no-edit origin/main")[0], 0)
    verifier("données venues de main : passent, même par l'adresse", p.envoyer(f"git push -q {p.distant} HEAD:pret/sujet"), (True, [], ""))
    p.sh("git switch -q -C suite origin/main")
    p.commit(**{"base/stock.sql.gz": gzip.compress(b"vraies ventes"), "page2.py": CODE})
    envoye, fichiers, texte = p.envoyer("git push -q origin HEAD:pret/suite")
    verifier("base déjà sur main, plus récente : refusée", (envoye, fichiers), (False, ["base/stock.sql.gz"]))
    verifier("message suivi, base déjà sur main", suivre(p, texte, "base/stock.sql.gz"), (4, (0, " M base/stock.sql.gz\nA  page2.py\n")))
    verifier("message suivi, base déjà sur main : sa version y reste", (p.envoyer("git push -q origin HEAD:pret/suite")[0], p.sh("git diff --name-only origin/main origin/pret/suite")[1].split()), (True, ["page2.py"]))


def app_deja_faite(d):
    def avant(p):
        p.sh("git init -q -b travail")
        p.commit(**{"main.py": CODE, "data/app.db": BASE, "CLAUDE.md": "# à moi\n"})

    p = Projet(d, avant=avant)
    p.ecrire(".gitignore", "data/\n")
    p.sh("git add -A && git commit -qm Tout")
    recette = RELIER.split("depuis la branche qui le contient :\n", 1)[1].split("\n5. ", 1)[0]
    commandes = [re.split(r"  +\(", li.strip())[0] for li in recette.splitlines() if li.strip().startswith("git ")]
    verifier("première version : recette de relier.txt", (len(commandes), p.sh(" && ".join(commandes))[0]), (5, 0))
    verifier("première version d'une app déjà faite, ses données dans .gitignore : envoyée", p.envoyer(), (True, [], ""))
    verifier("ses données restent sur l'ordinateur, pas sur GitHub", (os.path.exists(f"{p.app}/data/app.db"), p.sh("git ls-tree -r --name-only origin/pret/sujet")[1].split()), (True, [".gitignore", "CLAUDE.md", "main.py"]))
    verifier("ancien historique, qui les contient : refusé", p.envoyer("git push -q origin avant-github/travail")[:2], (False, ["data/app.db"]))


def accord(d):
    p = neuf(d)
    p.commit(**{"modele.xlsx": EXCEL})
    verifier("modèle vide : refusé, puis envoyé avec l'accord, puis plus redemandé",
             [p.envoyer(c)[0] for c in ("git push -q -u origin HEAD", "git push -q --no-verify -u origin HEAD", "git push -q origin HEAD:pret/sujet")], [False, True, True])


def pose(d):
    p = neuf(d)
    crochet = f"{p.app}/.git/hooks/pre-push"
    verifier("posé par relier.txt", (p.pose, open(crochet).read() == lire("plateforme/pre-push"), os.access(crochet, os.X_OK)), ("Verrou posé\n", True, True))
    verifier("téléchargement raté : pas de « Verrou posé », l'ancien reste", (p.sh(POSER, PANNE="1"), os.access(crochet, os.X_OK)), ((22, ""), True))
    p.ecrire("bin/awk", "#!/bin/sh\nexit 127\n")
    p.commit(**{"main.py": CODE})
    verifier("awk en panne : refusé plutôt que pas regardé", p.envoyer(f"chmod +x bin/awk; PATH=$PWD/bin:$PATH git push -q origin HEAD")[0], False)
    open(crochet, "w").write("#!/bin/sh\n")
    verifier("accès redonné : remis à jour", (p.sh(POSER), open(crochet).read() == lire("plateforme/pre-push")), ((0, "Verrou posé\n"), True))
    p = neuf(f"{d}/socle", sur_main={".claude/hooks/pre-push": "#!/bin/sh\n# celui de l'app\n"})
    verifier("app du socle : sa propre copie, celle que sa garde connaît, même sans réseau", (p.sh(POSER, PANNE="1"), open(f"{p.app}/.git/hooks/pre-push").read()), ((0, "Verrou posé\n"), "#!/bin/sh\n# celui de l'app\n"))


# --- Les textes ------------------------------------------------------------------------------------------

TEXTES = {f: " ".join(lire(f).split()) for f in ("GUIDE-CLAUDE.md", "CONSIGNE.md", "README.md", "plateforme/CLAUDE-projet.md", "plateforme/tableau/relier.txt")}
verifier("même commande pour poser le verrou dans le guide", " ".join(POSER.split()) in TEXTES["GUIDE-CLAUDE.md"], True)
verifier("relier.txt : le verrou d'abord, l'envoi ensuite", RELIER.index("verrou=") < RELIER.index("git push"), True)
verifier("aucun texte n'envoie encore des données par le dépôt", [f for f, t in TEXTES.items() if re.search(r"chemin normal|export complet|mets l'export dans|\bcoupe-le\b|données réelles volumineuses", t)], [])
verifier("la règle, dans tout ce que lit le Claude d'une personne", [f for f, t in TEXTES.items() if "pousse tout" not in t or "dans le code" not in t], [])
verifier("son rôle de développeur, partout aussi", [f for f, t in TEXTES.items() if "Ton rôle" not in t], [])
verifier("toujours un site web, dans le guide et la marche à suivre", [f for f in ("GUIDE-CLAUDE.md", "plateforme/tableau/relier.txt") if "L'app est toujours un site web" not in TEXTES[f].replace("*", "")], [])

CAS = (pousse_tout, historique, nom_qui_ment, par_le_nom, ordinaire, deja_sur_main, app_deja_faite, accord, pose)
with tempfile.TemporaryDirectory(ignore_cleanup_errors=WINDOWS) as racine, concurrent.futures.ThreadPoolExecutor(6) as pool:
    for cas in [pool.submit(cas, f"{racine}/{cas.__name__}".replace("\\", "/")) for cas in CAS]:
        cas.result()

if ecarts:
    # « ::error:: » : lisible sur la page de l'essai chez GitHub, sans ouvrir son journal.
    print("\n".join(("::error::" if "GITHUB_ACTIONS" in os.environ else "") + e.replace("\n", " ") for e in ecarts))
    sys.exit(1)
print("verrou_donnees : tout est conforme")
