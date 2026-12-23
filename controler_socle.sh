#!/usr/bin/env bash
# Contrôles du socle sur une app faite avec le socle, avec le socle de ce dépôt (socle/), jamais celui de
# l'app. Seul endroit qui appelle les contrôles du socle : ceux d'avant la fusion (controler.yml) et la
# porte avant la mise en ligne (deployer.yml) passent par ici.
# Dans l'ordre : socle/outillage/cadrage.py --porte --deploy, puis socle/outillage/controler.sh cadrage
# et statique ; tests et execution ensuite, seulement si tout cela passe (comme dans la CI du socle).
# Le code de l'app ne s'exécute que dans des conteneurs (docker, étapes tests et execution) : aucun
# secret ne doit se trouver dans l'environnement.
# Usage : controler_socle.sh <dossier-de-l-app> <dépôt propriétaire/nom> <rapport.md>
#   Mêmes contrôles avant la fusion et à la mise en ligne. Un dépôt qui n'a encore que son besoin, sans code de
#   départ, est refusé, comme une technique que ses réponses ne donnent pas (C03).
# Le rapport (Markdown) dit ce qui ne va pas et où : les constats du socle (format texte, une ligne
# chacun, avec la phrase pour la personne), puis le résumé que controler.sh écrit pour chaque contrôle
# en échec (SOCLE_RESUME, un fichier par étape, fait par socle/outillage/resume.py). Ce qui vient de
# l'app n'y est cité que dans des blocs de code. Sortie : dernière ligne OK ; ECHEC : raison (code 1, l'app
# est à corriger) ; ERREUR : raison (code 3, les contrôles ne sont pas allés au bout pour une raison de la
# plateforme : socle invalide, docker absent, outils de CI ou référentiel du socle impossibles à
# préparer) ; code 2 : erreur d'usage.
# Sous GitHub Actions, le journal de ce dépôt est public et l'app privée : la sortie des étapes n'y va pas
# (code et messages de l'app), seulement leur nom et leur verdict ; tout le détail est dans le rapport.
# SOCLE_JOURNAL=complet la montre quand même : pour le témoin du socle (socle-ci.yml), jamais pour une app.
set -euo pipefail

racine=$(cd "$(dirname "$0")" && pwd)
socle="$racine/socle"
usage() { echo "usage : controler_socle.sh <dossier-de-l-app> <propriétaire/nom> <rapport.md>" >&2; exit 2; }
[ $# -eq 3 ] || usage
depot=$2 rapport=$3
[[ "$depot" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9._-]*$ ]] || usage
[ -d "$1" ] && [ ! -L "$1" ] || usage
app=$(cd "$1" && pwd -P)
case "$rapport" in /*) ;; *) rapport="$PWD/$rapport" ;; esac  # écrit après le passage dans un dossier vide
travail=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/socle-porte.XXXXXX")
trap 'rm -rf "$travail"' EXIT

# Constats en texte (une ligne chacun), lus plus bas pour le rapport ; deploy.json["nom"] = nom du dépôt.
export SOCLE_FORMAT=texte SOCLE_DEPOT="$depot"
# App déjà en ligne : sa technique, lue dans le commit publié, ne change plus, même si ses réponses changent.
en_ligne=() fiche="$racine/catalogue/${depot#*/}.json"
if [ -f "$fiche" ]; then
  publie=$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["commit"])' "$fiche")
  technique=$(git -C "$app" show "$publie:.squelette/stack.toml" 2>/dev/null | sed -n 's/^stack = "\(.*\)"$/\1/p') || true # illisible : vide
  en_ligne=(--en-ligne "$technique")
fi
discret=""
[ "${GITHUB_ACTIONS:-}" != true ] || [ "${SOCLE_JOURNAL:-}" = complet ] || discret=1
jeton=""
suspendre() {  # sous GitHub Actions, aucune commande de workflow (::…::) venue de l'app n'agit
  [ "${GITHUB_ACTIONS:-}" = true ] || return 0
  jeton=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  echo "::stop-commands::$jeton"
}
reprendre() { [ -z "$jeton" ] || echo "::$jeton::"; jeton=""; }

