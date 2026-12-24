"""État de la session de Claude sur ce poste (zone socle : ne pas modifier).

Ce que ni git status ni la CI ne voient, parce que rien n'est versionné :
- .claude/settings.local.json qui ne se borne pas à des permissions (il peut couper les hooks :
  disableAllHooks, hooks, env...) ;
- un crochet actif dans .git/hooks (il s'exécute à chaque commit, sans protection), sauf le verrou
  des données de la plateforme (pre-push, reconnu à son empreinte) ;
- une configuration git locale qui fait exécuter un programme (core.fsmonitor, core.hooksPath,
  filtres, core.sshCommand, include...) : seule une liste de réglages sûrs est admise, avec la
  clé du projet (core.sshCommand, à la valeur exacte que pose la plateforme) ;
- un détour de git : .git/objects/info/alternates (objets lus ailleurs), une définition de
  distant à l'ancienne dans .git/remotes/ ou .git/branches/ (git push origin partirait vers le
  dépôt qu'elle nomme, dont les crochets tournent sur le poste), et, dans un .git ordinaire,
  .git/commondir ou .git/gitdir (dépôt lu ailleurs) ;
- un fichier de consignes ou de réglages de Claude ailleurs qu'à sa place (CLAUDE.md et .claude/
  de la racine, fournis par le socle) : CLAUDE.md, CLAUDE.local.md, AGENTS.md, .mcp.json ou
  .claude/ dans un sous-dossier, fichiers ignorés par git compris. Claude le lirait comme des
  consignes ; du code lancé par la session (tests, essais) a pu l'écrire. .git/ n'est pas
  parcouru (la garde refuse d'y lire). Dans les dossiers d'outils (.venv/ et .cache/ ;
  node_modules/ et .next/ : _technique.py), dont les paquets peuvent livrer leur AGENTS.md, seuls
  comptent les noms que Claude Code charge de lui-même : CLAUDE.md, CLAUDE.local.md et .claude/ ;
- un lien symbolique vers un dossier hors de l'app (la recherche ne le suit pas). Les liens que
  contiennent les dossiers d'outils ne sont pas signalés : uv et npm les écrivent eux-mêmes,
  peut-être en chemin absolu (une copie de l'app garderait des liens vers le cache d'origine), et
  la garde refuse déjà toute lecture à travers un lien.

Utilisé par la garde (avant chaque action : consignes ; avant chaque commande : état de git), par
les hooks de début de session et de fin de tour, et par « make verifier » (app Python) :
python3 -I -B -S .claude/hooks/_etat_session.py (alertes sur la sortie d'erreur, code 1).
Un hook coupé par settings.local.json ne tourne plus : make verifier reste alors le témoin.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HOOKS = str(Path(__file__).resolve().parent)
if HOOKS not in sys.path:
    sys.path.insert(0, HOOKS)
TECHNIQUE = importlib.import_module("_technique").TECHNIQUE
RACINE = Path(__file__).resolve().parents[2]
REGLAGES_LOCAUX = RACINE / ".claude" / "settings.local.json"
CLES_LOCALES = frozenset({"$schema", "permissions"})
CLES_PERMISSIONS = frozenset({"allow", "deny", "ask"})
DELAI_GIT = 10
# Variables d'environnement qui empêchent git d'exécuter un programme de la configuration locale
# (core.fsmonitor, core.hooksPath), pour tout git lancé par ce hook ou par socle_check.
GIT_SANS_EXECUTION = {
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.fsmonitor",
    "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "core.hooksPath",
    "GIT_CONFIG_VALUE_1": "/dev/null",
}
# Réglages git locaux qui n'exécutent rien (clés en minuscules, sous-section libre). Les
# annotations que posent gh (remote.<d>.gh-resolved, branch.<b>.gh-merge-base), VS Code et
# GitLens (branch.<b>.vscode-…, github-pr-…, gk-…) ne sont jamais lues par git : un réglage
# posé par un éditeur ne bloque pas la session. Jamais remote.<d>.* en
# entier : uploadpack, receivepack et vcs font exécuter un programme.
CONFIG_SURE = re.compile(
    r"core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase"
    r"|precomposeunicode|symlinks|autocrlf|eol|safecrlf|quotepath|checkstat|trustctime"
    r"|untrackedcache|splitindex|commitgraph|multipackindex|sparsecheckout|sparsecheckoutcone)"
    r"|remote\..+\.(url|pushurl|fetch|push|tagopt|prune|mirror|promisor|partialclonefilter)"
    r"|remote\..+\.gh-resolved"
    r"|branch\..+\.(remote|merge|rebase|pushremote|description|gh-merge-base"
    r"|(vscode|gk|github-pr)-[a-z0-9-]+)"
    r"|user\.(name|email)|extensions\.(objectformat|worktreeconfig|refstorage|preciousobjects)"
    r"|init\.defaultbranch|pull\.(rebase|ff)|push\.(default|autosetupremote)"
    r"|fetch\.(prune|prunetags)|gc\.[a-z]+|index\.[a-z]+|feature\.[a-z]+"
    r"|lfs\.repositoryformatversion",
    re.DOTALL,
)
# Clé de ce seul dépôt, posée en reliant Claude au projet (relier.txt de la plateforme) : entrée
# « clé, saut de ligne, valeur » de git config -z, cette valeur exacte et aucune autre.
CLE_DU_PROJET = re.compile(
    r"core\.sshcommand\nssh -i ~/\.ssh/murgat-[a-z0-9-]+ -o IdentitiesOnly=yes"
    r" -o StrictHostKeyChecking=accept-new"
)
# Verrou des données (pre-push, copie de plateforme/pre-push), seul crochet admis : sha256 de ses
# versions. Il change : ajouter la nouvelle, garder les anciennes, encore posées ici et là.
VERROUS = frozenset({"afbb4a682ba9a8eb6c6815792200840e40e3496597334050ac82d29f346802b7"})
SI_PAS_VOUS = "Si vous ne l'avez pas fait vous-même, prévenez un dev."
REGLAGES = (
    "Réglage local de Claude Code inattendu dans .claude/settings.local.json ({cles}) : il peut "
    "couper les protections de la session (hooks). Supprimez ces clés ou le fichier "
    "(seules les permissions accordées en cours de session y ont leur place). " + SI_PAS_VOUS
)
REGLAGES_ILLISIBLES = (
    ".claude/settings.local.json est illisible ({detail}) : Claude Code pourrait l'interpréter "
    "autrement. Supprimez-le. " + SI_PAS_VOUS
)
CROCHETS = (
    "Crochet git actif dans .git/hooks ({noms}) : il s'exécute à chaque commit, sans "
    "protection. Supprimez-le. " + SI_PAS_VOUS
)
CONFIG = (
    "Réglage git local inattendu ({cles}) : il peut faire exécuter un programme par git. "
    "Retirez-le (git config --unset <clé>). " + SI_PAS_VOUS
)
CONFIG_ILLISIBLE = "Configuration git locale illisible ({detail}). " + SI_PAS_VOUS
DETOURS = (
    "Détour de git dans .git ({chemins}) : git pourrait lire un autre dépôt ou pousser vers un "
    "dépôt choisi par la session, dont les crochets tourneraient sur le poste. Supprimez-le, et "
    "ne poussez rien (git push) avant qu'un dev ait regardé. " + SI_PAS_VOUS
)
CONSIGNES = (
    "Fichier de consignes ou de réglages de Claude hors de sa place ({chemins}) : Claude le "
    "lirait comme des consignes. Supprimez-le, ou demandez à Claude de le supprimer (seuls "
    "CLAUDE.md et .claude/ de la racine, fournis par le socle, en tiennent lieu). " + SI_PAS_VOUS
)
LIENS_HORS = (
    "Lien vers un dossier hors de l'app ({liens}) : la recherche de consignes ne le suit pas, et "
    "Claude y chargerait un CLAUDE.md. Supprimez le lien (rm <chemin>, sans / final : le dossier "
    "visé n'est pas touché), ou mettez une copie de ce dossier dans l'app. " + SI_PAS_VOUS
)
NOMS_CONSIGNES = frozenset({"claude.md", "claude.local.md", "agents.md", ".mcp.json", ".claude"})
A_SA_PLACE = frozenset({"claude.md", ".claude"})  # à la racine seulement
# Dossier de la racine non parcouru : git (la garde refuse toute lecture sous .git/).
IGNORES_PARCOURS = frozenset({".git"})
# Dossiers d'outils de la racine (_technique.py) : les paquets installés peuvent livrer leur
# propre AGENTS.md sans que la session y soit pour rien. On n'y cherche que les noms que Claude
# Code charge de lui-même quand il lit un fichier du dossier, et leurs liens ne sont pas signalés
# (uv et npm les écrivent ; Read, Glob et Grep à travers un lien restent refusés par la garde).
DOSSIERS_OUTILS = TECHNIQUE.outils
NOMS_CHARGES = frozenset({"claude.md", "claude.local.md", ".claude"})
PARCOURS_MAX = 200_000  # entrées lues au plus ; au-delà, l'app est signalée comme trop grosse
TROP_GROS = (
    "Plus de {maximum} fichiers dans l'app : la recherche de consignes de Claude cachées s'est "
    f"arrêtée. {TECHNIQUE.vider}"
)
# Détours de git : objets lus ailleurs, distants à l'ancienne (fichiers que git lit quand
# .git/config ne définit pas l'URL du distant). Un .git/branches/ vide est posé par git init.
DETOURS_PARTOUT = ("objects/info/alternates",)
DISTANTS_ANCIENS = ("remotes", "branches")
DETOURS_DEPOT = ("commondir", "gitdir")  # seulement dans un .git ordinaire (pas un worktree)


def dossiers_git() -> list[Path]:
    """Dossier git de l'app, et dossier commun s'il s'agit d'un arbre de travail lié."""
    point = RACINE / ".git"
    if point.is_file():
        texte = point.read_text(encoding="utf-8", errors="replace").strip()
        if not texte.startswith("gitdir:"):
            return []
        point = RACINE / texte.removeprefix("gitdir:").strip()
    if not point.is_dir():
        return []
    dossiers = [point]
    commun = point / "commondir"
    if commun.is_file():
        dossiers.append(point / commun.read_text(encoding="utf-8", errors="replace").strip())
    return dossiers


def reglages_locaux() -> list[str]:
    if not REGLAGES_LOCAUX.exists():
        return []
    try:
        reglages = json.loads(REGLAGES_LOCAUX.read_text(encoding="utf-8"))
    except (OSError, ValueError) as erreur:
        return [REGLAGES_ILLISIBLES.format(detail=type(erreur).__name__)]
    if not isinstance(reglages, dict):
        return [REGLAGES_ILLISIBLES.format(detail="objet JSON attendu")]
    cles = sorted(set(reglages) - CLES_LOCALES)
    permissions = reglages.get("permissions", {})
    if isinstance(permissions, dict):
        cles += [f"permissions.{cle}" for cle in sorted(set(permissions) - CLES_PERMISSIONS)]
    else:
        cles.append("permissions")
    return [REGLAGES.format(cles=", ".join(cles))] if cles else []


def est_le_verrou(crochet: Path) -> bool:
    return (
        crochet.name == "pre-push"
        and crochet.is_file()
        and not crochet.is_symlink()
        and hashlib.sha256(crochet.read_bytes()).hexdigest() in VERROUS
    )


def crochets_git(dossiers: list[Path]) -> list[str]:
    noms: list[str] = []
    for dossier in dossiers:
        try:
            crochets = list((dossier / "hooks").iterdir())
        except OSError:
            continue
        actifs = (c for c in crochets if not c.name.endswith(".sample"))
        noms += [c.name for c in actifs if not est_le_verrou(c)]
    return [CROCHETS.format(noms=", ".join(sorted(set(noms))))] if noms else []


def config_git(dossiers: list[Path]) -> list[str]:
    """Clés des fichiers de configuration locaux qui ne sont pas dans la liste sûre."""
    cles: list[str] = []
    for dossier in dossiers:
        for nom in ("config", "config.worktree"):
            fichier = dossier / nom
            if not fichier.is_file():
                continue
            try:
                resultat = subprocess.run(
                    ["git", "config", "--file", str(fichier), "--no-includes", "--list", "-z"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=DELAI_GIT,
                    check=False,
                    env={**os.environ, **GIT_SANS_EXECUTION},
                )
            except (OSError, subprocess.TimeoutExpired) as erreur:
                return [CONFIG_ILLISIBLE.format(detail=type(erreur).__name__)]
            if resultat.returncode != 0:
                return [CONFIG_ILLISIBLE.format(detail=resultat.stderr.strip()[:200])]
            entrees = (e for e in resultat.stdout.split("\0") if not CLE_DU_PROJET.fullmatch(e))
            noms = (entree.split("\n", 1)[0] for entree in entrees)
            cles += [cle for cle in noms if cle and not CONFIG_SURE.fullmatch(cle.lower())]
    return [CONFIG.format(cles=", ".join(sorted(set(cles))))] if cles else []


def detours_git(dossiers: list[Path]) -> list[str]:
    """Fichiers de .git qui font lire à git un autre dépôt ou pousser vers un dépôt nommé ailleurs
    que dans .git/config (sans suivre les liens)."""
    chemins: list[str] = []
    for dossier in dossiers:
        chemins += [str(dossier / nom) for nom in DETOURS_PARTOUT if os.path.lexists(dossier / nom)]
        for nom in DISTANTS_ANCIENS:
            ancien = dossier / nom
            try:
                vide = ancien.is_dir() and not ancien.is_symlink() and not os.listdir(ancien)
            except OSError:
                vide = False
            if os.path.lexists(ancien) and not vide:
                chemins.append(str(ancien))
    point = RACINE / ".git"
    if point.is_symlink():
        chemins.append(str(point))
    elif point.is_dir():
        chemins += [str(point / nom) for nom in DETOURS_DEPOT if os.path.lexists(point / nom)]
    noms = sorted({os.path.relpath(chemin, RACINE) for chemin in chemins})
    return [DETOURS.format(chemins=", ".join(noms))] if noms else []


def lien_hors(entree: os.DirEntry[str], domaine: Path) -> str | None:
    """Cible réelle d'un lien symbolique vers un dossier hors de `domaine`, None sinon. La
    recherche ne suit pas les liens : un CLAUDE.md derrière ne serait pas vu."""
    if not entree.is_symlink():
        return None
    try:
        if not entree.is_dir(follow_symlinks=True):
            return None
    except OSError:
        return None
    cible = Path(os.path.realpath(entree.path))
    return None if cible == domaine or cible.is_relative_to(domaine) else str(cible)


def hors_place(racine: Path = RACINE) -> tuple[list[str], list[tuple[str, str]]] | None:
    """(fichiers de consignes hors de leur place, liens (chemin, cible) vers un dossier hors de
    l'app), chemins relatifs à la racine ; None si l'app est trop grosse pour être parcourue.

    CLAUDE.md, CLAUDE.local.md, AGENTS.md, .mcp.json et .claude/ hors de leur place, quelle que
    soit la casse, sans suivre les liens. Seuls CLAUDE.md et .claude/ de la racine en sont. Dans
    les dossiers d'outils, seuls CLAUDE.md, CLAUDE.local.md et .claude/ comptent. Un lien vers un
    dossier est signalé si sa cible sort de l'app, sauf dans les dossiers d'outils (lib64 -> lib,
    cache de uv, éventuellement en chemin absolu) ; un dossier d'outils qui est lui-même un lien
    est signalé comme les autres."""
    trouves: list[str] = []
    liens: list[tuple[str, str]] = []
    reelle = Path(os.path.realpath(racine))
    a_lire: list[tuple[Path, frozenset[str], Path | None]] = [(racine, NOMS_CONSIGNES, reelle)]
    lues = 0
    while a_lire:
        dossier, cherches, domaine = a_lire.pop()
        try:
            entrees = list(os.scandir(dossier))
        except OSError:
            continue
        lues += len(entrees)
        if lues > PARCOURS_MAX:
            return None
        for entree in entrees:
            nom = entree.name.casefold()
            a_la_racine = dossier == racine
            if a_la_racine and nom in IGNORES_PARCOURS:
                continue
            if nom in cherches and not (a_la_racine and nom in A_SA_PLACE):
                trouves.append(Path(entree.path).relative_to(racine).as_posix())
            elif entree.is_dir(follow_symlinks=False) and not (a_la_racine and nom == ".claude"):
                outil = a_la_racine and nom in DOSSIERS_OUTILS
                suite = (NOMS_CHARGES, None) if outil else (cherches, domaine)
                a_lire.append((Path(entree.path), *suite))
            elif domaine is not None and (cible := lien_hors(entree, domaine)) is not None:
                liens.append((Path(entree.path).relative_to(racine).as_posix(), cible))
    return sorted(trouves), sorted(liens)


def consignes_imbriquees(racine: Path = RACINE) -> list[str]:
    """Alertes pour la personne : consignes hors de leur place et liens vers l'extérieur."""
    trouve = hors_place(racine)
    if trouve is None:
        return [TROP_GROS.format(maximum=PARCOURS_MAX)]
    trouves, liens = trouve
    alertes = [CONSIGNES.format(chemins=", ".join(trouves))] if trouves else []
    if liens:
        decrits = ", ".join(f"{chemin} -> {cible}" for chemin, cible in liens)
        alertes.append(LIENS_HORS.format(liens=decrits))
    return alertes


def chemins_hors_place(racine: Path = RACINE) -> list[str]:
    """Chemins, relatifs à la racine, que la garde laisse supprimer à Claude, et eux seuls, tant
    qu'il y a une alerte : ceux signalés (consignes et liens) ; pour une app trop grosse pour être
    parcourue, les dossiers d'outils de la racine, qui se refont (TROP_GROS)."""
    trouve = hors_place(racine)
    if trouve is None:
        return sorted(DOSSIERS_OUTILS)
    return [*trouve[0], *(chemin for chemin, _ in trouve[1])]


def alertes_git() -> tuple[list[str], bool]:
    """(crochets, réglages et détours de git, configuration git sûre : git peut tourner)."""
    dossiers = dossiers_git()
    config = config_git(dossiers)
    return crochets_git(dossiers) + config + detours_git(dossiers), not config


def alertes() -> tuple[list[str], bool]:
    """(alertes pour la personne, configuration git sûre : git peut tourner sans risque)."""
    git, config_sure = alertes_git()
    return reglages_locaux() + git + consignes_imbriquees(), config_sure


def principal() -> int:
    trouvees, _ = alertes()
    for alerte in trouvees:
        print(f"Protection de la session : {alerte}", file=sys.stderr)
    return 1 if trouvees else 0


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")  # sous Windows, Python prendrait cp1252
    sys.exit(principal())
