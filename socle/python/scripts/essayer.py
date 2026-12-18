"""Essai local de l'app : « make essayer » (zone socle ; jamais dans l'image : .dockerignore).

Joue le rôle d'oauth2-proxy sur le poste. L'app tourne sur 127.0.0.1:8081 (uvicorn, par uv) ; ce
relais écoute sur 127.0.0.1:8080 et, à chaque requête, efface tout en-tête d'identité reçu puis
pose X-Auth-Request-Email, l'adresse de la personne d'essai : « make essayer email=... » (défaut
essai@exemple.fr). make la passe par l'environnement (email) ; ESSAI_EMAIL, posée dans le
terminal de la personne, reste lue si elle manque. La session de Claude ne pose aucune variable
(la garde refuse « NOM=valeur commande ») : elle passe par make.

Rôles : ceux que app/acces.py donne à cette adresse, comme en production ; l'app les lit
elle-même, et rien d'ici ne les change. Pour essayer un rôle, la personne relance make essayer
avec une adresse listée pour ce rôle (email=...). « roles= » est refusé avec cette explication :
un rôle posé par le relais n'existerait pas pour l'app déployée.

Variables obligatoires de deploy.json : les migrations passent par
scripts/migrer.py, comme « make migration » (valeurs fictives posées dans son seul processus) ;
l'app reçoit une valeur fictive pour chaque variable obligatoire absente ou vide de
l'environnement, dans son environnement à elle seulement, et la liste s'affiche. Les noms admis
viennent de la même source unique (.squelette/variables_reservees.toml, par migrer.noms_fictifs) :
un nom réservé ne reçoit jamais de valeur. Une vraie valeur se pose dans le terminal de la
personne avant make essayer.
Adresse à ouvrir : http://<nom>.localhost:8080 (APP_URL de l'app). Données : dossier donnees/.
"""

import ast
import http.client
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import ClassVar

RACINE = Path(__file__).resolve().parent.parent
DONNEES = RACINE / "donnees"
MIGRER = Path(__file__).resolve().with_name("migrer.py")
# Migrations par le lanceur du socle, comme « make migration » (arguments de uv run --locked).
MIGRATION = ("python", "-I", "-B", "scripts/migrer.py", "upgrade", "head")
VALEUR_FICTIVE = "valeur-factice-d-essai"
HOTE = "127.0.0.1"
PORT_RELAIS = 8080
PORT_APP = 8081
EMAIL_DEFAUT = "essai@exemple.fr"
ROLE_ADMIN_DEFAUT = "admin-apps"
LONGUEUR_EMAIL = 254
CORPS_MAX = 10 * 1024 * 1024
DELAI = 60
METHODES = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")
NOM_APP = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
# En-têtes propres à une connexion : jamais relayés.
SAUT = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-connection",
        "transfer-encoding",
        "te",
        "trailer",
        "upgrade",
        "proxy-authorization",
        "proxy-authenticate",
    }
)
IDENTITE = frozenset({"remote-user", "authorization", "forwarded", "x-real-ip"})


SANS_ROLES = (
    "roles= n'existe plus : les rôles viennent de app/acces.py, où chaque personne est listée "
    "par son e-mail (personnes= d'un rôle, admins= pour l'admin de l'app). Pour essayer un rôle, "
    "relance make essayer email=<une adresse listée pour ce rôle dans app/acces.py>."
)


@dataclass(frozen=True)
class Essai:
    nom_app: str
    role_admin: str
    email: str

    @property
    def hote(self) -> str:
        return f"{self.nom_app}.localhost:{PORT_RELAIS}"


def est_identite(nom: str) -> bool:
    """En-tête d'identité, sous toutes ses formes (casse, « _ » au lieu de « - »)."""
    normal = nom.lower().replace("_", "-")
    return normal.startswith(("x-auth-request-", "x-forwarded-")) or normal in IDENTITE


def lire_essai(environ: Mapping[str, str]) -> Essai:
    deploiement = json.loads((RACINE / "deploy.json").read_text(encoding="utf-8"))
    nom = deploiement.get("nom") if isinstance(deploiement, dict) else None
    if not isinstance(nom, str) or not NOM_APP.fullmatch(nom):
        raise ValueError("deploy.json : « nom » manquant ou invalide.")
    email = (environ.get("email") or environ.get("ESSAI_EMAIL") or EMAIL_DEFAUT).strip().lower()
    if len(email) > LONGUEUR_EMAIL or not EMAIL.fullmatch(email):
        raise ValueError(f"email invalide : « {email} » (ex. : email=essai@exemple.fr).")
    if environ.get("roles") or environ.get("ESSAI_ROLES"):
        raise ValueError(SANS_ROLES)
    return Essai(nom, environ.get("ROLE_ADMIN") or ROLE_ADMIN_DEFAUT, email)


