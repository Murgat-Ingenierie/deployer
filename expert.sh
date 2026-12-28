#!/usr/bin/env bash
# Claude, expert de la plateforme, examine une app avant sa mise en ligne (deployer.yml) : une nouvelle app, ou une mise à
# jour que verifier.sh refuse. Il corrige ce qui l'empêche de tourner, ou dit précisément ce qui la bloque (EXPERT.md, puis
# CONSIGNE.md). Une mise à jour qui passe part sans lui : aucun coût, une vérification de plus.
# - Il n'est jamais seul à dire qu'une app est bonne : chercher_secrets.sh et verifier.sh repassent après lui.
# - Rien ne dépend de lui : sans clé, sans crédit ou en panne, on continue avec l'app telle qu'elle a été envoyée.
# - Enfermé (essayé avec Claude Code 2.1.358) : il lit et écrit dans une copie de l'app et lance verifier.sh, rien d'autre ;
#   ni réseau, ni variables d'environnement (la clé), ni réglages ou CLAUDE.md venus du dépôt.
# Le journal est public : seule la raison d'un blocage y paraît ; ses changements vont dans le dépôt de l'app (« Publier »).
# Usage : expert.sh <dossier-de-l-app> <propriétaire/nom>    Sortie 1 : app bloquée, ::error:: dit pourquoi.
set -euo pipefail

app=$(cd "${1:?usage : expert.sh <dossier-de-l-app> <propriétaire/nom>}" && pwd)
depot=${2:?usage : expert.sh <dossier-de-l-app> <propriétaire/nom>}
cd "$(dirname "$0")"
racine=$PWD copie_de=$(basename "$app") temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT

sans_lui() {
  echo "::warning::Claude n'a pas pu examiner l'app : ${1//%/%25}"
  echo "EXPERT_ABSENT=$1" >>"${GITHUB_ENV:-/dev/null}" # repris par « Vérification indépendante » si elle échoue
  exit 0
}

