#!/usr/bin/env bash
# Installe les outils de CI (requirements-outils.txt, même dossier) dans un environnement virtuel.
#
# Usage : installer_outils.sh <dossier-venv>
# Le dossier doit être absent ou déjà un environnement virtuel. Une installation identique (même
# requirements-outils.txt) est réutilisée telle quelle.
# Codes : 0 succès ; 1 échec ; 2 erreur d'usage.
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage : installer_outils.sh <dossier-venv>" >&2
  exit 2
fi

ici="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
exigences="$ici/requirements-outils.txt"
venv="$1"

empreinte="$(sha256sum -- "$exigences" | cut -d ' ' -f 1)"
if [[ -f "$venv/.empreinte-outils" && "$(cat -- "$venv/.empreinte-outils")" == "$empreinte" ]]; then
  echo "Outils de CI déjà installés dans $venv."
  exit 0
fi
if [[ -e "$venv" && ! -f "$venv/pyvenv.cfg" ]]; then
  echo "installer_outils.sh : $venv existe et n'est pas un environnement virtuel." >&2
  exit 2
fi

python3 -m venv --clear "$venv"

options=(--isolated --disable-pip-version-check --no-input --quiet --prefer-binary)
if grep -q -E -e '^[^#]*--hash=' -- "$exigences"; then
  options+=(--require-hashes)
else
  message="requirements-outils.txt n'a pas encore de hachages : outils installés sans"
  message+=" --require-hashes. Un dev les génère avec « uv pip compile --generate-hashes »."
  if [[ "${GITHUB_ACTIONS:-}" == "true" ]]; then
    printf '::warning title=Outils de CI::%s\n' "$message"
  else
    printf 'Avertissement : %s\n' "$message" >&2
  fi
fi

"$venv/bin/python" -m pip install "${options[@]}" --requirement "$exigences"
printf '%s\n' "$empreinte" > "$venv/.empreinte-outils"
echo "Outils de CI installés dans $venv."
