# Groupes d'une app, les mêmes sur le serveur (synchro.sh) et à la vérification (verifier.sh). Groupe
# principal : GID_APPS (config.env), qu'aucun compte de la VM n'a. Un compte de la VM au même UID ET au
# même groupe que l'app (murgat : 1000, l'UID de beaucoup d'images) lirait par /proc son environnement,
# donc ses secrets, et ses fichiers. Les groupes que Docker lui donnait restent en groupes
# supplémentaires, pour les fichiers de l'image : celui déclaré par USER, sinon celui de son UID dans
# /etc/passwd de l'image (0 sans entrée) et ceux où /etc/group l'inscrit.
# Fichier à sourcer. groupes_origine <image> <USER de l'image> : un groupe par ligne.
groupes_origine() {
  local groupe=${2#*:} c passwd nom
  if [ "$groupe" != "$2" ] && [ -n "$groupe" ]; then
    [[ "$groupe" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ ]] || return 1
    echo "$groupe"
    return 0
  fi
  # Conteneur créé, jamais lancé : seulement pour lire /etc/passwd et /etc/group de l'image.
  c=$(docker create --entrypoint "" "$1" true 2>/dev/null) || return 1
  passwd=$(docker cp "$c:/etc/passwd" - 2>/dev/null | tar -xOf - 2>/dev/null | awk -F: -v u="${2%%:*}" '$3 == u {print $1 ":" $4; exit}')
  nom=${passwd%%:*} groupe=${passwd#*:}
  [[ "${groupe:-0}" =~ ^[0-9]+$ ]] || { docker rm -f "$c" >/dev/null 2>&1; return 1; }
  echo "${groupe:-0}"
  [ -z "$nom" ] || docker cp "$c:/etc/group" - 2>/dev/null | tar -xOf - 2>/dev/null |
    awk -F: -v n="$nom" -v g="${groupe:-0}" '$3 ~ /^[0-9]+$/ && $3 != g && index("," $4 ",", "," n ",") {print $3}'
  docker rm -f "$c" >/dev/null 2>&1
  return 0
}