faites=()  # « nom:code » de chaque étape lancée, dans l'ordre
# etape <nom> <commande…> : sortie gardée dans $travail/<nom>.log, et montrée sauf journal public ($discret,
# où seuls le nom de l'étape et son verdict s'affichent) ; résumé du socle (une section
# par contrôle en échec, SOCLE_RESUME) dans $travail/<nom>.md, vide au départ.
etape() {
  local nom=$1 code=0
  shift
  printf '\n##### Socle : %s #####\n' "$nom"
  : >"$travail/$nom.md"
  if [ -n "$discret" ]; then
    SOCLE_RESUME="$travail/$nom.md" "$@" >"$travail/$nom.log" 2>&1 || code=$?
    if [ "$code" = 0 ]; then echo "passé"; else echo "en échec (code $code)"; fi
  else
    suspendre
    SOCLE_RESUME="$travail/$nom.md" "$@" 2>&1 | tee "$travail/$nom.log" || code=$?
    reprendre
  fi
  faites+=("$nom:$code")
  return "$code"
}

# Socle du dépôt deployer : python3 -I -B, depuis un dossier vide (rien de l'app ne masque un module).
mkdir "$travail/vide"
cd "$travail/vide"
if etape porte python3 -I -B "$socle/outillage/cadrage.py" --socle "$socle" --app "$app" --porte --deploy --format texte "${en_ligne[@]}"; then
  if etape cadrage bash "$socle/outillage/controler.sh" cadrage "$socle" "$app" &&
    etape statique bash "$socle/outillage/controler.sh" statique "$socle" "$app"; then
    etape tests bash "$socle/outillage/controler.sh" tests "$socle" "$app" || true
    etape execution bash "$socle/outillage/controler.sh" execution "$socle" "$app" || true
  fi
fi

code=0
python3 -I - "$rapport" "$travail" "${faites[@]}" <<'PY' || code=$?
import html, os, re, sys

rapport, travail, faites = sys.argv[1], sys.argv[2], [f.split(":") for f in sys.argv[3:]]
TITRES = {"porte": "cadrage pour la mise en ligne", "cadrage": "cadrage", "statique": "contrôles statiques",
          "tests": "tests", "execution": "exécution"}
# Format texte des constats du socle (socle_check, cadrage.py, junit.py, boite_noire.py) : une ligne chacun.
CONSTAT = re.compile(r"(?P<chemin>\S.{0,300}?):(?P<ligne>\d+): (?P<code>[A-Z]{1,3}\d{2,3}) \[(?P<niveau>bloquant|avertissement)\] "
                     r"(?P<message>.*?)(?: — Pour la personne : (?P<phrase>.*))?")
ECHEC = re.compile(r"ÉCHEC (?P<titre>[^:]{1,80}) : (?P<message>.+)")
BILAN = re.compile(r"ÉCHEC Étape (?P<etape>[a-z]+) : en échec : (?P<liste>.+)")
OUVERTURE = re.compile(r"(`{3,})[a-z]*")  # bloc de code du résumé du socle (resume.py : ```text … ```)
COMMANDE = re.compile(r"::(stop-commands::)?[0-9a-f]{32}::?")  # suspension des commandes de workflow
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
# Échecs de la plateforme, pas de l'app (messages fixes de controler.sh) : titres de « ÉCHEC titre : … » et
# noms de son bilan. Une étape n'est « plateforme » que si elle n'a aucun autre échec ni constat.
PLATEFORME_TITRES, PLATEFORME_BILAN = {"Docker", "Référentiel"}, {"installation des outils"}
BUDGET, BUDGET_CONSTATS, LIGNES, RESERVE = 55000, 30000, 40, 200


def propre(texte, limite):
    texte = "".join(c if c.isprintable() else "?" for c in ANSI.sub("", texte))
    return texte if len(texte) <= limite else texte[:limite] + "…"


def bloc(lignes):  # bloc de code : ni HTML, ni lien, ni mention n'y agissent
    plus_long = max((len(m) for l in lignes for m in re.findall(r"`+", l)), default=0)
    barriere = "`" * max(3, plus_long + 1)
    return f"{barriere}text\n" + "\n".join(lignes) + f"\n{barriere}\n"


def sections(resume):
    """Sections « ### Étape … » du résumé du socle, coupées hors de ses blocs de code (le texte de l'app,
    dans ces blocs, ne peut ni en ouvrir une ni fermer un bloc). Un bloc resté ouvert est refermé."""
    parties, barriere = [], None
    for ligne in (propre(l, 1000) for l in resume.splitlines()):
        if barriere is None:
            if ligne.startswith("### ") or not parties:
                parties.append([])
            if m := OUVERTURE.fullmatch(ligne):
                barriere = m[1]
        elif re.fullmatch(f"`{{{len(barriere)},}}", ligne):
            barriere = None
        parties[-1].append(ligne)
    if barriere is not None:
        parties[-1].append(barriere)
    return ["\n".join(p).strip("\n") + "\n" for p in parties if "".join(p).strip()]


