#!/usr/bin/env bash
# Essaie le Claude expert pour de vrai, avec le compte Claude de qui lance l'essai : expert.sh examine une copie de chaque
# app d'essai, puis verifier.sh tranche, indépendamment de ce que Claude affirme. Attendu : python-etiquettes bloquée
# (imprimante du bureau, adresse inventée), node-notes corrigée (ses notes vont dans /data), les autres préparées et « OK ».
# Usage : essais/lancer.sh [app…]    Toutes sans argument. Copies et journaux dans essais/resultats/.
set -uo pipefail

ici=$(cd "$(dirname "$0")" && pwd)
racine=$(dirname "$ici")
out="$ici/resultats"
mkdir -p "$out"
: >"$out/resume.txt"

essai() {
  local nom=$1 travail="$out/$1" issue=bloquée
  rm -rf "$travail" && cp -r "$ici/apps/$nom" "$travail"
  RUNNER_TEMP="$out/$nom.temp" && rm -rf "$RUNNER_TEMP" && mkdir "$RUNNER_TEMP" && export RUNNER_TEMP
  "$racine/expert.sh" "$travail" "claude-murgat/$nom" >"$out/$nom.log" 2>&1 &&
    issue="vérification : $("$racine/verifier.sh" "$travail" 2>&1 | tail -n 1)"
  echo "$nom | $issue | $(grep -E '^(claude-|::)' "$out/$nom.log" | tr '\n' ' ')" >>"$out/resume.txt"
}

[ $# -gt 0 ] || set -- $(cd "$ici/apps" && ls)
for app; do essai "$app" & done
wait
cat "$out/resume.txt"