fiche=$(grep -liF "\"depot\": \"$depot\"" catalogue/*.json | head -n 1 || true) # déjà en ligne : sa fiche
if [ -n "$fiche" ] && ./verifier.sh "$app" >"$temp/verif.txt" 2>&1; then
  echo "Mise à jour qui passe la vérification : pas d'examen."
  exit 0
fi

if [ -n "${GITHUB_ACTIONS:-}" ]; then # ailleurs (essais/lancer.sh) : le Claude Code et le compte de la personne
  [ -n "${ANTHROPIC_API_KEY:-}" ] || sans_lui "le secret ANTHROPIC_API_KEY manque dans le dépôt deployer"
  npm install -g --silent @anthropic-ai/claude-code@2.1.358 || sans_lui "installation de Claude Code impossible"
fi

# Des copies : il ne peut changer ni les scripts de la plateforme, ni l'app à publier s'il s'arrête en route.
mkdir "$temp/app" "$temp/plateforme"
copie="$temp/app/$copie_de" changements="${RUNNER_TEMP:-$temp}/changements.txt"
cp GUIDE-CLAUDE.md README.md verifier.sh parefeu-exceptions "$temp/plateforme/"
{
  sed "s#{{VERIFIER}}#$racine/verifier.sh#g; s#{{PLATEFORME}}#$temp/plateforme#g" EXPERT.md
  if [ -n "$fiche" ]; then
    printf '\n## Cette app est déjà en ligne\n\nCe qui tourne en ce moment (sa fiche) :\n\n'
    cat "$fiche"
    printf '\nSa nouvelle version ne passe pas la vérification. Fin de la sortie :\n\n'
    tail -n 60 "$temp/verif.txt"
  else
    printf "\n## Cette app n'est pas en ligne\n\nElle n'est pas au catalogue : c'est sa première mise en ligne, ou elle en avait été retirée (ses données l'attendent alors sur le serveur : ne change sa base que si elle ne peut pas tourner sans cela).\n"
  fi
  printf '\n---\n\n'
  cat CONSIGNE.md
} >"$temp/invite.md"

# Haiku suffit presque toujours (0,01 à 0,02 $ par app d'essai). Sonnet, dix fois plus cher, reprend l'app telle qu'envoyée
# seulement si Haiku veut la bloquer (second avis avant d'arrêter une app), n'a pas rendu d'avis, ou n'a pas réussi à la
# faire passer verifier.sh.
for modele in claude-haiku-5-5 claude-sonnet-5-6; do
  rm -rf "$copie" "$changements" && cp -a "$app" "$copie"
  (cd "$copie" && CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 BASH_DEFAULT_TIMEOUT_MS=600000 timeout 600 \
    claude -p --model "$modele" --effort medium --tools Bash,Read,Edit,Write \
    --permission-mode acceptEdits --permission-prompts none --allowedTools "Bash($racine/verifier.sh *)" \
    --restricted --setting-sources '' --strict-mcp-config --add-dir "$temp/plateforme" --no-session-persistence \
    --max-budget-usd 1 --output-format json --json-schema '{"type":"object","additionalProperties":false,
      "properties":{"decision":{"enum":["deployable","bloque"]},"raison":{"type":"string"},"changements":{"type":"string"}},
      "required":["decision","raison","changements"]}' <"$temp/invite.md") >"$temp/reponse.json" 2>/dev/null || echo "Claude Code : sortie $?"
  # Deux lignes : la décision (vide sans avis utilisable), puis la raison.
  python3 -I - "$modele" "$temp/reponse.json" "$copie/deploy.json" "$app/deploy.json" "$fiche" "$changements" >"$temp/avis.txt" <<'PY' || true
import json, sys
modele, reponse, apres, avant, fiche, changements = sys.argv[1:]


def lire(chemin):
    try:
        d = json.load(open(chemin, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def ligne(texte):
    return " ".join(str(texte or "").split())[:500]


r = lire(reponse)
avis = {} if r.get("is_error") else r.get("structured_output") or {}
decision, raison = avis.get("decision"), ligne(avis.get("raison"))
if r:
    print(f"{modele} : {r.get('num_turns')} tours, {(r.get('duration_ms') or 0) / 1000:.0f} s, {r.get('total_cost_usd') or 0:.2f} $", file=sys.stderr)
if decision not in ("deployable", "bloque") or (decision == "bloque" and not raison):
    decision, raison = "", ligne(r.get("result") or r.get("errors") or "pas de réponse (10 minutes au plus)") if r.get("is_error") or not r else "avis incomplet"
elif decision == "deployable" and fiche:
    # Ce qui désigne les données d'une app en ligne reste celui de la personne, ou de la version en service : changé par
    # erreur, l'app repartirait vide, ou base_initiale remplacerait ses données (recharger_base).
    a, b, c = lire(apres), lire(avant), lire(fiche)
    if touches := [x for x in ("nom", "donnees", "base", "recharger_base") if a.get(x) not in (b.get(x), c.get(x))]:
        decision, raison = "", f"sa correction changeait {', '.join(touches)} (deploy.json) d'une app en ligne, elle est écartée"
if decision == "deployable" and avis.get("changements", "").strip():
    open(changements, "w", encoding="utf-8").write(avis["changements"].strip() + "\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n")
print(decision, raison, sep="\n")
PY
  decision="" raison=""
  { read -r decision && read -r raison; } <"$temp/avis.txt" || true
  if [ "$decision" = deployable ] && ./verifier.sh "$copie" >/dev/null 2>&1; then break; fi
done

case "$decision" in
  deployable)
    rm -rf "$app"
    mv "$copie" "$app"
    ./chercher_secrets.sh "$app" # aussi dans ce qu'il a écrit
    echo "Claude : l'app peut tourner sur la plateforme."
    ;;
  bloque)
    echo "::error::${raison//%/%25}"
    echo "## $raison" >>"${GITHUB_STEP_SUMMARY:-/dev/null}"
    exit 1
    ;;
  *) sans_lui "${raison:-réponse illisible}" ;;
esac