def roles_listes(email: str, source: str) -> list[str] | None:
    """Rôles que app/acces.py (texte `source`) donne à cette adresse, « admin » pour admins= ;
    None si le fichier n'a pas la forme du socle (règle S19) : l'app le dira au démarrage."""
    try:
        arbre = ast.parse(source)
    except SyntaxError:
        return None
    appels = [n.value for n in arbre.body if isinstance(n, ast.Assign)]
    appel = appels[-1] if appels else None
    if not isinstance(appel, ast.Call):
        return None
    trouves: list[str] = []
    for argument in appel.keywords:
        valeur = argument.value
        if isinstance(valeur, ast.Call) and getattr(valeur.func, "id", "") == "Role":
            personnes = [m.value for m in valeur.keywords if m.arg == "personnes"]
            valeur = personnes[0] if personnes else ast.Tuple([])
        if not isinstance(valeur, ast.Tuple):
            return None
        adresses = {
            e.value.strip().lower()
            for e in valeur.elts
            if isinstance(e, ast.Constant) and isinstance(e.value, str)
        }
        if email in adresses:
            trouves.append("admin" if argument.arg == "admins" else str(argument.arg))
    return trouves


def decrire_roles(email: str) -> str:
    """Ce que make essayer dit des rôles de la personne d'essai."""
    try:
        source = (RACINE / "app" / "acces.py").read_text(encoding="utf-8")
    except OSError:
        source = ""
    roles = roles_listes(email, source)
    if roles is None:
        return "rôles : ceux de app/acces.py"
    if roles:
        return f"rôles d'après app/acces.py : {', '.join(roles)}"
    return (
        "aucun rôle dans app/acces.py ; pour essayer un rôle : make essayer email=<une adresse "
        "listée pour ce rôle dans app/acces.py>"
    )


def entetes_relayes(recus: Sequence[tuple[str, str]], essai: Essai) -> list[tuple[str, str]]:
    """En-têtes envoyés à l'app : ceux du navigateur sans identité, puis l'identité d'essai."""
    gardes = [
        (nom, valeur) for nom, valeur in recus if not est_identite(nom) and nom.lower() not in SAUT
    ]
    gardes.append(("X-Auth-Request-Email", essai.email))
    gardes.append(("Connection", "close"))
    return gardes


@dataclass(frozen=True)
class Reponse:
    statut: int
    raison: str
    entetes: list[tuple[str, str]]
    corps: bytes


def transmettre(methode: str, chemin: str, corps: bytes, entetes: list[tuple[str, str]]) -> Reponse:
    connexion = http.client.HTTPConnection(HOTE, PORT_APP, timeout=DELAI)
    try:
        connexion.putrequest(methode, chemin, skip_host=True, skip_accept_encoding=True)
        for nom, valeur in entetes:
            connexion.putheader(nom, valeur)
        connexion.endheaders(corps or None)
        reponse = connexion.getresponse()
        return Reponse(reponse.status, reponse.reason, reponse.getheaders(), reponse.read())
    finally:
        connexion.close()


