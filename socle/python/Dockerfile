# Image de l'app (zone socle). Étapes : base, deps, tests (CI), final (plateforme).
# Le conteneur tourne en lecture seule : rien n'écrit hors /tmp et /data à l'exécution.
# Dépendances installées depuis uv.lock seulement : --locked refuse un verrou qui ne correspond
# plus à pyproject.toml, --no-build refuse toute distribution source (aucun code de paquet
# exécuté à l'installation : roues seulement).

FROM ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 AS uv

FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2 \
    PATH="/opt/venv/bin:${PATH}"
WORKDIR /app

FROM base AS deps
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-build --no-dev --no-install-project

FROM deps AS tests
# Groupe tests : pytest, coverage, httpx2 et mypy (lancé ici par la CI, sans réseau).
RUN uv sync --locked --no-build --no-install-project --group tests
COPY . .
# Aucun greffon pytest chargé d'office depuis les paquets du verrou (la CI le pose aussi).
ENV COVERAGE_FILE=/tmp/.coverage \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
USER 10001:10001
CMD ["python", "-m", "pytest"]

FROM base AS final
COPY --from=deps /opt/venv /opt/venv
COPY socle/ socle/
COPY app/ app/
COPY migrations/ migrations/
COPY alembic.ini deploy.json ./
# .squelette/ : la version (motif : la copie reste possible hors d'une app posée, version alors
# « inconnue ») et la source unique des noms de variables réservées, que socle.reglages lit au
# démarrage : sans elle, seul son plancher refuserait. Toujours posée avec le socle : son
# absence fait échouer la construction (fermé par défaut).
COPY .squelette/versio[n] .squelette/variables_reservees.toml .squelette/
RUN python -m compileall -q socle app migrations \
    && mkdir -p /data \
    && chown 10001:10001 /data \
    && chmod 700 /data
USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "socle.demarrer"]
