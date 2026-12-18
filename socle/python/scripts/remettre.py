"""Remet un fichier de la zone socle tel que le socle l'a posé (zone socle).

« make remettre fichier=<chemin> » : le contenu vient de git (dernier commit, puis versions
précédentes du fichier), et seulement s'il a l'empreinte sha256 que donne le manifeste du socle
(.squelette/manifeste.json) : on ne remet jamais une version que le socle n'a pas posée. Un
fichier ajouté dans la zone socle (absent du manifeste) est retiré. Sinon, un message clair : il
faut un dev. La garde de la session autorise cette commande ; si la sandbox de Claude Code empêche
l'écriture, la personne tape elle-même dans Claude Code la commande affichée, précédée de « ! » :
« make -r -R -C <app> -f Makefile remettre ... », qui ne lit que le Makefile du socle (jamais un
GNUmakefile ou un makefile posé par la session, que make lirait d'abord), sans règle ni variable
implicite de make (-r -R : aucun fichier de l'app ne fait refaire le Makefile).
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SQUELETTE = RACINE / ".squelette"
OUTILS = SQUELETTE / "outils"
VERSION_MINIMALE = (3, 11)
VERSIONS_MAX = 50
DELAI_GIT = 20
GIT = ("git", "-c", "core.fsmonitor=false", "-C", str(RACINE))
LOCAUX = frozenset({".claude/settings.local.json"})
VALIDER = "Valide le changement avec le reste (git add, puis commit)."
USAGE = "Usage : make remettre fichier=<chemin d'un fichier du socle, depuis la racine de l'app>"
DEV = (
    "Il faut un dev pour remettre « {chemin} » : {raison}. Note la demande avec make "
    'demande-dev sujet="remettre {chemin}", et préviens la personne.'
)
SANDBOX = (
    "La protection de la session (sandbox de Claude Code) empêche d'écrire « {chemin} » ({detail})."
    " Demande à la personne de taper elle-même, dans Claude Code : !make -r -R -C {racine} -f "
    "Makefile remettre fichier={chemin} (ou la même commande sans « ! » dans un terminal)."
)


class RefusError(Exception):
    """Remise en état impossible : message pour Claude et la personne."""


def zones() -> tuple[object, str]:
    """(structure du socle, chemin exclu du manifeste), lus par socle_check."""
    if str(OUTILS) not in sys.path:
        sys.path.insert(0, str(OUTILS))
    module = importlib.import_module("socle_check.structure")
    return module.charger_structure(SQUELETTE), str(module.EXCLU_DU_MANIFESTE)


def classer(relatif: str, structure: object) -> str:
    module = importlib.import_module("socle_check.structure")
    return str(module.classer(relatif, structure))


def manifeste() -> dict[str, str]:
    fichiers = json.loads((SQUELETTE / "manifeste.json").read_text(encoding="utf-8"))["fichiers"]
    if not isinstance(fichiers, dict):
        raise RefusError(
            DEV.format(chemin=".squelette/manifeste.json", raison="manifeste illisible")
        )
    return {str(chemin): str(empreinte) for chemin, empreinte in fichiers.items()}


def relatif_de(brut: str, attendus: dict[str, str]) -> str:
    """Chemin relatif à la racine de l'app ; la casse suit le manifeste (disques de macOS)."""
    chemin = Path(brut.strip())
    if not brut.strip() or "\x00" in brut:
        raise RefusError(USAGE)
    if chemin.is_absolute():
        lexical = Path(os.path.normpath(chemin))
        if not lexical.is_relative_to(RACINE):
            raise RefusError(f"« {brut} » est hors de l'app. {USAGE}")
        chemin = lexical.relative_to(RACINE)
    relatif = os.path.normpath(chemin).replace(os.sep, "/")
    if relatif in (".", "") or relatif == ".." or relatif.startswith("../"):
        raise RefusError(f"« {brut} » n'est pas un fichier de l'app. {USAGE}")
    if relatif not in attendus:
        relatif = next((c for c in attendus if c.casefold() == relatif.casefold()), relatif)
    return relatif


def empreinte(contenu: bytes) -> str:
    return hashlib.sha256(contenu).hexdigest()


def git(*arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [*GIT, *arguments], capture_output=True, timeout=DELAI_GIT, check=False, cwd=RACINE
    )


