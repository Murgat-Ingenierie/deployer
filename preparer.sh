#!/usr/bin/env bash
# Claude prépare l'app d'un dossier selon CONSIGNE.md, sans interaction. Sortie : son JSON.
# Utilisé par le bouton « Déployer » et par essais/lancer.sh.
# Permissions (vérifiées avec Claude Code 2.1.327) : lire et écrire seulement dans ce dossier,
# lancer verifier.sh ; aucun réglage ni serveur MCP chargé, même venant du dépôt de l'app.
# Usage : preparer.sh <dossier-de-l-app>
set -euo pipefail

racine=$(cd "$(dirname "$0")" && pwd)
cd "${1:?usage : preparer.sh <dossier-de-l-app>}"
exec claude -p "$(sed "s#{{VERIFIER}}#$racine/verifier.sh#g" "$racine/CONSIGNE.md")" \
  --model claude-opus-5-5 --output-format json \
  --permission-mode acceptEdits --permission-prompts none \
  --allowedTools "Bash($racine/verifier.sh *)" \
  --setting-sources '' --strict-mcp-config --no-session-persistence \
  --max-budget-usd 3
