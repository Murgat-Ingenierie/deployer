"""Ce qui dépend de la technique de l'app, en une seule table (zone socle).

La garde et les autres hooks sont les mêmes pour toute app. Ils lisent ici les commandes, les
dossiers et les phrases propres à la technique que nomme .squelette/stack.toml.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Technique:
    # Commandes ; leurs règles sont dans _garde.py
    programmes: frozenset[str]
    permises: str
    refuses: dict[str, str]  # programme refusé : pourquoi, et la forme admise
    tester: str
    essayer: str
    valeurs: str  # par où passe une valeur, faute de variable du shell
    racine: str  # ce que ces commandes cherchent à la racine de l'app
    aide: str
    remettre: str  # comment remettre un fichier du socle abîmé
    remise_par_git: bool  # par git restore et rm, vérifiés par la garde ; sinon par make
    # Fichiers et dossiers
    places: str
    code: str
    makefiles: frozenset[str]  # lus par make avant, ou à la place de, Makefile : jamais créés
    caches: re.Pattern[str]  # chemins ignorés par git où une commande peut écrire
    paquets: str  # dossier des paquets installés : jamais écrit à la main
    installer: str
    outils: frozenset[str]  # dossiers de la racine que remplissent des outils
    vider: str
    # Contrôle d'un fichier de l'app
    regles: str  # de socle_check, sur le contenu avant l'écriture
    lanceur: str
    requis: str  # sans ce fichier (paquets pas encore installés), pas de contrôle
    suffixes: tuple[str, ...]
    controles: tuple[tuple[str, tuple[str, ...]], ...]  # (nom, options), dans l'ordre


def refuser(noms: str, raison: str) -> dict[str, str]:
    return dict.fromkeys(noms.split(), raison)


AIDE_PYTHON = 'Si le besoin est réel, utilise la skill hors-cadre (make demande-dev sujet="...").'
AIDE_NEXTJS = (
    "Si le besoin est réel, note-le dans docs/demandes-dev.md (CLAUDE.md, « Hors du cadre »)."
)
CONFIG_RUFF = str(RACINE / ".squelette" / "outils" / "configs" / "ruff.toml")

TECHNIQUES = {
    "python": Technique(
        programmes=frozenset({"make", "uv"}),
        permises="make (make verifier, make page, make essayer...), uv run pytest",
        refuses={
            **refuser(
                "pytest mypy alembic uvicorn coverage uvx lint-imports gunicorn",
                "il se lance par make, avec la configuration du socle : make verifier (ruff, mypy, "
                'imports, pytest), make formater, make migration message="...", make essayer ; '
                "pour un test précis : uv run pytest tests/<fichier>.",
            ),
            **refuser(
                "ruff black isort autopep8 yapf autoflake prettier djlint",
                "il réécrirait aussi la zone socle. Pour mettre en forme ton code : make formater "
                "(ruff, configuration du socle, code métier seulement).",
            ),
            **refuser(
                "pip pip3",
                "pip install est interdit : les dépendances se déclarent dans pyproject.toml "
                "(paquets autorisés par le socle), puis make verrou. " + AIDE_PYTHON,
            ),
        },
        tester="make verifier (ou uv run pytest tests/...)",
        essayer="make essayer",
        valeurs="Passe une valeur à make en argument (make essayer email=..., make page nom=...).",
        racine="le Makefile, le projet uv et son cache (.cache/uv)",
        aide=AIDE_PYTHON,
        remettre="make remettre fichier=<chemin> (rien d'autre : ni git checkout, ni git restore, "
        "ni copie)",
        remise_par_git=False,
        places="app/pages, app/services, app/depots, app/modeles, app/formulaires, app/templates, "
        "app/static, tests/pages, tests/services, docs... ; pour une nouvelle page : make page "
        "nom=<ressource>",
        code="app/ ou tests/",
        makefiles=frozenset({"gnumakefile", "makefile"}),
        caches=re.compile(
            r"(\.pytest_cache|\.mypy_cache|\.ruff_cache|\.cache|htmlcov|donnees|data)(/.*)?"
            r"|(.*/)?__pycache__/.*"
            r"|\.coverage(\.[\w.-]+)?|coverage\.(json|xml|lcov)|junit[\w.-]*\.xml",
            re.DOTALL,
        ),
        paquets=".venv",
        installer="uv (make verrou, uv sync)",
        outils=frozenset({".venv", ".cache"}),
        vider="Le cache de uv et l'environnement se refont seuls : Claude peut les vider (rm -rf "
        ".cache .venv), seule commande permise d'ici là. Si ça ne suffit pas, videz les dossiers "
        "de données d'essai (donnees/, data/), ou prévenez un dev.",
        regles="S02,S04,S05",
        lanceur="ruff",
        requis=CONFIG_RUFF,
        suffixes=(".py",),
        controles=(
            ("ruff format", ("format", "--config", CONFIG_RUFF, "--no-cache", "--")),
            (
                "ruff check",
                (
                    *("check", "--config", CONFIG_RUFF, "--no-cache", "--ignore-noqa"),
                    *("--output-format", "concise", "--"),
                ),
            ),
        ),
    ),
    "nextjs": Technique(
        programmes=frozenset({"npm", "node"}),
        permises="npm ci, npm run verifier (essayer, migration, formater)",
        refuses={
            **refuser(
                "npx next eslint prettier tsc drizzle-kit",
                "il se lance par npm, avec la configuration du socle : npm run verifier (mise en "
                "forme, ESLint, migrations, types, tests), npm run formater, npm run migration, "
                "npm run essayer.",
            ),
            **refuser(
                "yarn pnpm bun corepack",
                "l'app n'ajoute aucun paquet, et npm ci installe ceux du socle. " + AIDE_NEXTJS,
            ),
        },
        tester="npm run verifier",
        essayer="npm run essayer",
        valeurs="Seule admise, pour essayer l'app comme une autre personne : ESSAI_EMAIL=<adresse> "
        "npm run essayer.",
        racine="package.json et node_modules/",
        aide=AIDE_NEXTJS,
        remettre="git restore <chemin> (déjà dans un commit : git restore --source=origin/main "
        "<chemin>), ou rm <chemin> si le fichier a été ajouté",
        remise_par_git=True,
        places="src/app/<adresse>/page.tsx, src/metier/ (schema, depots, services, actions, "
        "formulaires, composants), tests/pages, tests/services, docs (CLAUDE.md, « Où va chaque "
        "chose »)",
        code="src/ ou tests/",
        makefiles=frozenset(),
        caches=re.compile("(?!)"),  # aucun
        paquets="node_modules",
        installer="npm ci",
        outils=frozenset({"node_modules", ".next"}),
        vider="Les paquets et la construction se refont (npm ci, npm run verifier) : Claude peut "
        "les vider (rm -rf .next node_modules), seule commande permise d'ici là. Si ça ne suffit "
        "pas, prévenez un dev.",
        regles="S02,S05",  # ESLint refuse lui-même ce qui le ferait taire
        lanceur="node",
        requis=str(RACINE / "node_modules" / ".package-lock.json"),  # écrit par npm ci, à la fin
        suffixes=(".ts", ".tsx", ".css"),
        controles=(
            ("prettier", ("node_modules/prettier/bin/prettier.cjs", "--write", "--log-level=warn")),
            ("ESLint", ("node_modules/eslint/bin/eslint.js", "--no-warn-ignored")),
        ),
    ),
}
TECHNIQUE = TECHNIQUES[
    tomllib.loads((RACINE / ".squelette" / "stack.toml").read_text(encoding="utf-8"))["stack"]
]
