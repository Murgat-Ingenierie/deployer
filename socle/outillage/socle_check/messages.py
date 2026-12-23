"""Messages des règles (ARCHITECTURE.md §7.5) : consigne pour Claude, phrase pour la personne.

Chaque constat porte un détail précis (quoi, où) suivi du remède de la règle (l'outil du socle à
utiliser à la place) ; la phrase pour la personne est fixe par règle et sans jargon.
"""

from dataclasses import dataclass, replace

from .constats import BLOQUANT, Constat


@dataclass(frozen=True, slots=True)
class Message:
    remede: str
    phrase: str


CATALOGUE: dict[str, Message] = {
    "S01": Message(
        "Range le fichier selon .squelette/structure.toml (liste fermée : app/pages, app/services, "
        "app/depots, app/modeles, app/formulaires, app/templates, app/static, tests/pages…) ; pour "
        "une nouvelle page, lance « make page nom=<r> ».",
        "Un fichier est rangé à un endroit que le modèle de l'app n'autorise pas ; Claude le range "
        "au bon endroit.",
    ),
    "S02": Message(
        "Donne-lui le nom de ce qu'il contient (la ressource, en français, minuscules) ; pas de "
        "copie numérotée ou datée : modifie le fichier existant.",
        "Un fichier porte un nom trop vague ou un nom de copie ; Claude lui donne un nom qui dit "
        "ce qu'il contient.",
    ),
    "S03": Message(
        "La zone socle est figée : remets le fichier tel que le socle l'a posé avec « make "
        "remettre fichier=<chemin> » et n'y écris jamais ; un besoin hors cadre passe par la "
        "skill hors-cadre.",
        "Une partie fournie par la plateforme a été modifiée, supprimée ou complétée ; Claude la "
        "remet comme à l'origine.",
    ),
    "S04": Message(
        "Retire la directive et corrige la cause signalée par l'outil : aucun contrôle ne se fait "
        "taire.",
        "L'app contenait une consigne pour faire taire un contrôle ; Claude corrige le problème au "
        "lieu de le cacher.",
    ),
    "S05": Message(
        "Supprime ce fichier ou cette section : les configurations des outils viennent du socle "
        "(.squelette/outils/configs/), jamais de l'app.",
        "L'app contenait ses propres réglages des contrôles, ce que la plateforme interdit ; "
        "Claude les retire.",
    ),
    "S06": Message(
        "Retire le saut, l'échec attendu ou l'accès à pytest (configuration, greffons, request) "
        "et à coverage, et fais passer le test en corrigeant le code ; un test impossible à faire "
        "passer se signale à un dev (make demande-dev).",
        "Un test était désactivé ou trafiquait les résultats ; Claude le fait passer au lieu de "
        "l'écarter.",
    ),
    "S10": Message(
        "Utilise Moi (socle.identite) pour la personne connectée, Vue (socle.vues) pour la page et "
        "socle.reglages.variable() pour une variable déclarée dans deploy.json ; jamais la requête "
        "brute.",
        "L'app lisait l'identité ou la requête d'une manière que la plateforme interdit ; Claude "
        "corrige.",
    ),
    "S11": Message(
        "N'utilise que les modules et noms de la liste blanche du socle "
        "(.squelette/outils/configs/imports.toml, avec la raison de chacun) : socle.http pour le "
        "réseau (hôte déclaré dans deploy.json), un dépôt pour la base, socle.reglages.variable "
        "pour la configuration, BytesIO pour un fichier produit ; aucun accès au système, aucun "
        "code dynamique, aucun nom « __x__ » ni membre privé d'un autre objet, aucune "
        "modification d'un nom importé. Un vrai besoin hors liste passe par un dev "
        "(make demande-dev).",
        "L'app utilisait un outil que la plateforme n'autorise pas, ou touchait à l'intérieur de "
        "la plateforme ; Claude passe par les outils prévus.",
    ),
    "S12": Message(
        "Pas d'état partagé entre requêtes : garde les données en base via un dépôt ou "
        "recalcule-les à chaque requête ; une constante de module ou de classe est immuable "
        "(tuple, frozenset, MappingProxyType, Decimal…) et ne se modifie jamais depuis une "
        "fonction.",
        "L'app gardait des données en mémoire d'une visite à l'autre, ce qui peut mélanger les "
        "personnes ; Claude corrige.",
    ),
    "S13": Message(
        "Le code doit se comporter pareil en essai et en production : retire toute détection des "
        "tests, de la CI ou du navigateur.",
        "L'app se comportait différemment pendant les contrôles automatiques ; Claude retire ce "
        "code.",
    ),
    "S14": Message(
        "Écris la requête dans un dépôt (app/depots/<r>.py, classe Depot) à partir de "
        "self.requete(), avec des conditions SQLAlchemy (==, and_, or_), jamais du SQL en texte "
        "ni self._session ; puis appelle le dépôt depuis le service ou la page.",
        "L'app accédait à la base sans passer par la couche prévue ; Claude corrige.",
    ),
    "S15": Message(
        "Mets le HTML dans un gabarit (app/templates/pages/<r>/<v>.html, composants/, fragments/) "
        "et rends-le avec vue.page() ou vue.fragment().",
        "L'app fabriquait des pages à la main au lieu d'utiliser les gabarits ; Claude corrige.",
    ),
    "S16": Message(
        "Garde le gabarit simple : ni |safe, ni script en ligne, ni attribut on…= ; les calculs se "
        "font dans le service et arrivent prêts dans vue.page() ; le JavaScript va dans "
        "app/static/js/, le style dans app/static/css/.",
        "Un gabarit de page contenait du code risqué ou du calcul ; Claude corrige.",
    ),
    "S17": Message(
        "La connexion est faite par la plateforme (Keycloak) : utilise Moi et exiger(role) ; "
        "aucune route de connexion, aucun mot de passe ni jeton en base.",
        "L'app essayait de gérer elle-même la connexion ou des mots de passe ; c'est le rôle de la "
        "plateforme, Claude retire ce code.",
    ),
    "S18": Message(
        "Aucun cookie ni en-tête CORS : la session vient de la plateforme ; l'état d'un écran "
        "passe par l'URL ou par la base.",
        "L'app posait des cookies ou s'ouvrait à d'autres sites ; Claude retire ce code.",
    ),
    "S19": Message(
        "app/acces.py contient seulement « from socle.roles import Role, roles » et « ROLES = "
        "roles(admins=(\"adresse@…\",), nom=Role(\"description\", personnes=(\"adresse@…\", "
        "…)), …) » : les personnes de chaque rôle et les admins de l'app y sont listés par leur "
        "e-mail, que Keycloak donne à la connexion. app/principal.py contient seulement « from app.acces import ROLES », « from app.pages "
        "import accueil, … », « from socle.app import creer_app » et « app = creer_app("
        "titre=\"…\", routeurs=[accueil.routeur, …], roles=ROLES) ».",
        "La liste des rôles (et des personnes qui les ont) ou la création de l'app n'avait pas la "
        "forme attendue ; Claude la corrige.",
    ),
    "S20": Message(
        "Découpe : extrais une fonction, un service, un composant de gabarit "
        "(app/templates/composants/) ou un fichier ; seuils dans .squelette/seuils.toml.",
        "Un fichier ou une fonction est trop long ; Claude le découpe pour qu'il reste lisible.",
    ),
    "S21": Message(
        "Crée tests/pages/test_<r>.py sur le modèle de tests/pages/test_accueil.py (ou relance "
        "« make page nom=<r> »).",
        "Une page de l'app n'a pas de test ; Claude en écrit un.",
    ),
    "S22": Message(
        "Corrige deploy.json (§4 du socle : base sqlite, sans base initiale, sans sortie réseau) ; "
        "un vrai besoin passe par un dev (make demande-dev).",
        "Le fichier de mise en ligne demande quelque chose que le modèle n'autorise pas ; Claude "
        "corrige ou un dev doit regarder.",
    ),
    "S23": Message(
        "Ajoute index=True à mapped_column(ForeignKey(…)), puis « make migration message=\"…\" ».",
        "Un lien entre deux tables n'est pas indexé, ce qui ralentirait l'app ; Claude ajoute "
        "l'index.",
    ),
    "S24": Message(
        "Garde les dépendances du socle à leur version, épingle chaque paquet en == ; un paquet "
        "absent de .squelette/outils/configs/dependances.toml demande un dev (make demande-dev), "
        "puis « make verrou ». uv.lock ne s'écrit jamais à la main : « make verrou » le produit.",
        "Les bibliothèques de l'app ne correspondent pas à la liste autorisée ; Claude corrige ou "
        "un dev doit valider.",
    ),
    "S25": Message(
        "Ajoute des tests qui passent par les lignes et les branches non couvertes "
        "(tests/services/ pour les services, tests/pages/ pour les pages).",
        "Les tests ne vérifient pas assez de code ; Claude en ajoute.",
    ),
    "S26": Message(
        "Simplifie : retours anticipés, petites fonctions, règle métier dans un service ; un "
        "gestionnaire de page appelle le service puis rend la vue.",
        "Une fonction est trop compliquée à relire ; Claude la simplifie.",
    ),
    "S27": Message(
        "Écris la fonction avec « def » et non « async def » : le socle exécute les pages dans des "
        "fils.",
        "Une page était écrite d'une façon que le socle ne prend pas en charge ; Claude corrige.",
    ),
    "S28": Message(
        "CSS : des classes simples, ni !important ni #id, imbrication de sélecteurs ≤ 2 ; JS : ni "
        "eval ni innerHTML, pas de stockage local, requêtes vers l'app seulement (htmx de "
        "préférence).",
        "Le style ou le script de l'app contenait une construction interdite ou fragile ; Claude "
        "corrige.",
    ),
    "S29": Message(
        "Ce sont des données : une table, un écran pour les saisir ou les importer, et les vraies "
        "valeurs une fois l'app en ligne ; jamais une liste découpée pour passer sous le seuil.",
        "Des données étaient écrites dans le code, où personne ne peut les corriger ; Claude les "
        "met dans la base de l'app, avec un écran pour les saisir.",
    ),
}

