#!/usr/bin/env python3
# Repère la base de données d'un projet : moteurs probables avec leurs indices, et fichiers de base
# fournis par le projet (schéma, données de départ, export, SQLite). Affiché dans le résumé du workflow
# (deployer.yml), pour aider à comprendre un échec ; lecture seule : c'est « base » (deploy.json) qui compte.
#   detecter_base.py <dossier>
import itertools, os, re, sys

IGNORES = {".git", "node_modules", "vendor", "__pycache__", ".venv", "venv", "dist", "build", ".next", "target", ".claude"}
INSTALLE = r"(?:apk|apt-get|apt|yum|dnf|microdnf)\b[^\n]*"
MOTEURS = [  # moteur, ce qui le trahit dans le code, les dépendances ou la configuration
    ("mariadb", rf"{INSTALLE}\bmariadb(-server)?\b|\bmariadbd\b|mariadb-install-db|image:\s*[\"']?mariadb|\bmariadb://|[\"']mariadb[\"']\s*:"),
    ("mysql", rf"{INSTALLE}\b(default-)?mysql-server\b|\bmysqld\b|image:\s*[\"']?mysql|[\"']mysql2?[\"']\s*:|\bpymysql\b|mysqlclient|"
              r"mysql-connector|pdo_mysql|[\"']mysql:(host|dbname)=|\bmysql(\+\w+)?://"),
    ("postgres", rf"{INSTALLE}\bpostgresql(-\d+)?\b|image:\s*[\"']?(postgres|postgis)|[\"'](pg|pg-promise|postgres)[\"']\s*:|\bpsycopg|"
                 r"\basyncpg\b|pdo_pgsql|[\"']pgsql:|\bpostgres(ql)?(\+\w+)?://|provider\s*=\s*\"postgresql\""),
    ("mongodb", rf"{INSTALLE}\bmongodb(-org)?\b|\bmongod\b|image:\s*[\"']?mongo|[\"'](mongoose|mongodb)[\"']\s*:|\bpymongo\b|\bmongodb(\+srv)?://"),
    ("redis", rf"{INSTALLE}\bredis(-server)?\b|redis-server|image:\s*[\"']?redis|[\"'](redis|ioredis|bullmq)[\"']\s*:|^redis\b|\bredis://"),
    ("couchdb", r"image:\s*[\"']?couchdb|[\"'](nano|pouchdb)[\"']\s*:|\bcouchdb\b"),
    ("sqlite", r"[\"'](sqlite3|better-sqlite3)[\"']\s*:|\bsqlite3\.connect|\bsqlite:///|[\"']sqlite:|provider\s*=\s*\"sqlite\"|^sqlite3\b"),
]
FICHIER_BASE = re.compile(r"\.(sql|sql\.gz|dump|sqlite3?|db|rdb|archive)(\.\d{2,4})?$", re.I)  # .00, .01… : morceaux (split -d)
INITDB = re.compile(r"[\"']?([\w./-]+?)/?:/docker-entrypoint-initdb\.d")  # montage d'un docker-compose
CHARGE = re.compile(r"\b(?:mysql|mariadb|psql|sqlite3|mongorestore)\b[^\n]*?(?:<|-f|--file[= ]|\.read\s)\s*[\"']?([\w./-]+\.(?:sql|sql\.gz|dump|archive))")


def fichiers(dossier):
    for racine, dossiers, noms in os.walk(dossier):
        dossiers[:] = sorted(d for d in dossiers if d not in IGNORES)
        for nom in sorted(noms):
            yield os.path.relpath(os.path.join(racine, nom), dossier)


def detecter(dossier):
    indices, donnees, references = {}, {}, {}
    for chemin in itertools.islice(fichiers(dossier), 5000):
        complet = os.path.join(dossier, chemin)
        if os.path.islink(complet) or not os.path.isfile(complet):
            continue
        taille = os.path.getsize(complet)
        if FICHIER_BASE.search(chemin):
            donnees[chemin] = taille
            continue
        if taille > 300_000:
            continue
        with open(complet, "rb") as f:
            brut = f.read()
        if b"\0" in brut:
            continue
        texte = brut.decode("utf-8", "replace")
        for moteur, motif in MOTEURS:
            if m := re.search(motif, texte, re.I | re.M):
                ligne = texte[texte.rfind("\n", 0, m.start()) + 1:].split("\n", 1)[0].strip()
                indices.setdefault(moteur, []).append(f"{chemin} (« {ligne[:70]} »)")
        for m in INITDB.finditer(texte):  # dossier ou fichier monté pour la première initialisation
            cible = os.path.normpath(os.path.join(os.path.dirname(chemin), m.group(1)))
            references[cible] = f"monté dans docker-entrypoint-initdb.d par {chemin}"
        for m in CHARGE.finditer(texte):  # chemin du dépôt, ou dans le conteneur (/app/sql/x.sql)
            references[os.path.normpath(os.path.join(os.path.dirname(chemin), m.group(1)))] = f"chargé par {chemin}"
    lignes = []
    if indices:
        lignes.append("Moteurs repérés (indices, à confirmer en lisant le code) :")
        lignes += [f"- {moteur} : {', '.join(liste[:3])}" for moteur, liste in indices.items()]
    if donnees:
        lignes.append("Fichiers de base dans le projet :")
        for chemin, taille in sorted(donnees.items()):
            raison = next((r for c, r in references.items()
                           if chemin == c or chemin.startswith(c + "/") or (c.startswith("/") and c.endswith("/" + chemin))), "")
            note = "migration, appliquée par l'app" if "migration" in chemin.lower() else raison
            lignes.append(f"- {chemin} ({max(1, round(taille / 1024))} Ko){' : ' + note if note else ''}")
    return "\n".join(lignes) or "Aucun indice de base de données."


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        sys.exit("usage : detecter_base.py <dossier>")
    print(detecter(sys.argv[1]))