def version_du_socle(relatif: str, attendue: str) -> tuple[bytes, bool]:
    """(contenu, exécutable) de la version du socle trouvée dans git : HEAD d'abord, puis les
    commits qui ont touché le fichier. Toujours vérifiée par son empreinte."""
    historique = git("rev-list", f"--max-count={VERSIONS_MAX}", "HEAD", "--", f"./{relatif}")
    commits = ["HEAD"]
    if historique.returncode == 0:
        commits += historique.stdout.decode("ascii", errors="replace").split()
    for commit in commits:
        contenu = git("cat-file", "blob", f"{commit}:./{relatif}")
        if contenu.returncode == 0 and empreinte(contenu.stdout) == attendue:
            mode = git("ls-tree", commit, "--", f"./{relatif}").stdout.decode(errors="replace")
            return contenu.stdout, mode.startswith("100755")
    raise RefusError(
        DEV.format(chemin=relatif, raison="git n'a pas la version posée par le socle (empreinte)")
    )


def ecrire(cible: Path, contenu: bytes, *, executable: bool) -> None:
    """Écriture atomique : un nouveau fichier remplace l'ancien (un lien est rompu, pas suivi)."""
    cible.parent.mkdir(parents=True, exist_ok=True)
    descripteur, provisoire = tempfile.mkstemp(dir=cible.parent, prefix=".remettre-")
    try:
        with os.fdopen(descripteur, "wb") as sortie:
            sortie.write(contenu)
        os.chmod(provisoire, 0o755 if executable else 0o644)
        os.replace(provisoire, cible)
    except BaseException:
        Path(provisoire).unlink(missing_ok=True)
        raise


def remettre(brut: str) -> str:
    structure, exclu = zones()
    attendus = manifeste()
    relatif = relatif_de(brut, attendus)
    if relatif in LOCAUX:
        raise RefusError(
            f"« {relatif} » est un réglage local de la personne : elle seule le modifie."
        )
    if relatif == exclu:
        raise RefusError(DEV.format(chemin=relatif, raison="le manifeste ne se remet pas ainsi"))
    if classer(relatif, structure) != "socle":
        raise RefusError(
            f"« {relatif} » n'est pas dans la zone socle : c'est du code de l'app, corrige-le avec "
            "Edit (git diff montre ce qui a changé)."
        )
    try:
        return remettre_dans_l_app(relatif, attendus)
    except OSError as erreur:
        detail = erreur.strerror or type(erreur).__name__
        raise RefusError(
            SANDBOX.format(
                chemin=shlex.quote(relatif), racine=shlex.quote(str(RACINE)), detail=detail
            )
        ) from erreur


def remettre_dans_l_app(relatif: str, attendus: dict[str, str]) -> str:
    cible = RACINE / relatif
    if relatif not in attendus:
        if cible.is_symlink() or cible.is_file():
            cible.unlink()
            return f"« {relatif} » ne fait pas partie du socle : retiré. " + VALIDER
        if cible.exists():
            raise RefusError(DEV.format(chemin=relatif, raison="dossier ajouté dans la zone socle"))
        raise RefusError(
            f"« {relatif} » n'est pas un fichier du socle (absent du manifeste). {USAGE}"
        )
    if cible.is_dir() and not cible.is_symlink():
        raise RefusError(DEV.format(chemin=relatif, raison="un dossier occupe la place du fichier"))
    intact = cible.is_file() and not cible.is_symlink() and cible.stat().st_nlink == 1
    if intact and empreinte(cible.read_bytes()) == attendus[relatif]:
        return f"« {relatif} » est déjà tel que le socle l'a posé : rien à faire."
    contenu, executable = version_du_socle(relatif, attendus[relatif])
    ecrire(cible, contenu, executable=executable)
    return f"« {relatif} » est remis tel que le socle l'a posé. " + VALIDER


def principal(arguments: list[str]) -> int:
    if tuple(sys.version_info[:2]) < VERSION_MINIMALE:
        print("make remettre demande Python 3.11 ou plus récent.", file=sys.stderr)
        return 2
    if len(arguments) != 1:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        message = remettre(arguments[0])
    except RefusError as refus:
        print(refus, file=sys.stderr)
        return 2
    except OSError as erreur:
        print(DEV.format(chemin=arguments[0].strip(), raison=str(erreur)), file=sys.stderr)
        return 2
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
