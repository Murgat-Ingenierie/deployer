#!/usr/bin/env bash
# Lance l'image finale d'une app comme la plateforme (ARCHITECTURE.md §4 et §8.2), pour la boîte
# noire : système de fichiers en lecture seule, /tmp en tmpfs de 64 Mo, /data sur un volume propre
# au conteneur (gardé au redémarrage, comme sur la plateforme), aucune capacité, 512 Mo sans swap,
# 1 CPU, 256 processus, réseau interne sans sortie.
#
# Usage :
#   lancer_conteneur.sh demarrer IMAGE CONTENEUR RESEAU NOM_APP [VARIABLE ...]
#   lancer_conteneur.sh arreter CONTENEUR RESEAU
# Chaque VARIABLE (nom déclaré dans deploy.json) reçoit une valeur factice.
# Codes : 0 succès ; 1 échec ; 2 erreur d'usage.
set -euo pipefail

readonly MOTIF_NOM_DOCKER='^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$'
readonly MOTIF_IMAGE='^[a-z0-9][a-z0-9._/-]{0,127}(:[A-Za-z0-9_.-]{1,128})?$'
readonly MOTIF_NOM_APP='^[a-z]([a-z0-9-]{0,61}[a-z0-9])?$'
readonly MOTIF_VARIABLE='^[A-Z][A-Z0-9_]{0,63}$'

usage() {
  echo "Usage : lancer_conteneur.sh demarrer IMAGE CONTENEUR RESEAU NOM_APP [VARIABLE ...]" >&2
  echo "        lancer_conteneur.sh arreter CONTENEUR RESEAU" >&2
  exit 2
}

exiger() {  # exiger <valeur> <motif> <description>
  if [[ ! "$1" =~ $2 ]]; then
    echo "lancer_conteneur.sh : $3 invalide." >&2
    exit 2
  fi
}

demarrer() {
  [[ $# -ge 4 ]] || usage
  local image="$1" conteneur="$2" reseau="$3" nom="$4"
  shift 4
  exiger "$image" "$MOTIF_IMAGE" "image"
  exiger "$conteneur" "$MOTIF_NOM_DOCKER" "nom de conteneur"
  exiger "$reseau" "$MOTIF_NOM_DOCKER" "nom de réseau"
  exiger "$nom" "$MOTIF_NOM_APP" "nom d'app"

  # La plateforme exige un USER numérique non nul dans l'image : 10001:10001.
  local utilisateur
  utilisateur="$(docker image inspect --format '{{.Config.User}}' "$image")"
  if [[ ! "$utilisateur" =~ ^10001(:10001)?$ ]]; then
    echo "lancer_conteneur.sh : l'image doit déclarer USER 10001:10001" \
      "(trouvé : « ${utilisateur//[^0-9a-zA-Z:_-]/?} »)." >&2
    return 1
  fi

  local options=(
    --detach
    --name "$conteneur"
    --network "$reseau"
    --user 10001:10001
    --read-only
    --tmpfs /tmp:rw,nosuid,nodev,noexec,size=64m
    --mount type=volume,destination=/data
    --cap-drop ALL
    --security-opt no-new-privileges
    --memory 512m
    --memory-swap 512m
    --cpus 1
    --pids-limit 256
    --env "APP_URL=https://${nom}.exemple.invalid"
    --env PORT=8080
    --env DATA_DIR=/data
  )
  local variable
  for variable in "$@"; do
    exiger "$variable" "$MOTIF_VARIABLE" "nom de variable"
    options+=(--env "${variable}=valeur-factice-de-ci")
  done

  docker network create --internal "$reseau" >/dev/null
  docker run "${options[@]}" "$image" >/dev/null
}

arreter() {
  [[ $# -eq 2 ]] || usage
  exiger "$1" "$MOTIF_NOM_DOCKER" "nom de conteneur"
  exiger "$2" "$MOTIF_NOM_DOCKER" "nom de réseau"
  docker rm --force --volumes "$1" >/dev/null 2>&1 || true
  docker network rm "$2" >/dev/null 2>&1 || true
}

[[ $# -ge 1 ]] || usage
commande="$1"
shift
case "$commande" in
  demarrer) demarrer "$@" ;;
  arreter) arreter "$@" ;;
  *) usage ;;
esac
