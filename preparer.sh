#!/usr/bin/env bash
# Claude prépare l'app d'un dossier selon CONSIGNE.md, sans interaction. Sortie : un JSON
# (result, total_cost_usd, num_turns, modelUsage). Utilisé par le bouton « Déployer » et essais/lancer.sh.
# Haiku d'abord (environ 0,005 $ par app d'essai) ; Sonnet reprend seulement si verifier.sh échoue encore.
# Permissions (vérifiées avec Claude Code 2.1.327) : lire et écrire seulement dans ce dossier,
# lancer verifier.sh ; aucun réglage ni serveur MCP chargé, même venant du dépôt de l'app.
# Usage : preparer.sh <dossier-de-l-app>
set -euo pipefail

racine=$(cd "$(dirname "$0")" && pwd)
cd "${1:?usage : preparer.sh <dossier-de-l-app>}"
consigne=$(sed "s#{{VERIFIER}}#$racine/verifier.sh#g" "$racine/CONSIGNE.md")
# Base de données repérée dans le projet (moteurs, fichiers de base fournis) : Claude la confirme.
indices=$(python3 -I "$racine/plateforme/detecter_base.py" . 2>&1 || true)
consigne=${consigne//"{{INDICES}}"/"$indices"}
sorties=$(mktemp -d)
trap 'rm -rf "$sorties"' EXIT
essais=()
for modele in claude-haiku-5-5 claude-sonnet-5-5; do
  essais+=("$sorties/$modele.json")
  claude -p "$consigne" --model "$modele" --tools Bash,Read,Edit,Write --output-format json \
    --permission-mode acceptEdits --permission-prompts none \
    --allowedTools "Bash($racine/verifier.sh *)" \
    --setting-sources '' --strict-mcp-config --no-session-persistence \
    --max-budget-usd 1 >"${essais[-1]}" || true
  "$racine/verifier.sh" . >/dev/null 2>&1 && break
done

# Un seul JSON : la réponse du dernier modèle, coûts et tours additionnés.
python3 -I - "${essais[@]}" <<'PY'
import json, sys
runs = []
for f in sys.argv[1:]:
    try:
        runs.append(json.load(open(f)))
    except Exception:
        pass
fin = dict(runs[-1]) if runs else {"result": "Claude n'a pas répondu : vérifier la clé ANTHROPIC_API_KEY."}
fin["total_cost_usd"] = sum(r.get("total_cost_usd") or 0 for r in runs)
fin["num_turns"] = sum(r.get("num_turns") or 0 for r in runs)
fin["modelUsage"] = {m: u for r in runs for m, u in (r.get("modelUsage") or {}).items()}
if len(sys.argv) > 2:
    fin["result"] = "Haiku n'a pas suffi : Sonnet a repris la préparation.\n\n" + (fin.get("result") or "")
print(json.dumps(fin, ensure_ascii=False))
PY