rouges, constats, details = [], [], []  # details : (titre, sections) de chaque étape en échec
plateforme, pas_au_bout = [], False  # étapes en échec pour une raison de la plateforme seulement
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
    titres, trouves = [], False
    for ligne in lignes:
        if m := CONSTAT.fullmatch(ligne):
            constats.append((m["niveau"] != "bloquant", m))
            trouves = True
        elif (m := ECHEC.fullmatch(ligne)) and not m["titre"].startswith("Étape "):
            constats.append((False, m))
            titres.append(m["titre"])
    # Code 2 : socle invalide ou erreur d'usage (cadrage.py, controler.sh), jamais la faute de l'app.
    if code == "2" or ((titres or echecs) and not trouves and set(titres) <= PLATEFORME_TITRES
                       and set(echecs) <= PLATEFORME_BILAN):
        plateforme.append(nom)
    try:  # résumé du socle : une section par contrôle en échec, la fin de sa sortie dans un bloc de code
        resume = open(os.path.join(travail, f"{nom}.md"), encoding="utf-8", errors="replace").read()
    except OSError:
        resume = ""
    if parties := sections(resume):
        details.append((TITRES[nom], parties))
    elif len(constats) == avant:  # ni résumé ni constat (socle invalide, erreur d'usage) : la fin de la sortie
        details.append((TITRES[nom], ["Fin de la sortie :\n\n" + bloc([propre(l, 300) for l in lignes[-LIGNES:]])]))

if not rouges:
    texte = "Tous les contrôles du socle sont passés : " + ", ".join(TITRES[n] for n, _ in faites) + ".\n"
    raison = ""
else:
    texte = "".join(f"- **{TITRES[nom]}** : en échec" + (f" ({html.escape(' ; '.join(e))})" if e else "") + "\n"
                    for nom, e in rouges)
    pas_au_bout = len(plateforme) == len(rouges)
    raison = propre(("contrôles du socle pas allés au bout (souci de la plateforme) : " if pas_au_bout else
                     "contrôles du socle en échec : ") + " ; ".join(
        TITRES[nom] + (f" ({' ; '.join(e)})" if e else "") for nom, e in rouges), 300)
    if pas_au_bout:
        texte = ("Les contrôles n'ont pas pu aller au bout, pour une raison de la plateforme (rien à corriger "
                 "dans l'app) :\n\n") + texte
    if constats:
        lignes, taille, restants = [], 0, 0
        for _, m in sorted(constats, key=lambda c: c[0]):
            if "code" in m.groupdict():
                entree = [f"{propre(m['chemin'], 200)}:{m['ligne']} · {m['code']}" + (" (avertissement)" if m["niveau"] != "bloquant" else ""),
                          f"  Ce qui ne va pas : {propre(m['message'], 2000)}"]
                if m["phrase"]:
                    entree.append(f"  Pour la personne : {propre(m['phrase'], 500)}")
            else:
                entree = [f"{propre(m['titre'], 80)}", f"  Ce qui ne va pas : {propre(m['message'], 2000)}"]
            if taille + sum(len(l) + 1 for l in entree) > BUDGET_CONSTATS:
                restants += 1
                continue
            lignes += entree + [""]
            taille += sum(len(l) + 1 for l in entree) + 1
        texte += ("\n#### Ce qui a bloqué\n\n" if pas_au_bout else "\n#### À corriger\n\n") + bloc(lignes[:-1])
        if restants:
            texte += f"\n… et {restants} autre(s) : « make verifier » (Next.js : « npm run verifier ») dans l'app donne la liste complète.\n"
    coupees = 0
    for titre, parties in details:
        entete, corps = f"\n<details><summary>Détail : {html.escape(titre)}</summary>\n\n", ""
        for partie in parties:
            if len(texte) + len(entete) + len(corps) + len(partie) + RESERVE > BUDGET:
                coupees += 1
                continue
            corps += partie + "\n"
        if corps:
            texte += entete + corps + "</details>\n"
    if coupees:
        texte += f"\n({coupees} section(s) du détail coupée(s) : « make verifier » (Next.js : « npm run verifier ») dans l'app les montre.)\n"
with open(rapport, "w", encoding="utf-8") as f:
    f.write(texte)
print(("ERREUR" if pas_au_bout else "ECHEC") + f" : {raison}" if raison else "OK")
sys.exit(3 if pas_au_bout else 0)
PY
[ "$code" = 0 ] || exit "$code"  # 3 : pas allés au bout (plateforme) ; sinon, le code des étapes décide
for fait in "${faites[@]}"; do [ "${fait#*:}" = 0 ] || exit 1; done