CODES: frozenset[str] = frozenset(CATALOGUE)

# Règles de chaque technique : seule liste des techniques que socle_check connaît. S25 se lance par
# la commande « couverture » (il lui faut le rapport). Next.js : ESLint juge le code.
REGLES_PAR_STACK: dict[str, frozenset[str]] = {
    "python": CODES - {"S25"},
    "nextjs": frozenset({"S01", "S02", "S03", "S05", "S22"}),
}

# Remèdes propres à Next.js, qui n'a ni make ni .squelette/outils/configs/.
REMEDES_PAR_STACK: dict[str, dict[str, str]] = {
    "nextjs": {
        "S01": "Range le fichier selon .squelette/structure.toml (liste fermée) ; CLAUDE.md dit où "
        "va chaque sorte de fichier.",
        "S03": "La zone socle est figée : remets le fichier avec « git restore "
        "--source=origin/main <chemin> », retire un fichier ajouté avec « rm <chemin> », et n'y "
        "écris jamais ; un besoin hors cadre passe par un dev.",
        "S05": "Supprime ce fichier : les réglages des outils viennent du socle, jamais de l'app.",
        "S22": "Corrige deploy.json (base sqlite, sans base initiale, ni sortie réseau, ni "
        "variable) ; un vrai besoin passe par un dev.",
    },
}


