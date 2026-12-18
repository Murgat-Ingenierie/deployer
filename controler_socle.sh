#!/usr/bin/env bash
# Contrôles du socle sur une app faite avec le socle (dossier .squelette/ à sa racine), avec le socle de
# ce dépôt (socle/), jamais celui de l'app. Seul endroit qui appelle les contrôles du socle : la porte
# avant la mise en ligne (deployer.yml) et les contrôles d'une PR (controler.yml) passent par ici.
# Dans l'ordre : socle/outillage/cadrage.py --porte --deploy, puis socle/outillage/controler.sh cadrage
# et statique ; tests et execution ensuite, seulement si tout cela passe (comme dans la CI du socle).
# Le code de l'app ne s'exécute que dans des conteneurs (docker, étapes tests et execution) : aucun
# secret ne doit se trouver dans l'environnement.
# Usage : controler_socle.sh porte|pr <dossier-de-l-app> <dépôt propriétaire/nom> <rapport.md>
#   porte : mise en ligne (un dépôt encore à l'état d'amorce, sans code, est refusé) ; pr : une PR.
# Le rapport (Markdown) dit ce qui ne va pas et où, avec les consignes du socle ; ce qui vient de l'app
# n'y est cité que dans des blocs de code. Sortie : dernière ligne OK, ou ECHEC : raison (code 1) ;
# code 2 : erreur d'usage.
set -euo pipefail

