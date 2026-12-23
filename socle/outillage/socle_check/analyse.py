"""Contexte d'une vérification : l'app, son référentiel, les fichiers visés et leurs contenus.

Liste des fichiers : si l'app est la racine d'un dépôt git, « git ls-files » (suivis, plus non
suivis non ignorés : tout ce qui peut atteindre la CI, sans .venv ni caches de session) ; sinon,
parcours complet du dossier. Seul .git/ est écarté. Un lien symbolique est listé tel quel (S01).
"""

import ast
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .constats import ErreurSocleCheck
from .referentiel import Referentiel
from .structure import METIER, classer, normaliser_chemin


class NonUtf8(ErreurSocleCheck):
    """Contenu binaire ou mal encodé : illisible pour une règle de texte."""


def lister_fichiers(app: Path) -> list[str]:
    if (app / ".git").exists():
        return _lister_git(app)
    return _parcourir(app)


def _lister_git(app: Path) -> list[str]:
    # Ni fsmonitor ni crochets : la configuration du dépôt de l'app ne lance aucun programme.
    commande = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C"]
    commande += [str(app), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    try:
        resultat = subprocess.run(commande, capture_output=True, check=False, timeout=120)
    except (OSError, subprocess.SubprocessError) as erreur:
        raise ErreurSocleCheck(f"git ls-files impossible dans {app} : {erreur}") from erreur
    if resultat.returncode != 0:
        detail = resultat.stderr.decode("utf-8", "replace").strip()
        raise ErreurSocleCheck(f"git ls-files a échoué dans {app} : {detail}")
    chemins = {os.fsdecode(brut) for brut in resultat.stdout.split(b"\0") if brut}
    return sorted(c for c in chemins if os.path.lexists(app / c))


def _parcourir(app: Path) -> list[str]:
    chemins: list[str] = []

    def signaler(erreur: OSError) -> None:
        raise ErreurSocleCheck(f"dossier illisible : {erreur}")

    for dossier, sous_dossiers, fichiers in os.walk(app, onerror=signaler, followlinks=False):
        relatif = Path(dossier).relative_to(app)
        if relatif == Path("."):
            sous_dossiers[:] = [d for d in sous_dossiers if d != ".git"]
        for nom in list(sous_dossiers):
            if (Path(dossier) / nom).is_symlink():
                chemins.append((relatif / nom).as_posix())
        chemins.extend((relatif / nom).as_posix() for nom in fichiers)
    return sorted(chemins)


def relativiser(app: Path, chemin: str) -> str:
    """Chemin donné à --fichiers (absolu, ou relatif à l'app) → chemin relatif à l'app."""
    brut = Path(chemin)
    complet = brut if brut.is_absolute() else app / brut
    normal = Path(os.path.normpath(complet.absolute()))
    candidats = [normal, Path(os.path.normpath(normal.parent.resolve())) / normal.name]
    for base in {Path(os.path.normpath(app.absolute())), app.resolve()}:
        for candidat in candidats:
            try:
                relatif = candidat.relative_to(base).as_posix()
            except ValueError:
                continue
            texte = normaliser_chemin(relatif)
            if texte is not None:
                return texte
    raise ErreurSocleCheck(f"chemin hors de l'app : {chemin}")


@dataclass(slots=True)
class Analyse:
    app: Path
    referentiel: Referentiel
    cibles: tuple[str, ...]
    mode_fichiers: bool = False
    depot: str | None = None
    _zones: dict[str, str] = field(default_factory=dict, repr=False)
    _liens: dict[str, bool] = field(default_factory=dict, repr=False)
    _textes: dict[str, str] = field(default_factory=dict, repr=False)
    _arbres: dict[str, ast.Module] = field(default_factory=dict, repr=False)

    def zone(self, chemin: str) -> str:
        if chemin not in self._zones:
            self._zones[chemin] = classer(chemin, self.referentiel.structure)
        return self._zones[chemin]

    def est_lien(self, chemin: str) -> bool:
        """Le chemin ou l'un de ses dossiers est un lien symbolique (il pourrait sortir de l'app)."""
        if chemin not in self._liens:
            partiel = self.app
            self._liens[chemin] = False
            for segment in chemin.split("/"):
                partiel = partiel / segment
                if partiel.is_symlink():
                    self._liens[chemin] = True
                    break
        return self._liens[chemin]

    def existe(self, chemin: str) -> bool:
        """Fichier ordinaire présent, atteint sans lien symbolique."""
        return not self.est_lien(chemin) and (self.app / chemin).is_file()

    def est_dossier(self, chemin: str) -> bool:
        return not self.est_lien(chemin) and (self.app / chemin).is_dir()

    def fichiers(self, zone: str | None = None, prefixe: str = "", suffixe: str = "") -> list[str]:
        """Cibles présentes (fichiers ordinaires), filtrées par zone, début et fin de chemin."""
        return [
            c
            for c in self.cibles
            if c.startswith(prefixe)
            and c.endswith(suffixe)
            and (zone is None or self.zone(c) == zone)
            and self.existe(c)
        ]

    def metier(self, prefixe: str = "", suffixe: str = "") -> list[str]:
        return self.fichiers(METIER, prefixe, suffixe)

    def octets(self, chemin: str) -> bytes:
        try:
            return (self.app / chemin).read_bytes()
        except OSError as erreur:
            raise ErreurSocleCheck(f"{chemin} illisible : {erreur}") from erreur

    def texte(self, chemin: str) -> str:
        if chemin not in self._textes:
            try:
                self._textes[chemin] = self.octets(chemin).decode("utf-8")
            except UnicodeDecodeError as erreur:
                raise NonUtf8(f"{chemin} n'est pas en UTF-8 : {erreur}") from erreur
        return self._textes[chemin]

    def texte_ou_rien(self, chemin: str) -> str | None:
        """Texte UTF-8, ou None pour un fichier binaire (images, documents de docs/)."""
        try:
            return self.texte(chemin)
        except NonUtf8:
            return None

    def arbre(self, chemin: str) -> ast.Module:
        if chemin not in self._arbres:
            try:
                self._arbres[chemin] = ast.parse(self.texte(chemin), filename=chemin)
            except SyntaxError as erreur:
                ligne = erreur.lineno or 0
                raise ErreurSocleCheck(
                    f"{chemin}:{ligne}: Python invalide, analyse impossible : {erreur.msg}"
                ) from erreur
        return self._arbres[chemin]