def constat(code: str, chemin: str, ligne: int, detail: str, niveau: str = BLOQUANT) -> Constat:
    """Fabrique un constat : détail précis + remède de la règle, et phrase pour la personne."""
    message = CATALOGUE[code]
    return Constat(
        chemin=chemin,
        ligne=max(ligne, 0),
        code=code,
        niveau=niveau,
        message=f"{detail} {message.remede}",
        phrase=message.phrase,
    )


def pour_la_stack(constat: Constat, stack: str) -> Constat:
    """Le même constat, avec le remède de la technique quand elle a le sien."""
    remede = REMEDES_PAR_STACK.get(stack, {}).get(constat.code)
    if remede is None:
        return constat
    general = CATALOGUE[constat.code].remede
    return replace(constat, message=constat.message.replace(general, remede))


# Cas propres à une règle, dont le remède général tromperait : le message et la phrase sont
# entiers (aucun remède de la règle ajouté).
PAGE_EN_COURS = Message(
    "Ne range, ne déplace ni ne modifie ces fichiers à la main : make page les pose lui-même.",
    "Une création de page a été interrompue ; Claude relance la même commande pour la terminer.",
)


# Fichier « sensible » ([zones].sensibles) modifié : rien à ranger, le commit le nomme.
FICHIER_SENSIBLE = Message(
    "Rien à ranger ni à déplacer : le fichier est à sa place ; les contrôles de la plateforme le "
    "jugent avant la mise en ligne, et le message de commit dit ce qui change.",
    "Un fichier important de l'app a changé ; Claude le dit dans sa demande de mise en ligne.",
)

