"""Boîte noire : contrôle l'image finale lancée comme la plateforme (ARCHITECTURE.md §8.2).

Usage :
    python3 boite_noire.py --conteneur NOM --reseau NOM --nom-app NOM
                           [--port 8080] [--delai 30] [--format texte|github|json]

Le conteneur est lancé au préalable par lancer_conteneur.sh. La boîte noire parle HTTP à l'app
par son adresse sur le réseau interne et pilote docker (mesure de mémoire, redémarrage).
Constats au format du §7.1 ; codes : 0 aucun constat bloquant, 1 au moins un, 2 erreur d'usage.

Codes :
    B01  /healthz ne répond pas 200 {"etat": "ok"} dans le délai (démarrage)
    B02  sans identité, la page ne répond pas 401
    B03  identité forgée (en-tête interdit, e-mail doublé, groupes sans e-mail) : pas 401
    B04  avec identité (admin de la plateforme, qui a tous les rôles), / ne répond pas 200
    B05  Content-Security-Policy absente, doublée ou différente de la CSP du socle (nonce à part)
    B06  autre en-tête de sécurité du §5.6 absent ou différent (dont Cache-Control: no-store)
    B07  Set-Cookie dans une réponse
    B08  en-tête Access-Control-* dans une réponse
    B09  /docs, /redoc ou /openapi.json répond 200
    B10  POST avec Sec-Fetch-Site: cross-site : pas 403
    B11  POST sans Sec-Fetch-Site avec une Origin étrangère : pas 403
    B12  mémoire au repos au-delà de 40 % de la limite (ou mesure impossible)
    B13  après redémarrage, /healthz ne répond pas 200 dans le délai
"""

from __future__ import annotations

import argparse
import http.client
import ipaddress
import json
import re
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Protocol

