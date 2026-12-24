#!/usr/bin/env bash
# Rapport d'un contrôle, dans le dépôt privé de l'app : son Claude le lit par git, avec sa seule clé
# (git show origin/controles/<sujet>:rapport.md). Lancé par controler.yml et deployer.yml, dont les journaux sont publics.
# Usage : JETON=… ecrire_rapport.sh <.git de l'app> <branche controles/…> [<commit contrôlé>] [<rapport.md>] [<branche pret/…>] [<mise à jour>]
#   <rapport.md> : écrit en un commit, l'arbre du commit contrôlé plus rapport.md, avec lui pour parent (aucun fichier
#     de l'app ne change, donc aucun workflow). Vide : le rapport de cette branche est effacé, s'il y en a un.
#   <branche pret/…> : la branche contrôlée. Avec un rapport, elle est retirée dans le même envoi : tout, ou rien.
#   <mise à jour> : commit de la plateforme, qui la suit (socle remis à jour) : elle avance jusqu'à lui, rien d'autre.
# Code : 0, fait ; 3, la branche contrôlée a changé entre-temps, rien n'est écrit ; autre, GitHub a refusé ou n'a pas répondu.
set -euo pipefail

depot=$1 controles=$2 commit=${3:-} rapport=${4:-} pret=${5:-} suivant=${6:-}
auth="http.https://github.com/.extraheader=AUTHORIZATION: basic $(printf 'x-access-token:%s' "$JETON" | base64 -w0)"
g() { git --git-dir="$depot" -c "$auth" -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" "$@" 2>/dev/null; } # muet : git nomme les branches
tete() { g ls-remote origin "refs/heads/$1" | cut -f1; }
inchangee() {
  [ -n "$pret" ] || return 0
  local actuel
  actuel=$(tete "$pret")
  [ "$actuel" = "$commit" ] || exit 3
}

inchangee
if [ -n "$suivant" ]; then
  envoi=("$suivant:refs/heads/$pret")
elif [ -n "$rapport" ]; then
  GIT_INDEX_FILE=$(mktemp -u)
  export GIT_INDEX_FILE
  trap 'rm -f "$GIT_INDEX_FILE"' EXIT
  g read-tree "$commit"
  fichier=$({ printf 'Commit contrôlé : %s\n\n' "$commit"; cat "$rapport"; } | g hash-object -w --stdin)
  g update-index --add --replace --cacheinfo "100644,$fichier,rapport.md"
  arbre=$(g write-tree)
  nouveau=$(g commit-tree "$arbre" -p "$commit" -m "Rapport de la plateforme")
  envoi=("+$nouveau:refs/heads/$controles" ${pret:+":refs/heads/$pret"})
else
  ancien=$(tete "$controles")
  [ -n "$ancien" ] || exit 0
  envoi=(":refs/heads/$controles")
fi
g push -q --atomic ${pret:+"--force-with-lease=refs/heads/$pret:$commit"} origin "${envoi[@]}" && exit 0
inchangee # refusé parce qu'elle vient de changer ? sinon, c'est une panne
exit 1