# Routeur(…) avec autre chose que prefix=.
ROUTEUR = Message(
    "Le rôle exigé se pose sur chaque route, pas sur le routeur ; mypy refuserait tout autre "
    "argument de Routeur.",
    "Un groupe de pages était déclaré d'une façon que le socle ne prend pas ; Claude le corrige.",
)

# @routeur.put, patch ou delete : le démarrage les refuserait.
METHODE_DE_ROUTE = Message(
    "Une page lit en GET et écrit en POST : @routeur.get(\"/x\") pour afficher, "
    "@routeur.post(\"/x/{ident}/modifier\") ou @routeur.post(\"/x/{ident}/supprimer\") pour "
    "écrire (un formulaire HTML ou htmx n'envoie que GET ou POST) ; l'app refuserait sinon de "
    "démarrer (« méthodes non admises sur … »).",
    "Une page utilisait une méthode web que le socle n'accepte pas ; Claude la remplace par la "
    "forme prévue.",
)

# Ligne trop large dans un gabarit, une feuille de style ou un script.
LARGEUR = Message(
    "Coupe la ligne : dans un gabarit, une balise longue ({% with … %}, {% include … %}, "
    "<input …>) se coupe sur plusieurs lignes, un argument ou un attribut par ligne ; en CSS ou "
    "en JS, passe à la ligne entre deux propriétés ou deux arguments. Seuils dans "
    ".squelette/seuils.toml.",
    "Une ligne est trop longue pour se relire ; Claude la coupe.",
)


# Type de colonne de sqlalchemy hors liste dans app/modeles/ (D3) : le remède
# général de S14 (« écris la requête dans un dépôt ») serait hors sujet. FORME_FICHIER_ENVOYE nomme
# la forme du socle pour un fichier envoyé (rules/services-et-depots.md).
# D3 : la forme du socle (socle.fichiers, lot runtime), nommée en entier dans le message.
FORME_FICHIER_ENVOYE = (
    "un fichier envoyé (justificatif, devis, photo) ne se garde pas dans une colonne "
    "LargeBinary ni en base64 dans un texte : passe par la forme du socle pour un fichier envoyé, "
    "from socle.fichiers import Fichier, colonne_fichier, puis dans le modèle "
    "justificatif: Mapped[Fichier | None] = colonne_fichier() ; la page le lit par "
    "lire_envoi(fichier, champ=\"fichier\") (taille bornée, type reconnu), le dépôt le relit sur "
    "demande par self.fichier(ident, Modele.justificatif), et la page le rend par "
    "vue.telecharger(fichier) ; il n'est jamais chargé avec l'objet, ni par lister()"
)
COLONNE_HORS_LISTE = Message(
    "Un modèle déclare ses colonnes par Mapped[…] = mapped_column(…) avec les types admis ; un "
    "autre type demande un dev (make demande-dev).",
    "Une table de l'app utilisait un type de donnée que le socle n'autorise pas ; Claude prend "
    "la forme prévue.",
)


