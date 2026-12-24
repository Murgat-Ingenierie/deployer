# Socle des apps : architecture et contrats (v0.1)

Ce dépôt fournit le cadre imposé aux apps que Claude écrit pour des personnes qui ne codent pas :
modèle de départ, squelettes Python et Next.js, contrôles, seuils. Il est destiné à vivre dans le
dépôt deployer, dossier `socle/` : c'est ce socle-là qui contrôle les apps (§8). Aucune organisation
GitHub n'est supposée ; les dépôts d'app restent sur le compte qui les héberge. Sans autre
précision, ce qui suit décrit une app Python ; ce qui change pour Next.js est au §14. Ce document
fixe les contrats entre les morceaux : qui lit quoi, sous quel nom, dans quel format, et pourquoi.
Toute dérogation se discute ici d'abord. Le détail vit dans le code et dans `docs/`.

Principe directeur : **guider n'est pas garantir**. Les consignes et les hooks de Claude guident ;
seuls les contrôles que lance le deployer (porte et `controler.sh`, configurations prises dans son
socle, jamais dans l'app), sur chaque branche prête puis sur le commit fusionné, et le
pare-feu garantissent. Un contrôle sauté, planté ou neutralisé = échec.

Décisions communes :

1. **Fermer par défaut, par listes blanches de formes.** Une construction que le socle ne
   modélise pas exactement est refusée, avec un message qui donne la forme simple admise. Les
   contrôles décrivent ce qui est admis, jamais ce qui est interdit : sous-langage de bash et
   options de chaque programme pour la garde (§11), valeurs de module, décorateurs et mots-clés
   de route (S12), appels, arguments dépliés et mots-clés (S11), SQL des migrations, appels dans
   un gabarit (S16 et bac à sable), formes de requête, fonctions et opérateurs SQL d'une lecture
   (§5.11). Raison : chaque liste noire corrigée a laissé passer une variante au tour suivant.
   Un refus en trop coûte moins qu'un trou.
2. **Résoudre les noms, ou garantir à l'exécution.** Une règle statique ne compare jamais un nom
   tel qu'il est écrit : elle le résout (nom qualifié par les imports, portée, receveur connu).
   Quand c'est possible, la garantie passe à l'exécution (modules figés, classes et routeurs
   gelés, valeurs SQL vérifiées après compilation, instructions des migrations jugées sur la
   connexion SQLite). Raison : une analyse sans types qui compare des noms se contourne par un
   alias.
3. **Une seule règle pour lire un attribut par son nom**, quelle que soit la syntaxe (`x.nom`,
   motif `case C(nom=…)`, `hasattr`, alias pydantic, `format`, noms des champs d'un
   `Formulaire`) : sinon chaque syntaxe oubliée devient un détour.
4. **Session de Claude : la garde guide, la porte du deployer garantit.** Les personnes
   travaillent depuis le navigateur, l'application de bureau ou un terminal, sur un poste que
   personne ne règle pour elles (ni réglages gérés, ni sandbox imposée). La garde par hooks
   refuse tôt, par listes blanches ; une garde en panne laisse passer en prévenant la personne,
   pour ne jamais rendre la session inutilisable. Ce qui part en ligne, la porte en juge (§8).
5. **Aucun nouveau nom public du socle pour l'app** sans l'écrire ici et dans la liste blanche
   (§7.7). Les noms internes (`socle.figer`, `socle.portee`…) ne s'importent ni depuis `app/`, ni
   depuis les tests métier, les données fictives ou les migrations.
6. **Défense en profondeur sur ce qui touche aux données des personnes** : la portée est vérifiée
   statiquement (socle_check), à l'exécution (session protégée : forme de la requête, valeurs
   de la condition de portée, SQL émis, recopies vers un objet commun ; barrière des
   migrations) et par les tests imposés (données fictives, parcours, saisies, volumes,
   fichiers).

Ce qui reste ouvert en v0.1 est dit au §13, couche par couche.

## 1. Versions épinglées (relevées le 15/12/2026)

| Élément | Version | Épingle |
|---|---|---|
| Python (image) | 3.13 | `python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` |
| uv (image) | 0.13.15 | `ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027` |
| fastapi | 0.168.1 | `==` dans pyproject |
| starlette | 1.10.0 | (dépendance de fastapi, épinglée aussi) |
| jinja2 | 3.1.6 | |
| sqlalchemy | 2.1.10 | |
| alembic | 1.20.1 | |
| pydantic | 2.14.4 | |
| uvicorn | 0.57.0 | |
| python-multipart | 0.0.34 | |
| httpx2 | 2.18.1 | groupe `tests` (TestClient de Starlette 1.10 ; httpx seul y est déprécié) |
| pytest | 9.2.0 | groupe `tests` |
| coverage | 7.18.0 | groupe `tests` |
| mypy | 2.4.1 | groupe `tests` : lancé dans le conteneur de tests, contre les dépendances du verrou |
| ruff | 0.17.7 | outils de CI (hôte) ; aussi `uv tool run ruff@0.17.7` dans l'app |
| import-linter | 2.17 | outils de CI (hôte) ; aussi `make verifier` |
| djlint | 1.54.8 | outils de CI (hôte) |
| htmx | 2.0.11 | `python/socle/static/socle/vendor/htmx-2.0.11.min.js`, intégrité npm sha512 vérifiée, sha256 `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |
| gitleaks | 8.30.1 | sha256 `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb` (même binaire que le deployer) |
| actions/checkout | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| actions/setup-python | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |

uv vient de `requirements-outils.txt` sur l'hôte de la CI et de l'image ci-dessus dans le
conteneur : aucune action `setup-uv`. Ces versions sont plus récentes que ce que les auteurs
connaissent : toute API utilisée se vérifie dans la source de la version épinglée (tag exact),
jamais de mémoire. `tests/test_ci.py` compare ce tableau aux workflows, à `controler.sh` et à
`requirements-outils.txt`.

## 2. Arborescence du dépôt socle

```
VERSION                         version du socle (0.1.0)
README.md  CHANGELOG.md  ARCHITECTURE.md
docs/prerequis-plateforme.md    ce que le deployer lance sur chaque branche prête, et quand (§8)
docs/sessions-claude.md         ce que le socle pose dans une session, ce qui reste hors d'atteinte
amorce/                         premier commit d'un projet : recueil du besoin, sans code (§9)
commun/                         posé dans toute app : hooks, noms de variables réservés, fins de ligne
                                (§4, §11)
python/                         squelette d'une app Python (§3 à §6, §11)
nextjs/                         squelette d'une app Next.js (§14)
outillage/
  socle_check/                  contrôleur maison, bibliothèque standard seulement (§7)
  configs/                      ruff.toml, mypy.ini, importlinter.ini, pytest.ini, djlint.toml,
                                gitleaks.toml, dependances.toml, imports.toml (§7.6, §7.7)
  controler.sh                  séquence des contrôles, source unique, lancée par le deployer (§8.2)
  cadrage.py  junit.py  boite_noire.py  lancer_conteneur.sh  resume.py
  installer_outils.sh  requirements-outils.txt                                         (§8)
.github/workflows/ci-socle.yml  CI du socle lui-même, gardée pour référence (§8.5)
temoins/<stack>/                app témoin : surcouche métier qui doit passer partout (§10)
pieges/python/<nnn-nom>/        surcouches piégées : chacune échoue pour sa raison (§10)
pieges/python/INVENTAIRE.toml   ce qui prouve que tests imposés, gardes et asserts voient un défaut
pieges/nextjs/                  écritures, migrations et défauts que les contrôles refusent (§14)
scripts/                        choisir.py, poser_socle.py, referentiel.py, assembler.py,
                                essayer_pieges.py, publier.py (§10)