# CSP du socle (§5.6), la même pour les deux techniques ; Next.js y ajoute un nonce par réponse
# (src/proxy.ts), qui n'autorise que ses propres scripts : retiré avant de comparer.
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)
NONCE = re.compile(r"(?<=script-src 'self') 'nonce-[A-Za-z0-9+/]{22}=='")
ENTETES_ATTENDUS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
    "x-frame-options": "DENY",
    "cross-origin-opener-policy": "same-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
    "cache-control": "no-store",
}
SEUIL_MEMOIRE = 40.0
CORPS_MAX = 2 * 1024 * 1024
EMAIL_ESSAI = "essai@exemple.fr"
IDENTITE = (("X-Auth-Request-Email", EMAIL_ESSAI),)
# L'admin de la plateforme passe toutes les gardes de rôle : / répond 200 même réservée à un rôle.
IDENTITE_ADMIN = (
    ("X-Auth-Request-Email", "admin@exemple.fr"),
    ("X-Auth-Request-Groups", "role:admin-apps"),
)
FORGES: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("X-Forwarded-Email", IDENTITE + (("X-Forwarded-Email", EMAIL_ESSAI),)),
    ("X-Forwarded-User", IDENTITE + (("X-Forwarded-User", "essai"),)),
    ("Remote-User", IDENTITE + (("Remote-User", "essai"),)),
    ("Authorization", IDENTITE + (("Authorization", "Bearer essai"),)),
    ("X_Auth_Request_Email", IDENTITE + (("X_Auth_Request_Email", EMAIL_ESSAI),)),
    ("deux X-Auth-Request-Email", IDENTITE + (("X-Auth-Request-Email", "autre@exemple.fr"),)),
    ("groupes sans e-mail", (("X-Auth-Request-Groups", "role:admin-apps"),)),
)
DOCUMENTATION = ("/docs", "/redoc", "/openapi.json")
MOTIF_NOM_DOCKER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
MOTIF_NOM_APP = re.compile(r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")

PHRASES = {
    "B01": "L'app ne démarre pas comme sur la plateforme ; Claude corrige.",
    "B02": "L'app s'ouvre sans connexion ; Claude corrige avant toute mise en ligne.",
    "B03": "L'app accepte une identité falsifiée ; Claude corrige avant toute mise en ligne.",
    "B04": "La page d'accueil ne s'affiche pas pour une personne connectée ; Claude corrige.",
    "B05": "Une protection du navigateur manque sur l'app ; Claude corrige.",
    "B06": "Une protection du navigateur manque sur l'app ; Claude corrige.",
    "B07": "L'app pose un cookie, ce que la plateforme interdit ; Claude corrige.",
    "B08": "L'app s'ouvre à d'autres sites, ce que la plateforme interdit ; Claude corrige.",
    "B09": "L'app expose sa documentation technique ; Claude corrige.",
    "B10": "L'app accepte des envois venus d'un autre site ; Claude corrige.",
    "B11": "L'app accepte des envois venus d'un autre site ; Claude corrige.",
    "B12": "L'app consomme trop de mémoire au repos ; Claude allège ce qui se charge au démarrage.",
    "B13": "L'app ne redémarre pas proprement ; Claude corrige.",
}


@dataclass(frozen=True, slots=True)
class Constat:
    code: str
    niveau: str
    chemin: str
    ligne: int
    message: str
    phrase: str


@dataclass(frozen=True, slots=True)
class Reponse:
    statut: int  # 0 : pas de réponse
    entetes: tuple[tuple[str, str], ...] = ()
    corps: bytes = b""
    erreur: str = ""

    def valeurs(self, nom: str) -> list[str]:
        return [valeur for cle, valeur in self.entetes if cle.lower() == nom.lower()]

    def decrire(self) -> str:
        return f"statut {self.statut}" if self.statut else f"pas de réponse ({self.erreur})"


class ErreurConteneur(Exception):
    """La commande docker a échoué."""


class Conteneur(Protocol):
    def url(self) -> str: ...
    def memoire_pourcent(self) -> float: ...
    def redemarrer(self) -> None: ...


class ConteneurDocker:
    """Conteneur piloté par la CLI docker (arguments en liste, jamais de shell)."""

    def __init__(self, nom: str, reseau: str, port: int = 8080) -> None:
        self.nom = nom
        self.reseau = reseau
        self.port = port

    def _docker(self, *arguments: str, delai: float = 60.0) -> str:
        try:
            resultat = subprocess.run(
                ["docker", *arguments],
                capture_output=True,
                text=True,
                timeout=delai,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ErreurConteneur(f"docker {arguments[0]} : {exc}") from exc
        if resultat.returncode != 0:
            detail = nettoyer(resultat.stderr.strip())
            raise ErreurConteneur(f"docker {arguments[0]} : code {resultat.returncode} {detail}")
        return resultat.stdout

    def url(self) -> str:
        sortie = self._docker(
            "inspect", "--type", "container", "--format", "{{json .NetworkSettings.Networks}}",
            self.nom,
        )
        try:
            adresse = ipaddress.ip_address(json.loads(sortie)[self.reseau]["IPAddress"])
        except (ValueError, KeyError, TypeError) as exc:
            raise ErreurConteneur(f"adresse du conteneur sur {self.reseau} introuvable") from exc
        hote = f"[{adresse}]" if adresse.version == 6 else str(adresse)
        return f"http://{hote}:{self.port}"

    def memoire_pourcent(self) -> float:
        sortie = self._docker("stats", "--no-stream", "--format", "{{.MemPerc}}", self.nom)
        try:
            return float(sortie.strip().rstrip("%"))
        except ValueError as exc:
            raise ErreurConteneur(f"mesure de mémoire illisible : {nettoyer(sortie)}") from exc

    def redemarrer(self) -> None:
        self._docker("restart", "-t", "10", self.nom, delai=90.0)


def nettoyer(texte: str, limite: int = 200) -> str:
    """Rend affichable sur une ligne une valeur venue de l'app."""
    propre = "".join(c if c.isprintable() else "?" for c in texte)
    return propre if len(propre) <= limite else propre[:limite] + "…"


def requete(
    base: str,
    methode: str,
    chemin: str,
    entetes: Sequence[tuple[str, str]] = (),
    *,
    hote: str,
    delai: float = 5.0,
) -> Reponse:
    """Requête HTTP brute : en-têtes envoyés tels quels (doublons et « _ » compris)."""
    adresse = urllib.parse.urlsplit(base)
    connexion = http.client.HTTPConnection(adresse.hostname or "", adresse.port, timeout=delai)
    try:
        connexion.putrequest(methode, chemin, skip_host=True, skip_accept_encoding=True)
        connexion.putheader("Host", hote)
        for nom, valeur in entetes:
            connexion.putheader(nom, valeur)
        if methode == "POST":
            connexion.putheader("Content-Type", "application/x-www-form-urlencoded")
            connexion.putheader("Content-Length", "0")
        connexion.endheaders()
        reponse = connexion.getresponse()
        corps = reponse.read(CORPS_MAX)
        return Reponse(reponse.status, tuple(reponse.getheaders()), corps)
    except (OSError, http.client.HTTPException) as exc:
        return Reponse(0, erreur=type(exc).__name__)
    finally:
        connexion.close()


class BoiteNoire:
    def __init__(
        self,
        conteneur: Conteneur,
        nom_app: str,
        *,
        delai_demarrage: float = 30.0,
        attente_repos: float = 3.0,
    ) -> None:
        self.conteneur = conteneur
        self.nom_app = nom_app
        self.hote = f"{nom_app}.exemple.invalid"
        self.origine = f"https://{self.hote}"
        self.delai_demarrage = delai_demarrage
        self.attente_repos = attente_repos
        self.constats: list[Constat] = []

    def constat(self, code: str, chemin: str, message: str) -> None:
        nouveau = Constat(code, "bloquant", chemin, 0, message, PHRASES[code])
        if nouveau not in self.constats:
            self.constats.append(nouveau)

    def envoyer(
        self, methode: str, chemin: str, entetes: Sequence[tuple[str, str]] = ()
    ) -> Reponse:
        try:
            base = self.conteneur.url()
        except ErreurConteneur as exc:
            return Reponse(0, erreur=nettoyer(str(exc)))
        return requete(base, methode, chemin, entetes, hote=self.hote)

    def attendre_sante(self) -> tuple[Reponse | None, str]:
        """Interroge /healthz jusqu'au délai ; renvoie la réponse valide ou la dernière raison."""
        fin = time.monotonic() + self.delai_demarrage
        raison = "aucune réponse"
        while True:
            reponse = self.envoyer("GET", "/healthz")
            if reponse.statut == 200 and self.sante_valide(reponse):
                return reponse, ""
            raison = reponse.decrire() if reponse.statut != 200 else "corps inattendu"
            if time.monotonic() >= fin:
                return None, raison
            time.sleep(0.5)

    def sante_valide(self, reponse: Reponse) -> bool:
        try:
            donnees = json.loads(reponse.corps)
        except ValueError:
            return False
        return (
            isinstance(donnees, dict)
            and donnees.get("etat") == "ok"
            and donnees.get("app") == self.nom_app
        )

    def verifier_entetes(self, chemin: str, reponse: Reponse) -> None:
        if reponse.statut == 0:
            return
        csp = reponse.valeurs("content-security-policy")
        if [NONCE.sub("", valeur) for valeur in csp] != [CSP]:
            recu = nettoyer(" | ".join(csp)) or "absente"
            self.constat(
                "B05", chemin,
                f"{chemin} : Content-Security-Policy reçue « {recu} », attendu celle du "
                "socle, qui la pose sur chaque réponse : ne la contourne pas.",
            )
        for nom, attendu in ENTETES_ATTENDUS.items():
            valeurs = reponse.valeurs(nom)
            if valeurs != [attendu]:
                recu = nettoyer(" | ".join(valeurs)) or "absent"
                self.constat(
                    "B06", chemin,
                    f"{chemin} : en-tête {nom} reçu « {recu} », attendu « {attendu} » (§5.6).",
                )
        if reponse.valeurs("set-cookie"):
            self.constat(
                "B07", chemin,
                f"{chemin} : la réponse pose un cookie. L'identité vient de la plateforme : "
                "aucun cookie, aucune session maison.",
            )
        croisees = sorted(
            {cle.lower() for cle, _ in reponse.entetes if cle.lower().startswith("access-control-")}
        )
        if croisees:
            self.constat(
                "B08", chemin,
                f"{chemin} : en-têtes {nettoyer(', '.join(croisees))} présents. Pas de CORS : "
                "l'app ne sert que sa propre origine.",
            )

    def verifier_acces(self) -> None:
        sans = self.envoyer("GET", "/")
        self.verifier_entetes("/", sans)
        if sans.statut != 401:
            self.constat(
                "B02", "/",
                f"/ sans identité : {sans.decrire()}, attendu 401. Chaque page passe par le "
                "contrôle d'identité du socle.",
            )
        for description, entetes in FORGES:
            forgee = self.envoyer("GET", "/", entetes)
            self.verifier_entetes("/", forgee)
            if forgee.statut != 401:
                self.constat(
                    "B03", "/",
                    f"/ avec identité forgée ({description}) : {forgee.decrire()}, attendu 401. "
                    "Seul le socle lit l'identité : n'accède jamais aux en-têtes.",
                )
        avec = self.envoyer("GET", "/", IDENTITE_ADMIN)
        self.verifier_entetes("/", avec)
        if avec.statut != 200:
            self.constat(
                "B04", "/",
                f"/ avec identité (admin) : {avec.decrire()}, attendu 200. "
                "Lis le journal de l'app.",
            )
        for chemin in DOCUMENTATION:
            documentation = self.envoyer("GET", chemin, IDENTITE_ADMIN)
            if documentation.statut == 200:
                self.constat(
                    "B09", chemin,
                    f"{chemin} répond 200 : le socle la désactive, ne la rétablis pas.",
                )

    def verifier_meme_origine(self) -> None:
        croise = self.envoyer("POST", "/", IDENTITE + (("Sec-Fetch-Site", "cross-site"),))
        self.verifier_entetes("/", croise)
        if croise.statut != 403:
            self.constat(
                "B10", "/",
                f"POST / avec Sec-Fetch-Site: cross-site : {croise.decrire()}, attendu 403 : "
                "le socle refuse toute écriture venue d'un autre site.",
            )
        etranger = self.envoyer(
            "POST", "/", IDENTITE + (("Origin", "https://ailleurs.exemple.invalid"),)
        )
        self.verifier_entetes("/", etranger)
        if etranger.statut != 403:
            self.constat(
                "B11", "/",
                f"POST / avec une Origin étrangère : {etranger.decrire()}, attendu 403 : "
                "le socle refuse toute écriture venue d'un autre site.",
            )

    def verifier_memoire(self) -> None:
        time.sleep(self.attente_repos)
        try:
            pourcent = self.conteneur.memoire_pourcent()
        except ErreurConteneur as exc:
            message = f"Mémoire au repos non mesurable : {nettoyer(str(exc))}."
            self.constat("B12", "conteneur", message)
            return
        if pourcent > SEUIL_MEMOIRE:
            self.constat(
                "B12", "conteneur",
                f"Mémoire au repos : {pourcent:.1f} % de la limite, seuil {SEUIL_MEMOIRE:.0f} %. "
                "Ne charge rien de lourd à l'import ni au démarrage.",
            )

    def verifier_redemarrage(self) -> None:
        try:
            self.conteneur.redemarrer()
        except ErreurConteneur as exc:
            self.constat("B13", "/healthz", f"Redémarrage impossible : {nettoyer(str(exc))}.")
            return
        reponse, raison = self.attendre_sante()
        if reponse is None:
            self.constat(
                "B13", "/healthz",
                f"Après redémarrage, /healthz : {raison} en {self.delai_demarrage:.0f} s, "
                "attendu 200. L'app doit redémarrer sur une base existante.",
            )

    def controler(self) -> list[Constat]:
        sante, raison = self.attendre_sante()
        if sante is None:
            self.constat(
                "B01", "/healthz",
                f"/healthz : {raison} en {self.delai_demarrage:.0f} s, attendu 200 avec "
                f'{{"etat": "ok", "app": "{self.nom_app}"}}. Lis le journal de l\'app.',
            )
            return self.constats
        self.verifier_entetes("/healthz", sante)
        self.verifier_acces()
        self.verifier_meme_origine()
        self.verifier_memoire()
        self.verifier_redemarrage()
        return self.constats


def echapper_donnee(texte: str) -> str:
    return texte.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def echapper_propriete(texte: str) -> str:
    return echapper_donnee(texte).replace(":", "%3A").replace(",", "%2C")


def formater(constats: list[Constat], format_sortie: str) -> str:
    """Constats au format du §7.1 (une ligne chacun, ou un objet JSON)."""
    if format_sortie == "json":
        bloquant = any(c.niveau == "bloquant" for c in constats)
        return json.dumps(
            {"constats": [asdict(c) for c in constats], "bloquant": bloquant}, ensure_ascii=False
        )
    lignes = []
    for c in constats:
        if format_sortie == "github":
            commande = "error" if c.niveau == "bloquant" else "warning"
            proprietes = f"title={echapper_propriete(c.code)}"
            if c.ligne > 0:
                proprietes = (
                    f"file={echapper_propriete(c.chemin)},line={c.ligne},{proprietes}"
                )
            message = f"{c.message} — Pour la personne : {c.phrase}"
            lignes.append(f"::{commande} {proprietes}::{echapper_donnee(message)}")
        else:
            lignes.append(
                f"{c.chemin}:{c.ligne}: {c.code} [{c.niveau}] {c.message} "
                f"— Pour la personne : {c.phrase}"
            )
    return "\n".join(lignes)


def nom_docker(valeur: str) -> str:
    if not MOTIF_NOM_DOCKER.fullmatch(valeur):
        raise argparse.ArgumentTypeError(f"nom docker invalide : {valeur!r}")
    return valeur


def nom_app(valeur: str) -> str:
    if not MOTIF_NOM_APP.fullmatch(valeur):
        raise argparse.ArgumentTypeError(f"nom d'app invalide : {valeur!r}")
    return valeur


def analyser_arguments(arguments: list[str] | None) -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(description="Boîte noire de l'image finale d'une app.")
    analyseur.add_argument("--conteneur", required=True, type=nom_docker)
    analyseur.add_argument("--reseau", required=True, type=nom_docker)
    analyseur.add_argument("--nom-app", required=True, type=nom_app)
    analyseur.add_argument("--port", type=int, default=8080)
    analyseur.add_argument("--delai", type=float, default=30.0, help="secondes pour /healthz")
    analyseur.add_argument("--format", choices=("texte", "github", "json"), default="texte")
    return analyseur.parse_args(arguments)


def principal(arguments: list[str] | None = None) -> int:
    options = analyser_arguments(arguments)
    conteneur = ConteneurDocker(options.conteneur, options.reseau, options.port)
    boite = BoiteNoire(conteneur, options.nom_app, delai_demarrage=options.delai)
    constats = boite.controler()
    if constats or options.format == "json":
        print(formater(constats, options.format))
    else:
        print("Boîte noire : aucun constat.")
    return 1 if any(c.niveau == "bloquant" for c in constats) else 0


if __name__ == "__main__":
    sys.exit(principal())
