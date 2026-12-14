#!/usr/bin/env bash
# Cherche des secrets (mots de passe, clés d'API…) dans le dossier d'une app, avec gitleaks et les
# seules règles de la plateforme (gitleaks.toml). Lancé par le bouton « Déployer » (deployer.yml)
# avant la préparation par Claude, puis après : ce qu'il a écrit est contrôlé aussi.
# Rien dans l'app ne peut régler la recherche : sa propre configuration gitleaks est ignorée
# (--config), ses commentaires « gitleaks:allow » aussi (--ignore-gitleaks-allow), et un
# .gitleaksignore à sa racine (que gitleaks lit toujours, quelles que soient ses options) est refusé.
# Restent les chemins que gitleaks saute d'office (gitleaks.toml) ; et un secret maquillé exprès
# passe toujours : c'est un filet contre les oublis, pas contre la malveillance.
# Usage : chercher_secrets.sh <dossier-de-l-app> avant|apres
set -euo pipefail

racine=$(cd "$(dirname "$0")" && pwd)
app=${1:?usage : chercher_secrets.sh <dossier-de-l-app> avant|apres}
moment=${2:?usage : chercher_secrets.sh <dossier-de-l-app> avant|apres}
# Un dossier absent, ou un lien (que gitleaks ne suit pas), donnerait « rien trouvé ».
[ -d "$app" ] && [ ! -L "$app" ] || { echo "::error::Dossier de l'app introuvable : $app"; exit 1; }
resume=${GITHUB_STEP_SUMMARY:-/dev/null}
outils=$(mktemp -d)
trap 'rm -rf "$outils"' EXIT

# Téléchargé à chaque appel, empreinte vérifiée : rien de ce qui a tourné entre-temps ne peut le remplacer.
curl -sSfL --retry 3 --retry-all-errors --connect-timeout 20 -o "$outils/gitleaks.tgz" \
  https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz ||
  { echo "::error::Téléchargement de gitleaks impossible (GitHub ?) : relancer le déploiement."; exit 1; }
echo "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb  $outils/gitleaks.tgz" | sha256sum -c --quiet
tar -xzf "$outils/gitleaks.tgz" -C "$outils" gitleaks
mkdir "$outils/vide"

if [ -e "$app/.gitleaksignore" ] || [ -L "$app/.gitleaksignore" ]; then
  if [ "$moment" = avant ]; then
    echo "::error::Fichier .gitleaksignore interdit dans l'app : il désactive la recherche de secrets. Le retirer du dépôt, puis relancer."
    echo "## Le dépôt contient un fichier .gitleaksignore, qui ferait taire la recherche de secrets : retire-le du dépôt, puis relance." >>"$resume"
  else
    echo "::error::La préparation a écrit un fichier .gitleaksignore : déploiement arrêté. Transmettre le lien de cette page à un référent."
    echo "## La préparation par Claude a écrit un fichier .gitleaksignore, qui ferait taire la recherche de secrets : déploiement arrêté. Transmets le lien de cette page à un référent." >>"$resume"
  fi
  exit 1
fi

if ! "$outils/gitleaks" dir "$app" --config "$racine/gitleaks.toml" --ignore-gitleaks-allow --gitleaks-ignore-path "$outils/vide" \
  --redact --no-banner --verbose --report-format json --report-path "$outils/fuites.json"; then
  fuites=$(jq -r --arg app "$app/" '[.[] | "\(.RuleID) dans \(.File | ltrimstr($app)), ligne \(.StartLine)"] | "\(length) trouvé(s) : " + (.[:3] | join(" ; "))' "$outils/fuites.json" 2>/dev/null || echo "détail dans le journal")
  if [ "$moment" = avant ]; then
    echo "::error::Secret écrit dans le code, ${fuites//%/%25}. Le retirer du code (et le changer chez son fournisseur), puis le coller dans le tableau."
    echo "## Un secret (mot de passe, clé d'API…) semble écrit dans le code : le détail, masqué, est dans le journal de cette étape. Retire-le du code et demande à un référent de le poser sur la VM, puis relance." >>"$resume"
  else
    echo "::error::Secret écrit pendant la préparation, ${fuites//%/%25}. Déploiement arrêté : transmettre le lien de cette page à un référent."
    echo "## Un secret semble avoir été écrit pendant la préparation par Claude : rien n'est publié. Le détail, masqué, est dans le journal de cette étape ; transmets le lien de cette page à un référent." >>"$resume"
  fi
  exit 1
fi