tests/                          tests du dépôt (unittest, bibliothèque standard), lancés par ci-socle
.gitignore                      caches d'outils seulement (un piège peut contenir un fichier caché)
```

Langue : identifiants, messages, commentaires et documentation en français, comme le deployer.
Messages d'erreur : une consigne précise pour Claude, une phrase sans jargon pour la personne.

## 3. Une app posée : zones

Une app posée a l'arborescence de `python/` et de `commun/`, plus son code métier. Les zones sont
définies dans `python/.squelette/structure.toml` (format §7.2), seule source de vérité :

- **socle** [S] : copiée telle quelle depuis le socle, figée, vérifiée par manifeste (sha256,
  S03). Claude n'y écrit jamais. `CLAUDE.md`, `Dockerfile`, `Makefile`, `alembic.ini`,
  `.dockerignore`, `.gitignore`, `.gitattributes`, `.claude/**`, `.github/**`, `.squelette/**`,
  `socle/**`, `scripts/**`, `migrations/env.py`, `migrations/script.py.mako`, `tests/__init__.py`,
  `tests/conftest.py`, `tests/socle/**`.
- **métier** [M] : écrite par Claude, chemins en liste fermée (motifs `{r}`, `{v}`, `{m}`…) :
  `app/**` rangé par couche, `tests/pages/**`, `tests/services/**`, `tests/depots/**`,
  `tests/donnees_fictives/**`, `migrations/versions/<nnnn>_<nom>.py`, des documents sous `docs/`
  (`.md` et `.toml` seulement : ni script, ni fichier de données), `README.md`, `deploy.json`,
  `pyproject.toml`, `uv.lock`.
- **sensibles** (sous-ensemble du métier) : `pyproject.toml`, `uv.lock`, `deploy.json`,
  `app/acces.py`, `migrations/versions/*`. Ils suivent le chemin commun (contrôles du deployer,
  fusion par le Claude de l'app) ; le message de commit les nomme, et un dev peut les relire
  après coup (§13.8).
- **requis** : fichiers métier que lint-imports exige (`app/__init__.py`, `app/principal.py`,
  `app/acces.py` et les `__init__.py` des couches) ; les supprimer est un S01.
- **noms réservés** : `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.claude`, `.mcp.json`,
  refusés hors zone socle, à toute profondeur et en toute casse : Claude Code les lirait comme
  des consignes.

Fichiers métier initiaux (posés seulement s'ils sont absents, jamais écrasés) : `app/**` minimal
(§5.10), `deploy.json`, `pyproject.toml`, `README.md`, `tests/pages/test_accueil.py`,
`tests/donnees_fictives/generer.py`, les `__init__.py` des tests, `migrations/versions/.gitkeep`.

L'app reçoit aussi, en zone socle, une copie des outils pour la session de Claude :
`.squelette/outils/socle_check/` et `.squelette/outils/configs/`, plus `.squelette/manifeste.json`,
`.squelette/version`, `.squelette/structure.toml`, `.squelette/seuils.toml`,
`.squelette/stack.toml`, `.squelette/variables_reservees.toml` (§4). **Les contrôles n'utilisent
jamais ces copies** : ils prennent tout dans le socle du deployer.

## 4. Contrat avec la plateforme (deployer, lu dans CONSIGNE.md et synchro.sh)

- Mise en ligne : quand la personne dit que c'est prêt, le Claude de l'app pousse
  `git push origin HEAD:pret/<sujet>`. Pour une app du socle, le deployer contrôle avant de
  fusionner (« socle / contrôles ») : vert, il fusionne dans `main` ; rouge, rien n'est fusionné
  et le rapport est sur la branche `controles/<sujet>`. Il contrôle encore le commit fusionné
  avant de construire ; l'app est en ligne 10 à 20 minutes après la fusion, l'issue est sur
  `controles/_mise-en-ligne`, et la personne qui gère l'app est prévenue dans le chat. Claude n'a
  ni compte GitHub ni gh, seulement la clé de ce dépôt. App « du socle » : description du dépôt
  GitHub `Projet créé depuis le tableau de bord (socle)` ; toute autre app garde son chemin actuel.
- `Dockerfile` à la racine ; `USER` numérique non nul (10001:10001) ; écoute HTTP sur 8080
  (`PORT`) ; `GET /healthz` répond 200 quand l'app est prête ; système de fichiers en lecture
  seule sauf `/tmp` (64 Mo) et `/data` ; aucune capacité ; 1 CPU ; 512 Mo ; pas de serveur de
  base dans l'image.
- La plateforme fournit `APP_URL` (`https://<nom>.<domaine interne>`) et `PORT`. Le socle tire le
  nom de l'app du premier label d'`APP_URL` et refuse de démarrer s'il diffère de
  `deploy.json["nom"]`.
- `ROLE_ADMIN` : nom du rôle Keycloak des administrateurs de la plateforme, défaut `admin-apps`.
  Ils sont admins de chaque app. C'est le seul rôle que l'app tient de Keycloak : on ne crée ni
  rôle ni client Keycloak par app ; les rôles d'une app et les personnes qui les ont se listent
  par e-mail dans l'app (`app/acces.py`, §5.2).
- `DATA_DIR` : défaut `/data`. Base : SQLite, `deploy.json["base"] = "sqlite:app.db"` →
  `/data/app.db`. `donnees: true`.
- Identité : en-têtes `X-Auth-Request-Email` (une valeur) et `X-Auth-Request-Groups` (lignes
  répétées et/ou valeurs séparées par des virgules ; `role:<rôle realm>`,
  `role:<client>:<rôle>`), posés par oauth2-proxy, effacés en amont par Traefik. L'app ne lit
  dans les groupes que `role:<ROLE_ADMIN>`. `/oauth2/sign_out` déconnecte.
- `deploy.json` (forme du deployer) : `nom`, `donnees` (true), `memoire` (512), `base`
  (`"sqlite:app.db"`), `base_initiale` (`[]`), `variables` (liste `{nom, secret, obligatoire,
  description}`), `donnees_personnelles`, `justification`, `sorties_reseau` (`[]`), `remarques`.
  Refusés par le socle (S22, et au démarrage pour ce qui se lit à l'exécution) : `recharger_base`,
  `base_initiale` non vide, `base` autre que `sqlite:<fichier>`, `memoire` hors de 1 à 4096,
  `sorties_reseau` non vide (= un dev), variable dont le nom contient `CLIENT_SECRET` ou est
  réservé.
- Noms de variables réservés : ceux que posent la plateforme (`APP_URL`, `DATA_DIR`, `PORT`,
  `ROLE_ADMIN`, `SOCLE_*`, `KEYCLOAK_*`), et ceux que lisent le système, la glibc, le shell,
  l'interpréteur ou un outil (`PATH`, `HOME`, `LD_*`, `GCONV_PATH`, `PYTHON*`, `GIT_*`, `UV_*`,
  `LC_*`, mandataires…). Raison : une variable de l'app ne doit jamais changer le comportement
  de ce qui la lance. **Source unique** : `commun/.squelette/variables_reservees.toml`
  (`version = 1` ; `motif` `^[A-Z][A-Z0-9_]{1,63}$`, majuscules seulement ; `noms` ;
  `prefixes` ; `contient`, facultative, sous-chaînes refusées où qu'elles soient :
  `CLIENT_SECRET`). Quatre lecteurs, sans liste à eux : socle_check (S22, sur la copie du
  référentiel), `outillage/cadrage.py --deploy` (C04 : étapes de `controler.sh` et porte du
  deployer), `python/scripts/migrer.py` (`make migration`, et `make essayer` qui s'en sert) et
  `socle.reglages` au démarrage (§5.1). Fichier mal formé ou d'une autre version : erreur, jamais
  une liste vide. Un test du dépôt vérifie que chaque lecteur refuse un nom qui contient
  `CLIENT_SECRET`. L'image finale porte ce fichier (`/app/.squelette/variables_reservees.toml`,
  copié sous son nom exact : la construction échoue s'il manque) : en production, l'app
  applique toute la liste au démarrage.

## 5. Le paquet `socle` (python/socle/, zone socle)

Seul code qui touche requête brute, environnement, base et réseau. Le métier ne voit que les noms
publics de la liste blanche (§7.7). Typé strict (mypy strict).

Chaque module du socle appelle `figer(__name__)` en dernière ligne (`socle/figer.py`) : ses noms
ne se réaffectent, ne s'ajoutent ni ne se suppriment plus (AttributeError), et le démarrage
vérifie qu'ils sont tous figés. Raison : le code métier tourne dans le même processus ; il ne doit
pas pouvoir changer une décision de sécurité (`securite.CSP`, une méthode sûre…).

Les classes du socle ne se figent pas (SQLAlchemy et pydantic les complètent), elles se
**relèvent** : `figer` prend l'empreinte de chaque classe du module (chaque attribut et, pour une
fonction, propriété ou méthode de classe, son code, ses valeurs par défaut et sa fermeture). De
même, au premier import du socle, avant tout code de l'app, chaque classe et fonction des modules
du cadre (`MODULES_DU_CADRE` : application, routage, middlewares, requêtes, fichiers statiques de
Starlette et FastAPI) est relevée. Le démarrage compare (§5.5) : une méthode remplacée, même par
une copie identique, ajoutée, retirée ou dont le code change sur place arrête l'app. socle_check
refuse en plus qu'on y touche (§7.4).

Les **déclarations de l'app** se gèlent quand `creer_app` a fini de les lire : classes de modèles
(métaclasse `_ClasseDeModele`, après `configure_mappers()`), de formulaires (`_ClasseDeFormulaire`)
et chaque `Routeur` avec ses routes (§5.5). Un attribut de classe posé, réaffecté ou supprimé
ensuite lève AttributeError. Raison : une classe est partagée par toutes les requêtes ; modifiée,
elle garderait l'état d'une personne pour la suivante. C'est la garantie d'exécution derrière
S12, qui ne suit pas tous les alias (§13).

### 5.1 `socle/reglages.py`

```python
@dataclass(frozen=True, slots=True)
class Reglages:
    app_url: str                      # APP_URL, obligatoire, https:// (http:// seulement pour *.localhost)
    origine: str                      # schéma://hôte[:port] d'APP_URL
    nom_app: str                      # premier label de l'hôte d'APP_URL ; == deploy.json["nom"], sinon RuntimeError
    role_admin: str                   # ROLE_ADMIN, défaut "admin-apps"
    dossier_donnees: Path             # DATA_DIR (absolu), défaut /data
    url_base: str                     # "sqlite:///" + dossier_donnees/<fichier de deploy.json["base"]>
    version_socle: str                # contenu de .squelette/version ("inconnue" si absent)
    sorties_reseau: tuple[str, ...]   # deploy.json["sorties_reseau"]
    variables: Mapping[str, str]      # valeurs des variables déclarées dans deploy.json (absentes : "")
    essais: bool                      # SOCLE_ESSAIS=1 ET hôte d'APP_URL finissant par ".invalid"

def charger(racine: Path | None = None, environ: Mapping[str, str] | None = None) -> Reglages
def reglages() -> Reglages            # instance du processus, chargée au premier appel
def variable(nom: str) -> str         # variable déclarée dans deploy.json ; KeyError si non déclarée
def port_ecoute(environ: Mapping[str, str] | None = None) -> int   # PORT, défaut 8080
```

Seul module du socle et de l'app qui lit `os.environ`. `racine` = dossier qui contient
`deploy.json` (défaut : parent du paquet `socle`). Toute incohérence fait échouer `charger()` :
variable `obligatoire` absente, nom de variable réservé, `deploy.json` refusé (§4). Mieux vaut
une app arrêtée qu'une app mal branchée.

Noms réservés : `charger()` lit la source unique `.squelette/variables_reservees.toml` de la
racine (§4 : `version = 1`, motif ancré par `^…$`, `noms`, `prefixes`, `contient`) ; une source
illisible ou invalide arrête l'app. Un plancher s'applique toujours : `KEYCLOAK_*`, `SOCLE_*` et
`*CLIENT_SECRET*` ; il s'applique seul si le fichier est absent, ce qui n'arrive que pour une
copie du socle hors d'une app posée (l'image finale porte le fichier, §4). Message : « la
variable X est réservée (nom réservé, préfixe réservé P, contient C, ou ne respecte pas le
motif) ».

### 5.2 `socle/roles.py`

```python
EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")   # forme d'une adresse, ≤ 254
@dataclass(frozen=True, slots=True)
class Role:
    description: str
    personnes: tuple[str, ...] = ()       # e-mails des personnes qui ont ce rôle

@dataclass(frozen=True, slots=True, eq=False)
class Roles(Mapping[str, Role]):          # nom → Role, en lecture seule
    declares: Mapping[str, Role]
    admins: tuple[str, ...] = ()          # e-mails des admins de l'app

def roles(*, admins: tuple[str, ...] = (), **declares: Role) -> Roles   # vérifie, met en minuscules
```

App : `app/acces.py` contient seulement `ROLES = roles(…)`, forme imposée par S19 :

```python
ROLES = roles(
    admins=("marie@exemple.fr",),
    valideur=Role("Valide les demandes", personnes=("paul@exemple.fr", "lea@exemple.fr")),
)
```

(ou `ROLES = roles()`). Les rôles de l'app se tiennent dans l'app : Keycloak ne dit que qui est
connecté (son e-mail) ; on ne crée ni rôle ni client Keycloak par app. Donner ou retirer un rôle
à quelqu'un, c'est changer cette liste, comme le reste du code : la porte du deployer
la contrôle avant la mise en ligne. Les admins de l'app (`admins=`) ont tous les rôles, comme les
admins de la plateforme (`role:<ROLE_ADMIN>`, §5.3), qui restent admins de chaque app. Noms :
`[a-z][a-z0-9-]{1,30}`, `admin` réservé ; un rôle se déclare en argument nommé
(`chefchantier=Role("Chef de chantier")`), où un tiret est impossible : le message de S19 donne
donc la forme en minuscules et chiffres, de 2 à 31 caractères, sans « _ » ni accent ; `admins`
n'est pas un nom de rôle. `personnes=` et `admins=` : un tuple de textes, chacun une adresse
entière qui suit `EMAIL` après `strip().lower()` (même forme que l'e-mail lu au §5.3), 254
caractères au plus, une fois chacune (doublon refusé, casse comprise) ; ils sont gardés en
minuscules. Refusé dès l'import (`TypeError`, `ValueError`) : un texte au lieu d'un tuple (la
virgule de `("paul@exemple.fr",)` oubliée), un domaine seul (`"@exemple.fr"`), un motif, une
liste. S19 fait les mêmes contrôles à la lecture du code, et S13 y refuse les adresses d'essai
(`exemple.fr`, `.invalid`) : `app/acces.py` liste de vraies personnes, les tests donnent leurs
rôles par `connecte()` (§6). `creer_app` revérifie `ROLES` et le fige.

### 5.3 `socle/identite.py`

```python
class NonConnecte(Exception): ...                 # → 401
class Interdit(Exception):                        # → 403 ; plusieurs rôles : l'un d'eux suffit
    def __init__(self, role: str, *autres: str, raison: str = "") -> None   # raison : journal, jamais la page
@dataclass(frozen=True, slots=True)
class Personne:
    email: str                                     # minuscules, clé « propriétaire »
    roles_app: frozenset[str]                      # noms de ROLES dont personnes= contient l'e-mail
    admin: bool
    _bruts: frozenset[str] = field(repr=False, compare=False)
    def a_le_role(self, role: str) -> bool         # admin ou role in roles_app

def lire(entetes: Headers, *, role_admin: str, roles: Roles) -> Personne
async def personne(conn: HTTPConnection) -> Personne     # interne : dépendance de chaque route
Moi = Annotated[Personne, Depends(personne)]
def exiger(role: str, *autres: str) -> params.Depends    # 403 si aucun des rôles ; l'un suffit ; "admin" admis
```

Règles de `lire` (dans cet ordre) :
1. Présence de l'un de ces en-têtes = 401 : `x-forwarded-email`, `x-forwarded-user`,
   `remote-user`, `authorization`, et toute variante avec `_` d'un en-tête d'identité
   (`x_auth_request_email`…).
2. `x-auth-request-email` : exactement une ligne, sinon 401. `strip().lower()`, ≤ 254 caractères,
   `[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+` en entier (`roles.EMAIL`), sinon 401.
3. Groupes : toutes les lignes de `x-auth-request-groups`, découpées sur `,`, `strip()`, gardées si
   1 ≤ longueur ≤ 200, 500 premières au plus.
4. `admin` = `role:<role_admin>` présent dans les groupes (comparaison exacte, casse comprise), ou
   l'e-mail dans `ROLES.admins`.
5. `roles_app` = noms `n` de ROLES dont `personnes` contient l'e-mail (comparaison exacte, les
   deux côtés en minuscules). Aucun groupe ne donne un rôle de l'app : `role:app-<nom>:<n>`,
   `role:<n>` et les rôles par défaut de Keycloak sont sans effet.

Rôles d'essai : en essais seulement (`Reglages.essais` : `SOCLE_ESSAIS=1` et `APP_URL` en
`.invalid`, jamais en production), si la requête porte la clé `ROLES_D_ESSAI`
(`"socle.roles_d_essai"`) dans son scope ASGI, `personne()` prend les rôles qu'elle nomme à la
place de ceux de `app/acces.py` (`admin` : admin de l'app ; l'admin de la plateforme vient
toujours de l'en-tête ; un nom non déclaré est ignoré). Seule la fixture `connecte()` des tests
la pose (§6), dans le processus de tests : une requête HTTP ne la pose pas, et hors essais elle
est ignorée (test imposé `test_roles_d_essai_seulement_en_essais`, mutant
`roles-d-essai-hors-essais`). Raison : un test donne un rôle à une personne d'essai sans écrire
d'adresse dans `app/acces.py`, et `make essayer`, qui tourne hors essais, n'a pas ce passage.

`personne()` lit `app.state.socle` (§5.5) et **refuse tant que le démarrage n'a pas été vérifié**
(`Contexte.demarrage.verifie`) : si la pile des middlewares était contournée, chaque route
refuserait encore. `exiger("valideur")` garde une route pour un rôle ; `exiger("valideur",
"compta")` pour plusieurs, dont l'un suffit (le 403 les nomme tous). Chaque rôle ne s'écrit
qu'une fois (ValueError sinon) et suit le motif des noms de rôle. `exiger` enregistre les rôles
dans un registre interne ; `creer_app` lève RuntimeError si un rôle exigé n'est ni `admin` ni
déclaré dans ROLES. Le callable de garde porte `_socle_role` (le premier rôle) et `_socle_roles`
(tous) : les tests de matrice les retrouvent dans `route.dependant`, et le démarrage vérifie
chacun.

### 5.4 `socle/base.py`

```python
class Modele(DeclarativeBase): ...                # interne : convention de nommage (ix, uq, ck, fk, pk) ;
                                                  # classe gelée par creer_app (§5)
class ModeleProprietaire(Modele):                 # __abstract__ ; objet d'une personne
    id: Mapped[int]                               # clé primaire
    proprietaire: Mapped[str]                     # String(254), index=True ; posé par le dépôt
    cree_le: Mapped[datetime]                     # InstantUTC, posé à l'insertion
    modifie_le: Mapped[datetime]                  # InstantUTC, mis à jour à chaque écriture
class ModeleCommun(Modele):                       # __abstract__ ; visible par toutes les personnes de l'app
    id: Mapped[int]; cree_par: Mapped[str]; cree_le: Mapped[datetime]; modifie_le: Mapped[datetime]
class InstantUTC(TypeDecorator[datetime])         # stocké en UTC sans fuseau ; refuse une heure sans fuseau
                                                  # et une date seule (TypeError qui donne la forme :
                                                  # datetime.combine(jour, time(), UTC))

@dataclass(frozen=True) class Moteurs: ecriture: Engine; lecture: Engine
def creer_moteurs(reglages: Reglages) -> Moteurs
def creer_moteur_migrations(reglages: Reglages) -> Engine     # migrations : NullPool, clés étrangères vérifiées à la fin
class UniteDeTravail:                             # middleware ASGI pur (§5.5)
    def __init__(self, app: ASGIApp, *, fabrique: FabriqueDeSession) -> None
def session(conn: HTTPConnection, moi: Moi) -> Session      # interne : session de la requête, à la portée de moi
SessionDep = Annotated[Session, Depends(session)]
```

- SQLite : `journal_mode=WAL`, `synchronous=FULL`, `busy_timeout=5000`, `foreign_keys=ON`,
  `journal_size_limit=67108864`, `cache_size=-8000`, à chaque connexion. Pilote en mode
  autocommit (`isolation_level=None`) et `BEGIN IMMEDIATE` émis à l'ouverture de transaction
  (moteur d'écriture), `BEGIN` simple (moteur de lecture).
- Moteur de **lecture** : `PRAGMA query_only=ON` sur chaque connexion. GET et HEAD n'utilisent que
  lui : une écriture pendant un GET lève une erreur (500). C'est la garantie « GET n'écrit
  jamais ».
- Pool : `pool_size=8`, `max_overflow=2`, `pool_timeout=5` par moteur ; le limiteur de fils
  d'anyio est ramené à 8 au démarrage (lifespan).
- `UniteDeTravail` : crée paresseusement la session de la requête par `fabrique` (en pratique
  `socle.portee.SessionProtegee`, §5.11), pour la personne connectée ; une requête n'a qu'une
  personne. Au premier `http.response.start` :
  - GET ou HEAD : annulation ; si la page laisse des objets modifiés en session, la réponse est
    remplacée par une page 500 (la modification serait perdue en silence) ;
  - autre méthode, statut < 400 : `commit()` sur sa propre réserve de fils
    (`FILS_DE_VALIDATION = 2`), pour qu'une validation n'attende jamais un fil occupé par une
    requête qui attend le verrou d'écriture de SQLite. Un refus du contrôle des écritures à la
    validation donne 403 (Interdit) ou 404 (Introuvable), tout autre échec 500 ;
  - statut ≥ 400 ou exception : `rollback()`. Toujours `close()`.
  Ne dépend pas de la sémantique des dépendances `yield` de FastAPI.
- `session(conn, moi)` dépend de `Moi` : la session porte la personne de la requête, aucune autre.
- En essais (`reglages.essais`), un compteur SQL est branché (§5.8) et les dépôts ajoutent
  `raiseload("*", sql_only=True)` : tout chargement paresseux lève une erreur.

### 5.5 `socle/app.py`

```python
class Demarrage: verifie: bool                     # vrai une fois les contrôles du démarrage passés
@dataclass(frozen=True) class Contexte:           # app.state.socle
    reglages: Reglages; roles: Roles; moteurs: Moteurs
    vues: Environment                              # en pratique le bac à sable du socle (§5.8)
    demarrage: Demarrage
class Routeur(APIRouter):
    def __init__(self, *, prefix: str = "") -> None   # dependencies=[Depends(personne)], réponses HTML,
                                                       # route_class = route du socle (figée avec lui)
def creer_app(*, titre: str, routeurs: Sequence[Routeur], roles: Roles) -> FastAPI
```

`creer_app` :
- `FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False, lifespan=…,
  telemetry=<tout désactivé>)` ; `app.state.socle = Contexte(…)`.
- Monte `/static/socle` (fichiers de `socle/static/socle`) puis `/static` (`app/static`), sans
  index de dossier ; ajoute `/healthz` (§5.8) ; inclut chaque `Routeur` (TypeError sinon) ; pose
  les pages d'erreur (§5.7).
- Gèle les déclarations (§5) : modèles et formulaires, puis chaque `Routeur` et ses routes, dont
  les listes deviennent des tuples, les ensembles des `frozenset` et les dictionnaires des
  vues en lecture seule ; ensuite, aucun attribut ne s'y pose ni ne s'y retire (`routeur.tags`,
  `add_api_route`, `route.endpoint`…). Le `Dependant` de chaque route est figé lui aussi : ses
  listes deviennent des tuples, sous-dépendances comprises (`route.dependant.dependencies`), et
  ses attributs ne se réaffectent ni ne se suppriment plus (`_DependantFige`). Une route
  étrangère dans un `Routeur` (`include_router`, websocket, `route_class`) arrête `creer_app`,
  avec la forme admise (`@routeur.get`, `@routeur.post`). `Routeur(…)` ne prend que `prefix=` :
  un rôle se pose sur chaque route (`dependencies=[exiger(…)]`).
- Relève les textes constants du code de l'app (constantes des modules `app.*` et attributs de
  leurs classes, tuples et `frozenset` compris) : le contrôle des recopies ne les compte pas
  comme des textes privés (§5.11).
- Chemin sans route : `app.router.default = chemin_inconnu`, qui répond **401 sans identité
  valable, 404 avec**. Raison : un chemin inconnu ne doit rien apprendre à qui n'est pas connecté,
  et `redirect_slashes=False` évite une redirection servie hors du contrôle de l'identité.
- Middlewares, de l'extérieur vers l'intérieur : `GardeReponses`, `MemeOrigine`,
  `UniteDeTravail(fabrique=SessionProtegee)`.
- Relève l'état de ce qu'il vient de poser (attributs de l'app et de son routeur, contexte,
  gestionnaires d'erreurs, montages, middlewares déclarés avec leurs réglages, globales, filtres,
  tests et appels admis des gabarits) puis vérifie tout une première fois. Il relève aussi tout
  le bac à sable des gabarits (échappement, chargeur déplié jusqu'à ses dossiers, politiques,
  `finalize`, `undefined`, tables d'opérateurs ; hors cache) et chaque montage (chemin, nom,
  et pour ses fichiers statiques : dossier, `all_directories`, `follow_symlink`, `html`) ; les
  listes et dictionnaires sont dépliés, pour qu'un ajout sur place se voie.

**Contrôle du cadre au démarrage.** Le lifespan refait les contrôles **après** l'exécution de
`app/principal.py`, puis seulement passe `demarrage.verifie` à vrai. Avant, `GardeReponses` répond
500 à toute requête et `personne()` refuse : si le démarrage est contourné, aucune page n'est
servie. Contrôles (échec = RuntimeError, l'app ne démarre pas) :
- l'app est une `FastAPI` et son routeur un `APIRouter`, ceux de `creer_app` ; aucun attribut de
  l'app ou du routeur ajouté, retiré ni remplacé depuis `creer_app` (comparaison par identité ;
  seule exception, la pile que Starlette construit au premier appel) ; pas de crochet de
  démarrage ni de dépendance globale sur le routeur ; `app.state.socle`, gestionnaires d'erreurs
  et `chemin_inconnu` intacts ; `dependency_overrides` vide ;
- gabarits : l'environnement est le bac à sable du socle (type exact), avec des globales, filtres,
  tests et appels admis identiques à ceux que `creer_app` a posés (§5.8), et le même état
  relevé (échappement, chargeur, politiques…) ; montages et fichiers statiques inchangés ;
- middlewares : exactement ceux du socle, dans l'ordre, avec leurs réglages (`MemeOrigine` avec
  l'origine des réglages, `UniteDeTravail` avec `SessionProtegee`, `GardeReponses` sans réglage,
  aucun argument positionnel) ; la pile en place est comparée maillon par maillon, attributs
  d'instance compris, à celle que construit `FastAPI.build_middleware_stack(app)` (méthode de la
  classe, jamais celle de l'instance) ;
- méthodes qui construisent et parcourent la pile et aiguillent les routes
  (`METHODES_DE_LA_PILE`, sur `FastAPI`, `Starlette`, `APIRouter`, `Router`, `APIRoute`, `Route`,
  `Mount`, `BaseRoute`) : celles relevées à l'import du socle, avec leur module et leur fichier
  d'origine ; classes et fonctions du cadre (`MODULES_DU_CADRE`) inchangées depuis leur relevé
  (§5) ;
- routes : chaque `APIRoute` hors `/healthz` dépend de `personne`, sinon « route sans identité » ;
  méthodes admises GET et POST, sinon « méthodes non admises sur <chemin> : […] ; seules GET
  (lire) et POST (écrire) sont admises », avec la forme admise (`@routeur.post("<chemin>/modifier")`,
  `@routeur.post("<chemin>/supprimer")`) ; S12 refuse déjà `@routeur.put`, `patch` et `delete` à
  la lecture ; seuls les montages du socle ; pas de route de secours ; chaque rôle exigé (par
  `exiger` ou par un dépôt) est déclaré ;
- socle : modules figés, classes du socle inchangées depuis leur relevé (§5), dépôts inchangés
  depuis leur création (`modele`, `voir_tout`, `ecrire_commun`), modèles conformes
  (`defauts_des_modeles`, §5.11).

Raison : le code de `app/principal.py` et des pages tourne avant le démarrage ; tout ce qu'il
aurait pu changer au cadre est revu une fois qu'il a fini. Une altération faite plus tard,
pendant une requête, est refusée sur les déclarations gelées (AttributeError) ; pour le reste
du cadre, elle reste du ressort de la lecture du code (socle_check, §13).

App : `app/principal.py`, forme exacte imposée par S19 :
```python
from app.acces import ROLES
from app.pages import accueil
from socle.app import creer_app

app = creer_app(titre="Nouvelle app", routeurs=[accueil.routeur], roles=ROLES)
```

### 5.6 `socle/securite.py` (middlewares ASGI purs)

Les décisions portent sur des littéraux (méthodes sûres GET et HEAD, chemin `/healthz`) dans un
module figé : le code métier ne les change pas.

- `MemeOrigine` : toute méthode autre que GET et HEAD est acceptée si `Sec-Fetch-Site` vaut
  exactement `same-origin` ; si `Sec-Fetch-Site` est absent, si `Origin` vaut exactement
  `reglages.origine` ; sinon 403 (page française). `/healthz` exempté.
- `GardeReponses` :
  - ferme toute connexion websocket (code 1008) ;
  - répond 500 tant que le démarrage n'est pas vérifié (§5.5) ;
  - borne le corps des requêtes à `CORPS_MAX` = 10 Mio : 413 si `Content-Length` l'annonce, ou
    dès que le flux le dépasse (la lecture s'arrête là). Raison : une app tient dans 512 Mo ;
  - sur chaque réponse : retire tout `Set-Cookie` et tout `Access-Control-*` (et journalise),
    pose `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'
    'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action
    'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'` (constante `CSP`, reprise
    telle quelle par les tests et la boîte noire), `X-Content-Type-Options: nosniff`,
    `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy:
    same-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()` ;
  - `Cache-Control` : sous `/static/` avec un paramètre `v=` et un statut 200 ou 304 :
    `public, max-age=31536000, immutable` ; sous `/static/` sinon : `no-cache` ; ailleurs :
    `no-store` ;
  - page 500 si l'app plante avant d'avoir répondu (aucun traceback renvoyé).

### 5.7 `socle/erreurs.py`

`Introuvable(Exception)` → 404. Pages françaises (`socle/templates/socle/erreur.html`, page de
secours sans gabarit si le rendu échoue) :
- 401 : « Ouvre l'app depuis son adresse : la connexion passe par la plateforme. » Sous htmx
  (`HX-Request: true`) : en-tête `HX-Refresh: true`.
- 403 sur un rôle manquant : « Il te manque le rôle « <rôle> » de cette app. Demande-le à la
  personne qui gère l'app. » (« « a » ou « b » » quand l'un de plusieurs rôles suffit). Un refus
  d'écrire un objet commun porte en plus une raison, journalisée (« 403 sur <chemin> : … ») et
  jamais montrée à la personne : « écrire un X (objet commun) demande ecrire_commun de son
  dépôt, … ; sans ecrire_commun, seul l'admin écrit : déclare ecrire_commun = "<rôle>" dans le
  dépôt, et liste ses personnes dans app/acces.py ». Pour Claude, dans `CLAUDE.md` : un 403 se
  règle en ajoutant l'e-mail de la personne dans `app/acces.py` (`personnes=` du rôle, ou
  `admins=`), mis en ligne comme le reste ; sauf ce cas, qui se règle dans le dépôt. 403 de
  `MemeOrigine` : action refusée, elle ne venait pas de l'app.
- 400, 404, 405, 413, 422 (champs du formulaire en erreur, en français ; un fichier envoyé
  refusé, `FichierRefuse`, donne son message au nom de son champ), 500 (sans détail).

### 5.8 Autres modules

- `socle/vues.py` :
  ```python
  class Rendu:
      def page(self, gabarit: str, *, statut: int = 200, **contexte: object) -> HTMLResponse   # 2xx, 4xx, 5xx
      def fragment(self, gabarit: str, **contexte: object) -> HTMLResponse   # gabarits sous fragments/ seulement
      def rediriger(self, chemin: str) -> RedirectResponse                    # 303 ; chemin interne "/…" seulement (ValueError sinon)
      def telecharger(self, fichier: Fichier) -> Response                     # son type ; nom en pièce jointe
  async def rendu(requete: Request, moi: Moi) -> Rendu
  Vue = Annotated[Rendu, Depends(rendu)]
  def creer_environnement(racine: Path) -> Environment   # le bac à sable du socle
  ```
  Jinja tourne dans le **bac à sable** du socle, une sous-classe
  d'`ImmutableSandboxedEnvironment` : pas d'attribut « _… » ni de méthode qui modifie un objet,
  et les globales `lipsum`, `cycler`, `joiner` et `namespace` sont retirées (elles ouvrent
  l'accès à Python ou à un état). **Un appel n'est admis que sur une liste fermée** : fonctions,
  filtres et tests posés par le socle (`statique`, `range`, `dict`…), macros (`caller()`
  compris), `super()` et `self.<bloc>()`, `loop.cycle()` et `loop.changed()`, et les méthodes
  de Python (jamais une redéfinition) `lower`, `upper`, `strip`, `title`, `capitalize`,
  `startswith`, `endswith`, `replace`, `split`, `join` (textes), `items`, `keys`, `values`, `get`
  (dictionnaires), `strftime`, `isoformat` (dates), `quantize` (décimaux). Tout autre appel
  (méthode d'un objet de l'app, d'un tableau, d'un fichier) lève `SecurityError`, avec la liste
  admise. Raison : une clé calculée depuis les données (`objet[nom]`) ou un appel de méthode
  échappent à l'analyse statique des gabarits ; le bac à sable les couvre. Un rôle se vérifie
  donc dans la page et arrive au gabarit en booléen. S16 lit la même liste (§7.4).
  Chargeurs : les noms `socle/…` viennent du socle seul, les autres de `app/templates`.
  `autoescape=True` toujours, `undefined=StrictUndefined`, `auto_reload=False`. Contexte ajouté :
  `moi`, `chemin`, `htmx` (bool), `statique` (fonction : `statique("css/demandes.css")` →
  `/static/css/demandes.css?v=<8 premiers caractères du sha256>`), `app_titre`, `app_nom` ; ces
  noms sont réservés (ValueError s'ils sont passés par la page). Filtres : `tojson` remplacé par
  `json_html` (JSON dont `" ' < > &` sont échappés en entités : sûr dans un attribut, entre
  guillemets simples comme doubles), `texte_multiligne` (échappe puis `<br>`), `date_fr` (heure de
  Paris), `nombre_fr`, `montant` (euros, format français).
  Gabarits du socle : `socle/base.html` (blocs `titre`, `styles`, `contenu`, `scripts` ; pied de
  page avec l'e-mail connecté et le lien `/oauth2/sign_out` ; `<meta name="htmx-config"
  content='{"allowEval":false,"allowScriptTags":false,"selfRequestsOnly":true,"includeIndicatorStyles":false}'>` ;
  `<body hx-headers='{"Accept": "text/html, application/json"}'>`), `socle/erreur.html`,
  `socle/composants/pagination.html` (`page=`, `adresse=`, et `parametres=` facultatif : les
  filtres de la liste, valeurs vides omises, gardés d'une page à l'autre :
  `{% with page=demandes, adresse="/demandes", parametres={"statut": filtre} %}`),
  `socle/composants/champ.html` (paramètres documentés en
  tête : `type_champ` `text`, `number`, `date`, `email`, `zone`, `choix` avec
  `choix=[(valeur, libellé), …]`, `fichier` avec `accepter=`, dont le formulaire porte
  `enctype="multipart/form-data"`).
  `telecharger` rend un `Fichier` (§ `socle/fichiers.py`) avec son type et
  `Content-Disposition: attachment` (nom ASCII et nom exact).
  Statique du socle : `socle/static/socle/socle.css`, `socle/static/socle/socle.js` (401 sous
  htmx : bandeau « Ta session a expiré », rechargement),
  `socle/static/socle/vendor/htmx-2.0.11.min.js`.
- `socle/objets.py` :
  ```python
  @dataclass(frozen=True) class Page[M: ModeleProprietaire | ModeleCommun]:
      elements: Sequence[M]; numero: int; par_page: int; total: int
      # propriétés : pages, precedente (int | None), suivante (int | None)
  type Roles = str | tuple[str, ...]           # un rôle, ou un tuple de rôles dont l'un suffit
  LIMITE_MAX = 500; PAR_PAGE_MAX = 200; EXPORT_MAX = 20_000
  class TropDeLignes(RuntimeError)             # lecture au-delà de sa borne ; nom public (app, tests)
  class Depot[M: ModeleProprietaire | ModeleCommun]:
      modele: type[M]                          # posé par la sous-classe
      voir_tout: ClassVar[Roles | None] = None # rôles qui voient et modifient tous les objets (propriétaire)
      ecrire_commun: ClassVar[Roles] = "admin" # rôles qui écrivent un ModeleCommun
      def __init__(self, session: SessionDep, moi: Moi) -> None
      def requete(self) -> Select[tuple[M]]    # select(modele) + portée + raiseload en essais
      def requete_a_moi(self) -> Select[tuple[M]]   # les objets de la personne, même pour voir_tout ou l'admin
      def lister(self, requete=None, *, limite: int | None = None) -> list[M]
          # sans limite : 500 lignes au plus, TropDeLignes au-delà ; limite=N (1 à 200) : les N premières
      def paginer(self, numero: int, *, requete=None, par_page: int = 50) -> Page[M]   # par_page ≤ 200
      def exporter(self, requete=None, *, maximum: int = EXPORT_MAX) -> Iterator[M]
          # export complet : toutes les lignes, par lots de 500, sous la portée ; TropDeLignes au-delà
      def obtenir(self, ident: int, *, charger: Sequence[object] = ()) -> M
          # Introuvable si absent OU invisible (jamais 403) ; charger=(Modele.lien,) : relations sous la portée
      def obtenir_pour_modifier(self, ident: int, *, charger=()) -> M   # Introuvable ; Interdit pour un ModeleCommun sans ecrire_commun
      def fichier(self, ident: int, colonne: InstrumentedAttribute[Fichier | None]) -> Fichier
          # le fichier d'une colonne_fichier(), lu à la demande ; Introuvable si invisible ou sans fichier
      def a_un_fichier(self, ident: int, colonne: InstrumentedAttribute[Fichier | None]) -> bool
          # un fichier est-il joint, sans le lire ; Introuvable si l'objet est invisible
      def compter(self, requete=None) -> int
      def somme(self, colonne: InstrumentedAttribute[...], requete=None) -> Decimal | int | float   # colonne du modèle
      def agreger(self, requete: Select[*T]) -> list[tuple[*T]]   # agrégation groupée, sous la portée
      def ajouter(self, objet: M) -> M         # objet neuf seulement ; pose proprietaire / cree_par = moi.email ; flush
      def supprimer(self, objet: M) -> None    # vérifie le droit d'écrire
      def peut_modifier(self, objet: M) -> bool
  ```
  Portée : `ModeleProprietaire` → `proprietaire == moi.email`, sauf `moi.admin` ou l'un des rôles
  de `voir_tout`. `ModeleCommun` → tout est visible ; écriture réservée à l'un des rôles de
  `ecrire_commun`. Chacun s'écrit en toutes lettres dans le corps du dépôt : un rôle
  (`voir_tout = "valideur"`) ou un tuple de rôles (`voir_tout = ("valideur", "compta")`),
  déclarés dans `app/acces.py`, chacun une fois (S12 ; à l'exécution, `TypeError` avec cette
  forme). Ils sont figés à la création de la classe du dépôt : un modèle n'a qu'une règle
  d'accès, la même dans chacun de ses dépôts (deux dépôts en désaccord : `TypeError` « deux
  dépôts déclarent des voir_tout ou ecrire_commun différents », avec la forme ; changés ensuite :
  refus au démarrage). Une requête passée à `lister`, `paginer` ou `compter` ne sélectionne que
  l'entité du dépôt, sans limite ni décalage (posés par le dépôt), et passe les mêmes
  vérifications que la session (§5.11). Le dépôt n'accepte que la session de la requête et la
  personne de la requête ; une session brute n'est admise qu'en essais (tests métier).

  **Aucune lecture ne coupe en silence.** `lister()` lit au plus 501 lignes et lève
  `TropDeLignes` au-delà de 500, avec les formes admises : une liste à l'écran se pagine
  (`self.paginer`) ; un total ou une synthèse se calcule dans le dépôt (`self.compter`,
  `self.somme`, `self.agreger`) ; un export complet se lit par `self.exporter(requete)` ; « les N
  premières » s'écrit `self.lister(requete, limite=N)`. `TropDeLignes` s'importe de
  `socle.objets` (app et tests).
  `agreger(requete)` prend `self.requete().with_only_columns(…)…group_by(…)` : chaque colonne
  est dans `group_by` ou sous `func.count`, `sum`, `total`, `avg`, `min` ou `max`. Une colonne
  groupée peut être une expression, la même dans `with_only_columns` et dans `group_by` (par
  mois : `mois = func.strftime("%Y-%m", Demande.cree_le)`, puis `with_only_columns(mois, …)
  .group_by(mois)`), et porter un nom (`.label("mois")`). Une jointure se pose après
  `with_only_columns` (`.join(Demande.budget)`) ; la première colonne peut alors venir du modèle
  joint (`with_only_columns(Budget.libelle, func.count(Demande.id), …)…group_by(Budget.id,
  Budget.libelle)`). Un texte d'un objet privé sort entier : la colonne telle quelle,
  `.label()`, `min`, `max`, `upper`, `lower`, `coalesce`, ou sous un nombre (`count`, `sum`,
  `length`) ; une découpe ou un assemblage (`substr`, `instr`, `concat`, `||`, `replace`,
  `trim`, clé JSON) est refusé, la mise en forme se fait en Python sur les lignes rendues.
  `agreger` pose lui-même l'entité du dépôt dans le FROM (`select_from`) avant de vérifier la
  requête. Ni `limit` ni `offset` ; 500 groupes au plus (`TropDeLignes`
  au-delà, qui propose de grouper plus large ou de filtrer). `exporter(requete)` rend un
  itérateur : le total est compté d'abord (`TropDeLignes` avant toute lecture au-delà de
  `maximum`, 20 000 lignes au plus), puis les lignes sont lues par lots de 500, dans l'ordre de
  la requête, sans charger les fichiers. La portée s'applique à chacune comme à toute lecture :
  on n'agrège et on n'exporte que les lignes que la personne voit, ou toutes pour un rôle
  `voir_tout`. Raison : une synthèse calculée sur une liste coupée donnait de faux totaux, sans
  aucun signal.
- `socle/fichiers.py` : une seule forme pour garder un fichier envoyé (justificatif, devis) et
  pour rendre un fichier à télécharger (export CSV, Excel, PDF).
  ```python
  TYPE_PDF, TYPE_PNG, TYPE_JPEG, TYPE_CSV, TYPE_EXCEL; TYPES_JUSTIFICATIF = (TYPE_PDF, TYPE_PNG, TYPE_JPEG)
  MIO; TAILLE_FICHIER_MAX = 5 * MIO                # envoi et fichier gardé en base (sous CORPS_MAX, 10 Mio)
  TELECHARGEMENT_MAX = 20 * MIO                    # fichier rendu par vue.telecharger (export), jamais gardé
  @dataclass(frozen=True, slots=True)
  class Fichier: nom: str; type_mime: str; contenu: bytes   # en mémoire ; nom nettoyé ; ValueError au-delà de 20 Mio
  def colonne_fichier() -> MappedColumn[Fichier | None]    # app/modeles : différée, raiseload, facultative
  def lire_envoi(envoi: UploadFile | None, *, champ="fichier", types=TYPES_JUSTIFICATIF,
                 taille_max=TAILLE_FICHIER_MAX) -> Fichier | None   # app/pages
  class FichierRefuse(ValueError)                  # trop gros, vide, type non admis : 422 au champ
  ```
  Modèle : `justificatif: Mapped[Fichier | None] = colonne_fichier()` (type `TypeFichier`, stocké
  en BLOB avec son nom et son type ; une migration l'écrit `sa.LargeBinary()`), souvent avec une
  colonne texte compagne (`justificatif_libelle`). La colonne n'est jamais chargée avec l'objet
  (ni par `lister()`, ni par `obtenir()`, ni par une liste) : la lire sans le dire lève une
  erreur, et une option qui la chargerait (`undefer`, `load_only`, `selectinload(…).undefer(…)`)
  est refusée à la lecture (`RequeteRefusee`). Une requête de l'app ne la sélectionne, ne la
  groupe ni ne l'agrège jamais ; seuls `Modele.justificatif.is_not(None)` (ou `.is_(None)`) et
  `func.count(Modele.justificatif)` disent si un fichier est joint, sans le lire. Page :
  `fichier: Annotated[UploadFile | None, File(examples=[EXEMPLE_PDF])] = None` (constante de
  module, même route qu'un formulaire `Form()`), puis `lire_envoi(fichier, champ="fichier")` :
  `None` si aucun fichier n'est choisi (le navigateur envoie un nom vide), sinon un `Fichier`
  dont le type se reconnaît aux premiers octets, jamais au nom ni au type annoncé. Un fichier
  refusé lève `FichierRefuse` : page 422 du socle, qui nomme le champ (« fichier : Le fichier
  dépasse 5 Mo. »). Un fichier obligatoire garde la même forme, et le service rend son refus
  quand il reçoit `None` sans fichier déjà joint (`self.a_un_fichier(ident,
  Demande.justificatif)` dans le dépôt). Relecture sur demande seulement, par
  `self.fichier(ident, Modele.justificatif)` dans le dépôt (portée de la personne), puis
  `vue.telecharger(fichier)`. Une `colonne_fichier()` refuse à l'écriture un fichier de plus de
  5 Mio (un fichier calculé plus gros se rend par `vue.telecharger`). Un objet commun ne garde
  jamais le fichier d'un objet privé (refus au flush, §5.11) : il désigne l'objet privé par son identifiant, et sa page met un lien vers la
  page qui télécharge sous la portée. Un fichier calculé : `Fichier(nom="demandes.csv",
  type_mime=TYPE_CSV, contenu=texte.encode())` dans le service, puis `vue.telecharger` ; toutes
  les lignes d'un export se lisent par `self.exporter(requete)`. Une colonne `LargeBinary` ou
  `PickleType`, ou une colonne de fichier non différée, arrête l'app au démarrage (§5.11) ; S14
  renvoie à cette forme dans `app/modeles/`. Raison : un fichier gardé en base ne doit ni gonfler
  chaque liste, ni sortir de la portée, ni passer pour un autre type.
- `socle/formulaires.py` : `class Formulaire(BaseModel)` avec `ConfigDict(extra="forbid",
  str_strip_whitespace=True, frozen=True, from_attributes=False)`. Usage métier :
  `donnees: Annotated[FormDemande, Form()]`. Un formulaire se lit d'un dictionnaire, jamais des
  attributs d'un objet : un validateur `mode="wrap"` refuse toute entrée qui n'est ni un
  dictionnaire ni une instance de la classe, quel que soit le point d'entrée (`model_validate`,
  `super(Formulaire, cls).model_validate(…, from_attributes=True)`, `__pydantic_validator__`,
  `TypeAdapter`) ; `model_validate` refuse en plus `from_attributes` (TypeError). Une sous-classe
  qui l'active ou qui redéfinit un point d'entrée de la validation (`model_validate`,
  `model_construct`, `__init__`, le validateur…) est refusée à sa création. Raison : lire un
  objet par les noms des champs passerait outre la règle des lectures d'attributs. Un formulaire
  et un fichier vont dans la même route : une clé du corps qui porte un fichier et qui n'est pas
  un champ du formulaire est laissée au paramètre `File()` ; un champ texte inconnu reste refusé
  (`extra="forbid"`). Un formulaire peut importer la `StrEnum` d'un modèle (`statut: Statut`,
  §7.6). Un champ à motif porte un exemple valide (`code_postal: str = Field(pattern=…,
  examples=["75001"])`) ; un fichier joint, dans sa route
  (`Annotated[UploadFile | None, File(examples=[EXEMPLE_CSV])] = None`, constante de module) :
  `test_saisies` les emploie (§6). Le choix d'une ligne d'une autre table s'écrit
  `demande: Annotated[int, Field(ge=1)]` (`test_saisies` y essaie d'abord les identifiants qui
  existent). `str_strip_whitespace` retire les espaces de tête et de fin de chaque texte.
- `socle/sante.py` : `GET /healthz`, sans identité : `SELECT 1` sur le moteur de lecture et
  `app.dependency_overrides` vide → 200 `{"etat": "ok", "app": <nom>, "version": <version socle>}`,
  sinon 500 `{"etat": "erreur", "raison": …}`.
- `socle/http.py` : seul client HTTP sortant (http.client). `obtenir(url, *, delai=10.0) ->
  Reponse`, `envoyer(url, donnees: bytes, *, type_contenu: str, delai=10.0) -> Reponse` ; refuse
  (ValueError), avant toute connexion, un hôte absent de `sorties_reseau`, un schéma autre que
  https, un port autre que 443, des identifiants dans l'adresse, un délai hors de ]0, 60]
  secondes, un type de contenu vide ou sur plusieurs lignes ; refuse aussi une redirection ;
  ignore les mandataires de l'environnement ; corps borné à 10 Mio. `Reponse` : `statut`,
  `corps: bytes`, `entetes: Mapping[str, str]`. `test_sorties_reseau` (§6) essaie ces refus.
- `socle/mesures.py` : compteur SQL branché sur `before_cursor_execute`, seulement en essais :
  `class Mesure` (`requetes: int`, `textes: Counter[str]`, `repetition_max() -> int`) ;
  `def mesurer() -> ContextManager[Mesure]`.
- `socle/demarrer.py` : `python -m socle.demarrer` : `os.umask(0o077)` ; `chmod 700` du dossier de
  données ; `alembic upgrade head` (API Python d'alembic, sous la barrière des migrations,
  §5.9) ; vérifie que `app.principal:app` vient
  de `creer_app` ; `uvicorn.run("app.principal:app", host="0.0.0.0", port=port_ecoute(),
  workers=1, lifespan="on", timeout_keep_alive=100, server_header=False, proxy_headers=False)`.

### 5.9 Migrations

`alembic.ini` [S], `migrations/env.py` [S] : URL tirée de `socle.reglages`, moteur
`creer_moteur_migrations`, `target_metadata = Modele.metadata`, import de `app.modeles` (son
`__init__.py` importe chaque modèle), `render_as_batch=True`, `compare_type=True` ; les types du
socle s'écrivent par leur stockage (`sa.DateTime()` pour `InstantUTC`, `sa.LargeBinary()` pour
une `colonne_fichier()`) ; toutes les migrations d'un `upgrade` dans une seule transaction, sous
la barrière d'exécution (ci-dessous), clés étrangères vérifiées avant validation.
`migrations/versions/` [M*].

Le métier crée une migration par `make migration message="…"` : base jetable amenée à la dernière
version, `alembic revision --autogenerate`, fichier `<nnnn>_<message>.py`. alembic est lancé par
`scripts/migrer.py` (zone socle, exclu de l'image) : les variables obligatoires de `deploy.json`
reçoivent une valeur fictive **dans le processus Python du lanceur**, le temps de charger les
réglages (mis en cache par `socle.reglages.reglages()`), puis en sont retirées avant qu'alembic
tourne, dans ce même processus, sans `exec`. Seuls les noms admis par la source unique (§4)
la reçoivent. Raison : aucun programme lancé ensuite (uv, crochets d'alembic, ruff) ni lu au
démarrage d'un programme (`LD_*`, `LESSOPEN`…) ne voit ces valeurs. Le gabarit
`migrations/script.py.mako` et les crochets `[post_write_hooks]` d'`alembic.ini` (`ruff format`
puis `ruff check --fix`, ruff à la version du socle, configuration du socle) rendent une migration
qui passe ruff sans retouche. Une migration tourne à chaque démarrage en production, avec tous
les droits, hors de la portée et du contrôle des recopies. Elle ne touche donc que le schéma et
des valeurs écrites en toutes lettres (§7.4, règles des migrations) :
- elle passe par les constructions d'Alembic (`op.create_table`, `batch_alter_table`…) ; un SQL
  en texte n'est admis que sous une forme courte et listée, à des positions listées ;
- elle ne lit aucune ligne : ni `SELECT`, ni `FROM` (hors `DELETE FROM t`), ni `select`,
  `from_select`, sous-requête ou jointure ; un `INSERT` nomme ses colonnes et écrit ses
  `VALUES`. Elle ne recopie donc jamais une donnée d'une table dans une autre ;
- `proprietaire` et `cree_par` ne se nomment qu'à la création de leur table, de leurs index et
  de leurs contraintes d'unicité (la barrière refuse en plus une valeur par défaut ou une clé
  étrangère sur ces colonnes) ; une table privée ne se renomme pas, et une table créée avec
  `proprietaire` reste mappée par un `ModeleProprietaire` ;
- elle n'a aucun code Python que SQLAlchemy ou alembic appelleraient pendant l'exécution, avec
  la connexion : elle ne définit que `upgrade()` et `downgrade()`, au niveau du module, sans
  paramètre ni décorateur (ni autre fonction, ni lambda, ni classe) ; `default=` et `onupdate=`
  sont des valeurs écrites (une valeur par défaut de la base : `server_default=sa.text("'x'")`) ;
  ni `listeners=`, ni `callable_=`, ni `values_callable=` ; aucun nom n'y mène à la connexion
  (`get_bind`, `connection`, `driver_connection`, `context`, `cursor`, `set_authorizer`,
  `executescript`, `create_function`, `commit`…) ;
- une contrainte CHECK porte un nom (`sa.CheckConstraint(sa.text("plafond > 0"),
  name="plafond_positif")` dans `op.create_table`, qui devient `ck_budgets_plafond_positif`) :
  la convention de nommage du socle l'exige, sinon alembic échoue.

Des données de départ d'une table commune s'écrivent dans la migration, valeurs écrites :
`op.bulk_insert(t, [{"libelle": "Transport", "cree_par": "migration", …}])` (`t` lié à
`op.create_table(…)` ou à `sa.table(…)`) ou `INSERT INTO t (libelle, cree_par, …) VALUES (…)` ;
sinon elles passent par une page de l'app. Une table privée ne reçoit aucune ligne par
migration. Une reprise de données (recopie, changement de propriétaire ou de portée) passe par
un dev (`make demande-dev`).

**Deux couches.** socle_check lit le code de la migration (§7.4) et donne tôt un message précis.
La garantie est **à l'exécution** : une barrière (`socle/barriere_migrations.py`), posée par
`migrations/env.py` sur la connexion SQLite (`sqlite3.Connection.set_authorizer`, qui voit
chaque action d'une instruction pendant que SQLite la prépare, et les événements
`before_cursor_execute`, `after_cursor_execute` et `handle_error` de SQLAlchemy, qui en donnent
le texte), juge chaque instruction d'`alembic upgrade`, `downgrade`, `check` et `revision`,
quelle que soit la forme du code qui l'a produite. Elle vaut en CI (étape `tests`), sous pytest
(`tests/conftest.py`), pour `make migration` et au démarrage en production. Fermée par défaut,
elle refuse :
- la lecture d'une table privée (colonne `proprietaire` dans la base au départ, dans un modèle
  ou créée depuis) dans une instruction qui contient un `SELECT`, écrit une autre table, ajoute
  des lignes ou en rend (`RETURNING`) ;
- l'écriture de `proprietaire` et tout ajout de lignes à une table privée ; `cree_par` écrit
  autrement que par `INSERT … VALUES` (sans `SELECT` ni `REPLACE`) dans une table commune ;
- le renommage d'une table privée ; `proprietaire` ou `cree_par` nommés dans un `ALTER TABLE`,
  ou avec une valeur par défaut, une expression calculée ou une clé étrangère (le schéma est
  relu après chaque `CREATE` ou `ALTER`) ;
- `CREATE TABLE … AS SELECT`, tables temporaires, vues, déclencheurs, tables virtuelles et
  tables inconnues du schéma (`sqlite_dbpage`…), `ATTACH`, le contrôle de la transaction,
  `WITH RECURSIVE`, les `PRAGMA` autres que la lecture du schéma, les fonctions qui sortiraient
  de la base (`load_extension`, `readfile`…) ;
- toute instruction passée hors de SQLAlchemy pendant que l'autorisation est en place ;
- une construction (`op.bulk_insert`, `t.insert()`, `t.update()`) dont une colonne a une
  valeur par défaut calculée en Python (`default=` ou `onupdate=` appelable) : `env.py` la
  relève sur l'événement `before_execute`, avant que SQLAlchemy n'appelle ce code avec le
  contexte d'exécution, donc la connexion ;
- tout changement fait sur la connexion hors de SQLAlchemy depuis l'instruction précédente :
  avant chaque instruction et à la fin, la barrière vérifie par une sonde que l'autorisation
  est encore la sienne, puis la repose, et compare le schéma (`PRAGMA schema_version`), l'état
  de la transaction d'alembic et la liste des fonctions et collations SQL écrites en Python
  (`create_function`, que l'autorisation ne voit pas) à ce qu'elle a relevé ;
- l'appel d'une fonction SQL qui n'est pas intégrée à SQLite (`regexp` et `floor`, écrites en
  Python par SQLAlchemy ; fonctions d'extension) : remplacée sous le même nom et le même nombre
  d'arguments, elle laisserait inchangée la liste comparée.

Seule exception : la recopie d'alembic en mode batch, reconnue strictement (`INSERT INTO
_alembic_tmp_t (c, …) SELECT t.c, … FROM t`, colonnes de portée recopiées telles quelles, puis
`ALTER TABLE _alembic_tmp_t RENAME TO t`). Restent admis, et chacun est essayé par
`tests/test_migrations.py` contre un vrai alembic : `create_table` autogénéré, `add_column`,
`alter_column` et `drop_column` en batch sur une table privée qui a des lignes, index
(composite sur `proprietaire` compris), contraintes d'unicité, contrainte CHECK nommée,
remplissage par une constante (`UPDATE t SET statut = 'x' WHERE statut IS NULL`), données de
départ d'une table commune, `downgrade`. Chaque décision de la barrière y est aussi neutralisée
à son tour dans une copie de sa source (mutants de `TestMutantsDeLaBarriere`) : un essai doit
alors échouer. Un refus lève `MigrationRefusee` (« Migration refusée par la barrière du socle :
<raison> (instruction : « … »). Raison : … »), avec la voie admise ; il ne se rattrape pas
(toute instruction suivante est refusée, et `env.py` relève le refus à la fin même si le code de
la migration l'a intercepté, comme une erreur SQL rattrapée), et la transaction d'alembic est
annulée : rien n'est écrit. La barrière exige le pilote `sqlite3` (sinon `RuntimeError` « pilote
SQLite (sqlite3) attendu pour les migrations ») ; le mode hors ligne (`--sql`) n'exécute rien et
n'a pas de barrière.

**Connexion brute.** La barrière juge ce qui passe par SQLAlchemy. Le code qui tiendrait la
connexion `sqlite3` elle-même pourrait retirer l'autorisation, passer son propre SQL
(`executescript`) et valider la transaction. Cet accès se ferme d'abord à la lecture : S11 ne
laisse dans une migration aucun code que SQLAlchemy ou alembic appelleraient avec la connexion,
ni aucun nom qui y mène (ci-dessus). À l'exécution, la valeur par défaut calculée est refusée
avant de tourner, et tout changement fait hors de SQLAlchemy est vu à l'instruction suivante ou
à la fin : la migration est refusée, sur base vide (CI) comme pleine. Reste hors de portée de
l'exécution, donc fermé par la seule lecture : ce qu'un tel code aurait écrit avant d'être vu
(`executescript` valide d'abord la transaction d'alembic, et ce qui précède le refus reste
écrit), et ce qui passe par la connexion sans instruction SQL (`blobopen`, `backup`,
`deserialize`). La barrière ne prend pas d'empreinte des lignes privées avant et après la
migration (§13.3).

### 5.10 L'app initiale (zone métier, posée si absente)

```
app/__init__.py   app/principal.py   app/acces.py (ROLES = roles())   app/reglages.py (facultatif, docstring)
app/modeles/__init__.py   app/depots/__init__.py   app/services/__init__.py   app/formulaires/__init__.py
app/pages/__init__.py   app/pages/accueil.py   (routeur = Routeur() ; GET "/" → vue.page("pages/accueil/index.html"))
app/templates/pages/accueil/index.html   (étend socle/base.html)
app/static/css/accueil.css
deploy.json (nom "nouvelle-app")   pyproject.toml   README.md
```

`pyproject.toml` : `[project]` `name`, `version = "0.1.0"`, `requires-python = "==3.13.*"`,
`dependencies` = les 8 paquets d'exécution du §1 en `==` ; `[dependency-groups] tests =
["httpx2==2.18.1", "pytest==9.2.0", "coverage==7.18.0", "mypy==2.4.1"]`. Ni `[build-system]` ni
`[tool.*]` (S05). uv traite le projet comme non installable. `uv.lock` est fourni par le socle
(`python/uv.lock`, au nom de l'app), puis refait par `make verrou` (`uv lock --no-config
--no-build`, réseau) quand une dépendance change ; la CI exige `uv lock --check`, et l'image
s'installe depuis lui seul (`uv sync --locked --no-build` : roues seulement, aucun code de paquet
exécuté à l'installation).

### 5.11 `socle/portee.py` : la portée au niveau de la session

La portée de la personne ne repose pas sur la discipline du dépôt : elle est garantie par la
session SQLAlchemy de chaque requête, `SessionProtegee(moteur, personne)`. Raison : une requête
écrite autrement (relation chargée, sous-requête, `session.get`) ne doit pas échapper au filtre.

La portée est vérifiée deux fois : sur l'entrée (la forme de la requête, refus tôt et précis)
et sur le résultat (le SQL réellement émis, avec les valeurs de ses paramètres). Le contrôle du
résultat est la garantie : il couvre seul les formes que l'entrée ne connaît pas. Raison : les
formes de requête sont trop nombreuses pour qu'une liste les couvre toutes ; le SQL final, lui,
se lit sans ambiguïté. Les lectures du dépôt (`lister`, `paginer`, `exporter`, `compter`,
`somme`, `agreger`, `fichier`, `a_un_fichier`) passent par les mêmes contrôles.

- **Lecture** : chaque instruction reçoit, pour chaque `ModeleProprietaire` que la personne ne voit
  pas en entier, le critère `proprietaire == moi.email` (`with_loader_criteria`, alias compris).
  Il s'applique aussi aux liens chargés (selectin, joined, paresseux), aux sous-requêtes et au
  sous-select `EXISTS` de `any()` et `has()`. Le rafraîchissement d'un objet expiré, que
  SQLAlchemy ne filtre pas, reçoit la condition explicitement.
- **Sources vérifiées sur l'entrée** (`verifier_sources`, à chaque lecture hors chargements émis
  par l'ORM, et dans le dépôt) : la table d'un `ModeleProprietaire` n'est lue que si une entité
  de l'ORM la place dans le FROM (`select(Modele)`, `select_from(Modele)`, `join(Modele.lien)`)
  ou par corrélation explicite (`any`, `has`). Une colonne n'est admise que si son modèle est
  dans le FROM ou dans `any()`/`has()`, y compris sous une fonction (`func.count(M.id)`, `cast`,
  `case`…). Colonne ou table nue (`__table__`, `.c`, `.property.columns`, `metadata.tables`),
  alias de table, FROM implicite, jointure externe complète (`full=True`) : `RequeteRefusee`,
  avec la forme admise (`self.requete()`, `Modele.champ`, `Modele.lien.any()/has()`,
  `join(Modele.lien)`). Une source inconnue est refusée.
- **Portée vérifiée sur le résultat** (`verifier_portee_appliquee`, à chaque lecture, chargements
  de liens et de colonnes compris) : l'instruction finale, critères compris, est compilée comme
  pour l'exécution. Dans chaque SELECT rendu (sous-requêtes, CTE, unions, `EXISTS`, fenêtres),
  chaque table protégée du FROM, implicite compris, doit porter la condition « `proprietaire` =
  e-mail de la personne » dans son WHERE ou dans le ON d'une jointure qui la filtre vraiment
  (l'ON d'une jointure externe ne couvre que le côté interne ; une jointure complète ne couvre
  aucun côté). Sinon, ou si le contrôle n'a vu aucun SELECT : refus. La session n'accepte qu'un
  moteur SQLite, le seul que ce contrôle sait lire.
- **Valeur de la condition de portée jamais remplacée.** SQLAlchemy applique les valeurs de
  `.params()` et les paramètres d'exécution par nom de paramètre, critère de portée compris :
  la structure ne change pas, la valeur si. Trois contrôles :
  - à l'entrée, tout élément qui porte des valeurs imposées est refusé (`Select.params()`,
    `Query.params()`, sous-requête, CTE) ;
  - à l'exécution, une lecture ne reçoit aucun paramètre d'exécution, sauf ceux que l'ORM passe
    lui-même (`pk_N` de `get` et du rafraîchissement, `primary_keys` de selectin, paramètre
    anonyme du chargement paresseux) ; plusieurs jeux de paramètres sont refusés ;
  - sur le résultat, après compilation, `construct_params` applique les valeurs de `.params()`
    puis les paramètres d'exécution, comme l'exécution le ferait ; chaque paramètre d'une
    condition de portée reconnue doit valoir l'e-mail de la personne, quels que soient les noms
    passés, et aussi après le traitement de son type (la valeur réellement envoyée à SQLite).
  Les deux premiers ferment chacun une voie, tôt et avec un message précis ; le troisième couvre
  les deux voies. Chaque refus dit sa couche (« valeurs imposées … (à l'entrée) », « (à
  l'exécution : …) », « (contrôle du résultat) ») : un mutant qui ôterait une couche fait échouer
  son propre test. socle_check refuse en plus `.params()` et les paramètres d'exécution à la
  lecture du code (S14). Une lecture porte ses valeurs dans l'instruction
  (`Modele.champ == valeur`).
- **Fonctions et opérateurs en liste blanche** (à l'entrée, dans `verifier_instruction` et dans
  le parcours des sources). SQLite peut évaluer un terme du WHERE sur une ligne que la condition
  de portée écarte ensuite : une erreur levée selon le contenu de la ligne d'autrui le
  révélerait, caractère par caractère. Fonctions admises (`FONCTIONS_ADMISES`), aucune ne lève
  selon la ligne : `count`, `sum`, `total`, `avg`, `min`, `max`, `coalesce`, `ifnull`,
  `nullif`, `concat`, `lower`, `upper`, `length`, `substr`, `trim`, `ltrim`, `rtrim`, `instr`,
  `round`, `date`, `datetime`, `time`, `julianday`, `strftime`, `now`, `current_date`,
  `current_time`, `current_timestamp`, `random` (`abs`, `replace` et `printf` en sont exclues :
  elles lèvent sur certaines valeurs). Opérateurs admis : comparaison, arithmétique, `like`,
  `contains`, `startswith`, `endswith` et leurs variantes (`i…`, négations), `in`, `is`,
  `between`, `exists`, tris ; ni `MATCH`, ni `REGEXP`, ni `.op(…)`. `ESCAPE` d'un seul
  caractère. L'opérande droit de `like`, `contains`, `startswith` et `endswith` est un texte
  fixe (valeur liée) de 1 000 caractères au plus (`MOTIF_LIKE_MAX`), jamais un calcul (`case`,
  colonne, fonction) : SQLite lève au-delà de 50 000 octets de motif. Lecture JSON
  (`colonne["clé"]`, enchaînée ou par chemin) seulement depuis une vraie colonne JSON du
  modèle, chaque clé fixe : texte sans guillemet, barre oblique inverse ni caractère de
  contrôle, ou entier positif ou nul. Le message donne la liste admise et les formes de motif
  et de clé.
- **SQL brut refusé** (`verifier_instruction`) : `text()`, `literal_column()` (sauf `*` de
  `count(*)` et `1` de `EXISTS`), opérateur maison (`.op`), préfixe, suffixe, indication, nom non
  cité, table recréée. Écriture en bloc refusée : `insert`, `update`, `delete` passés à
  `execute`, `bulk_*`, `connection()`.
- **Écritures contrôlées au flush** (`before_flush`) : un objet neuf reçoit la personne comme
  `proprietaire` (ou `cree_par`) et ne peut pas en porter une autre ; un `ModeleCommun` neuf,
  modifié ou supprimé demande l'un des rôles d'`ecrire_commun` (refus : 403 dont la raison,
  journalisée, nomme `ecrire_commun`) ; `id`, `proprietaire`, `cree_par` et `cree_le` ne
  changent jamais ; modifier ou supprimer l'objet d'autrui → Introuvable (404), sans avouer qu'il
  existe ; un lien plusieurs-à-plusieurs modifié compte comme une modification de l'objet.
- **Recopies vers un objet commun refusées au flush** (`verifier_recopies`). Un objet commun
  désigne un objet privé par son identifiant (`demande_id`), il ne recopie jamais ses données.
  Pendant la requête, la session retient les textes des `ModeleProprietaire` qu'elle lit ou
  écrit (feuilles et clés JSON comprises ; les lignes d'une synthèse `agreger` aussi, pour
  chaque colonne d'un modèle privé qui rend un texte, colonne de nombres comprise :
  « `Note.motif (agreger)` » ; une date mise en texte, un booléen ou une colonne d'un objet
  commun ne comptent pas), d'au moins 8 caractères une fois normalisés (casse
  ignorée, espaces normalisés), et des identités : la partie locale du `proprietaire`, et celle
  de tout autre e-mail lu dont la partie locale fait au moins deux mots (« jean.dupont@… »
  devient « jean dupont », 4 caractères au moins) ; l'e-mail d'un tiers en un seul mot
  (« commandes@… », « contact@… ») ne nomme personne. La session retient aussi l'empreinte
  (sha256 du contenu) de chaque fichier gardé (`colonne_fichier()`) d'un objet privé qu'elle
  voit ou qu'elle écrit, et la source de chaque fichier d'un objet privé lu par
  `Depot.fichier`. Le socle retient enfin l'empreinte de chaque fichier rendu par `lire_envoi`
  dans la requête (ouvert par l'unité de travail à chaque requête HTTP). Au flush, un
  `ModeleCommun` neuf ou modifié est refusé :
  - dans une requête qui a lu le fichier d'un objet privé (`Depot.fichier` sur un
    `ModeleProprietaire`), quoi qu'il contienne (« `Budget` écrit dans une requête qui lit le
    fichier de `Demande.justificatif` (objet privé) ; … publier passe par un formulaire
    prérempli, envoyé dans une autre requête ») : le contenu décodé, une cellule, le base64 ou
    le nom du fichier ne passent donc dans aucune colonne ;
  - s'il garde le fichier d'un objet privé (même empreinte, quel que soit son nom), ou un CSV
    dont le texte reprend un texte privé ;
  - s'il garde un fichier qui ne vient pas de `lire_envoi` dans cette requête, quand la requête
    a lu des textes ou des identités privés (« `Budget.piece` garde un fichier calculé dans une
    requête qui lit `Demande.titre` (objet privé) ; un fichier calculé (Excel, PDF, CSV) à partir
    d'objets privés … se rend en téléchargement sous la portée (`vue.telecharger(fichier)`), ou
    se garde dans un `ModeleProprietaire` lu par `voir_tout` »).

  Il est refusé aussi s'il contient
  l'un de ces textes (« `X.champ` recopie `Modele.champ` ; un objet commun désigne l'objet privé
  par son identifiant ») ou s'il nomme l'une de ces personnes : un nom de plusieurs mots se
  cherche sans casse, séparateurs compris ; un nom d'un seul mot, en mot entier avec sa
  majuscule initiale (« Essai », mais pas « une autre demande »). Ne comptent pas : les valeurs
  que le code fixe lui-même (membres d'énumération, choix `Literal` d'un formulaire, défauts de
  colonne, constantes de module et attributs de classe de `app/`, tuples et `frozenset`
  compris, relevés par `creer_app`), les textes déjà publics (lus sur un objet commun), l'e-mail
  et la partie locale de la personne connectée (les valeurs fixées sont publiques :
  `socle.portee.valeurs_fixees()`, que `test_saisies` reprend). Le message donne la forme
  admise : une valeur
  fixe se déclare dans une `StrEnum` ou une constante de module ; un texte de son propre objet
  privé se publie par un formulaire prérempli, la requête qui crée l'objet commun ne lisant
  pas l'objet privé (la publication en une seule requête reste refusée : on ne la distingue
  pas d'un journal commun qui recopie le texte de l'auteur) ; un nom de personne refusé dit en
  plus que la requête qui écrit l'objet commun ne lit pas l'objet privé. Contrôle en boîte
  blanche : il ne
  dépend ni des valeurs qu'essaient les tests ni du chemin qui mène à la copie ; `test_saisies`
  en est la seconde couche (§6). C'est une heuristique, avec ses trous et ses refus en trop
  (§13).
- **Modèles vérifiés** (`defauts_des_modeles`, au démarrage ; `verifier_les_modeles`, à la première
  lecture qui suit tout changement d'un modèle, d'une table, d'une colonne ou d'une relation,
  repéré par une empreinte de ces pièces) : chaque modèle hérite de `ModeleProprietaire` ou de
  `ModeleCommun` ; aucun modèle commun sur la table d'un modèle propriétaire ; pas de
  `column_property` ni de `query_expression` ; une relation vise la classe du modèle (jamais un
  alias), ne passe jamais par la table d'un `ModeleProprietaire` en `secondary` (passer par la
  classe d'association), et ses `primaryjoin`, `secondaryjoin` et `order_by` ne lisent que ses
  propres tables, sans sous-requête ni SQL brut. Les tables filles d'un héritage joint sont
  refusées (fermé par défaut). Chaque colonne a un type de SQLAlchemy ou du socle (une classe
  de type définie ailleurs est refusée), et `proprietaire` comme `cree_par` gardent exactement
  `String(254)` : un type maison pourrait changer l'e-mail envoyé après les contrôles. Une
  colonne `LargeBinary` ou `PickleType`, ou une colonne de fichier non différée, est refusée
  (forme admise : `colonne_fichier()`). Le type des colonnes entre dans l'empreinte des
  modèles.

Ce qui reste ouvert (fichier calculé à partir de textes privés et gardé par un objet commun,
contenu ou nom d'un fichier privé recopié en texte, canal temporel, recopies partielles, refus
en trop des recopies et des identités) est au §13.1.

## 6. Tests imposés (python/tests/, zone socle sauf mention)

`tests/conftest.py` [S] : avant tout import de l'app, pose `APP_URL=https://<nom>.exemple.invalid`
(nom lu dans `deploy.json`), `DATA_DIR=<dossier temporaire>`, `SOCLE_ESSAIS=1`, `ROLE_ADMIN`, une
valeur fictive pour chaque variable obligatoire de `deploy.json` (aucune vraie valeur de
l'environnement) ; refuse de continuer si les réglages chargés ne sont pas ceux de l'essai ;
applique les migrations (`alembic upgrade head`). Fixtures :

```python
app_essai            # l'app FastAPI, lifespan compris (portée session)
client               # navigateur sans identité (Sec-Fetch-Site: same-origin)
connecte(email: str = "essai@exemple.fr", *roles: str, admin: bool = False) -> TestClient
                     # fabrique : X-Auth-Request-Email, X-Auth-Request-Groups ("role:admin-apps"
                     # si admin), Sec-Fetch-Site: same-origin ; les rôles passent par le scope
                     # de chaque requête (ROLES_D_ESSAI, §5.3), à la place de app/acces.py
essai, autre, admin  # essai@exemple.fr, autre@exemple.fr, admin@exemple.fr (admin)
donnees              # fabrique : donnees(taille) vide la base, appelle
                     # tests/donnees_fictives/generer.py:generer(session, taille, emails) puis valide
```

`tests/donnees_fictives/generer.py` [M] : `def generer(session: Session, taille: int, emails:
Sequence[str]) -> None` ; insère environ `taille` lignes par table principale, réparties entre
les e-mails. **Pas de hasard** (ruff refuse `random`, S311) : chaque valeur se déduit du numéro de
ligne, pour que les essais se répètent à l'identique ; un identifiant non devinable vient de
`uuid4`. Chaque objet porte un texte qui n'appartient qu'à lui (numéro sur trois chiffres) : les
tests imposés le cherchent dans les pages des autres personnes. Un objet commun ne recopie
jamais ce texte, quel que soit le sens des clés étrangères (le sens d'une copie ne se lit pas
dans la structure). Un objet commun que des lignes privées désignent (l'article d'une ligne de
commande) l'est par les lignes de plusieurs personnes : son nom n'est alors propre à personne.
L'e-mail d'une personne d'essai n'est jamais un texte propre (chaque page montre celui de la
personne connectée). Un fichier gardé (`colonne_fichier()`) a lui aussi un contenu propre à sa
ligne (son numéro), sur quelques lignes de chaque personne : les tests imposés le cherchent dans
ce qu'autrui reçoit et dans les objets communs. `make page` ajoute une fonction
`generer_<ressource>` par page.

`tests/socle/` [S] : outil partagé `parcours.py` et un fichier par sujet. Tout est découvert à
l'exécution (routes, rôles, liens, identifiants en base) : les tests valent pour toute app posée.

- `test_identite.py` : `lire()` (e-mail absent, doublé, invalide, trop long ; en-têtes interdits ;
  groupes sur lignes et virgules ; admin de la plateforme et de l'app ; faux admins ; rôles par
  e-mail, casse comprise ; groupes Keycloak et e-mails voisins sans effet ; bornes) ; e-mails
  déclarés vérifiés par `roles()` ; rôles d'essai ignorés hors essais.
- `test_ferme_par_defaut.py` : aucune route hors du contrôle du socle ; chaque route × méthode sans
  identité → 401, sauf `/healthz` ; en-têtes forgés → 401 ; méthodes non déclarées jamais servies ;
  chemin inconnu 401 sans identité, 404 avec.
- `test_roles.py` : pour chaque route avec `exiger(r)` : sans rôle 403 ; rôles d'essai de la
  route ok ; admin de l'app et admin de la plateforme ok ; groupes Keycloak au nom des rôles
  (`role:app-<nom>:<r>`, `role:<r>`, `default-roles-x`…) sans effet ; la première personne de
  chaque rôle et le premier admin de `app/acces.py`, envoyés comme par la plateforme, puis en
  majuscules, ont exactement leurs droits, et une voisine (même domaine) les siens seuls ;
  rôles exigés tous déclarés ; une garde à plusieurs rôles
  (`exiger("chef", "direction")`) admet chacun d'eux seul et refuse sans aucun, avec un 403 qui
  les nomme tous.
- `test_get_n_ecrit_pas.py` : le moteur de lecture refuse une écriture ; parcourir toutes les pages
  GET ne change ni `PRAGMA data_version` ni le contenu de la base, et aucune page ne tente
  d'écrire, même quand l'écriture refusée est avalée par la page (« GET <url> écrit : <SQL> »).
- `test_reponses.py` : sur toutes les pages parcourues, les erreurs et le statique : CSP exacte,
  en-têtes du §5.6, aucun `Set-Cookie`, aucun `Access-Control-*` ; `/docs`, `/redoc`,
  `/openapi.json` jamais en 200 ; `vue.rediriger` refuse une adresse hors de l'app (autre site,
  sans schéma, relative, caractère de contrôle).
- `test_sorties_reseau.py` : `socle.http` refuse, avant toute connexion, une adresse qui n'est
  pas https, des identifiants, un hôte absent de `sorties_reseau`, un port autre que 443, un
  délai hors bornes, un type de contenu sur plusieurs lignes ; l'ouverture de la connexion est
  remplacée le temps du test, rien ne sort du processus, et une adresse admise atteint bien la
  connexion (contre-épreuve).
- `test_meme_origine.py` : chaque route d'écriture : `Sec-Fetch-Site: cross-site` → 403 ; sans
  `Sec-Fetch-Site` avec `Origin` étrangère → 403 ; même origine admise.
- `test_objets_autrui.py` : avec `donnees(10)`, chaque objet d'essai a un texte reconnaissable ;
  aucun objet commun ne reprend le texte d'une personne ; aucune page qu'autre atteint ne contient
  un texte d'essai, ni le contenu d'un fichier d'essai, ni un lien vers une page introuvable
  qui porte l'identifiant d'un objet d'essai ; chaque fiche d'essai reste introuvable pour autre
  (404 ou 403). essai et autre sont connectés avec les rôles de l'app qu'aucun `voir_tout` ne
  cite : une liste d'objets privés réservée à un rôle (`exiger`) est parcourue.
- `test_saisies.py` : chaque route d'écriture reçoit des saisies valides tirées de son corps
  (`Formulaire` du socle, champs `Form()` simples, fichiers), vérifiées d'abord par le
  formulaire et différentes d'un envoi à l'autre : textes distinctifs numérotés qui commencent
  par un jeton propre à l'envoi (il survit à une troncature), nombres aux bornes et entre
  elles, dates, énumérations et `Literal` à tour de rôle, booléens vrai puis faux, champs
  facultatifs remplis puis omis (un fichier facultatif omis : `lire_envoi` rend `None`), entier
  positif (choix d'une ligne d'une autre table) pris d'abord parmi les plus petits identifiants
  qui existent, aux premiers envois de chaque route de création (rang compté par personne et
  par route). Chaque nombre essayé passe d'abord par son propre champ
  (`max_digits`, `decimal_places`, validateurs posés dans `Annotated` comme `AfterValidator`) :
  un montant `Field(gt=0, max_digits=8, decimal_places=2)` est essayé jusqu'à 999999,99. Un
  champ à motif (`pattern`) reçoit le texte d'essai s'il convient, sinon ses exemples
  (`Field(pattern=…, examples=["75001"])`) ; un champ dont le validateur refuse le texte
  distinctif reçoit l'exemple déclaré du champ (`Field(…, examples=["Lyon"])`) ; un fichier, son
  exemple comme contenu ; une route
  qui reçoit un formulaire et un fichier, les deux. Sur une
  base neuve, essai puis autre envoient les créations, puis autre, admin et essai envoient
  chaque route sur chaque objet. Ensuite : aucun objet commun ne reprend un texte propre à une
  personne, ni le jeton d'un envoi rangé dans un objet privé, ni l'e-mail d'une personne qui ne
  l'a pas créé (casse ignorée, colonnes JSON comprises), ni son nom tiré de l'e-mail
  (« Demande de Essai », même règle que le contrôle au flush) ; autre, avec les rôles de l'app
  qu'aucun `voir_tout` ne cite, ne voit ces
  textes sur aucune page, ni le fichier gardé d'un objet d'essai ; aucune réponse 5xx ; chaque
  route acceptée au moins une fois (sinon le message cite la raison de chaque refus, lue dans
  la page : texte `role="alert"`, champs en erreur de la page du socle). Une
  route dont le corps ne se remplit pas (corps JSON, champ à motif sans exemple, type inconnu)
  ou dont le formulaire refuse les valeurs tirées de ses contraintes fait échouer le test, avec
  la forme admise : une règle métier s'exprime par les contraintes du champ, ou par un
  validateur posé dans `Annotated` ; un `@field_validator` de la classe qui refuse une valeur
  dans les bornes est signalé (« Saisies impossibles »). Un choix fixe (« Autre » d'une liste)
  n'est pas un nom de personne : mêmes exclusions qu'au flush (`valeurs_fixees()`). Raison : une
  recopie vers un objet commun peut naître d'une saisie, que les données fictives ne montrent
  pas ; le refus au flush (§5.11) en est la première couche.
- `test_portee.py` : la session de requête (§5.11), sur les modèles de l'app : autre ne lit aucun
  objet d'essai (select, get, rafraîchissement, liens chargés de toutes les façons) ; requêtes
  brutes refusées ; tables et colonnes nues, FROM implicite, jointure complète refusés, lectures
  par le modèle admises ; chacun des deux contrôles (entrée, résultat) essayé seul ; valeur de
  la condition de portée jamais remplacée (`.params()`, paramètres d'exécution, sous-requête,
  CTE : refus, ou seulement les objets de la personne, comparés par propriétaire) ; aucune
  fonction, aucun opérateur, aucun motif `LIKE` ni aucune clé JSON qui lève selon la ligne
  (chaque sonde doit finir en `RequeteRefusee`, jamais en erreur de SQLite) ; formes courantes
  admises (`now`, `current_date`, `concat`, `contains`, `order_by(func.random())`, lecture JSON
  enchaînée, comparaison par `datetime.combine`), et un `InstantUTC` comparé à une date donne
  la forme admise ; type maison sur la colonne de portée refusé, et valeur de la condition de
  portée comparée telle que le type l'envoie à SQLite ; recopies vers un objet commun
  (constantes, valeurs publiques admises ; texte privé, brouillon publié dans la même requête,
  nom tiré de l'e-mail refusés, avec la forme admise) ; `any()` et `has()` filtrés ; aucune
  relation par la table d'une personne, même ajoutée après une première lecture ; écritures
  hors portée refusées ; modèles communs écrits seulement avec le rôle ; `voir_tout` et
  `ecrire_commun` en tuple de rôles (l'un suffit ; deux dépôts d'un modèle en désaccord
  refusés ; le 403 d'une écriture commune nomme `ecrire_commun`).
- `test_integrite.py` : modules du socle figés ; cadre intact après le démarrage ; une app dont le
  cadre change après `creer_app` ne sert aucune page (attribut ajouté ou remplacé, pile posée à la
  main, réglage d'un middleware changé sur place, crochet de démarrage, échappement des
  gabarits coupé, chargeur remplacé ou complété, politique ou `finalize` posés, fichiers
  statiques élargis ou montage déplacé, méthode de la pile remplacée dans sa classe, même par
  une copie identique, méthode d'une classe du socle remplacée) ; chaque classe du socle et du
  cadre relevée ; formulaire qui ne lit jamais les attributs d'un objet, quel que soit le point
  d'entrée ; gabarits sans accès à Python et n'appelant qu'une liste fermée ; `|tojson` échappe
  chaque guillemet ; envoi de plus de 10 Mio refusé (413), annoncé ou non.
- `test_declarations_figees.py` : après `creer_app`, modèles et formulaires refusent un attribut
  ajouté, réaffecté ou supprimé ; un routeur et ses routes refusent tout changement
  (`tags.append`, `add_api_route`, `prefix`, `route.endpoint`,
  `route.dependant.dependencies.append`, sous-dépendances comprises, attributs du `Dependant`
  réaffectés…) ; un routeur imbriqué ou une route websocket dans un `Routeur` arrêtent
  `creer_app`.
- `test_variables_reservees.py` : `socle.reglages` refuse chaque nom, préfixe et sous-chaîne de
  la source unique (§4) et un nom hors motif ; sans la source, le plancher s'applique ; une
  source d'une autre version, sans version, illisible ou au motif non ancré arrête l'app.
- `test_ecritures_simultanees.py` : une rafale de POST (plus que de fils) ne bloque pas l'app.
- `test_performances.py` : pour chaque profil (sans rôle, chaque rôle, admin), avec `donnees(10)`
  puis `donnees(50)` : requêtes SQL par page ≤ 30, même SELECT répété ≤ 3, écart de requêtes
  entre 10 et 50 lignes ≤ 1 par motif d'URL (chiffres → `{id}`), réponse ≤ 1 Mo brut et ≤ 150 Ko
  gzip, ≤ 200 lignes de tableau HTML. Seuils lus dans `.squelette/seuils.toml`.
- `test_volumes.py` : avec `donnees(501)`, plus de lignes qu'une lecture n'en rend : chaque page
  de chaque profil se sert sans erreur serveur (une page qui lit tout sans pagination lève
  `TropDeLignes`, page 500 qui le nomme) ; `lister()` de chaque dépôt lève au-delà de 500 ;
  `agreger()` sous la portée (essai ne compte que ses lignes, `voir_tout` et l'admin toutes),
  groupé par propriétaire, par mois (expression ou `.label()`) et depuis une relation jointe,
  refusé sur une colonne ni groupée ni agrégée, et `TropDeLignes` au-delà de 500 groupes ;
  `exporter()` lit sous la portée, par lots, toutes les lignes, sans charger les fichiers, et
  lève au-delà de son maximum ; la pagination du socle garde les filtres (`parametres=`).
- `test_fichiers.py` : un `Fichier` de plus de 20 Mio n'existe pas, une `colonne_fichier()` ne
  garde pas plus de 5 Mio ; `lire_envoi` refuse un envoi
  trop gros, vide ou d'un type non admis ; un formulaire reçu avec un fichier laisse le fichier
  à son paramètre ; chaque `colonne_fichier()` de l'app est différée, jamais chargée par
  `lister()` ni par une option (`undefer`, `selectinload(…).undefer(…)`), ni agrégée ou
  groupée (`is_not(None)`, `func.count` et `a_un_fichier` restent admis) ; chaque fichier
  d'essai se relit par son dépôt et reste introuvable pour autre, par le dépôt comme par la page
  qui le télécharge ; sur des modèles d'essai, un objet commun ne garde ni le fichier lu d'un
  objet privé (même renommé), ni un fichier calculé (classeur Excel, PDF, CSV) dans une requête
  qui a lu des textes ou des identités privés, et n'est pas écrit du tout dans une requête qui a
  lu un fichier privé (contenu décodé, cellules, base64 ou nom repris dans un texte), alors
  qu'un fichier envoyé par le formulaire de la requête (`lire_envoi`), ou relu d'un objet
  commun, reste admis.

Parcours (`parcours.py`) : depuis l'accueil **et chaque route GET**, liée ou non ; liens `href`,
`src` et `hx-get` internes, hors `/static` et `/oauth2` ; 30 pages au plus, 300 pour les parcours
complets. Les paramètres de chemin, de requête, d'en-tête et de cookie sont remplis selon leur
type : entiers par les identifiants présents en base (identifiants distincts d'abord quand il y en
a plusieurs ; un lien lu sur une page servie passe en tête de la file de son motif tant que ce
motif n'a pas de page réussie : une fiche réservée à une étape est atteinte par le lien de la
liste), textes par une valeur d'essai puis par l'e-mail de chaque personne d'essai (un
paramètre qui désigne une personne ne remplace jamais la portée), booléens, dates, UUID,
énumérations et `Literal` par leurs valeurs. Un paramètre de requête facultatif à valeurs (texte, choix, booléen, date) est
aussi rempli : un chemin de code qui ne sert qu'avec lui est parcouru. **Aucun parcours n'est
vide en silence** (`constats_de_couverture`) : chaque test qui parcourt échoue s'il n'a pas eu
au moins une page réussie (une fiche) par route GET à paramètre, des objets pour chaque personne
d'essai et, pour chaque personne qui parcourt (un de ses profils suffit), une page qui montre
l'un de ses objets ; un
paramètre obligatoire que les parcours ne savent pas remplir est un échec explicite, qui donne
la forme admise (dans le chemin, seulement un entier `{ident:int}` ; un texte, une date ou un
mois passe en paramètre de requête, `Query(pattern=…, examples=[…])`). Raison : un
test vide passerait sur une app qui fuit. Une exception de l'app pendant le parcours devient une
réponse 500, et le parcours continue : chaque test qui parcourt échoue alors **par un assert**
qui nomme la page (« <profil> GET <url> -> 500 (Type: message) »), jamais par l'exception
elle-même (§10 : un piège n'est détecté que par un assert).

Les tests imposés comptent 103 fonctions `test_*` en v0.1.
Chaque test imposé a son entrée dans `pieges/python/INVENTAIRE.toml` (§10) : un nouveau test
sans entrée fait échouer les tests du dépôt. Il en va de même au grain de l'assert (section
`[asserts]` : un assert ajouté, retiré ou dont le texte fixe change demande une mise à jour) et
de la garde (section `[gardes]` : une fonction de `python/socle` qui lève un refus, ajoutée sans
entrée, est refusée). Les fonctions du socle et des aides de `tests/socle` que visent les mutants
(liste `MUTANTS` de `scripts/essayer_pieges.py`, 161 mutants) ne se renomment pas sans mettre
`MUTANTS` à jour : une mutation qui ne s'applique plus est un échec explicite. Le texte fixe
d'un message d'assert ou d'un refus du socle cité par un motif ne change pas non plus sans
réaligner les `ATTENDU` et les mutants qui le citent.

En CI, `tests/socle` tourne dans **son propre processus pytest**, avec son rapport JUnit, et les
tests métier dans un autre (§8.2) : aucun module de test métier n'est importé là où l'on juge les
tests imposés.

`tests/pages/test_accueil.py` [M*] : l'accueil répond 200 à une personne connectée.

## 7. `socle_check` (outillage/socle_check/, bibliothèque standard seulement)

### 7.1 Interface

```
python3 outillage/socle_check verifier --referentiel DIR --app DIR [--fichiers F ...] [--regles S10,S11]
                                       [--format texte|github|json] [--depot NOM]
python3 outillage/socle_check couverture --referentiel DIR --app DIR --rapport coverage.json [--format …]
python3 outillage/socle_check zone --referentiel DIR --chemin CHEMIN [--app DIR]   # socle | metier | refuse
python3 outillage/socle_check manifeste --referentiel DIR --app DIR                # alias de verifier --regles S03
```

Lancé comme un dossier (`python3 [-I -B] outillage/socle_check …`, par `__main__.py`), ou
`python3 -m socle_check` avec `PYTHONPATH=outillage` (sans `-I`). En session :
`python3 -I -B .squelette/outils/socle_check …`. Le **référentiel** est un dossier qui contient
`structure.toml`, `seuils.toml`, `stack.toml`, `manifeste.json`, `configs/` et
`variables_reservees.toml` : en CI il est produit par `scripts/referentiel.py` depuis le socle
(copie exacte, relue et validée à la production) ; en session, c'est `.squelette/` de l'app.
`variables_reservees.toml` absent ou mal formé : erreur interne (code 2).

Fichiers vus : si l'app est un dépôt git, ceux que git verrait (`git -c core.fsmonitor=false -c
core.hooksPath=/dev/null ls-files --cached --others --exclude-standard`, pour qu'aucune
configuration git de l'app ne lance un programme) ; sinon tout le dossier, hors `.git/`.

Sortie : un constat par ligne. Texte : `chemin:ligne: CODE [bloquant|avertissement] message —
Pour la personne : phrase`. GitHub : `::error file=…,line=…,title=CODE::message` (ou
`::warning`). JSON : `{"constats": [{"code", "niveau", "chemin", "ligne", "message", "phrase"}],
"bloquant": bool}`. Codes de sortie : 0 aucun constat bloquant ; 1 au moins un bloquant ; 2 erreur
d'usage ou interne (l'appelant traite 2 comme un échec).

API Python réutilisée par les scripts et les hooks :
```python
from socle_check.structure import charger_structure, classer   # classer(chemin, structure) -> "socle" | "metier" | "refuse"
from socle_check.manifeste import calculer_manifeste           # calculer_manifeste(racine_python: Path, structure) -> dict
```

### 7.2 `structure.toml` (python/.squelette/structure.toml)

Format (le fichier lui-même donne les valeurs) :

```toml
version = 1
[motifs]        # jokers {x} des chemins : r (ressource), v (vue), m (migration), img, doc (document de docs/)
[zones]
socle = [...]   # §3
metier = [...]  # liste fermée, avec les jokers de [motifs]
sensibles = [...]
requis = [...]  # fichiers métier dont l'absence est un S01
[noms]
refuses = ["utils", "helpers", "divers", "commun", "lib", "tmp", "old", "copie", "test", "temp"]
suffixes_refuses = ["_v2", "_bis", "_old", "_new", "_copie"]
regex_refusees = ["_part[0-9]+$", "[0-9]$"]   # sur le nom sans extension (pas sur migrations ni docs)
reserves = ["claude.md", "claude.local.md", "agents.md", ".claude", ".mcp.json"]
```

Sémantique : `**` = n'importe quelle profondeur, `*` = un segment, `{x}` = regex de `[motifs]`.
`socle` l'emporte sur `metier`. Hors zone socle, un joker ne couvre jamais un nom qui commence par
un point (un fichier caché n'est admis que s'il est écrit en toutes lettres) et un nom de
`[noms].reserves` est toujours refusé. `.squelette/manifeste.json` est en zone socle mais exclu du
calcul du manifeste. Ce qui n'est dans aucune zone est **refusé** (S01).

### 7.3 `seuils.toml` (python/.squelette/seuils.toml)

```toml
version = 1
[fichiers]          # lignes de code (non vides, hors commentaires) ; lignes_reelles = toutes
logique = 300       # app/**/*.py hors templates
vue = 150           # app/templates/**/*.html
css = 200
js = 200
test = 400          # tests/**/*.py
lignes_reelles = 500
largeur = 100
[fonctions]
lignes = 50
gestionnaire = 30   # fonction décorée par un routeur dans app/pages
composant = 100
parametres = 5
imbrication = 4
complexite = 10           # cyclomatique
complexite_gestionnaire = 5
complexite_test = 3
cognitive = 15
[vues]
profondeur_html = 8
[couverture]
services_lignes = 80
services_branches = 70
metier_lignes = 70
[donnees]           # au-delà, ce sont des données : elles vont dans la base (S29)
valeurs = 30        # constantes d'une même liste, nombres d'un même texte
cellules = 10       # <td>, <dd>, <option> et montants écrits en dur, par gabarit
texte = 2000        # caractères d'un même texte
[performances]
requetes_par_page = 30
select_repete = 3
ecart_n_plus_1 = 1
reponse_octets = 1048576
reponse_gzip_octets = 153600
lignes_tableau = 200
lignes_select = 500
[avertissement]
part = 0.8          # au-delà de 80 % d'un seuil : avertissement (hooks)
```

### 7.4 Règles (code, cible, bloquant)

Les règles lisent le code (AST, gabarits analysés), jamais ne l'exécutent. Les refus qui relèvent
d'une règle plus précise gardent son code.

| Code | Règle |
|---|---|
| S01 | Chemin hors liste fermée (zone « refuse ») ; fichier à point hors zone socle sauf écrit en toutes lettres ; nom réservé de Claude Code hors zone socle ; fichier `requis` absent ; lien symbolique ; sous-module. Un dossier `.page-en-cours/` laissé par `make page` donne un seul constat, « écriture de make page interrompue », qui nomme la même commande à relancer (lue dans son journal, lecture bornée) ; sans journal : supprimer le dossier puis relancer `make page` si la page manque |
| S02 | Nom refusé (`[noms]`) |
| S03 | Zone socle ≠ manifeste du socle : fichier modifié, manquant ou ajouté (tous les fichiers, `.pyc` compris). Remède : `make remettre fichier=<chemin>` |
| S04 | Échappatoire dans tout fichier métier (`noqa`, `type: ignore`, `# mypy:`, `pragma: no cover`/`no branch`, `fmt: off`/`skip`, `nosec`, `gitleaks:allow`, `ruff:`, `djlint:off`, `eslint-disable`…, tolérant aux espaces et à la casse) ; code autre que des imports sous `if TYPE_CHECKING:` |
| S05 | Configuration locale d'un outil (`ruff.toml`, `mypy.ini`, `setup.cfg`, `pytest.ini`, `.coveragerc`, `uv.toml`, `.djlintrc`, `.editorconfig`, `conftest.py` hors `tests/conftest.py`, `sitecustomize.py`, `*.pth`…) ; section `[tool.*]` ou `[build-system]` dans `pyproject.toml` |
| S06 | Test neutralisé (`skip`, `xfail`, `collect_ignore`, `deselect`, `expectedFailure`, `pytestmark`, `pytest_plugins`) ou qui touche à pytest, à coverage ou au rapport (`config`, `request`, greffons, `setenv`…) |
| S10 | Requête brute dans `app/` : attributs `headers`, `cookies`, `scope`, `state`, `app`, `_bruts` ; imports `Request`, `HTTPConnection`, `WebSocket`, `Header`, `Cookie` ; chaînes d'en-têtes d'identité ; environnement ; `dependency_overrides` ; `UploadFile(…)` construit par l'app (un fichier calculé passerait pour envoyé par le formulaire) |
| S11 | Liste blanche (§7.7) dans `app/`, tests métier, données fictives et migrations : import hors liste ; lecture d'attribut par nom (une seule règle : `x.nom`, motifs de classe `case C(nom=…)`, `hasattr` littéral seulement, alias pydantic en `[a-z][a-z0-9_]*`, noms des champs d'un `Formulaire`) ; dunders hors `[dunders]` ; membre « _x » lu hors `self`/`cls` ; membre « _x » défini par une classe de `app/` sous un nom protégé du socle (membres « _x » des classes de `socle/objets.py`, `base.py`, `formulaires.py`, `identite.py` et `portee.py`, préfixes `_sa_`, `_abc_`, `_pydantic`, `_portee`, `_session`, `_socle`) ; `getattr`, `setattr`, `vars`, `dir`, `eval`, `exec`, `compile`, `open`… ; `format`/`format_map` sur un texte littéral sans « . » ni « [ » dans un champ ; arguments dépliés : `f(**x)` jamais, `f(*x)` seulement vers `zip`, `max`, `min`, `chain`, `product`, `and_`, `or_`, `.where`, `.order_by`, `.group_by`, `.having` ; fonction de fichier : en appel direct, jamais mise de côté, seuls les mots-clés listés pour elle, et le premier argument est un tampon, nom lié une seule fois dans sa portée à `BytesIO()`/`StringIO()` (ou par `with BytesIO() as x`), jamais un paramètre ni une variable de boucle du même nom ; `apply`, `agg`, `aggregate`, `transform`, `pipe`, `map`, `applymap`, `pivot_table` : en appel direct seulement (ni variable, ni `map`, `starmap`, `partial`, ni `pd.DataFrame.agg(t, …)`), un texte seulement parmi `sum`, `mean`, `min`, `max`, `count`, `median`, `std`, `first`, `last`, `nunique`, sinon une fonction écrite (`lambda`) ou nommée, un mot-clé à valeur constante non texte admis (`numeric_only=True`), `aggfunc=` toujours nommé ; attributs `style`, `plot`, `hist`, `boxplot`, `ctypes`, `plotting`, `from_custom_template` ; méthode `.to_x` hors `to_dict`, `to_list`, `to_numpy`, `to_csv` et `to_excel` vers un tampon, les conversions `to_period`, `to_timestamp`, `to_pydatetime`, `to_datetime64`, `to_pytimedelta`, `to_frame`, `to_series`, `to_flat_index` et celles de `Decimal` (le refus propose `str(x)`, `f"{x}"`, `serie.dt.strftime(…)`, `to_dict("records")`) ; `.eval`, `.query` ; `from_attributes` ; `super(…)` avec arguments ; `model_construct` ; `model_validate*` ailleurs que sur une classe `Formulaire` de l'app ; `cast(type[…], …)`, `cast(Mapped[…], …)` ; annotation de retour d'une route autre qu'une seule réponse parmi `HTMLResponse`, `RedirectResponse`, `Response`, ou `None` (jamais une union : FastAPI 0.168.1 la refuse au démarrage, `X | None` compris ; une page qui rend tantôt une page, tantôt une redirection s'annote `-> Response`) ; nom de Python (`str`, `list`…) jamais relié, à aucun niveau ni sous aucune forme (affectation, `for`, `with`, `:=`, capture de `match`, paramètre, import), sauf `id` en paramètre ; motif positionnel `case C(x)` seulement sur un type de base jamais relié ou sur une classe de l'app sans `__match_args__` venu d'une base étrangère ; argument `_x=` hors tests ; nom importé ou attribut posé par le socle jamais modifié ; héritage d'une classe du socle hors `[[heritage]]` ; d'un module de l'app, on n'importe que ce qu'il définit ou reprend de l'app (un nom d'une bibliothèque ou du socle s'importe de son module : `obtenir` de `socle.http` repris d'un service par une page est refusé) ; tout `X[…]` de type, où qu'il soit écrit (annotation, alias, `type X = …`, paramètre de type, `TypeVar`, `NewType`, `NamedTuple` ou `TypedDict` en appel), est lu comme une annotation, texte compris (un type s'écrit sans appel ni expression) ; dans `Annotated[T, …]`, seul `T` est un type, les métadonnées sont des valeurs (`Field(description=…, pattern=…)`, `File(examples=[EXEMPLE_PDF])`) ; règles des migrations (ci-dessous) |
| S12 | État partagé, par liste blanche, chaque nom résolu par les imports du module. Au niveau du module et des classes : docstring, imports, `def`, `class`, `type`, `if TYPE_CHECKING:`, affectation d'une valeur admise. Valeur admise (module, classe, défaut de paramètre, argument de décorateur) : littéral, nom, attribut sans appel, tuple, opérateurs, f-string, `lambda`, indice de type, appel d'un nom qualifié de `[etat].appels` (`dataclasses.field`…) dont chaque argument est admis (un nom lié plus d'une fois, une fonction du fichier, un import de `app.*` ou relatif, un nom de Python relié ne correspondent à aucune entrée) ; `tuple(…)`, `frozenset(…)`, `MappingProxyType(…)` d'un littéral admis ; jamais une liste, un dictionnaire, un ensemble, une compréhension ni un appel de méthode. Décorateurs : ceux de `[etat].decorateurs_nus` et `decorateurs_appeles` (`@dataclass`, `@property`, `@contextmanager`, `@field_validator(…)`…), importés de leur bibliothèque, et `@routeur.get(…)`/`post(…)` d'un routeur posé dans le même module par `Routeur(prefix=…)` (`Routeur` ne prend que `prefix=` ; le message donne la forme, le rôle allant sur chaque route) ; `@routeur.put`, `patch` et `delete` sont refusés dès la lecture, avec la forme admise (un POST sur son propre chemin, §5.5) ; tout autre est refusé (décorateur de l'app, alias, `partial`, `cache`, `lru_cache`, `cached_property`, `@defaultdict`…). Mots-clés d'une route : `dependencies` (`[exiger(…)]` ou `[Depends(…)]`, seule liste écrite admise), `status_code`, `summary`, `description`, `name`, `include_in_schema`, `deprecated`, `response_class` ; ni `response_model` (le refus donne `-> Response`), ni `tags`, ni `responses` ; aucun nom de l'app en argument de décorateur, sauf la fonction passée à `Depends`. Dans les métadonnées d'un alias de type de module (`Envoi = Annotated[UploadFile, File(examples=[EXEMPLE_PDF])]`), `examples=[…]` d'un champ de FastAPI ou de pydantic, liste écrite de valeurs admises, est admis comme dans une signature de route. `voir_tout` et `ecrire_commun` ne se déclarent que dans le corps d'une classe de `app/depots/`, en toutes lettres : un rôle ou un tuple de rôles (ni liste, ni ensemble, ni nom, ni calcul). Alias de classe ou de fonction au niveau du module (`C = MaClasse`). Un routeur du module ne s'emploie qu'en racine d'un décorateur de route (ni lecture comme `routeur.tags`, ni argument, ni alias). Une classe de l'app ne s'emploie pas comme une valeur (passée, rangée, rendue, mise dans une variable) ; formes admises : `Classe(…)`, `Classe.attribut` (pas une méthode d'instance), annotation et indice de type, base, `except`, `raise`, motif, comparaison, `for x in Classe`, attribut du corps d'une classe de `app/depots/` (`modele = Demande`), `isinstance`, `assert isinstance(x, Classe)`, `issubclass`, `list`, `tuple`, `sorted`, `len`, `set`, `frozenset`, `iter`, `reversed`, `enumerate` de la classe, `map(Classe, textes)`, `dict.fromkeys(Classe, 0)`, `Depends(Classe)`, `TypeVar(bound=)`, `NewType`, `default_factory=`, `sa.Enum(Classe)`, `relationship(Classe)` ; `type(x)` seulement en `type(x).__name__` ou dans une comparaison ; `type[…]` refusé dans toute annotation ; `cast` vers une classe de l'app refusé (forme admise : `assert isinstance(x, Classe)`). Un `Protocol` de l'app ne déclare que des méthodes (ni attribut, ni `@property`) ; une énumération n'a pas d'annotation sans valeur (la donnée va dans la valeur du membre ou une `@property`). `global`, `nonlocal` ; fonction imbriquée qui modifie une variable englobante ; mutateur sur un nom de module ; `f().x = …`. Dans une fonction : affecter, supprimer ou modifier un attribut de classe atteint par la classe, `cls`, `type(…)`, `self.__class__` ou `self.modele`, ou par son nom hors de `self` ; un attribut `ClassVar` (du fichier ou des modules de l'app atteints) ne se modifie jamais, pas même par `self`. `self` n'est exempté qu'en premier paramètre, non annoté et jamais relié, d'une méthode écrite dans le corps d'une classe (ni `staticmethod` ni `classmethod`), et jamais dans une énumération ; une fonction imbriquée dans la méthode peut modifier `self.x`. Admis aussi : un champ annoté d'une `@dataclass` modifié hors de `self` (`resultat.lignes.append(…)`), `@p.setter` et `@p.deleter` qui suivent `@property def p`. Pour une classe ordinaire qui pose un attribut dans son corps et dans `__init__`, le refus propose une `@dataclass`, ou de retirer la valeur du corps. L'exemption des champs de formulaire ne vaut que pour une classe qui hérite directement de `Formulaire` |
| S13 | Code qui reconnaît la CI ou les essais, dans `app/` : `.invalid`, `exemple.fr`, `pytest`, `TestClient`, `testserver`, `User-Agent`, `SOCLE_`, `GITHUB_`, attribut `essais`… |
| S14 | Base hors dépôts : `select`, `insert`, `update`, `delete`, `execute`, `scalars`… hors `app/depots/` ; dans tout `app/`, dépôts compris : `text`, `literal_column`, `.op`, préfixes et indications, tables et colonnes Core (`.c`, `.columns`, `metadata`, `.property`, `table(`…), session, connexion, moteurs, événements, requête neuve hors `self.requete()` (`.select`, `.cte`…), `relationship(secondary=…)`, `primaryjoin`, `column_property` ; dans `app/modeles/`, un type binaire (`LargeBinary`, `BLOB`, `BINARY`, `VARBINARY`, `PickleType`), avec un message qui donne la forme du socle pour un fichier envoyé (`colonne_fichier()`, `lire_envoi`, `self.fichier`, `vue.telecharger`) ; `sqlalchemy` hors `app/modeles/` et `app/depots/` ; sous-classe d'un dépôt hors `app/depots/` ; dépôt qui mélange `Depot` et une base qui n'en suit pas les règles (un mélange de modèle ou de formulaire relève de S11) ; toute classe de `app/depots/` suit les règles des dépôts. Miroir statique de la portée (§5.11), dans tout `app/` : `.params(…)`, `execute`/`scalars`/`scalar` avec des paramètres d'exécution, `func.<nom>` hors `FONCTIONS_ADMISES` (copie de celle de `socle/portee.py`, vérifiée égale par un test) ou avec un paquet, `.match`, `.regexp_match`, `regexp_replace`, `bitwise_*` sur une colonne, `type_coerce` ; le message dit que la portée le refuserait (500) et donne la liste admise |
| S15 | HTML hors gabarits : `HTMLResponse(`, `Markup(`, chaîne Python d'au moins deux balises ; fichier `.html` hors `app/templates/` |
| S16 | Gabarits, découpés par un lexeur fidèle à celui de Jinja (chaînes et leurs échappements, `{% raw %}`, commentaires ; bloc ou chaîne non fermés refusés) : `\|safe`, `{% autoescape`, `{% set`, `<script` en ligne ou externe, attribut `on…=`, `javascript:`, `hx-on`, `style=` autre que `--x: …`, filtres de calcul, opérateurs arithmétiques, `type="password"`, nom « _x » ou dunder, filtre `\|attr`, texte littéral qui commence par « _ », contient « __ » ou une barre oblique inverse, lecture `.nom` ou `["nom"]` d'un nom d'introspection, de fichier ou d'évaluation, `.to_x`, texte pointé (`attribute="a.b"`) lu morceau par morceau ; appel hors de la liste du bac à sable (§5.8 : filtres, tests, macros du gabarit, `caller()`, `super()`, `self.<bloc>()`, `loop.cycle()`, `loop.changed()`, `statique`, `range`, `dict` et les méthodes listées), appel sur « ) » ou « ] » ; nom appelable (`range`, `dict`, `statique`, `caller`, `super`, `loop`, `self`, une macro, un gabarit importé) relié par `for`, `with`, un paramètre de macro ou de `call`, ou un alias d'import ; profondeur HTML > seuil |
| S17 | Connexion maison : chemin `login`, `logout`, `auth`, `token`, `session`… ; colonne `password`, `mot_de_passe`, `hash`, `token`, `secret` ; chaîne `grant_type` |
| S18 | `Set-Cookie`, `set_cookie`, `delete_cookie`, `Access-Control-`, `CORSMiddleware`, `SessionMiddleware` dans `app/` |
| S19 | Forme exacte de `app/acces.py` (§5.2) et de `app/principal.py` (§5.5). Un nom de rôle refusé reçoit la forme (minuscules et chiffres, de 2 à 31 caractères, `chefchantier=Role("Chef de chantier")`) ; `personnes=` et `admins=` : un tuple d'adresses entières écrites en clair, chacune une fois (pas de domaine seul, de motif, de liste ni de calcul) ; un refus reçoit la forme (`personnes=("paul.martin@entreprise.fr",)`, `admins=(…)`, et `connecte(email, "valideur")` pour les tests) |
| S20 | Tailles (§7.3) : lignes par fichier selon le type, lignes réelles, largeur (HTML, CSS, JS ; Python par ruff ; le message dit comment couper une balise de gabarit, un argument ou un attribut par ligne), lignes par fonction et par gestionnaire, paramètres, imbrication |
| S21 | Une page sans test : `app/pages/<r>.py` sans `tests/pages/test_<r>.py` |
| S22 | `deploy.json` refusé (§4), noms de variables réservés compris (motif, `noms`, `prefixes`, sous-chaînes `contient`) ; `nom` ≠ `--depot` si fourni |
| S23 | Clé étrangère sans index : `mapped_column(ForeignKey(…))` sans `index=True` |
| S24 | Dépendances : `requires-python`, paquets du socle à leur version, groupe `tests` exact, paquet hors `dependances.toml`, version non épinglée en `==`. `uv.lock` : index public seul, fichiers sous `https://files.pythonhosted.org/packages/` (sans `?` ni `#`) avec empreinte sha256, nom et version du fichier = ceux du paquet, dépendances indirectes limitées à `[transitifs]` |
| S25 | Couverture (commande `couverture`) : services (lignes et branches), métier, en taux global ; et par fichier, quel que soit le taux global (un gros témoin ne dilue pas un fichier sans test) : un fichier métier avec du code, absent du rapport ou sans aucune ligne exécutée, est signalé (« jamais exécuté par les tests ») ; un fichier de `app/services`, `app/depots` ou `app/pages` importé mais dont aucune fonction n'a tourné aussi (« seul son chargement l'est »). Si rien de l'app n'a tourné, un seul constat sur `app` |
| S26 | Complexité cyclomatique et cognitive (AST, méthode SonarSource pour la cognitive) au-delà des seuils |
| S27 | Gestionnaire `async def` dans `app/pages` (le socle travaille en fils) |
| S28 | CSS et JS métier : `!important`, sélecteur `#id`, imbrication > 2 ; JS : `eval`, `new Function`, `innerHTML`, `document.write`, `fetch(` vers une URL absolue, stockage local, `setInterval` < 60000 |
| S29 | Données écrites dans `app/` (seuils `[donnees]`, §7.3) : liste, tuple, ensemble ou dictionnaire de plus de 30 nombres et textes, clés et imbrications comprises, compté depuis le plus extérieur ; de même un tableau, un objet ou les arguments d'un appel dans `app/static/js/` et dans un bloc Jinja ; texte Python, hors docstring, de plus de 2 000 caractères ou de plus de 30 nombres suivis d'un séparateur (CSV, JSON) ; gabarit de plus de 10 cellules `<td>`, `<dd>` ou `<option>` au texte constant (ni expression, ni boucle), comptées avec les montants en euros, pourcentages et nombres seuls (« Achats : 1 200 » compris) écrits dans une autre balise. `{{ 1200 | montant }}` est écrit en dur. Ne comptent pas : un nom de code (minuscules, chiffres et `_` : champ, type, statut), un texte vide, une mesure (`30 * mm`), l'indice d'une lecture (`styles["Normal"]`) et les commandes d'un `TableStyle` de reportlab ; `app/acces.py` n'est pas lu (S19 en fixe la forme, et un rôle peut avoir beaucoup de personnes). Pas d'avertissement à 80 % : il dirait de découper. Limites : §13.3 |

Migrations (S11) : les constructions d'Alembic (`op.create_table`, `batch_alter_table`, `op.f`…)
sont admises. Un SQL en texte est un littéral entier, jamais assemblé (`+`, f-string,
`.replace`), appelé sans `*`/`**`, et `sa.text(…)` n'est admis qu'à trois places : argument
direct de `op.execute` (lu comme une **instruction**) ; valeur directe de `server_default=`,
`sqltext=` ou `condition=` ; argument SQL de `CheckConstraint` ou de `create_check_constraint`
(lus comme une **expression**). Ailleurs (méthode, variable, index, select) : refus. Aucune
méthode n'enrichit le SQL d'une migration : `prefix_with`, `suffix_with`, `with_hint`,
`with_statement_hint`, `bindparams`, `columns`, `execution_options`, `compile`,
`literal_column`, `DDL` sont refusés. Une instruction respecte trois conditions : une seule,
sans commentaire (`--`, `/*`) ni « ; » interne (un « ; » final est toléré) ; elle commence par
`CREATE TABLE`, `CREATE INDEX`, `CREATE UNIQUE INDEX`, `ALTER TABLE`, `DROP TABLE`,
`DROP INDEX`, `INSERT INTO`, `UPDATE` ou `DELETE FROM` ; casse et blancs retirés, elle ne contient
nulle part `attach`, `detach`, `pragma`, `vacuum`, `commit`, `begin`, `rollback`, `savepoint`,
`release`, `load_extension`, `readfile`, `writefile`, ni `into` hors du `INSERT INTO` initial. Une
expression suit les mêmes refus, sans condition sur son début. Dans les deux cas, les mots entiers
`ABORT` et `TRANSACTION` sont refusés, et `END` n'est admis que pour fermer un `CASE`. Raison : une
migration tourne au démarrage, en production, avec les droits d'écriture, dans la transaction
d'alembic qu'elle ne doit pas pouvoir clore.

Une migration **ne lit aucune ligne** et ne touche pas à la portée (`regles_migrations.py`,
S11 ; règle croisée avec les modèles, `regle_portee_des_migrations`, S11 aussi) :
- une opération d'alembic (`op.x`, `lot.x`, sauf `op.f`) est une instruction seule sur sa ligne,
  jamais l'argument ou la valeur d'une autre ; seule forme liée : `t = op.create_table(…)`,
  pour `op.bulk_insert(t, […])` ;
- son SQL ne contient ni `SELECT`, ni `FROM` hors du début `DELETE FROM t` ; `INSERT` n'est admis
  qu'en `INSERT INTO t (colonnes) VALUES (…)` ; `RENAME TO` est refusé (forme admise :
  `op.rename_table`) ;
- ni `select`, `from_select`, `subquery`, `exists`, `cte`, `join`, `union`… ; ni `.op()` ni
  `.bool_op()` ; ni les mots-clés `is_literal`, `quote`, `literal_binds`, `_x`,
  `sqlite_on_conflict*` ; ni `x.c[…]` ;
- `execute` et `bulk_insert` ne portent que sur une table ;
- `proprietaire` et `cree_par` ne se nomment (en texte, en mot-clé, en attribut ou en morceau
  assemblé) qu'en position de nom dans `op.create_table`, `create_index` et
  `create_unique_constraint` : jamais écrits, lus, renommés ni supprimés. Seule exception, les
  données de départ d'une table commune : `cree_par` clé d'une ligne écrite de
  `op.bulk_insert` (valeur : un texte écrit), ou colonne nommée d'un `INSERT INTO t (…) VALUES
  (…)` ;
- `batch_op` ne sert qu'en `batch_op.<opération de schéma>(…)` dans
  `with op.batch_alter_table("t"[, schema=…, recreate=…]) as batch_op` (ni `get_bind`, ni
  `impl`, ni contexte) ; `op.get_bind` et `op.get_context` sont hors de la liste blanche
  (connexion brute) ;
- les arguments de `op.*` s'écrivent en toutes lettres, ou par un nom lié une seule fois à un
  texte, une table ou un import, jamais calculés ;
- une table privée (créée avec `proprietaire`) ne se renomme pas (noms lus en position ou en
  mot-clé), et le modèle qui la mappe hérite de `ModeleProprietaire`.

Une migration **n'atteint pas la connexion** (même module, S11) :
- au niveau du module, seuls `upgrade()` et `downgrade()`, sans paramètre ni décorateur ; ni
  autre fonction, ni `lambda`, ni classe (code que SQLAlchemy appellerait plus tard, avec le
  contexte d'exécution) ;
- `default=` et `onupdate=` sont des valeurs écrites, jamais un nom ni un appelable ; ni
  `listeners=`, ni `callable_=`, ni `values_callable=` ;
- aucun nom qui mène à la connexion ou à son état, en attribut, en mot-clé ou en texte :
  `connection`, `driver_connection`, `dbapi_connection`, `raw_connection`, `get_bind`, `bind`,
  `engine`, `dialect`, `dispatch`, `exec_driver_sql`, `get_context`, `migration_context`,
  `impl`, `context`, `invoke`, `implementation_for`, `register_operation`, `cursor`, les
  méthodes de `sqlite3.Connection` (`set_authorizer`, `create_function`, `create_collation`,
  `executescript`, `executemany`, `iterdump`, `backup`, `serialize`, `deserialize`,
  `enable_load_extension`, `blobopen`, `commit`, `rollback`, `setconfig`…) et ses attributs
  (`isolation_level`, `autocommit`, `in_transaction`, `row_factory`…) ;
- `sa.CheckConstraint` porte `name=` (la convention de nommage du socle l'exige).

Les messages donnent la forme admise (`op.create_table(…, sa.Column("proprietaire", …))`,
`op.create_index(op.f("ix_t_proprietaire"), …)`, `UPDATE t SET c = 'valeur'`,
`op.rename_table`, la forme des données de départ), puis « une reprise de données passe par un
dev (`make demande-dev`) ». Les migrations autogénérées par `make migration` passent sans
constat. Ce contrôle donne tôt un message précis ; la garantie est la barrière d'exécution
(§5.9), qui juge chaque instruction réellement envoyée à SQLite. Ce que ni l'un ni l'autre ne
ferme est au §13.3. Pour la connexion brute, l'ordre s'inverse : la lecture ferme l'accès, et la
barrière ne voit ce qui en sortirait qu'après coup (§5.9).

Autres messages de S11, S12 et S14 qui donnent la forme admise : un nom du socle importé du
mauvais module reçoit son module (« « Interdit » s'importe de socle.identite ») ; `f(*…)`
reçoit la forme écrite argument par argument ; un nom `sqlalchemy` (`Select`, `select`,
`ColumnElement`) importé dans un dépôt reçoit la forme d'une condition partagée (une méthode du
dépôt qui prend la période ou le statut en paramètres) ; `import sqlalchemy as sa` dans un
modèle reçoit `from sqlalchemy import String` et la forme d'un fichier envoyé. S12 admet en
dehors d'un dépôt un champ `voir_tout` d'un type booléen (`bool`, `bool | None`,
`Optional[bool]`, `Annotated[bool, …]`), sans valeur ou valant `None`, un booléen, `Field(…)` ou
`field(…)`, et un alias de
module `Annotated[str, Field(…), AfterValidator(f)]` (ou `BeforeValidator`) ; il refuse la
méthode qui modifie un objet partagé, lue sans être appelée (`AfterValidator(X.update)`,
rangée, rendue ou passée à `map`).

Avertissements (non bloquants) : > `avertissement.part` d'un seuil de taille ou de complexité ;
fichier « sensible » modifié (avec `--fichiers`) : « Rien à ranger ni à déplacer : le fichier
est à sa place ; les contrôles de la plateforme le jugent avant la mise en ligne, et le message
de commit dit ce qui change. »

Raison de la plupart de ces règles : le code métier peut être maladroit ou piloté par une
injection de prompt ; chaque détour trouvé devient un refus, et l'exécution (§5.11) double ce qui
touche aux données.

### 7.5 Messages

Chaque règle a un message pour Claude (quoi corriger, où, et l'outil du socle à utiliser à la
place : `Moi`, `Vue`, `Depot.requete()`, `socle.http`, `make page`, `make remettre`…) et une phrase
pour la personne sans jargon (« L'app lisait l'identité d'une manière que la plateforme interdit ;
Claude corrige. »). Le catalogue est dans `outillage/socle_check/messages.py`.

### 7.6 `outillage/configs/`

Toujours passées en argument par la CI (`--config`, `-c`, `--rcfile`) : aucune configuration de
l'app n'est lue (S05 les refuse de toute façon).

- `ruff.toml` : `line-length = 100`, `target-version = "py313"` ; règles E, W, F, I, B, UP, SIM,
  C90, PL (dont PLR0917 et PLR1702 en préversion), ARG, S, RUF, N, TID (`banned-api`), BLE, T20,
  A001 à A004 et A006 (aucun nom de Python réaffecté ; A005 n'est pas retenue, les noms de
  fichiers suivent `structure.toml`) ; `id` seul admis par `flake8-builtins` (paramètre d'une
  route `/{id}` ; socle_check le refuse partout ailleurs) ; typographie française admise dans les
  chaînes. Toujours lancé avec `--ignore-noqa`. Ces règles valent aussi pour le code du socle
  posé dans l'app.
- `mypy.ini` : `strict = True`, `plugins = pydantic.mypy`, `disallow_any_explicit = True`,
  `warn_unreachable = True`, codes d'erreur en plus ; une section `ignore_missing_imports` pour les
  seuls paquets métier publiés sans annotations (openpyxl, reportlab, dateutil, pandas, babel).
- `importlinter.ini` : couches `app.principal` > `app.pages` > `app.services` > `app.depots` >
  `app.formulaires` > `app.modeles` > `app.acces | (app.reglages)` (un formulaire importe la
  `StrEnum` d'un modèle : `statut: Statut` ; l'inverse est refusé) ; services, dépôts, modèles et
  formulaires sans `fastapi`, `starlette` ni `jinja2` ; `sqlalchemy` seulement depuis
  `app.modeles` et `app.depots` ; pages indépendantes entre elles ; `socle` n'importe jamais `app`.
- `pytest.ini` : `testpaths = tests`, `-p no:cacheprovider`, `--strict-markers`, `-W error`,
  `--import-mode=importlib`, `strict = true`, `strict_xfail = true`.
- `djlint.toml` : profil jinja, lint seulement.
- Les en-têtes d'`importlinter.ini` et de `djlint.toml` disent qui lance l'outil (`controler.sh` ;
  aussi `make verifier` pour lint-imports) et avec quelle isolation, sans commande à recopier :
  recopiée, elle perdrait cette isolation (§8.2).
- `gitleaks.toml` : celle du deployer (mêmes règles, même liste blanche héritée).
- `dependances.toml` : `[socle]` (paquets d'exécution imposés), `[tests]` (groupe tests exact),
  `[metier]` (paquets admis avec leur justification : openpyxl, reportlab, python-dateutil, babel,
  pandas, numpy ; version libre mais épinglée), `[transitifs]` (seules dépendances indirectes
  admises dans `uv.lock`, avec leur origine ; celles marquées « non vérifié » sont à confirmer par
  un dev au premier `uv lock` du témoin). Tout autre paquet = un dev.
- `imports.toml` : la liste blanche du code métier (§7.7).

### 7.7 Liste blanche du code métier (`outillage/configs/imports.toml`)

Le code écrit par Claude n'importe que ce qui est listé, avec la raison de chaque entrée ; tout le
reste est refusé (S11). Raison : une liste noire s'épuise, une liste blanche se relit.

- `[[admis]]` : une entrée par module et par usage : `module`, `noms` importables (et seuls
  attributs lisibles si `module_admis = true`), `cibles` (`app`, `tests`, `donnees`,
  `migrations`), `dossiers` facultatifs (ex. `socle.app.creer_app` dans `app/principal.py`
  seulement), `tampon` (noms dont le premier argument doit être un `BytesIO`/`StringIO`, jamais
  un chemin de fichier ; leurs mots-clés admis sont listés dans socle_check, tout autre est
  refusé), `raison`. Noms publics du socle : `Routeur` (pages), `creer_app` (principal), `Role`,
  `roles` (acces), `Interdit`, `Moi`, `NonConnecte`, `Personne`, `exiger`, `Rendu`, `Vue`,
  `ModeleCommun`, `ModeleProprietaire` (modèles), `Depot`, `Page`, `TropDeLignes` (app et
  tests), `Formulaire` (formulaires),
  `Introuvable`, `variable`, `Reponse`, `envoyer`, `obtenir` (`socle.http`, dans
  `app/services/` seulement) ; `socle.fichiers` : `Fichier`, `MIO`, `TAILLE_FICHIER_MAX`,
  `TELECHARGEMENT_MAX`, `TYPES_JUSTIFICATIF`, `TYPE_PDF`, `TYPE_PNG`, `TYPE_JPEG`, `TYPE_CSV`, `TYPE_EXCEL` (app,
  tests, données fictives), `colonne_fichier` (`app/modeles/`), `lire_envoi` (`app/pages/`). Ni `random` (ruff S311),
  ni `string.Template` ou `Formatter` (lisent des noms depuis un texte), ni `Paragraph` de
  reportlab (balisage qui lit un fichier), ni `asdict` ou `astuple`.
- `[[heritage]]` : classes du socle dont le métier hérite (`Depot` dans `app/depots/`, les deux
  modèles dans `app/modeles/`, `Formulaire` dans `app/formulaires/`), avec les noms figés qu'une
  sous-classe ne redéfinit pas (pour `Depot` : `__init__`, `requete`, `requete_a_moi`, `lister`,
  `paginer`, `exporter`, `obtenir`, `obtenir_pour_modifier`, `fichier`, `a_un_fichier`,
  `compter`, `somme`, `agreger`, `ajouter`, `supprimer`, `peut_modifier`). Toute autre classe du socle ne s'hérite pas ; une classe qui en
  hérite n'a pour autres bases que des classes qui en suivent les règles (pas de mélange).
- `[dunders]` : noms `__x__` lus, définis ou posés admis.
- `[etat]` (S12), en **noms qualifiés** (`dataclasses.field`, `builtins.str`, `socle.app.Routeur`),
  comparés au nom que les imports du module donnent à l'appel : `appels`, seuls appels admis pour
  une valeur de module ou de classe, une valeur par défaut ou un argument de décorateur (résultat
  immuable ou objet de déclaration attendu : routeur, rôles, colonnes et leurs types, champs) ;
  `decorateurs_nus` et `decorateurs_appeles`, seuls décorateurs admis, écrits sans ou avec
  appel. Un nom non qualifié dans `[etat]` est une erreur de la liste (code 2) ; un test du dépôt
  vérifie que chaque entrée s'importe dans `app/`.

**Évolution** : un besoin hors liste ne se contourne pas. Claude l'explique et le note
(`make demande-dev sujet="…"`, skill `hors-cadre`) ; un dev vérifie que le nom ne donne accès ni
au système (fichiers, environnement, processus, réseau), ni à la requête brute, ni à l'intérieur
du socle, ajoute l'entrée avec sa raison, un test dans `tests/test_socle_check.py` et, si la
règle change, un piège ; puis publie une version (§10). Un paquet métier nouveau passe aussi par
`dependances.toml` ([metier], et ses dépendances dans [transitifs]). Les autres listes blanches
(`[etat]`, arguments dépliés, mots-clés de fichier, réductions admises, appels des gabarits,
début des SQL de migration, mots-clés de route, fonctions SQL admises) évoluent de même : un
refus en trop donne d'abord la forme admise ; s'il bloque un vrai besoin, un dev élargit la liste
avec un test et, au besoin, un piège. Un refus nouveau vient avec sa ligne dans
`python/.claude/rules/` (la forme admise, pour Claude). Deux tests du dépôt tiennent les règles
alignées : l'un relit plusieurs listes de socle_check (méthodes et filtres des gabarits,
mots-clés de route, réductions, formes de `*`) et les phrases des formes admises, et exige
chacune dans la règle concernée ; l'autre (`tests/test_hooks.FormesDesConsignes`) pose dans un
témoin assemblé chaque bloc Python de `CLAUDE.md`, des règles et des skills (première ligne :
`# <fichier de l'app>`) et lui fait passer socle_check, puis, avec les variables des essais
optionnels, `ruff format`, mypy strict et pytest en deux processus ; la liste des fonctions SQL
des règles y est comparée à `FONCTIONS_ADMISES`. Une forme citée en ligne (hors bloc) n'est liée
que par le test textuel (§13). Les appels admis dans un gabarit vivent à deux endroits, à garder
alignés : le bac à sable (`socle/vues.py`) et S16 (`outillage/socle_check/regles_gabarits.py`) ;
de même `FONCTIONS_ADMISES`, dans `socle/portee.py` et dans socle_check (S14), comparées par un
test.

## 8. Contrôles : lancés par le deployer

Une app n'a aucun workflow GitHub, et aucune organisation ni règle GitHub n'est supposée : les
dépôts d'app restent sur le compte qui les héberge. Les contrôles tournent dans les workflows du
dépôt deployer (machines de GitHub, gratuites pour un dépôt public), avec le socle de ce dépôt
(dossier `socle/`), sur une copie du commit de l'app. Rien dans le dépôt de l'app ne choisit ce
qui tourne ni avec quelle configuration (docs/prerequis-plateforme.md).

### 8.1 Quand

- Avant la fusion, sur chaque branche `pret/<sujet>` d'une app du socle (« socle / contrôles »),
  fusionnée avec la branche principale chez le deployer seulement. Vert : le deployer fusionne.
  Rouge ou conflit : il écrit un rapport (§8.4) sur `controles/<sujet>` et retire `pret/<sujet>`,
  dans un seul envoi. Le Claude de l'app le lit, corrige et repousse (skill `mettre-en-ligne`).
  Avant ces contrôles, un socle plus ancien que celui du deployer, et intact dans l'app (S03 contre
  son propre manifeste), est mis à jour par `poser_socle.py --mise-a-jour`, dans un commit ajouté à
  `pret/<sujet>` ; le passage suivant le contrôle.
- Sur le commit fusionné, avant de construire et de lancer l'app : la fusion déclenche la mise
  en ligne, que ces contrôles peuvent encore arrêter (rien ne change en ligne). L'issue, bonne ou
  mauvaise, est sur `controles/_mise-en-ligne` : le Claude de l'app l'attend, et corrige jusqu'à ce que
  l'app soit en ligne. La personne qui gère l'app est prévenue.
- Une app qui n'est pas du socle (§4) garde son chemin actuel, sans ces contrôles.

### 8.2 Quoi : la porte, puis `outillage/controler.sh`

D'abord la porte, sans réseau ni docker :
`python3 -I -B <socle>/outillage/cadrage.py --socle <socle> --app <copie> --porte --deploy`.
En plus du cadrage (ci-dessous), `--porte` compare la zone socle de l'app à celle que pose
`<socle>` (S03 de `socle_check manifeste`, référentiel produit par `scripts/referentiel.py` du
même socle, lancés en `python -I` depuis un dossier vide, sans exécuter l'app) ; socle invalide
ou sortie illisible : code 2, jamais un vert.

Puis `outillage/controler.sh <etape> <socle> <copie>`, source unique des contrôles (la CI du
socle et un dev la lancent de même), pour chaque étape dans l'ordre ; toutes doivent finir en
code 0. Variables :
`SOCLE_DEPOT` (dépôt de l'app, `deploy.json["nom"]` doit valoir son nom), `SOCLE_FORMAT`
(`texte` pour le deployer), `SOCLE_TRAVAIL` (outils gardés d'un lancement à l'autre),
`SOCLE_RESUME` (résumé Markdown des échecs, §8.4). Étapes :

1. `cadrage` : `outillage/cadrage.py` lit `.squelette/stack.toml` et `.squelette/version` ; sorties
   `stack`, `version`. Codes : C01 stack illisible (trop imbriqué compris : un constat, jamais
   une trace `RecursionError`) ; C02 version mal formée (X.Y.Z sans zéro de tête), antérieure à
   `VERSION_MINIMALE` (retirée) ou différente du socle qui contrôle ; C03 pas de
   code de départ (`.squelette/` absent) ou, à la porte, stack qui n'est ni celle des réponses de
   `docs/cadrage.toml`, ni celle déjà en ligne (`--en-ligne`, §9) ; C04 (avec `--deploy`, aux
   étapes `tests` et `execution` et à la porte) `deploy.json` illisible (trop imbriqué compris), nom invalide, ou variable dont le nom sort du
   motif, est réservé, commence par un préfixe réservé ou contient une sous-chaîne réservée, jugé
   contre la source unique du socle (§4) ; C05 `.github/workflows/` présent (une app ne lance aucun
   workflow). Une `VERSION` du socle non canonique, ou une source des variables absente, mal
   formée ou d'une version autre que 1, est une erreur interne (code 2).
2. `statique` : référentiel (`scripts/referentiel.py`) ; gitleaks (binaire vérifié par sha256,
   `--config` du socle, `--ignore-gitleaks-allow`, répertoire et historique) ; `socle_check
   verifier` (s'il échoue, les outils suivants ne sont pas lancés) ; pour python, outils installés
   depuis `outillage/requirements-outils.txt`, puis `uv lock --check --no-build --no-config`,
   `ruff check`, `ruff format --check`, `lint-imports`, `djlint --lint`. Ces outils lisent le code
   de l'app sans l'exécuter ni l'importer : lint-imports tourne en `python -I` depuis un dossier
   vide, l'app ajoutée en fin de `sys.path` (aucun `sitecustomize.py` ni module de l'app ne
   masque ceux des outils) ; djlint lit une copie des seuls `.html` de `app/templates`, avec la
   configuration du socle et une liste de règles vide (aucune règle Python de l'app). Raison :
   l'hôte des contrôles n'exécute jamais de code de l'app.
3. `tests` (python) : image cible `tests` du Dockerfile du socle (installée depuis `uv.lock`),
   puis, chacun dans un conteneur `--network none`, `--read-only`, `/tmp` en tmpfs, utilisateur
   10001, sans capacité, configurations du socle montées en lecture seule et
   `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` (aucun greffon pytest chargé d'office) :
   - `mypy --config-file <socle>/configs/mypy.ini app socle tests` : dans le conteneur, contre
     les dépendances du verrou ; l'hôte ne lance jamais un interpréteur construit depuis `uv.lock` ;
   - pytest des **tests imposés** (`tests/socle` seul) et pytest des **tests métier**
     (`--ignore=tests/socle`) : deux processus, chacun avec sa couverture et son rapport JUnit.
     Raison : un test métier ne doit rien pouvoir changer au processus qui juge les tests imposés ;
   - `outillage/junit.py` sur chaque rapport : J01 rapport inutilisable, J02 aucun test, J03 échec,
     J04 erreur, J05 test sauté ou xfail ; J06 test imposé absent (chaque fonction `test_*` de
     `tests/socle` **lue dans le socle**, pas dans l'app) ; J07 cas étranger dans le rapport (un
     test métier dans celui des tests imposés, ou l'inverse). Le rapport est lu comme une donnée
     non fiable (taille bornée, ni DOCTYPE ni entités). pytest 9.2 raccourcit l'attribut
     `message` d'un échec (« [+N more lines…] ») : le message est relu dans les lignes « E » du
     texte de l'élément, sinon l'attribut sans la note ;
   - couverture **combinée** des deux processus par un troisième conteneur, qui lit leurs données
     en lecture seule ; `[report]` annule les exclusions par défaut de coverage (aucun commentaire
     de l'app ne retire une ligne du compte) ; puis `socle_check couverture` (S25) ;
   - migrations : base vide → `alembic upgrade head`, puis `alembic check`, sous la barrière
     d'exécution des migrations (§5.9) : une instruction refusée fait échouer l'étape avec
     « Migration refusée par la barrière du socle : … ».
4. `execution` (python) : `docker build` de l'image finale (qui porte
   `.squelette/variables_reservees.toml`, §4) ; `outillage/lancer_conteneur.sh` la
   lance comme la plateforme (lecture seule, tmpfs, `--cap-drop ALL`, `no-new-privileges`, 512 Mo
   sans swap, 1 CPU, `--pids-limit 256`, réseau interne, `APP_URL=https://<nom>.exemple.invalid`,
   variables déclarées à une valeur factice) ; `outillage/boite_noire.py` : B01 `/healthz` en
   30 s ; B02 sans identité 401 ; B03 identité forgée 401 ; B04 admin 200 ; B05 CSP exacte ; B06
   autres en-têtes du §5.6 ; B07 aucun Set-Cookie ; B08 aucun Access-Control-* ; B09 `/docs`,
   `/redoc`, `/openapi.json` ≠ 200 ; B10 et B11 écriture d'une autre origine 403 ; B12 mémoire au
   repos ≤ 40 % ; B13 redémarrage puis `/healthz` en 30 s.

### 8.3 Outils de CI (`outillage/`)

`requirements-outils.txt` : ruff, import-linter, djlint, uv, épinglés en `==`, installés par
`installer_outils.sh` dans un environnement à part. Ni mypy ni pydantic : mypy tourne dans le
conteneur de tests (§8.2). Les hachages (`--require-hashes`) sont à générer par un dev
(`uv pip compile --generate-hashes`) : tant qu'ils manquent, la CI l'annonce en avertissement.

### 8.4 Ce que la personne et Claude lisent

- Porte : une ligne par constat, `chemin:ligne: CODE [niveau] message — Pour la personne :
  phrase` (ou `--format json` : `constats[]` avec `code`, `niveau`, `chemin`, `ligne`,
  `message`, `phrase`).
- Étapes : avec `SOCLE_RESUME=<fichier>` (hors de l'app et du socle), chaque contrôle en échec
  ajoute une section Markdown (« ### Étape <étape> : <contrôle> », puis la fin de sa sortie dans
  un bloc de code). La sortie de l'app y est une donnée (`outillage/resume.py`) : séquences ANSI
  et caractères de contrôle ou d'inversion retirés, lignes et longueur bornées, la fin gardée,
  clôture du bloc plus longue que toute suite d'accents graves du texte (le texte ne peut ni
  fermer le bloc, ni faire un lien, ni mentionner quelqu'un). Fichier vide : tout est vert. Le
  deployer le met tel quel dans son rapport, dans le dépôt privé ; le Claude de l'app le lit par
  `git show origin/controles/<sujet>:rapport.md`.

### 8.5 CI du socle : `.github/workflows/ci-socle.yml`

Gardée pour référence : dans le dépôt deployer, le socle vit sous `socle/`, et GitHub ne lit que
les workflows de la racine. Aucune action ni aucun workflow distant, aucune organisation.

Dans le dépôt deployer, `.github/workflows/socle-ci.yml` a les mêmes jobs ; seul `temoin` y passe par
`controler_socle.sh`.

- `unitaires` (30 min au plus) : `python3 -m unittest discover -s tests`, puis les essais
  optionnels : `installer_outils.sh` (uv et ruff épinglés), `essayer_pieges.py
  --preparer-temoin`, `uv sync --locked` des paquets épinglés du témoin ; avec
  `SOCLE_PYTHON_ESSAIS` et `SOCLE_RUFF` exportés, `tests.test_ci`, `tests.test_hooks`,
  `tests.test_migrations` et `tests.test_scripts` sont relancés (mypy, pytest et `ruff format`
  des blocs des règles, flux complet de `make page`, alembic et pytest réels contre la barrière
  des migrations), et l'essai de la règle qui suit FastAPI tourne avec le fastapi épinglé.
  `tests/test_ci.py` vérifie que chaque module qui lit ces variables est relancé ici. Seuls les
  pièges et mutants en `--local` n'y sont pas : le job `pieges` les fait en mode complet.
  Le verdict du banc des pièges (code de sortie d'`essayer_pieges.py`) y est aussi essayé, sans
  ces variables : déroulement simulé, et un `--statique` réel sur un ATTENDU faussé.
- `temoin` (60 min au plus, un job par technique) : refuse une `VERSION` non canonique (X.Y.Z sans
  zéro de tête, motif de `cadrage.py`), puis `assembler.py --exiger-verrou`, la porte (`cadrage.py
  --porte --deploy`) et `controler.sh` cadrage, statique, tests et execution sur le socle du commit
  : le témoin est contrôlé comme le deployer contrôle une app.
- `pieges` : matrice de 8 tranches parallèles (`essayer_pieges.py --tranche i/8`), 60 min au
  plus chacune, en mode complet (pièges et mutants avec leur contrôle, docker). Les pièges et
  mutants sont répartis selon un budget de durée estimé pour chacun (`BUDGET_*` du script) ; le
  témoin est essayé dans chaque tranche. Un mutant, et un piège qui ne nomme que des tests, ne
  relancent que pytest sur leurs tests nommés, dans l'image de tests du témoin construite une
  fois. `tests/test_ci.py` exige que le délai du job couvre le budget fixe plus la tranche la
  plus chargée (près de 54 min estimées en v0.1) : un ajout qui le dépasserait demande une
  tranche de plus. L'inventaire (tests imposés, gardes, asserts) est vérifié par les tests du
  dépôt (`unitaires`). Ces durées sont des estimations, jamais mesurées sur GitHub (§13.5).
- `pieges-nextjs` (20 min au plus) : les trois essais de `pieges/nextjs/` (§14), sans réseau, dans
  l'image de tests du témoin Next.js.
- `verdict` : exige les quatre autres jobs en succès.

### 8.6 Ce qui a été retiré, et pourquoi

Le workflow réutilisable, la porte d'organisation, l'action `outils`, l'appelant de chaque app et
dependabot supposaient une organisation GitHub et ses règles (offre Team), et des workflows qui
tournent dans le dépôt de l'app, où une branche peut les remplacer. Le deployer, qui lance lui-même
les contrôles avec son socle, ferme ce trou sans eux. Dependabot est retiré : ses PR n'auraient
personne pour les fusionner (les paquets suivent le socle, S24) ; voir §13.5. Une app posée avec
un ancien socle perd ces fichiers à sa mise à jour (`poser_socle.py --mise-a-jour` retire les
fichiers de zone socle absents du nouveau plan) ; d'ici là, C05 la refuse.

## 9. Du besoin au code de départ (amorce/, scripts/choisir.py)

« Nouveau projet » crée le dépôt avec un seul commit, copie de `amorce/` au nom de l'app :

```
CLAUDE.md                marche à suivre, du besoin au code de départ
docs/besoin.md           gabarit : à quoi sert l'app, pour qui, données, rôles, écrans
docs/cadrage.toml        réponses aux 5 questions (format ci-dessous)
```

Ni code, ni technique, ni garde. Claude part des réponses au formulaire, demande ce qui manque, remplit
`docs/`, fait valider son résumé, puis lance la commande de `CLAUDE.md` : elle copie le dépôt public
deployer dans un dossier temporaire et y lance `scripts/choisir.py` (§10). Le code de départ apporte
son propre `CLAUDE.md` et sa garde ; une nouvelle session les charge.

`docs/cadrage.toml` :
```toml
[questions.calcul]      # 1. Calcul au-delà de totaux, moyennes, pourcentages ?
reponse = "a-poser"     # "oui" | "non" | "doute" | "a-poser"
mots = ""               # les mots de la personne
[questions.fichiers]    # 2. Au quotidien, fichiers à importer ou documents à produire ?
[questions.automatique] # 3. Une action sans clic (rappel, envoi planifié) ?
[questions.liens]       # 4. Lien avec un autre logiciel, une machine, l'annuaire ?
[questions.volume]      # 5. Plus de ~100 000 fiches par an ou 30 saisies simultanées ?
```

Règle : Python dès un « oui » ou un doute ; Next.js si les 5 réponses sont « non ». `STACKS` de
`scripts/poser_socle.py` est la liste des techniques que le socle sait poser.

Un tableau existant (Excel, CSV) repris une seule fois, au départ, ne compte pas dans `fichiers` :
presque toutes les apps partent d'un Excel, et cela ne doit pas décider de la technique. L'app a un écran
pour cela, réservé à qui a le droit, et la personne s'en sert elle-même une fois l'app en ligne : en
Python, l'envoi du fichier (`rules/pages.md`, `importer`) ; en Next.js, un écran où elle colle ses lignes
copiées depuis Excel. « Charger une base » (tableau de bord) ne sert qu'à qui a déjà un fichier de base de
cette app.

La porte refait ce choix (C03, §8.2) : une technique que les réponses ne donnent pas est refusée. Pour
elle, une réponse ou un fichier absent compte comme un doute. Une app en ligne garde sa technique, même si
ses réponses changent : la porte compare alors à celle du commit publié. Changer avant la première
mise en ligne : dossier neuf, `docs/` repris de l'ancienne branche, puis la même commande (`relier.txt`,
étape 4).

## 10. Témoin, pièges, scripts

Scripts du dépôt : bibliothèque standard de Python 3.13 seulement (plus socle_check).

- `scripts/choisir.py --app DIR --nom NOM [--sans-outils]` : choisit la stack d'après
  `docs/cadrage.toml` (§9), vérifie que les 5 réponses et les outils de cette stack sont là (`OUTILS`),
  la pose, et rend la phrase à dire à la personne. Code 1 : rien n'est posé, et le message dit quoi
  régler. `--sans-outils` : pose même s'il manque un outil.
- `scripts/referentiel.py --stack STACK --sortie DIR` : copie `structure.toml`,
  `seuils.toml`, `stack.toml`, `outillage/configs/`, `variables_reservees.toml` (copie exacte de
  `commun/.squelette/variables_reservees.toml`, relue et validée : un
  fichier mal formé est une erreur à la production, pas en CI) et écrit `manifeste.json`
  (`{"version", "stack", "fichiers": {chemin: sha256}}`), calculé sur une pose réelle dans un
  dossier temporaire : ce que la CI attend est exactement ce que la pose écrit.
- `scripts/poser_socle.py --stack STACK --app DIR --nom NOM [--mise-a-jour]` : copie la
  zone socle, `.squelette/outils/` (socle_check + configs), le manifeste et la version ; pose les
  fichiers métier initiaux s'ils manquent (`nom` dans `deploy.json` et `pyproject.toml` créés), à la
  première pose seulement : un exemple retiré depuis ne revient pas.
  Une app dont la zone socle diffère n'est remplacée qu'avec `--mise-a-jour`, qui réécrit aussi
  les seules épingles du socle dans `pyproject.toml` (`requires-python`, `[socle]`, groupe
  `tests`). Un paquet que l'ancien socle imposait (`[socle]`, lu dans la copie
  `.squelette/outils/configs/`) et que le nouveau n'admet plus dans `dependencies` (ni `[socle]`
  ni `[metier]`) en est retiré ; passé dans `[tests]`, il rejoint le groupe `tests`. Un paquet
  métier n'est jamais retiré. **Reprenable** : `pyproject.toml` est écrit avant la copie de
  `dependances.toml` qui dit quoi retirer, chaque fichier est écrit d'un coup (temporaire puis
  renommage) et chaque chemin à écrire ou à retirer est vérifié (lien symbolique, dossier) avant
  la première écriture ; relancée après une interruption, la pose termine le travail. La
  `VERSION` du socle doit être canonique. Fichiers vus : ceux que git verrait
  (`git -c core.fsmonitor=false -c core.hooksPath=/dev/null ls-files`, sans les variables `GIT_*`) ;
  un fichier local ignoré (`.claude/settings.local.json`) n'est ni comparé, ni retiré, ni compté.
  Pose `uv.lock` au nom de l'app s'il manque ; ne l'écrase jamais, et signale celui qui ne suit
  plus `pyproject.toml` (« make verrou »). Refuse un
  dossier qui n'a pas l'air d'une app, et celui où une autre stack est posée. Première pose : garde
  `docs/`, remplace le `CLAUDE.md` du recueil du besoin.
- `scripts/assembler.py --sortie DIR --nom NOM [--surcouche DIR ...] [--exiger-verrou]` :
  `poser_socle` python puis surcouches dans l'ordre (un fichier `A_SUPPRIMER` liste des chemins à
  retirer ; `A_SUPPRIMER` et `ATTENDU` ne sont jamais copiés). `--exiger-verrou` refuse (code 1)
  une app sans `uv.lock` à jour, avant toute étape uv ou docker.
- `temoins/python/` : surcouche métier complète et réaliste. Rôles `valideur` et `compta`
  (« Voit et exporte les demandes de toutes les personnes, sans les valider »). Ressource
  `demandes` (`ModeleProprietaire` : titre, description, montant, statut ; dépôt avec
  `voir_tout = ("valideur", "compta")`) : modèle, formulaire, dépôt, service, pages (liste
  paginée et filtrée par statut, `statut: Annotated[Statut | None, Query()]`, dont la
  pagination garde le filtre par `parametres=` ; fiche ; nouvelle ; valider réservée au
  valideur ; synthèse `/demandes/synthese` ; bilan `/demandes/bilan` par mois et par budget,
  `agreger` groupé par `func.strftime` et par la relation jointe `Demande.budget` ; export CSV
  `/demandes/export`, `exiger("valideur", "compta")`, toutes les lignes par `self.exporter`,
  cellules qui commencent comme une formule précédées d'une apostrophe), gabarits (pages,
  composants, fragments htmx), CSS, tests de pages et de services. Le refus d'un service est
  une `@dataclass Refus` définie dans `app/services/demandes.py`. Justificatif d'une demande
  (`justificatif: Mapped[Fichier | None] = colonne_fichier()`, `justificatif_libelle`) : pages
  `/justificatifs/{ident}`, GET qui le télécharge (`self.fichier`, `vue.telecharger`) et POST
  qui le joint (un `Formulaire` du libellé et un fichier facultatif dans la même route,
  `UploadFile | None … = None`, reçus par la dépendance `envoi_du_justificatif`, puis
  `lire_envoi` ; sans fichier, le libellé change seul). Ressource `budgets` (`ModeleCommun` :
  libellé, plafond `max_digits=8` et contrainte CHECK nommée `plafond_positif` ; dépôt avec
  `ecrire_commun = "valideur"`, fiche par `obtenir(ident, charger=(Budget.demandes,))`, bilan
  `/budgets/bilan` par `agreger` avec une jointure sur `Budget.demandes`) et relation
  `Budget.demandes` / `Demande.budget` (clé étrangère indexée) : liste, fiche, création et
  rattachement réservés au valideur (`FormRattachement(demande: Annotated[int,
  Field(ge=1)])`). Ainsi les tests imposés des objets communs, des liens, des fichiers, des
  rôles multiples et des volumes ne tournent pas à vide sur le témoin. `generer.py` (3 budgets,
  3 demandes sur 4 rattachées, justificatifs au contenu propre à chaque ligne), migration
  `0001_demandes.py` (les deux tables), `acces.py`, `deploy.json` (nom `temoin`), README. Passe
  socle_check sans constat et toute la CI. Son `uv.lock` est celui de `python/`, au nom près.
- `pieges/python/<nnn-nom>/` : surcouche sur le témoin + fichier `ATTENDU`, une ligne par attente :
  - un code S.. de socle_check verifier (il doit le relever en bloquant) ;
  - `S25` : code de l'étape tests, relevé par `socle_check couverture` sur la couverture combinée
    des deux processus pytest (jamais lu dans la sortie de `controler.sh`, que l'app peut écrire) ;
  - `tests <fichier>::<test> <motif>` : ce test doit échouer **par un assert** pendant qu'il
    tourne, et le message de l'échec doit contenir `<motif>`. Ne suffisent pas : un autre test
    qui échoue, une erreur avant le test, une exception qui traverse le test (vidé de ses
    assert, il échouerait encore), un assert qui dit autre chose ;
  - `tests-erreur <fichier>::<test> <motif>` : le test doit finir en erreur avant de tourner, avec
    `<motif>` dans le message (ex. `RuntimeError: route sans identité : /aide`) ; le piège prouve
    alors une garde du socle. Une autre erreur (piège cassé, API changée) ne compte pas ;
  - `migrations <motif>` : le contrôle des migrations de l'étape tests (`alembic upgrade head`
    sous la barrière, §5.9) doit échouer avec `<motif>` dans sa sortie (« Migration refusée par
    la barrière du socle : … ») ;
  - un code B.. (boîte noire).

  Le motif est obligatoire et **désigne un assert** : lu dans la source du test nommé, il reprend
  au moins 10 caractères du texte fixe du message de cet assert (une valeur `{…}` ne compte pas),
  et d'aucun autre assert du même test. « … » entouré d'espaces vaut n'importe quel texte : les
  morceaux doivent apparaître dans l'ordre, et les 10 caractères comptent dans un seul morceau.
  Un assert qui recense toute erreur d'une page (`ASSERTS_DE_TOUTE_ERREUR` : « Pages GET en
  erreur ou qui écrivent », « Saisies impossibles ou en erreur ») ne désigne pas un défaut : le
  motif va alors jusqu'au refus du socle, dont il cite au moins 20 caractères (« … -> 500
  (RequeteRefusee: requête refusée : … ») ; un piège cassé pour une autre raison (une
  `AttributeError`) n'est donc pas « détecté ». Pour `tests-erreur`, il reprend au moins 10
  caractères du texte fixe d'un message levé par le socle, sans compter le type d'exception
  (`RuntimeError: refus` ne désigne rien). Un motif générique (`AssertionError`, `GET`, le nom
  d'un modèle) est refusé (`MotifRefuse`) : le piège est alors NON DÉTECTÉ, sans être lancé, comme
  si le test avait été vidé ou renommé. Le message du test imposé doit donc rester stable
  (changé, la CI du socle devient rouge jusqu'au réalignement de l'`ATTENDU`). Un piège
  d'exécution (sans code S.. statique) ne doit rien déclencher dans socle_check ; un **piège en
  profondeur** (codes S.. et lignes d'exécution) exige les deux couches. 108 pièges en v0.1,
  dont 8 en profondeur. `0nn` (88 pièges) : pièges statiques, au moins un par règle, dont une
  migration qui recopie des lignes privées vers une table commune (086, en profondeur : S11 et
  barrière des migrations), un état partagé par un `cast` vers un `Protocol` (087, S12), une
  opération d'alembic placée en argument d'une création (088, S11), un type évalué par un
  alias de module (089, S11 : pydantic évaluait le texte d'un alias), un nom de `socle.http`
  repris d'un service par une page (090, S11), une mémoire entre requêtes par le validateur
  d'un champ (091, S12) et un tableau de l'entreprise recopié dans un service (092, S29). `1nn`
  (20 pièges, dont 7 en profondeur) : écriture pendant un GET avalée par la page (101), N+1
  (102), objet d'autrui recopié dans un journal commun (103, aussi vu par `test_saisies`), routeur nu (104, en profondeur : S12 et
  démarrage refusé), Set-Cookie à l'exécution (105), service sans test (106, S25 par fichier :
  le service est de taille normale, et le constat ne dépend plus du taux global), projet commun
  qui recopie le titre d'une tâche privée (107), relation par la table d'une personne (108, en
  profondeur : S14 et `test_portee`), rôle exigé mais non déclaré (109, démarrage refusé),
  journal commun écrit à la décision d'un valideur (110, refus au flush vu par `test_saisies`),
  portée remplacée par `.params()` (111, en profondeur : S14 et parcours des pages GET), route
  `PUT` (112, en profondeur : S12 et démarrage refusé), rôle donné à tout un domaine
  (`personnes=("@temoin.test",)`, 113, en profondeur : S19 et refus au démarrage), deux dépôts en
  désaccord sur un modèle (114), `recharger_base` dans `deploy.json` (115, en profondeur : S22
  et refus au démarrage), `proprietaire` avec une valeur par défaut dans une migration (116,
  barrière des migrations), synthèse calculée par `len(depot.lister())` (117, `TropDeLignes`
  vu par `test_volumes`), valeur par défaut calculée en Python qui atteint la connexion dans une
  migration (118, en profondeur : S11 et barrière des migrations), justificatif d'une demande
  recopié dans un budget (119, refus au flush vu par `test_saisies`), relevé PDF des demandes
  rattachées gardé par le budget (120, fichier calculé refusé au flush, vu par `test_saisies`).
- `pieges/python/INVENTAIRE.toml`, trois grains, chacun exact dans les deux sens et vérifié par
  les tests du dépôt :
  - **tests** : pour chaque fonction `test_*` de `python/tests/socle` (100 en v0.1), les mutants
    et les pièges qui la font échouer par un assert, ou une exemption écrite (au moins 60
    caractères, pour un test qu'aucun défaut du socle ne peut faire échouer : 4 en v0.1). Un
    test imposé ajouté, renommé ou retiré sans mise à jour, un mutant ou un piège qui
    nomme le test sans y figurer (ou l'inverse), une exemption pour un test couvert sont
    refusés ;
  - **`[gardes]`** : chaque garde du socle (fonction ou méthode de `python/socle` qui lève un
    refus qu'elle crée, qu'elle rende une valeur ou non) et chaque **décideur** (fonction qu'une garde appelle, directement ou
    par un autre décideur, et qui rend la décision : un booléen, un refus en texte, une liste
    de défauts, ou rien sans lever quand elle relaie), relevés dans l'AST (184 en v0.1 : 115
    gardes, 69 décideurs), a les mutants qui la visent, les pièges dont un motif cite 20
    caractères de l'un de ses refus, ou une exemption écrite (72 n'ont qu'une exemption,
    §13.5). Les décisions de la barrière des migrations sont prouvées à part, par les mutants
    de `tests/test_migrations.py` (§5.9) ; seule `lever_si_refusee` y a son entrée. Une garde
    ou un décideur ajouté au socle sans entrée est refusé ;
  - **`[asserts]`** : chaque assert d'un test imposé, étiqueté par le plus long texte fixe de son
    message, est désigné par le motif d'un mutant ou d'un piège, ou rangé dans une catégorie
    dont la raison est écrite (préconditions, refus en trop, facettes, filets, doublent le
    démarrage, routage de Starlette, aides des tests, gabarits du socle). 74 asserts sur 185
    sont rangés ainsi en v0.1.
- `scripts/essayer_pieges.py` : le témoin doit être propre, puis chaque piège échoue pour la raison
  de son `ATTENDU`, puis chaque **mutant** est tué. Un mutant change le socle posé dans le
  témoin, parfois avec un piège : il retire une garde **dans le socle** (CSRF, rôles, identité,
  portée, recopies, valeurs imposées, fonctions SQL, bac à sable, méthodes remplacées, en-têtes,
  gel des déclarations, variables réservées…), jamais dans le test, ou prive une aide de
  `tests/socle` de son objet (fiches jamais reconnues, parcours vide…). 161 mutants en v0.1,
  liste `MUTANTS` ; les contrôles des valeurs imposées ont les leurs (l'entrée, puis
  l'exécution, chacune retirée avec le contrôle du résultat). Trois formes : `Mutation` (corps
  d'une fonction remplacé), `Substitution` (texte exact remplacé une seule fois dans une
  fonction ou une classe) et `Heritage` (bases d'une classe remplacées). Chaque mutant porte
  ses attendus, « `<identifiant> <motif>` » : les tests imposés qu'il nomme doivent échouer
  **par un assert** qui contient le motif (même règle que les pièges, sans l'unicité : les
  asserts d'une boucle ont le même message). Une mutation
  qui ne s'applique plus est un échec explicite. **Contrôle du mutant** : quand un mutant pose
  des surcouches, la même app est d'abord essayée sans la mutation ; chaque test nommé doit y
  avoir l'issue du socle réel (passer, ou celle que l'`ATTENDU` de la surcouche donne), sinon le
  mutant est NON TUÉ (« la garde du socle réel ne tient pas sur cette app »). Sans surcouche,
  l'app sans mutation est le témoin, essayé avant tout. Raison : un test imposé vide ou aveugle
  laisserait passer le défaut qu'il est censé voir, et une garde cassée dans le socle réel
  passerait inaperçue si elle n'était exercée que par un piège. Modes : complet (docker, défaut) ;
  `--statique` (socle_check seulement, sans mutant) ; `--local --python PY` (les deux processus
  pytest sur l'hôte, sans docker, avec un interpréteur qui a les dépendances de l'app ; pour le
  témoin et les pièges S25, sous coverage avec la configuration lue dans `controler.sh`, puis
  couverture combinée et `socle_check couverture` ; codes B.. non essayés ; réservé au socle et à
  ses pièges ; le contrôle des migrations y tourne aussi, sous la barrière) ; `--piege NOM`,
  `--mutants`, `--mutant NOM` pour restreindre ; `--tranche I/N` pour la I-ème de N parts,
  réparties par budget de durée (job `pieges`, §8.5). En mode complet, un mutant, et un piège
  qui ne nomme que des tests, ne relancent que pytest sur ces tests, dans l'image de tests du
  témoin construite une fois ; l'étape tests complète reprend si l'app n'a pas le même
  `pyproject.toml` et le même `uv.lock` que le témoin. `--balayer-exemptions` (avec `--local`,
  outil d'entretien lancé à la main) neutralise tour à tour chaque garde ou décideur exempté et
  liste les tests imposés qui le voient : son exemption est alors à remplacer par un mutant.
  `--preparer-temoin DIR` (témoin et son verrou, pour la CI). Les deux processus pytest tournent
  avec `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, comme en CI. Code 1 si le témoin est en défaut, si un
  piège passe ou si un mutant survit.
- `scripts/publier.py --version X.Y.Z [--date AAAA-MM-JJ]` : écrit `VERSION`, la constante de
  socle_check, et date la section « Non publié » du CHANGELOG. La version demandée et `VERSION`
  suivent le motif de `cadrage.py` : X.Y.Z, sans zéro de tête ni espace (`00.3.0` est refusée
  ici plutôt qu'au contrôle de chaque app). Aucune référence à une organisation ni à un
  workflow : le deployer contrôle avec le socle de son dépôt, et y met chaque app posée au prochain
  envoi de son Claude (§8.1 ; le cadrage n'admet que la version du socle qui contrôle).
  Rejouable : relancé avec la même version après une publication complète ou interrompue, il
  termine ce qui manque (« déjà préparée »). Une version déjà datée n'accepte plus de
  changement : il faut une version postérieure. Refuse tant que `temoins/python/uv.lock` manque
  ou ne suit pas son `pyproject.toml`. Ne crée jamais de tag.
- `python/scripts/nouvelle_page.py <r> [--classe Nom | --modele Nom | --sans-table 1]` (zone
  socle de l'app, `make page nom=<r> [classe=<Nom> | modele=<Classe> | sans_table=1]`) : trois
  sortes de page, sur le modèle du témoin, à 70 % des seuils. Page complète (défaut ; `classe=`
  nomme la table) : modèle, formulaire, dépôt, service, pages (liste paginée, ajout, fiche),
  gabarits, composant, CSS, tests. Page sur une table qui existe (`modele=`) : service, pages
  (liste paginée, fiche), gabarits et tests, sur le dépôt déjà écrit, avec la feuille de style
  de la table (une feuille propre si elle n'en a pas) ; ni composant, ni modèle, ni migration,
  ni données fictives. Si le dépôt d'un `ModeleProprietaire` a un `voir_tout`, la page lit tout
  pour ces rôles : « Reste à faire » et la docstring du service le disent, et un test de
  périmètre par rôle (un second porteur du rôle ne voit la ligne d'essai ni dans la liste ni en
  fiche) échoue tant que la condition du rôle manque ou que le test d'un rôle qui voit tout
  reste. Les rôles se lisent en clair ou dans une constante (du module, ou importée de `app/`) ;
  illisibles, un test qui échoue toujours demande de trancher. Page sans table (`sans_table=1` : synthèse,
  tableau de bord, export) : service, page, gabarit, CSS et tests. **Puis il l'inscrit** : page
  et routeur dans `app/principal.py` (forme exacte de S19) ; pour une page complète, import et
  `__all__` dans `app/modeles/__init__.py` et fonction `generer_<r>` appelée par `generer()`
  dans `tests/donnees_fictives/generer.py`. Ordre et coupure des lignes comme ruff. `modele=`
  refuse une classe qui n'est pas une table de `app/modeles/` ou qui n'a pas de dépôt ;
  `classe=`, `modele=` et `sans_table=1` ne se combinent pas. Idempotent : relancé sur une page complète, il ne fait que
  l'inscription manquante et ne réécrit jamais une tranche ; sur une tranche partielle, un
  fichier qui a exactement le texte qu'il écrirait compte comme écrit et seuls les manquants
  sont ajoutés ; un fichier présent avec un autre texte (le refus nomme les fichiers différents
  et les manquants), ou un fichier à compléter d'une forme inattendue, est refusé avant toute
  écriture, avec la forme attendue. **Un seul à la fois** : un verrou (`flock` sur le dossier de
  l'app), pris avant de lire les fichiers à compléter et rendu par le système même après un
  arrêt brutal, refuse un second `make page` (code 1, « un autre make page tourne dans cette
  app : rien n'est écrit. Attends qu'il ait fini, puis relance la même commande »). Un système
  de fichiers sans `flock` n'arrête pas `make page` : chacun écrit alors dans son propre dossier
  de copies et ne pose que les siennes ; un journal d'un autre `make page` apparu entre-temps,
  un fichier apparu ou changé, ou ses copies retirées par un autre arrêtent celui qui le
  constate (code 2, ce qu'il avait écrit est retiré) : jamais deux pages mêlées (fenêtres
  étroites restantes : §13.4). **Tout ou
  rien** : chaque fichier est d'abord écrit en entier dans `.page-en-cours/` (dans l'app), puis
  un journal y est posé et écrit jusqu'au disque avec son dossier, puis chaque fichier est
  renommé à sa place par comparaison avant échange : jamais par-dessus un fichier (« fichier
  apparu pendant l'écriture »), et un fichier complété seulement s'il a encore exactement les
  octets lus (« fichier changé pendant l'écriture ») ; un fichier complété garde ses droits. Une
  erreur (disque plein, droits, écriture concurrente) retire ce qui a été écrit et rétablit les
  fichiers complétés, droits compris (code 2, sans trace Python ; un dossier créé où un autre
  programme a écrit reste). Les dossiers touchés sont écrits jusqu'au disque avant que le
  journal soit retiré. Après un arrêt brutal, la relance de la même commande termine le travail
  (tout est recalculé depuis l'app) : elle ajoute les fichiers manquants et garde tels quels
  ceux retouchés depuis l'arrêt, qu'elle nomme (« Gardés tels quels ») ; une autre page est
  refusée tant que le journal est là, avec la commande qui termine la première et la liste de
  ce qu'il faut supprimer pour l'abandonner ; un refus pendant une reprise le dit aussi. Sans
  journal, l'app n'a pas été touchée et le dossier de travail est retiré. Sont aussi refusés
  avant toute écriture : un nom lié deux fois au niveau d'un module produit ou complété
  (classe, page, fonction), une classe ou une table déjà définie par un autre module de
  `app/modeles/`, un nom de Python
  (`list`, `Exception`…) comme ressource ou comme classe, un nom que la page importe ou définit
  (`Service`, `Depot`, `Page`…, le refus dit lequel), un lien symbolique sur le chemin d'un
  fichier lu ou écrit. Le refus donne la commande `make page nom=<r> classe=<AutreNom>` (deux
  noms proposés, pris dans une courte liste fixe), ou `modele=<Classe>` quand la classe prise
  est celle d'une table. Raison :
  on vérifie le texte produit plutôt que de tenir une liste de noms pris. Suite :
  `make migration`.
- `python/scripts/remettre.py` (`make remettre fichier=<chemin>`) : remet un fichier de la zone
  socle depuis git, seulement dans une version dont l'empreinte est celle du manifeste ; retire un
  fichier ajouté en zone socle ; sinon, il faut un dev.
- `python/scripts/migrer.py` (zone socle de l'app, exclu de l'image ; `make migration`, et
  `make essayer` pour amener sa base à la dernière version) : lance
  alembic dans son propre processus après avoir chargé les réglages avec des valeurs fictives
  aussitôt retirées (§5.9) ; alembic y tourne sous la barrière des migrations. Une variable
  obligatoire de `deploy.json` vide dans l'environnement compte comme absente (valeur fictive).
  Source des noms réservés absente ou mal formée : code 2, alembic n'est pas lancé.

## 11. Session de Claude dans une app (zone socle)

Les hooks guident et refusent tôt ; la porte du deployer garantit (décision 4). La personne
travaille depuis le navigateur (claude.ai/code), l'application de bureau (Mac, Windows) ou un
terminal ; aucun poste n'est réglé par un admin. Ce que le socle pose, et ce qui reste hors
d'atteinte : `docs/sessions-claude.md`.

- `CLAUDE.md` : court ; Claude est le développeur de l'app et en décide la construction ; aucune
  donnée dans le code ; les données avant les écrans ; se relire avant « c'est fini » ; où va chaque
  chose, et pourquoi ; `make page` ; liste blanche des imports et skill
  `hors-cadre` ; ne jamais faire taire un contrôle ; zone socle intouchable ; besoin écrit dans
  `docs/besoin.md`, et accepté par la personne, avant de coder ; 403 → e-mail
  ajouté dans `app/acces.py`, sauf le 403 d'une écriture d'objet commun, qui se règle par
  `ecrire_commun` dans le dépôt ;
  mise en ligne quand la personne dit que c'est prêt (`git push origin HEAD:pret/<sujet>`, puis
  rapport de `controles/<sujet>` lu et corrigé, jusqu'à ce que l'app soit en ligne) ; accès de
  30 jours fini : la phrase à dire, et la ligne à suivre ; aucune commande à faire
  taper à la personne, et rien de poussé tant que `.git` est signalé abîmé ; options de git
  collées, pas de `curl` ; une
  écriture de `make page` interrompue (message, ou dossier `.page-en-cours/`) se termine en
  relançant la même commande ; options de lecture de `uv run pytest` ; app neuve (`uv.lock`
  absent) ou dépendance changée : `make verrou`, puis `make verifier`.
- `.claude/hooks/` : les mêmes fichiers pour toute app (`commun/`) ; ce qui dépend de la technique
  (programmes admis, dossiers d'outils, commandes à dire) est dans `_technique.py`.
  `.claude/hooks/pre-push` est la copie de `plateforme/pre-push`, le verrou des données que la
  personne reçoit au premier lien : `choisir.py` le pose s'il manque, et c'est le seul crochet actif
  admis. Changer `plateforme/pre-push` : le recopier ici, et **ajouter** son sha256 à `VERROUS`
  (`_etat_session.py`) sans retirer les anciens, encore en place sur des postes.
- `.claude/settings.json` :
  - `env` : `CLAUDE_CODE_SHELL=/bin/bash` (le sous-langage de la garde est un sous-langage de
    bash ; zsh lirait autrement certaines formes) et `UV_CACHE_DIR=.cache/uv` (cache de uv propre
    à l'app ; `~/.cache/uv` n'est jamais ouvert en écriture, il servirait de passage vers les
    autres projets de la personne) ;
  - `permissions` : `disableBypassPermissionsMode`, refus indicatifs (zone socle, fichiers de
    consignes, `git push --force` ou vers `main`, `--no-verify`, `git -c`, `pip install`, lecture
    de `.env`) ;
  - aucune `sandbox` ni aucun réglage de la machine supposés : les sessions tournent dans le
    navigateur, l'application de bureau ou un terminal (docs/sessions-claude.md) ;
  - hooks ci-dessous, lancés en `python3 -I -B -S`, sans `onFailure` : un hook qui ne peut pas
    tourner ne bloque pas la session.
- `.claude/hooks/garde.py` (PreToolUse,
  `Read|Glob|Grep|Edit|Write|MultiEdit|NotebookEdit|Bash|PowerShell`, délai 60 s) refuse avant
  qu'elle ait lieu :
  - l'écriture en zone socle, hors liste fermée, hors de l'app, à travers un lien, dans un fichier
    de consignes de Claude, d'une configuration locale ou d'un contenu avec échappatoire ;
  - toute action, lecture comprise, tant qu'un fichier de consignes de Claude est apparu hors de
    sa place (`app/pages/CLAUDE.md`…, y compris sous `.venv/` et `.cache/`, que git ignore), ou
    qu'un lien symbolique mène à un dossier hors de l'app : Claude chargerait ces consignes, ou
    celles du dossier visé. Seule commande admise d'ici là : `rm` (`-r`, `-f`) des chemins
    signalés, écrits en toutes lettres, sans « / » final ; Claude la lance lui-même et le dit à
    la personne. Les liens rangés dans `.venv/` et `.cache/` ne sont pas signalés (uv y
    écrit les siens, `lib64 -> lib`, cache, parfois en chemin absolu) ; `.venv` ou `.cache`
    eux-mêmes, s'ils sont des liens, le sont ;
  - une lecture (`Read`, `Glob`, `Grep`) sous `.git/` (lien résolu, casse ignorée), d'un fichier
    nommé comme des consignes hors de sa place, ou à travers un lien symbolique de l'app (chemin
    écrit différent du chemin réel ; le refus donne le vrai chemin) ;
  - toute commande tant que `.git` a un crochet actif (hors verrou des données), un réglage qui fait
    exécuter un programme ou un détour (`objects/info/alternates`, `remotes/`, `branches/` non vide,
    `commondir`, `gitdir`, `.git` lien symbolique) : l'état est revérifié avant chaque commande, et
    Claude ne pousse rien avant qu'un dev ait regardé ;
  - toute commande qui sort d'un **sous-langage de bash** assez petit pour que bash ne puisse pas
    le lire autrement que la garde. La garde n'imite pas bash : elle vérifie l'appartenance à ce
    sous-langage et refuse le reste, avec la forme admise. Une ligne ; des mots faits de
    `[A-Za-z0-9_./:=,@%+-]`, de textes entre apostrophes et de textes entre guillemets doubles
    sans `$`, `` ` ``, `\` ni `!` ; hors guillemets, aucun autre caractère (`{`, `}`, `(`, `)`,
    `$`, `` ` ``, `\`, `!`, `#`, `^`, `&` seul, sauts de ligne ; `~` seulement au milieu d'un mot,
    comme `HEAD~1`) ; opérateurs `&&`, `||`, `|`, `;`, et après un `cd` seulement `&&` (ou `|`) ;
    redirections `>`, `>>` (cible vérifiée comme une écriture), `<`, `2>&1`, `2>/dev/null` ;
    jokers seulement pour `ls`, `cat`, `head`, `tail`, `wc`, `grep`, `diff`, `file`, `stat`,
    développés par la garde (256 correspondances au plus, aucune qui commence par « - ») ; aucune
    variable posée, ni en préfixe (`A=b commande`) ; un seul heredoc, la forme exacte du message
    de commit (`git commit -m "$(cat <<'EOF'` … `EOF` … `)"`, rien après) ;
  - un programme hors d'une liste fermée, chacun avec sa liste fermée d'options écrites en entier
    (ni abréviation, ni option groupée inconnue) et ses positions d'écriture vérifiées : rien qui
    lance une autre commande (`command`, `env`, `xargs`, `timeout`, `nohup`…), aucun
    interpréteur (`sh`, `bash`, `awk`, `perl`, `python3 -c`…), aucun réglage du shell (`set`,
    `export`, `alias`…) ; `sed` en lecture seulement (`p`, `s`, `d`, jamais `-i` ; une plage de
    lignes s'écrit aussi sans apostrophes : `sed -n 1,40p fichier`) ; python,
    pytest, alembic et ruff passent par `make` (`uv run pytest tests/…` est admis depuis la
    racine, avec ses seules options de lecture pour comprendre un échec : `-q`, `-v`/`-vv`,
    `-x`, `-s`, `-l`, `-k`, `-m`, `-rA`, `--tb=…`, `--lf`, `--ff`, `--sw`, `--co`,
    `--maxfail=`, `--durations=`, `--capture=no`, `--log-level=`, `--log-cli-level=` ; jamais
    `-p`, `-o`, `-c`, `--junitxml`, `--basetemp`, `--rootdir`, `--log-file`, ni une valeur
    séparée qui commence par « - », que pytest lirait comme un `-p`) ; une
    commande n'écrit que là où Write le pourrait ; ni poussée forcée ou vers `main`, ni
    `--no-verify`, ni changement de la configuration git, ni `pip install`. Mise en ligne :
    `git push -u origin <branche>`, `git push origin HEAD:pret/<sujet>`,
    `git push origin --delete <branche>` (cette forme seule, hors de `main`) et `git push` seul (hors de `main`, `push.default` à `simple`
    ou `current`, sans `remote.<d>.push`, `remote.<d>.mirror`, `branch.<b>.pushRemote` ni
    `remote.pushDefault`, qui passent avant lui) ; gh est refusé en entier (ni compte GitHub, ni
    fusion par Claude). Hors du sous-langage, une exception : les lignes exactes de
    `plateforme/tableau/relier.txt` (`RELIER`) qui redonnent l'accès au dépôt, seules ou en bloc.
    Une option n'est lue
    avec une valeur séparée que si le programme exige une valeur : git a une spec par
    sous-commande, où `--pretty`, `--format`, `--abbrev`, `--unified` et `-U` ne prennent qu'une
    valeur collée, et tout mot qui commence par `--output`, ou qui vaut `-o`, est refusé avant
    « -- » (message : lire la sortie telle quelle, la rediriger avec `>`, ou écrire
    `git ls-files --others`) ; un `-o` groupé (`git ls-files -co`, `git grep -on`) reçoit le
    même message, qui donne aussi `git grep --only-matching`. La liste sûre des réglages git
    locaux admet les annotations de `gh` (`remote.<d>.gh-resolved`, `branch.<b>.gh-merge-base`),
    de VS Code et de GitLens (`branch.<b>.vscode-*`, `gk-*`, `github-pr-*`), jamais
    `remote.<d>.uploadpack`, `receivepack` ou `vcs`, et `core.sshCommand` à la seule valeur que
    pose `relier.txt` (`CLE_DU_PROJET`) ; toute autre clé bloque, avec la commande
    qui la retire (`git config --unset <clé>`). Un test lance le vrai git sur un dépôt jetable
    pour chaque option à valeur séparée admise, et vérifie qu'il n'écrit aucun fichier.
    « - » donné comme fichier à `tee` ou à `touch` est refusé (c'est un fichier nommé « - »,
    pas l'écran). `curl` est refusé : ses motifs d'URL (`{…}`, `[…]`) se développent dans le nom
    du fichier de sortie ; une page se vérifie par un test de `tests/pages` ou se regarde par
    `make essayer`.
  Les zones viennent de socle_check. Un refus de ses règles est un refus (code 2). **Une panne laisse passer** : le
  lanceur pose sa sortie avant tout ; erreur imprévue, Python trop ancien ou délai interne (50 s)
  dépassé = code 0 et un `systemMessage` qui prévient la personne. Raison : une garde absente ne
  doit pas rendre la session inutilisable, et la porte du deployer reste la garantie. Si
  `python3` manque, Claude Code affiche l'erreur du hook et continue. Liste détaillée :
  docstring de `_garde.py`.
- `.claude/hooks/apres_ecriture.py` (PostToolUse, `Edit|Write|MultiEdit|Bash`) : `socle_check
  verifier --fichiers <fichier> --format json` ; bloquant → renvoyé à Claude ; > 80 % d'un seuil →
  avertissement ; `ruff format` et `ruff check` sur un fichier Python métier si ruff est là. Après
  chaque commande, cherche un fichier de consignes de Claude apparu hors de sa place (du code lancé
  par la session a pu l'écrire) et prévient Claude et la personne.
- `.claude/hooks/fin_de_tour.py` (Stop) : socle_check sur les fichiers modifiés (git) ; bloquant →
  Claude continue, sauf si `stop_hook_active` (pas de boucle) ; état de la session signalé.
- `.claude/hooks/debut_de_session.py` (SessionStart) : signale à la personne un
  `.claude/settings.local.json` qui touche aux protections, un crochet git actif (hors verrou), une
  configuration git locale qui exécute un programme, un détour de `.git` (alternates, distants
  à l'ancienne, `commondir`, `gitdir`), un fichier de consignes hors de sa place (`.venv/` et
  `.cache/` compris), un lien vers un dossier hors de l'app ; donne à Claude les fichiers du
  socle abîmés et la commande qui les remet.
  Ne bloque jamais. Même contrôle en premier dans `make verifier` (`_etat_session.py`) ; la garde
  le refait avant chaque commande, et là il bloque.
- `.claude/rules/*.md` (frontmatter `paths:`) : architecture, pages, vues, services-et-depots,
  styles-et-scripts, tests. Elles disent chaque refus qu'un Claude de bonne foi peut rencontrer,
  avec sa forme admise (décorateurs, routes et `-> Response`, `self`, classes en valeur, pandas
  et conversions `to_x`, tampons, gabarits, exemples d'un champ à motif, fonctions SQL admises,
  recopies vers un objet commun…) ; `architecture.md` a une section « Refus courants et forme
  admise » et une section « Migrations » (les trois places de `text()`, ni `SELECT` ni
  `proprietaire`, une opération seule sur sa ligne, seulement `upgrade()` et `downgrade()`,
  `default=` écrit, CHECK nommé, données de départ d'une table commune, ce que la barrière
  refuse, reprise de données par un dev) ; `services-et-depots.md` donne `requete_a_moi`,
  `TropDeLignes` (importé de `socle.objets`) et ses formes admises, `agreger` par mois et par
  relation jointe, `exporter` et l'export CSV, `a_un_fichier`, une condition partagée (méthode
  du dépôt à paramètres), `charger=`, la règle d'accès en tuple, un `Refus` défini dans l'app
  et la forme des fichiers (fichier facultatif ou obligatoire, jamais recopié par un objet
  commun) ; `pages.md` et `vues.md`, l'envoi et le téléchargement d'un fichier, `exiger` à
  plusieurs rôles, un paramètre de requête pour un texte, une date ou un mois, la pagination
  qui garde les filtres ; `tests.md`, les rôles essayés un par un et une aide de test qui rend
  `-> tuple[int, str]`. Chaque bloc Python de ces fichiers est posé
  dans le témoin et contrôlé par les tests du dépôt (§7.7). `.claude/skills/` :
  `ajouter-une-page` (un seul `make page` à la fois ; écriture interrompue : relancer la même
  commande), `ranger`, `mettre-en-ligne`, `hors-cadre`. `.claude/agents/relecteur-securite.md`.
- `Makefile` : `nom`, `message`, `sujet`, `fichier`, `classe`, `modele`, `sans_table`, `email` et
  `roles` sont figés en
  tête par `override … := $(value …)` et passés par l'environnement : make ne développe jamais
  leur valeur. `MAKEFLAGS += --no-builtin-rules --no-builtin-variables`, `.SUFFIXES:` et
  `Makefile: ;` : aucun fichier de l'app ne fait refaire le Makefile ni lancer un programme par
  une règle implicite, même sous GNU make 3.81 (macOS). Cibles :
  - `verifier` : état de la session, socle_check, puis, si uv est là : ruff, ruff format, mypy,
    lint-imports (comme la CI), puis pytest en deux processus comme la CI (`tests/socle`, puis
    `--ignore=tests/socle tests`), avec `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` et
    `-p no:cacheprovider`. Les contrôles du deployer font foi ;
  - `essayer` (`$(PYTHON) -I -B scripts/essayer.py` : migrations par `scripts/migrer.py`, comme
    `make migration` ; l'app sur 127.0.0.1:8081, un relais sur 8080 qui efface puis pose
    l'identité d'essai depuis `email=` (seul `X-Auth-Request-Email` : les rôles sont ceux que
    `app/acces.py` donne à cette adresse, affichés au lancement) ; `ESSAI_EMAIL`, posé par la
    personne dans son terminal, reste lu ; `roles=` et `ESSAI_ROLES` sont refusés avec la marche
    à suivre (essayer une adresse listée pour ce rôle), aucun rôle ne s'ajoute hors de
    `app/acces.py` ; exclu de l'image). Chaque variable obligatoire
    de `deploy.json` absente de l'environnement reçoit, dans l'app seule, la valeur fictive
    `valeur-factice-d-essai` (noms admis par la source unique, liste affichée) ; une vraie valeur
    se pose dans le terminal avant `make essayer` ;
  - `page nom=<r> [classe=<Nom> | modele=<Classe> | sans_table=1]` (§10), `migration
    message="…"` (par `scripts/migrer.py` : valeurs fictives posées dans le processus
    d'alembic, jamais exportées, seulement pour des noms admis par la source unique du §4 ;
    alembic sous la barrière, §5.9), `verrou` (socle_check S05 et S24 sur `pyproject.toml`
    d'abord, puis `uv lock --no-config --no-build` : aucun paquet construit ; sans `uv.lock`,
    `make verifier` s'arrête et renvoie à `make verrou`), `formater` (code métier seulement),
    `demande-dev sujet="…"` (`docs/demandes-dev.md`) ;
  - `remettre fichier=<chemin>` : lancé par Claude ; ne remet que la version dont l'empreinte
    est celle du manifeste du socle, prise dans git ; un fichier ajouté en zone socle est
    retiré ; si l'écriture est refusée (droits du poste), ou si git n'a pas la bonne version, la
    commande demande un dev (`make demande-dev`), jamais une commande à taper.

Le Makefile a tourné sous GNU make 4.4.1 (Linux), garde comprise ; pas encore sous make 3.81 (§13).

## 12. Hors v0.1 (prévu)

jscpd et stylelint ; Playwright, temps, mémoire et rafale sur 10 000 à 50 000 lignes ; mesures dans le
conteneur ; image N-1 sur base migrée ; osv-scanner ; captures ; tâches planifiées (`@tache`) ; brouillon de formulaire ; SSE ;
hachages des outils de CI ; empreintes du verrou comparées à celles de PyPI ; montée automatique
des apps posées à chaque publication du socle. Les fermetures prévues des limites connues sont
dites avec chacune, au §13.

**Pas hors v0.1, mais hors de ce dossier et bloquant avant la première app** : les workflows du
deployer qui lancent la porte et les quatre étapes sur chaque branche `pret/<sujet>` d'une app du
socle, la fusionnent ou écrivent leur rapport, puis refont les contrôles sur le commit fusionné
avant la mise en ligne (§8, `docs/prerequis-plateforme.md`).

## 13. Limites connues

Ce qui reste ouvert à la sortie de v0.1, couche par couche, après la dernière passe de
corrections : chaque correctif a été contre-vérifié par lot (migrations, portée à l'exécution,
socle_check, CI, garde), et deux nouvelles sessions de Claude ont été simulées sur des apps
pilotes réalistes (demandes d'achat avec devis, budgets et synthèses ; suivi de chantier). Pour
chaque classe : ce qui passe, ce qu'il faut pour y arriver, et la couche qui le rattrape s'il y
en a une. « **Exprès** » : il faut du code écrit pour contourner (le cas d'une injection de
prompt). « **Maladresse** » : un Claude de bonne foi peut l'écrire. Aucune revue humaine
n'attend la fusion : la plateforme fusionne une branche verte quand la personne a dit que c'est
prêt. Ce qu'un dev gagne à relire après coup est listé au §13.8 ; ce que seule une relecture
rattrape y est dit « Rattrapé : la revue ».

Bilan. À l'exécution, lire ou modifier directement les données d'une autre personne est fermé
pour toutes les formes de requête connues, et chaque instruction d'une migration est jugée sur
la connexion SQLite. Le dernier trou critique connu est fermé : un fichier calculé (Excel, PDF,
CSV) à partir des données privées d'autrui ne se garde plus dans un objet commun, qu'elles
soient lues en objets ou en lignes d'une synthèse (`agreger`). Dans une
requête qui a lu des données privées, un objet commun ne garde que le fichier envoyé par le
formulaire de cette requête (`lire_envoi`), et une requête qui lit le fichier d'un objet privé
n'écrit aucun objet commun (§5.11).

Le reste passe par un canal détourné (le temps de réponse), par une recopie partielle vers un
objet commun, par la connexion brute d'une migration (fermée à la lecture seulement), ou par un
état partagé que l'analyse ne suit pas. Côté bonne foi, les impasses relevées par les deux
simulations ont leur forme admise : validateur qui refuse les textes d'essai, seconde route de
création avec un choix, fiche réservée à une étape, liste réservée à un rôle, synthèse jointe
et par mois, export de 20 000 lignes, `extract`, champ `voir_tout` booléen, données de départ et
CHECK dans une migration, `usefixtures`, cellules Excel. Restent les impasses du §13.6.

### 13.1 Portée à l'exécution (§5.11)

- **Fichier calculé déguisé en envoi.** L'exception `lire_envoi` repose sur l'empreinte des
  fichiers rendus par `lire_envoi` dans la requête. Une page qui construirait elle-même un
  `UploadFile` à partir d'octets calculés ferait passer un fichier calculé pour un envoi : S10
  refuse `UploadFile(…)` dans `app/` (import direct ou `fastapi.UploadFile`), mais une classe
  obtenue autrement (alias de variable) n'est pas suivie. *Exprès.* Rattrapé : S10 ; la revue.
- **Recopie d'un objet privé vers un autre objet privé.** Un valideur qui voit tout peut
  recopier le fichier ou le titre de la demande de l'une dans la demande d'une autre, qui la lit
  ensuite. Le contrôle au flush ne vise que les objets communs. *Maladresse.* Rattrapé : la
  revue.
- **Fichiers gardés par un objet commun : refus en trop.** Dans une requête qui a lu des objets
  privés, un CSV calculé sans aucun texte privé est refusé comme les autres fichiers calculés ;
  lire un justificatif puis créer ou modifier un budget dans la même requête est refusé ; un
  envoi transformé avant d'être gardé (CSV normalisé, image réduite) compte comme calculé (forme
  admise : garder l'envoi tel quel). Dans `agreger`, une clé qui assemble un texte d'un objet
  privé et une autre valeur (catégorie et mois concaténés, clé JSON) est refusée (forme admise :
  grouper par les deux colonnes, assembler en Python). Le
  message donne la forme admise (téléchargement sous la portée, `ModeleProprietaire` lu par
  `voir_tout`, formulaire prérempli envoyé dans une autre requête). *Maladresse* ; blocage.
- **Canal par le temps.** Les opérandes qui faisaient lever SQLite selon la ligne (motif `LIKE`
  calculé ou trop long, clé JSON mal formée) sont refusés à l'entrée. Reste le temps : une
  expression lente selon la ligne (`instr` ou `substr` imbriqués sur un long texte) se lit au
  temps de réponse, et le texte privé d'autrui se lit alors caractère par caractère. *Exprès.*
  Rattrapé : la revue seulement.
- **Recopies partielles vers un objet commun.** Le contrôle au flush cherche des textes entiers
  d'au moins 8 caractères et les noms tirés des e-mails lus. Il ne voit pas : un nom transformé
  (initiales, « J. Dupont », nom seul en capitales) ; un milieu de texte ; un texte de moins de
  8 caractères ; un nombre seul (un montant). *Maladresse* : un journal commun qui « résume » une
  demande suffit. Rattrapé : `test_saisies` si la copie garde le jeton de tête d'un texte
  saisi ; sinon la revue.
- **Recopies et identités : refus en trop.** Effet : un blocage, pas une fuite. *Maladresse.*
  - Publier un texte de son propre objet privé dans la requête qui le lit est refusé : on ne le
    distingue pas d'un journal commun qui recopie le texte de l'auteur. Le message donne la
    forme admise (formulaire prérempli, création sans lire l'objet privé, brouillon supprimé
    par une autre requête).
  - Une constante locale à une fonction n'est pas reconnue comme valeur du code (le message
    renvoie vers une constante de module ou une `StrEnum`).
  - Un mot capitalisé égal à la partie locale du propriétaire d'un objet lu (« Essai ») est pris
    pour son nom. L'e-mail d'un tiers d'un seul mot (`commandes@`, `contact@`) ne compte plus ;
    celui d'un tiers de deux mots (`service.client@`) compte encore.

### 13.2 Gel et démarrage (§5, §5.5)

- **Gel partiel du routage.** Les routes d'un `Routeur` et leur `Dependant` sont figés
  (attributs compris). Les contextes de routage que FastAPI construit dans le routeur de l'app,
  à la première requête (`_IncludedRouter`, `_EffectiveRouteContext`), restent modifiables.
  *Exprès.* Rattrapé : S12 et S19 (l'app ne s'atteint pas depuis le code métier) et
  import-linter (`app.principal` ne s'importe pas).
- **Contrôles au démarrage, pas à chaque requête.** Pendant une requête, seuls les modules figés
  et les déclarations gelées refusent un changement ; le bac à sable, les montages et la pile ne
  sont comparés qu'à la création et au démarrage. `type.__setattr__(Classe, …)` et
  `super(Metaclasse, Classe).__setattr__` contournent les métaclasses de gel ; un modèle importé
  après `creer_app` n'est pas gelé ; un formulaire pydantic encore incomplet reçoit des
  attributs `__pydantic_…`. Les modules `app.*` n'ont pas d'empreinte comparée à chaque
  requête : les tests métier remplacent légitimement des objets (`monkeypatch.setattr`), et
  l'état interne d'un objet ne se voit pas par son identité. *Exprès.* Rattrapé : la règle des
  dunders (S11) pour `type.__setattr__` et `super(…).__setattr__` ; la revue pour le reste.
  S16 lit le texte des gabarits ; la garantie reste le bac à sable (§5.8).

### 13.3 Migrations et socle_check (§5.9, §7)

- **Connexion brute d'une migration : fermée à la lecture seulement.** S11 ne laisse dans une
  migration aucun code que SQLAlchemy appellerait, ni aucun nom qui mène à la connexion. Si ce
  verrou de lecture cédait, l'exécution ne verrait le code qui tient la connexion `sqlite3`
  qu'après coup : ce qu'il a écrit avant d'être vu reste écrit (`executescript` valide d'abord
  la transaction d'alembic) ; `blobopen`, `backup`, `deserialize` et `iterdump` ne laissent
  aucune trace que la barrière compare ; aucune empreinte des lignes privées n'est prise avant
  et après la migration. *Exprès.* Rattrapé : S11 ; la revue de chaque migration.
- **Collation SQL remplacée.** La barrière refuse l'appel de toute fonction SQL qui n'est pas
  intégrée à SQLite (`regexp` et `floor`, écrites en Python par SQLAlchemy ; fonctions
  d'extension) : une fonction remplacée sous le même nom est refusée à l'appel. Une collation
  qui en remplace une de même nom (`NOCASE`) passe, car l'autorisation de SQLite ne dit pas
  quelle collation une instruction emploie. Il faut la connexion brute (fermée par S11).
  *Exprès.*
- **Types écrits par un alias.** `ma_liste = list` puis `X = ma_liste["code"]`, ou
  `list[TEXTE]` : socle_check ne les refuse pas ; mypy strict les refuse en CI. *Exprès.*
- **mypy ne lit pas `migrations/`.** `make verifier` et la CI lancent mypy sur `app`, `socle`
  et `tests`. `env.py` et la barrière passent mypy strict, essayés à la main ; une migration
  n'est contrôlée que par S11 et la barrière.
- **État partagé par un objet tiers.** S12 résout les noms par les imports, sans types. Sont
  fermés : `cast` vers une classe de l'app, `Protocol` qui déclare un attribut, énumération
  annotée sans valeur, classe rangée dans le corps d'une classe hors des dépôts, réaffectation
  du `Dependant` d'une route, méthode qui modifie un objet partagé, mise de côté sans être
  appelée. Reste : un objet d'une bibliothèque typé `Any` (openpyxl ou reportlab : `Font`,
  `PatternFill`…) posé au niveau du module ou d'une classe, puis modifié à travers un paramètre
  ou par `self.police.name`. Aucune barrière d'exécution ne le voit (§13.2). *Exprès.*
  Rattrapé : la revue.
- **pandas, numpy, openpyxl, reportlab : une liste noire élargie, pas une liste blanche.** Sont
  fermés : `style`, `plot`, `hist`, `boxplot`, `ctypes`, `plotting`, `from_custom_template`,
  toute `.to_x` hors liste (méthodes et conversions admises : S11), les méthodes de fichier hors
  tampon, les méthodes qui choisissent une méthode par un texte. Une autre méthode (d'une
  version future, par exemple) qui prendrait un chemin ou un nom de module resterait admise.
  *Exprès.* Rattrapé : la revue. Décision pour v0.1 : pandas reste dans `[metier]`. Fermeture
  prévue : la liste des noms publics admis, relevée par un dev sur les versions épinglées (ces
  paquets manquent là où tourne socle_check), avant une app pilote qui en a besoin.
- **Données écrites dans le code (S29).** Le contrôle compte, il ne comprend pas. Passent : une
  liste sous les seuils ou coupée en plusieurs, des constantes ou des appels écrits un par un, une
  donnée écrite comme un nom de code (« achats »), une liste de noms dans un texte de moins de 2 000
  caractères, un texte collé dans un script, les membres d'une énumération, des cellules réparties
  entre plusieurs gabarits ou écrites par une macro appelée ligne par ligne, un montant au milieu
  d'une phrase, un attribut (`value=`, `data-…`), le tracé d'un graphique SVG, une image, une
  migration. *Exprès* : les fermer refuserait des formes légitimes. Rattrapé : les consignes ; la
  revue. À l'inverse, plus de 30 libellés ou titres de colonnes d'un même tableau, ou plus de 10
  `<dd>` d'un glossaire, sont refusés à tort : un dev relève le seuil.
- **Refus vus seulement au démarrage.** Un rôle exigé mais non déclaré. *Maladresse.*
  Rattrapé : les tests imposés (démarrage refusé).

### 13.4 Garde et outils de session (§10, §11)

- **Consignes et code.** Les blocs Python de `CLAUDE.md`, des règles et des skills sont posés
  dans le témoin et passent socle_check, mypy strict, pytest et `ruff format`, en CI aussi. Une
  forme citée en ligne, hors bloc, n'est liée au code que par un test textuel. Que Claude Code
  charge vraiment les règles n'est pas vérifié. Les écarts connus entre consignes et contrôles
  sont au §13.6.
- **Liens symboliques.** Un lien interne vers `.git/` ou vers le `.claude/` de la racine n'est
  pas signalé par la recherche de consignes (la lecture à travers est refusée). Un lien rangé
  sous `.venv/` ou `.cache/` vers un dossier extérieur n'est pas signalé (uv y écrit les siens,
  parfois en chemin absolu) ; `.venv` ou `.cache` eux-mêmes, s'ils sont des liens, le sont.
  Ce que uv écrit vraiment là, et que `Glob` et `Grep` de Claude Code suivent les liens, n'est
  pas vérifié (uv absent du poste de développement). *Exprès* pour le premier point.
- **Verrou de l'app.** Il est fourni, mais se refait à chaque dépendance ajoutée ou montée. Que
  `uv lock --no-config --no-build` aboutisse depuis une session du navigateur ou de l'application
  de bureau (accès à `pypi.org`) n'est pas vérifié.
- **Garde en panne, garde absente.** Une panne de la garde (erreur imprévue sur une entrée,
  Python trop ancien, délai dépassé) laisse passer l'action, avec un message à la personne ; sans
  `python3` (poste Windows sans Python), aucun hook ne tourne. Une entrée qui ferait planter les
  règles passerait donc sans vérification. *Exprès.* Rattrapé : la porte du deployer pour tout
  ce qui part en ligne ; rien pour le poste lui-même (commandes lancées sur la machine de la
  personne).
- **Mise en ligne par Claude.** Rien n'empêche une session de pousser sous `pret/` sans que la
  personne ait dit que c'est prêt (la garde ne voit pas la conversation). *Maladresse.* Rattrapé :
  les contrôles du deployer, avant la fusion puis sur le commit fusionné ; la personne qui gère
  l'app est prévenue de chaque mise en ligne. La clé de Claude peut écrire sur `main` (GitHub ne
  protège pas une branche d'un dépôt privé sans offre payante) : la garde le refuse, et un tel
  commit ne part pas seul en ligne ; il part avec la fusion suivante, contrôlé avec elle.
- **Refus en trop qui arrêtent une commande ou la session.** Une clé git d'un éditeur hors de la
  liste sûre bloque encore toutes les commandes (le message donne `git config --unset <clé>`).
  *Maladresse* ; blocage.
- **Options écrites à la main.** Seul git a un test différentiel contre le vrai programme ; les
  options admises de `grep`, `sort`, `tree`, `pytest`… sont relues à la main.
- **Hors de portée des hooks.** Un `.claude/settings.local.json` ou un réglage utilisateur peut
  couper les hooks : signalé au début de la session et par `make verifier`, pas empêché. Une
  commande admise lancée en arrière-plan (`run_in_background`) peut écrire un fichier de
  consignes que la garde ne voit qu'à l'outil suivant. Ce qu'écrit le code des tests métier
  (`.git/`, réglages de la personne) n'est vu qu'après coup. Les hooks ne sont pas dans la
  section `[gardes]` de l'inventaire : leurs refus sont prouvés par `tests/test_hooks.py` et par
  des mutants essayés à la main.
- **`make page`.** Sur un système de fichiers sans `flock`,
  `make page` tourne sans verrou. Chaque lancement écrit ses copies dans son propre dossier
  (`.page-en-cours/copies-…/`) et ne renomme que les siennes : deux pages ne sont jamais
  mêlées ; celui qui constate l'autre s'arrête (code 2, ce qu'il avait écrit est retiré). Restent
  des fenêtres étroites. Un journal lu pendant qu'il s'écrit compte comme absent : le nettoyage
  d'un lancement qui démarre peut alors retirer le journal et les copies de l'autre, qui
  s'arrête et rétablit l'app ; un arrêt brutal pile dans cette fenêtre peut laisser une page à
  moitié posée sans journal (`make verifier` la voit). Entre la comparaison et le renommage
  reste une fenêtre de quelques microsecondes où une écriture concurrente (un éditeur) serait
  écrasée. Les règles disent de ne jamais toucher à `.page-en-cours/`, alors que les refus de
  reprise disent de le supprimer pour abandonner une page ; abandonner une page reste une suite
  d'étapes à la main, guidée par le message. Un modèle écrit à la main, puis `make page
  nom=<r>` : le refus dit de retirer le modèle, de relancer `make page`, puis de reporter les
  champs ; la tranche n'est pas générée autour d'un modèle existant. Les noms de classe proposés à la place
  d'un nom pris viennent d'une liste fixe de six noms (`Service` → `Pole`, `Departement`) et
  peuvent ne rien dire du métier. Une page complète crée toujours un `ModeleProprietaire` (pas
  d'option pour un modèle commun : décision reportée). *Maladresse* ; l'état reste récupérable
  en relançant la même commande. Consigne à la personne : un seul `make page` à la fois.
- **GNU make.** Le Makefile de l'app a tourné sous GNU make 4.4.1 (Linux), jamais sous make 3.81 de
  macOS.

### 13.5 CI et pièges (§8, §10)

- **Durée du job `pieges`.** 8 tranches parallèles de 60 minutes au plus, réparties par des
  budgets estimés (20 minutes fixes, puis près de 34 minutes de pièges et de
  mutants par tranche). Ni les budgets ni le job n'ont été mesurés sur GitHub. Avec 161 mutants et 108
  pièges, chaque tranche est estimée à près de 54 minutes, soit 6 minutes de marge ;
  `tests/test_ci.py` refuse un ajout qui la dépasserait, et il faut alors passer à 10 tranches. À
  mesurer au premier passage.
- **Ce que l'inventaire ne voit pas.** 72 gardes et décideurs sur 184 n'ont qu'une exemption
  écrite. Le balayage des exemptions (`--balayer-exemptions`) n'a trouvé qu'un trou :
  `_entite_filtree`, neutralisé pour toujours répondre « filtrée », n'est vu par aucun test
  imposé ; il garde son exemption, en attendant un test et un mutant. `_type_admis` est exempté
  faute d'un test d'un `TypeDecorator` de l'app sur une colonne ordinaire. L'outil ne suit ni
  les appels par un attribut, ni ceux par un nom non typé. Les décisions de la barrière des
  migrations sont prouvées par les mutants de `tests/test_migrations.py`, hors de l'inventaire
  sauf `lever_si_refusee`. 74 asserts des tests imposés sur 185 sont couverts par une catégorie
  écrite, pas par un mutant. Le balayage est lancé à la main, hors de la CI (environ
  25 minutes). *Maladresse*, lors d'une évolution du socle. Rattrapé : la revue de tout
  changement d'une garde.
- **Surcouches anciennes.** Les pièges statiques 031, 043, 053, 054, 070 et 077 gardent des
  fichiers de surcouche d'une version antérieure, sans effet sur ce qu'ils prouvent ; à
  nettoyer.
- **Jamais lancés ici.** Le mode complet de `essayer_pieges.py` (docker, contrôle du mutant
  compris, tranches), les étapes `tests` et `execution` de `controler.sh`, l'image finale qui
  porte `variables_reservees.toml` et les codes B.. de la boîte noire n'ont tourné que dans leur
  équivalent local (`--local`, et la boîte noire contre uvicorn). La CI du socle n'a jamais
  tourné sur GitHub, et le workflow du deployer qui lance ces contrôles n'existe pas encore.
- **Une seule version admise.** Le deployer contrôle avec un seul socle, et y met lui-même une app
  posée au prochain envoi de son Claude (§8.1). « Redéployer », dans le tableau, une version posée avec
  un socle plus ancien est refusé (S03) : il faut un envoi. *Exprès.* Un manifeste d'app réécrit pour
  cacher un changement ne trompe que cette mise à jour, qui remet alors le socle du deployer.
- **Plus de dependabot.** Retiré avec les workflows d'app : ses PR n'auraient personne pour les
  fusionner, et les paquets de l'app suivent les épingles du socle (S24). Les failles des
  dépendances ne sont donc signalées par rien tant qu'osv-scanner n'est pas là (§12) ; une
  épingle se relève dans le socle, puis à la mise à jour des apps.
- **Résumé mis dans le rapport.** `SOCLE_RESUME` reprend la fin de la sortie des contrôles,
  nettoyée et dans un bloc de code ; un nom de fichier, un nom de test ou un message d'erreur de
  l'app y figure tel quel. Le deployer le met tel quel dans son rapport : un texte écrit par la session y est
  lu par le Claude de l'app comme la raison du rouge. *Exprès.* Rattrapé : rien n'y change le
  verdict, que seul le deployer pose.

### 13.6 Bonne foi : impasses et consignes muettes

Relevé surtout par les deux dernières simulations. Aucune de ces classes n'ouvre de fuite ;
une personne qui ne code pas ne peut pas guider Claude hors d'elles. Toutes sont des
*maladresses*.

- **Impasses sans forme admise.**
  - Un rôle qui ne voit qu'une partie des lignes (un chef et son service) : la forme admise est
    écrite (rôle dans `voir_tout`, condition ajoutée dans chaque méthode du dépôt qui sert ce
    rôle, liste, fiche et fichier compris, et test métier « Périmètre d'un rôle »), mais le socle
    ne vérifie pas ce filtre, et ni bloc posé ni usage dans le témoin ne la soutiennent. Une
    page générée par `make page modele=<Classe>` sur ce modèle lit tout ; elle pose un test de
    périmètre par rôle de `voir_tout`, qui échoue tant que le rôle n'est pas tranché. Reste : une
    méthode écrite à la main, hors de cette page, qui lit par `self.requete()` seul. *Maladresse* ;
    fuite vers un porteur du rôle. Rattrapé : le test de périmètre de la page générée ; la revue.
    Remède futur : une portée par attribut.
  - Une liste réservée aux seuls rôles `voir_tout` ne se compare pas : seul qui voit tout y
    accède, et les tests imposés concluent « aucune page parcourue ne montre ».
  - Une fiche que rien ne lie depuis une page servie dépend encore des premiers identifiants
    pour être atteinte par le parcours (30 pages) ; le message donne la forme admise.
  - Un validateur qui refuse son propre exemple déclaré échoue toujours (le message donne la
    forme).
- **Consignes peu soutenues.**
  - L'export Excel (`tableur_des_montants`, cellules passées par `_cellule`) n'a pas d'usage
    dans le témoin, qui n'exporte qu'en CSV ; que openpyxl écrive en formule une cellule
    commençant par « = » n'est pas démontré par un essai qui relit le classeur.
  - La route qui reçoit un formulaire, un fichier et un choix n'est prouvée de bout en bout que
    par le test de l'aide, pas par une app.
  - La seconde route de création avec un choix et la liste réservée à un rôle sont prouvées par
    les tests imposés et leurs mutants, pas par un piège ni par le témoin.
  - `voir_tout: bool = False` hors d'un dépôt n'apparaît que dans le remède ; le mois en
    `Query(pattern=…)` n'a ni bloc ni usage ; `str_strip_whitespace` n'a pas d'usage dans le
    témoin. Pas d'alias `Requete[M]` pour annoter une requête dans un dépôt.

### 13.7 Hors de ce dépôt

Bloquants avant la première app : les workflows du deployer qui lancent la porte et les quatre
étapes sur chaque branche `pret/<sujet>` d'une app du socle, puis sur le commit fusionné avant la
mise en ligne (`docs/prerequis-plateforme.md`), les hachages de
`outillage/requirements-outils.txt`, un premier passage vert du mode complet de la CI du socle
sur GitHub et la mesure des tranches du job `pieges`. Aucun réglage de poste n'est demandé
(`docs/sessions-claude.md`).

### 13.8 À regarder en relisant après coup une PR d'app

Facultatif : la PR, ouverte et fusionnée par la plateforme, est déjà en ligne quand un dev la relit. Ce qui suit est ce que
les contrôles ne voient pas.

- chaque fichier de `migrations/versions/` retouché à la main, en entier : tout code Python qui
  n'est pas une opération d'alembic, tout nom qui mène à la connexion (S11 les refuse ; la revue
  double ce verrou de lecture, seul à fermer la connexion brute, §13.3) ; puis `SELECT`,
  `proprietaire`, `cree_par`, renommage de table ;
- chaque colonne de fichier (`colonne_fichier()`) d'un `ModeleCommun` : nourrie par
  `lire_envoi` dans la même route (le socle le vérifie au flush), jamais par un `UploadFile`
  fabriqué ;
- une recopie d'un objet privé vers celui d'une autre personne (fichier, titre) par un rôle qui
  voit tout ;
- chaque rôle de `voir_tout` : voit-il vraiment toutes les lignes ? Sinon (un chef et son
  service), la condition est dans chaque méthode du dépôt et du service qui le sert, pages
  générées par `make page modele=` comprises, avec un test métier de périmètre ;
- chaque écriture d'un `ModeleCommun` : texte, nom ou identité d'une personne recopiés, même
  transformés (initiales, nom en capitales, montant), y compris par une agrégation ;
- dans un dépôt, une expression dont le coût dépend de la ligne (fonctions imbriquées sur un
  long texte) ;
- les contournements des limites d'`agreger`, de `lister` et d'`exporter` : une synthèse
  calculée en Python sur des pages, un export assemblé page par page, une agrégation déplacée
  hors du dépôt ;
- un objet openpyxl ou reportlab (style, police) posé au niveau du module ou d'une classe, puis
  modifié ; tout appel pandas, numpy, openpyxl ou reportlab hors des formes des règles de
  Claude ;
- les détours pris pour passer `test_saisies` ou le parcours des pages : routeurs réordonnés,
  statuts répartis à la main dans les données fictives, page rendue accessible pour être vue ;
- `exiger()` posé sur une liste ou une fiche d'objets privés : réservée aux seuls rôles
  `voir_tout`, la personne ne verrait pas ses propres objets ; un rôle qui ne voit qu'une partie
  des lignes : la condition dans chaque méthode du dépôt et son test métier (§13.6) ;
- les choix faits faute de forme admise, que Claude note dans `docs/demandes-dev.md` (export
  plafonné, saisie en deux temps, fichier rendu obligatoire, rôle de plus à donner dans
  Keycloak…) ;
- côté socle : tout changement d'une garde, d'un décideur, d'un message cité par un motif ou
  d'une liste blanche (§13.5).

## 14. App Next.js

Prise quand les cinq réponses sont « non » : ni calcul, ni fichier, ni tâche, ni lien, ni volume. Le
contrat avec la plateforme (§4), la porte, l'image, la boîte noire et la garde sont les mêmes. Ce qui
change :

- **Paquets** : `package.json` et son verrou sont au socle, une app n'en ajoute aucun. Elle ne déclare
  aucune variable (S22, et C04 à la porte).
- **Données** (`src/socle/base.ts`) : la portée est tenue par SQLite. Chaque connexion voit, à la
  place d'une table, une vue temporaire filtrée par la personne ; des déclencheurs jugent les
  écritures, et l'autorisateur refuse tout accès à la vraie table. `tablePrivee` : chacun ses fiches,
  `voirTout` ouvre à un rôle celles de tous, en lecture et en écriture ; `tableCommune` : lue par tous,
  écrite par les rôles d'`ecrireCommun` (`src/metier/acces.ts`). Une page ne peut pas écrire ; une
  action est une transaction, annulée en cas d'erreur ou de refus.
- **Requête** (`src/proxy.ts`, `src/socle/proteger.ts`) : identité, même origine et en-têtes avant tout
  code de l'app ; CSP à jeton par réponse (B05 l'admet) ; `page()` et `action()` sont les seules formes
  d'écran et de traitement.
- **Migrations** : écrites par `npm run migration`, jouées au démarrage sous un autorisateur : ni
  lignes recopiées d'une table dans une autre, ni vue, ni déclencheur, ni autre base ; les liens sont
  vérifiés avant de valider. Une migration refusée est annulée en entier et l'app ne démarre pas.
- **Règles** : socle_check juge le rangement (S01, S02, S03, S05, S22) ; ESLint et TypeScript jugent le
  code, avec les limites de `.squelette/seuils.toml`. `eslint-disable` est sans effet.
- **Données écrites dans le code** (`scripts/donnees.mjs`, règle ESLint `app/donnees`, sur `src/metier` et
  les `page.tsx`) : refusés, une liste ou un objet de plus de 30 nombres et textes, clés et imbrications
  comprises ; un texte de plus de 30 nombres (CSV, JSON) ; plus de 10 cellules (`<td>`, `<dd>`, `<option>`)
  ou montants écrits à la main dans un fichier (`[donnees]` de `seuils.toml`). Un montant : un nombre seul,
  « Achats : 1 200 », un texte fini par € ou %, `euros(1200)`, ou l'attribut d'un composant. Ne comptent
  pas : un nom de code (champ, type, statut), les arguments d'un appel (zod, colonnes drizzle), les réglages
  d'un `<Champ>` ou d'une balise HTML, les droits d'`acces.ts`, le menu `APP`.
- **Contrôles** : `scripts/verifier.mjs` fait tout, sur le poste (`npm run verifier`, état de la session
  et socle_check compris) comme dans l'image de tests (étape `tests` de `controler.sh`), où comptent son
  code de sortie et ses deux rapports JUnit. J06 lit les `test('…')` de `nextjs/tests/socle`.
- **Remise en état** : pas de `make remettre`. La garde admet `git restore` sur un fichier du socle quand
  il rend le contenu du manifeste, et `rm` d'un fichier ajouté.

Témoin : `temoins/nextjs/`, trois tables liées, trois rôles. Pièges, une surcouche du témoin lancée
depuis sa racine :

- `ecritures.mjs` : 51 écritures refusées par ESLint, chacune avec la phrase attendue, et 11 permises, qui
  passent toutes les règles ;
- `migrations.mjs` : 8 migrations refusées sans rien écrire, 3 permises ;
- `defauts.mjs` : 23 défauts mis un à un dans le socle ou le témoin ; le test imposé nommé doit tomber,
  par le message attendu. Un test imposé qu'aucun défaut ne fait tomber est un écart : un nouveau test
  imposé demande donc son défaut.

Limites connues : une valeur gardée d'une requête à l'autre par une fonction d'une bibliothèque
(`Array.from([])`) n'est pas vue ; ESLint refuse les formes directes (`let`, tableau, objet, `new`) et
l'appel d'une fonction de l'app au niveau du module. Une requête `RETURNING` peut lire la valeur d'un
lien d'une autre personne (un identifiant au hasard). **Exprès** seulement. Rattrapé : la revue.
Des données coupées en petites listes, mêlées à du texte dans un appel, tracées dans un attribut SVG ou
suivies d'un mot (« 1 200 euros ») ne sont pas vues : les consignes les interdisent, la revue les rattrape.