racine=$(cd "$(dirname "$0")" && pwd)
socle="$racine/socle"
usage() { echo "usage : controler_socle.sh porte|pr <dossier-de-l-app> <propriétaire/nom> <rapport.md>" >&2; exit 2; }
[ $# -eq 4 ] || usage
mode=$1 depot=$3 rapport=$4
[[ "$mode" =~ ^(porte|pr)$ ]] || usage
[[ "$depot" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9._-]*$ ]] || usage
[ -d "$2" ] && [ ! -L "$2" ] || usage
app=$(cd "$2" && pwd -P)
case "$rapport" in /*) ;; *) rapport="$PWD/$rapport" ;; esac  # écrit après le passage dans un dossier vide
travail=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/socle-porte.XXXXXX")
trap 'rm -rf "$travail"' EXIT

# Constats en texte (une ligne chacun), lus plus bas pour le rapport ; deploy.json["nom"] = nom du dépôt.
export SOCLE_FORMAT=texte SOCLE_DEPOT="$depot"
jeton=""
suspendre() {  # sous GitHub Actions, aucune commande de workflow (::…::) venue de l'app n'agit
  [ "${GITHUB_ACTIONS:-}" = true ] || return 0
  jeton=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  echo "::stop-commands::$jeton"
}
reprendre() { [ -z "$jeton" ] || echo "::$jeton::"; jeton=""; }

faites=()  # « nom:code » de chaque étape lancée, dans l'ordre
etape() {  # etape <nom> <commande…> : sortie montrée et gardée dans $travail/<nom>.log
  local nom=$1 code=0
  shift
  printf '\n##### Socle : %s #####\n' "$nom"
  suspendre
  "$@" 2>&1 | tee "$travail/$nom.log" || code=$?
  reprendre
  faites+=("$nom:$code")
  return "$code"
}

# Socle du dépôt deployer : python3 -I -B, depuis un dossier vide (rien de l'app ne masque un module).
mkdir "$travail/vide"
cd "$travail/vide"
if etape porte python3 -I -B "$socle/outillage/cadrage.py" --socle "$socle" --app "$app" --porte --deploy --format texte; then
  stack=$(sed -n 's/^stack=//p' "$travail/porte.log" | head -n 1)
  if [ "$mode" = porte ] && [ "$stack" != python ]; then
    echo "ÉCHEC Amorce : ce dépôt n'a encore que le cadrage du besoin (amorce), sans code : rien à mettre en ligne." |
      tee -a "$travail/porte.log"
    faites[-1]="porte:1"
  elif etape cadrage bash "$socle/outillage/controler.sh" cadrage "$socle" "$app" &&
    etape statique bash "$socle/outillage/controler.sh" statique "$socle" "$app"; then
    etape tests bash "$socle/outillage/controler.sh" tests "$socle" "$app" || true
    etape execution bash "$socle/outillage/controler.sh" execution "$socle" "$app" || true
  fi
fi

python3 -I - "$rapport" "$travail" "${faites[@]}" <<'PY'
import html, os, re, sys

rapport, travail, faites = sys.argv[1], sys.argv[2], [f.split(":") for f in sys.argv[3:]]
TITRES = {"porte": "cadrage pour la mise en ligne", "cadrage": "cadrage", "statique": "contrôles statiques",
          "tests": "tests", "execution": "exécution"}
# Format texte des constats du socle (socle_check, cadrage.py, junit.py, boite_noire.py) : une ligne chacun.
CONSTAT = re.compile(r"(?P<chemin>\S.{0,300}?):(?P<ligne>\d+): (?P<code>[A-Z]{1,3}\d{2,3}) \[(?P<niveau>bloquant|avertissement)\] "
                     r"(?P<message>.*?)(?: — Pour la personne : (?P<phrase>.*))?")
ECHEC = re.compile(r"ÉCHEC (?P<titre>[^:]{1,80}) : (?P<message>.+)")
BILAN = re.compile(r"ÉCHEC Étape (?P<etape>[a-z]+) : en échec : (?P<liste>.+)")
TITRE = re.compile(r"=== (?P<titre>.{1,200}) ===")
COMMANDE = re.compile(r"::(stop-commands::)?[0-9a-f]{32}::?")  # suspension des commandes de workflow
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
BUDGET, BUDGET_CONSTATS, LIGNES = 55000, 30000, 40


def propre(texte, limite):
    texte = "".join(c if c.isprintable() else "?" for c in ANSI.sub("", texte))
    return texte if len(texte) <= limite else texte[:limite] + "…"


def bloc(lignes):  # bloc de code : ni HTML, ni lien, ni mention n'y agissent
    plus_long = max((len(m) for l in lignes for m in re.findall(r"`+", l)), default=0)
    barriere = "`" * max(3, plus_long + 1)
    return f"{barriere}text\n" + "\n".join(lignes) + f"\n{barriere}\n"


rouges, constats, sorties = [], [], []
for nom, code in faites:
    if code == "0":
        continue
    avant = len(constats)
    try:
        lignes = open(os.path.join(travail, f"{nom}.log"), encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        lignes = []
    lignes = [l for l in lignes if not COMMANDE.fullmatch(l)]
    derniere = BILAN.fullmatch(lignes[-1]) if lignes else None  # écrite par controler.sh, après tout le reste
    echecs = [n.strip() for n in derniere["liste"].split(" ; ")] if derniere else []
    rouges.append((nom, echecs))
    for ligne in lignes:
        if m := CONSTAT.fullmatch(ligne):
            constats.append((m["niveau"] != "bloquant", m))
        elif (m := ECHEC.fullmatch(ligne)) and not m["titre"].startswith("Étape "):
            constats.append((False, m))
    sections, courante = {}, None  # sortie de chaque contrôle en échec (titre « === nom === » de controler.sh)
    for ligne in lignes:
        if m := TITRE.fullmatch(ligne):
            courante = sections.setdefault(m["titre"], [])
        elif courante is not None:
            courante.append(ligne)
    for echec in echecs:  # sortie d'un outil (ruff, mypy, pytest…) ; celle de socle_check est déjà dans les constats
        if sections.get(echec) and not any(CONSTAT.fullmatch(l) for l in sections[echec]):
            sorties.append((f"{TITRES[nom]} : {echec}", sections[echec]))
    if not echecs and len(constats) == avant:  # ni contrôle nommé ni constat : la fin de la sortie dit pourquoi
        sorties.append((TITRES[nom], lignes))

if not rouges:
    texte = "Tous les contrôles du socle sont passés : " + ", ".join(TITRES[n] for n, _ in faites) + ".\n"
    raison = ""
else:
    texte = "".join(f"- **{TITRES[nom]}** : en échec" + (f" ({html.escape(' ; '.join(e))})" if e else "") + "\n"
                    for nom, e in rouges)
    raison = propre("contrôles du socle en échec : " + " ; ".join(
        TITRES[nom] + (f" ({' ; '.join(e)})" if e else "") for nom, e in rouges), 300)
    if constats:
        lignes, taille, restants = [], 0, 0
        for _, m in sorted(constats, key=lambda c: c[0]):
            if "code" in m.groupdict():
                entree = [f"{propre(m['chemin'], 200)}:{m['ligne']} · {m['code']}" + (" (avertissement)" if m["niveau"] != "bloquant" else ""),
                          f"  Ce qui ne va pas : {propre(m['message'], 700)}"]
                if m["phrase"]:
                    entree.append(f"  Pour la personne : {propre(m['phrase'], 300)}")
            else:
                entree = [f"{propre(m['titre'], 80)}", f"  Ce qui ne va pas : {propre(m['message'], 700)}"]
            if taille + sum(len(l) + 1 for l in entree) > BUDGET_CONSTATS:
                restants += 1
                continue
            lignes += entree + [""]
            taille += sum(len(l) + 1 for l in entree) + 1
        texte += "\n#### À corriger\n\n" + bloc(lignes[:-1])
        if restants:
            texte += f"\n… et {restants} autre(s) : la liste complète est dans le journal de la vérification.\n"
    for titre, lignes in sorties:
        extrait = [propre(l, 300) for l in lignes[-LIGNES:]]
        morceau = f"\n<details><summary>Sortie : {html.escape(titre)}</summary>\n\n" + bloc(extrait) + "\n</details>\n"
        if len(texte) + len(morceau) > BUDGET:
            texte += "\n(Sorties suivantes coupées : elles sont dans le journal de la vérification.)\n"
            break
        texte += morceau
with open(rapport, "w", encoding="utf-8") as f:
    f.write(texte)
print(f"ECHEC : {raison}" if raison else "OK")
PY
for fait in "${faites[@]}"; do [ "${fait#*:}" = 0 ] || exit 1; done
