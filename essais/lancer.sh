#!/usr/bin/env bash
# Teste la consigne : Claude prépare chaque app d'essai sans interaction, puis
# verifier.sh tranche, indépendamment de ce que Claude affirme.
# Les copies de travail et les journaux vont dans essais/resultats/.
set -uo pipefail

ici=$(cd "$(dirname "$0")" && pwd)
racine=$(dirname "$ici")
out="$ici/resultats"
mkdir -p "$out"
: >"$out/resume.txt"
consigne=$(sed "s#{{VERIFIER}}#$racine/verifier.sh#g" "$racine/CONSIGNE.md")

essai() {
  local nom=$1 travail="$out/$1" debut duree verdict=ECHEC
  rm -rf "$travail" && cp -r "$ici/apps/$nom" "$travail"
  debut=$(date +%s)
  # Réglages utilisateur, plugins et serveurs MCP ignorés : on teste comme en CI.
  (cd "$travail" && timeout 900 claude -p "$consigne" --output-format json \
    --permission-mode acceptEdits --permission-prompts none \
    --allowedTools "Bash($racine/verifier.sh *)" Read Edit Write Glob Grep \
    --setting-sources project --strict-mcp-config --no-session-persistence \
    --max-budget-usd 3) >"$out/$nom.claude.json" 2>"$out/$nom.claude.err"
  duree=$(($(date +%s) - debut))
  "$racine/verifier.sh" "$travail" >"$out/$nom.verif.log" 2>&1 && verdict=OK
  python3 -I - "$out/$nom.claude.json" "$nom" "$verdict" "$duree" >>"$out/resume.txt" <<'PY'
import json, sys
f, nom, verdict, duree = sys.argv[1:]
try:
    d = json.load(open(f))
except Exception:
    d = {}
modeles = ",".join(d.get("modelUsage") or {}) or "?"
print(f"{nom} | {verdict} | {duree} s | {d.get('num_turns', '?')} tours | {d.get('total_cost_usd', '?')} $ | {modeles}")
PY
}

for app in "$ici"/apps/*/; do
  essai "$(basename "$app")" &
done
wait
cat "$out/resume.txt"