class Relais(BaseHTTPRequestHandler):
    """Répond à chaque méthode HTTP par relayer() (do_GET, do_POST... posés plus bas)."""

    essai: ClassVar[Essai]
    server_version = "relais-essai"

    def relayer(self) -> None:
        refus = self.refus()
        if refus is not None:
            self.repondre(*refus)
            return
        longueur = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(longueur) if longueur > 0 else b""
        entetes = entetes_relayes(list(self.headers.items()), self.essai)
        try:
            reponse = transmettre(self.command, self.path, corps, entetes)
        except OSError:
            self.repondre(
                502,
                "L'app ne répond pas : elle démarre encore, ou elle s'est arrêtée "
                "(regarde le terminal de make essayer).",
            )
            return
        self.renvoyer(reponse)

    def refus(self) -> tuple[int, str] | None:
        hote = self.essai.hote
        if self.headers.get("Host", "") != hote:
            return 421, f"Ouvre http://{hote}/ : le relais d'essai ne sert que cette adresse."
        if not self.path.startswith("/"):
            return 400, "Requête invalide."
        if self.path.split("?", 1)[0] == "/oauth2/sign_out":
            return 200, (
                "Essai local : pas de déconnexion. Pour changer de personne, relance "
                "make essayer avec une autre adresse (make essayer email=...)."
            )
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            return 411, "Envoi par morceaux non pris en charge par le relais d'essai."
        longueur = self.headers.get("Content-Length") or "0"
        if not longueur.isdigit() or int(longueur) > CORPS_MAX:
            return 413, "Requête trop grosse pour le relais d'essai."
        return None

    def renvoyer(self, reponse: Reponse) -> None:
        self.send_response_only(reponse.statut, reponse.raison)
        self.log_request(reponse.statut)
        for nom, valeur in reponse.entetes:
            minuscule = nom.lower()
            if minuscule in SAUT or (minuscule == "content-length" and self.command != "HEAD"):
                continue
            self.send_header(nom, valeur)
        if self.command != "HEAD":
            self.send_header("Content-Length", str(len(reponse.corps)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(reponse.corps)

    def repondre(self, statut: int, texte: str) -> None:
        corps = texte.encode("utf-8")
        self.send_response_only(statut)
        self.log_request(statut)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)


for _methode in METHODES:
    setattr(Relais, f"do_{_methode}", Relais.relayer)


def charger_migrer() -> ModuleType:
    """scripts/migrer.py, chargé par son chemin (python -I ne met pas scripts/ dans sys.path)."""
    sys.dont_write_bytecode = True  # rien d'écrit dans scripts/ (zone socle)
    spec = importlib.util.spec_from_file_location("migrer_du_socle", MIGRER)
    if spec is None or spec.loader is None:
        raise ImportError(str(MIGRER))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def variables_fictives(environ: Mapping[str, str]) -> list[str]:
    """Variables obligatoires de deploy.json absentes ou vides dans `environ`, aux noms admis par
    la source unique (migrer.noms_fictifs) ; ValueError si cette source est absente ou mal
    formée."""
    try:
        deploiement = json.loads((RACINE / "deploy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []  # socle.reglages le dira, avec son message
    declarees = deploiement.get("variables", []) if isinstance(deploiement, dict) else []
    obligatoires = {
        d.get("nom")
        for d in (declarees if isinstance(declarees, list) else [])
        if isinstance(d, dict) and d.get("obligatoire") is True
    }
    remplies = {cle: valeur for cle, valeur in environ.items() if valeur}
    migrer = charger_migrer()
    try:
        noms: list[str] = migrer.noms_fictifs(remplies)
    except ValueError as erreur:
        raise ValueError(migrer.SOURCE_INVALIDE.format(detail=erreur)) from erreur
    return [nom for nom in noms if nom in obligatoires]


def environnement_app(essai: Essai, fictives: Sequence[str] = ()) -> dict[str, str]:
    """Environnement de l'app : celui du poste, sans réglage du socle, plus ceux de l'essai, le
    cache de uv propre à l'app (jamais le cache commun de la personne) et une valeur fictive
    pour chaque nom de `fictives` (variables_fictives)."""
    environnement = {
        cle: valeur
        for cle, valeur in os.environ.items()
        if not cle.startswith("SOCLE_") and cle not in ("APP_URL", "DATA_DIR", "PORT")
    }
    environnement.update(dict.fromkeys(fictives, VALEUR_FICTIVE))
    environnement.update(
        APP_URL=f"http://{essai.hote}",
        DATA_DIR=str(DONNEES),
        ROLE_ADMIN=essai.role_admin,
        UV_CACHE_DIR=str(RACINE / ".cache" / "uv"),
    )
    return environnement


def principal() -> int:
    uv = shutil.which("uv")
    if uv is None:
        print(
            "uv est absent : make essayer en a besoin. Demande à un dev de l'installer.",
            file=sys.stderr,
        )
        return 1
    try:
        essai = lire_essai(os.environ)
        fictives = variables_fictives(os.environ)
    except ValueError as erreur:
        print(erreur, file=sys.stderr)
        return 2
    DONNEES.mkdir(mode=0o700, exist_ok=True)
    migration = [uv, "run", "--locked", *MIGRATION]
    if subprocess.run(migration, cwd=RACINE, env=environnement_app(essai), check=False).returncode:
        print("Migrations impossibles : lis le message ci-dessus.", file=sys.stderr)
        return 1
    environnement = environnement_app(essai, fictives)
    Relais.essai = essai
    try:
        serveur = ThreadingHTTPServer((HOTE, PORT_RELAIS), Relais)
    except OSError as erreur:
        print(
            f"Port {PORT_RELAIS} indisponible ({erreur}) : un autre essai tourne ?", file=sys.stderr
        )
        return 1
    app = subprocess.Popen(
        [
            uv,
            "run",
            "--locked",
            "uvicorn",
            "app.principal:app",
            "--host",
            HOTE,
            "--port",
            str(PORT_APP),
            "--no-server-header",
            "--no-proxy-headers",
            "--reload",
            "--reload-dir",
            "app",
        ],
        cwd=RACINE,
        env=environnement,
    )
    roles = decrire_roles(essai.email)
    if fictives:
        print(
            f"\nValeurs fictives : {', '.join(fictives)} (variables obligatoires de deploy.json "
            "absentes de l'environnement). Pour essayer avec une vraie valeur, la personne la "
            "pose dans son terminal avant make essayer."
        )
    print(
        f"\nOuvre http://{essai.hote}/ (personne : {essai.email} ; {roles}).\n"
        "Une modification du code de app/ relance l'app toute seule ; sinon (gabarit, "
        "migration), arrête avec Ctrl+C puis relance make essayer.\n"
    )
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nEssai arrêté.")
    finally:
        serveur.server_close()
        app.terminate()
        app.wait(timeout=DELAI)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
