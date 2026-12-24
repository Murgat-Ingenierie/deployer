#!/usr/bin/env bash
# Socle d'une app plus ancien que celui de ce dépôt : remplacé, dans un commit local que controler.yml ajoute à sa branche.
# Son Claude n'a pas le droit d'y toucher, et la porte refuse tout écart (S03) : sans cela, il serait bloqué.
# Seulement si le socle de l'app est intact, donc conforme au manifeste posé avec lui. Changé à la main, il reste tel quel, et
# les contrôles le disent. L'app n'est que lue : rien d'elle n'est lancé, et aucun secret n'est ici.
# Usage : actualiser_socle.sh <dossier de l'app> <dépôt propriétaire/nom> <commit déclaré prêt>
# Code : 0, commit fait ; autre, rien n'a changé (déjà à jour, changé à la main, sans code de départ, ou refus de la pose, dont la
# raison est alors affichée : elle nomme des fichiers de l'app, donc jamais dans un journal public).
set -euo pipefail

app=$1 depot=$2 commit=$3
socle="$(cd "$(dirname "$0")" && pwd)/socle"
g() { git -C "$app" -c user.name=plateforme -c user.email=plateforme@exemple.invalid "$@"; }

[ -f "$app/.squelette/manifeste.json" ] || exit 1
python3 -I -B "$socle/outillage/socle_check" manifeste --referentiel "$app/.squelette" --app "$app" >/dev/null 2>&1 || exit 1
technique=$(sed -n 's/^stack = "\(.*\)"$/\1/p' "$app/.squelette/stack.toml")
if refus=$(python3 -I -B "$socle/scripts/poser_socle.py" --stack "$technique" --app "$app" --nom "${depot#*/}" --mise-a-jour 2>&1 >/dev/null); then
  g add -A
  if ! g diff --cached --quiet; then
    # Le titre de la PR est celui du dernier commit : il reste celui du Claude de l'app, pas celui d'une PR déjà fusionnée.
    titre=$(g log -1 --no-merges --format=%s "$commit" --not refs/remotes/origin/HEAD)
    g commit -q -m "${titre:-Mise à jour du socle}" -m "Avec la mise à jour du socle, faite par la plateforme."
    exit 0
  fi
else
  echo "$refus"
fi
g reset -q --hard
g clean -fdq
exit 1