# Constat dont le détail donne déjà la forme admise (f(*…), annotation en texte, format, tampon,
# motif…) et qui ne porte pas sur un import : le remède général de la règle
# (liste blanche des modules, socle.http pour le réseau…) y serait hors sujet.
FORME_DONNEE = "Un vrai besoin hors de cette forme passe par un dev (make demande-dev)."

# Nom de sqlalchemy refusé dans un dépôt : le remède général de S14 (« écris la
# requête dans un dépôt ») serait déjà fait ; le besoin est souvent de partager une condition.
REQUETE_DANS_UN_DEPOT = Message(
    "Dans un dépôt, une requête part toujours de self.requete() (ou self.requete_a_moi()), qui "
    "porte la portée, avec les noms admis (and_, or_, func, desc…), jamais du SQL en texte ni "
    "self._session ; Select, select et ColumnElement ne s'importent pas (une requête construite "
    "à part échapperait à la portée). Pour une même condition dans plusieurs méthodes : une "
    "méthode du dépôt qui prend la période ou le statut en paramètres et rend le résultat (une "
    "Page par self.paginer, une liste par self.lister, des totaux par self.agreger), appelée "
    "par chaque service ou page ; sinon, répète la condition dans chaque méthode.",
    CATALOGUE["S14"].phrase,
)

# httpx, requests… importés dans un test : le remède du réseau (socle.http)
# serait hors sujet.
REPONSE_DANS_UN_TEST = (
    "Un test ne fait aucune requête réseau : le client de test (TestClient des fixtures essai, "
    "autre, client, connecte(…)) appelle l'app directement. Une aide de test qui envoie une "
    "requête rend ce que le test vérifie (statut et texte : -> tuple[int, str], avec "
    "reponse.status_code et reponse.text), ou fait elle-même ses assert ; elle n'annote pas la "
    "réponse par httpx."
)

# voir_tout ou ecrire_commun hors d'un dépôt : le remède de S12 (état partagé)
# serait hors sujet.
REGLE_D_ACCES_HORS_DEPOT = Message(
    "Un champ qui n'est pas une règle d'accès porte un autre nom (toutes: bool) ou s'annote "
    "bool (voir_tout: bool = False, dans un formulaire ou une @dataclass).",
    "Une règle d'accès était déclarée ailleurs que dans un dépôt ; Claude la range dans le dépôt "
    "ou renomme le champ.",
)


def constat_forme(code: str, chemin: str, ligne: int, detail: str) -> Constat:
    """Constat dont le détail donne la forme admise : remède court (FORME_DONNEE), phrase de la
    règle."""
    return constat_propre(
        code, chemin, ligne, detail, Message(FORME_DONNEE, CATALOGUE[code].phrase)
    )


def constat_propre(
    code: str, chemin: str, ligne: int, detail: str, message: Message, niveau: str = BLOQUANT
) -> Constat:
    """Constat dont le remède et la phrase sont propres au cas (PAGE_EN_COURS…)."""
    assert code in CATALOGUE
    return Constat(
        chemin=chemin,
        ligne=max(ligne, 0),
        code=code,
        niveau=niveau,
        message=f"{detail} {message.remede}",
        phrase=message.phrase,
    )
