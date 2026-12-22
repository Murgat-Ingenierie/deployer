#!/usr/bin/env bash
# Teste la consigne : Claude (compte de qui lance l'essai) prépare chaque app d'essai sans interaction,
# puis verifier.sh tranche, indépendamment de ce que Claude affirme.
# Les copies de travail et les journaux vont dans essais/resultats/.
set -uo pipefail

ici=$(cd "$(dirname "$0")" && pwd)
racine=$(dirname "$ici")
out="$ici/resultats"
mkdir -p "$out"
: >"$out/resume.txt"

essai() {
  local nom=$1 travail="$out/$1" debut duree verdict=ECHEC
  rm -rf "$travail" && cp -r "$ici/apps/$nom" "$travail"
  debut=$(date +%s)
  (cd "$travail" && timeout 900 claude -p "$(cat "$racine/CONSIGNE.md")"$'\n\n'"L'app est dans le dossier courant. Vérificateur : $racine/verifier.sh ." \
    --tools Bash,Read,Edit,Write --allowedTools "Bash($racine/verifier.sh *)" --permission-mode acceptEdits \
    --setting-sources '' --strict-mcp-config --no-session-persistence --output-format json) >"$out/$nom.claude.json" 2>"$out/$nom.claude.err"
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
