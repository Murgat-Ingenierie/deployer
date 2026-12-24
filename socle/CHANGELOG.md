# Journal des versions

Une section par version publiée. Les changements à venir s'écrivent sous « Non publié » ;
`scripts/publier.py --version X.Y.Z` transforme cette section en section datée de la version.

## Non publié

- Mise en ligne suivie jusqu'au bout : l'issue est toujours sur `controles/_mise-en-ligne` (en ligne, refusée,
  pas confirmée par le serveur). Le Claude de l'app l'attend et corrige seul, sans jargon, jusqu'à ce que l'app
  soit en ligne ; il répond à « ça en est où ? » d'après git, et reprend un envoi refusé à la session suivante.
- La PR d'une app dit ses contrôles réussis, avec le lien de leur passage : GitHub y affiche « Checks 0 ».
- Socle changé depuis la pose d'une app : le deployer l'y met à jour lui-même avant ses contrôles, si l'app n'y
  a rien changé. `poser_socle.py --mise-a-jour` ne remet plus un exemple retiré de l'app.
- Sous Windows : les contrôles de la session et `socle_check` écrivent en UTF-8 (leurs accents les faisaient
  planter, et la garde laissait alors passer un nom refusé) ; les tests Next.js ferment la base avant
  d'effacer leur dossier ; la consigne de départ ajoute `python3` quand Python ne répond qu'à `python`.
- Next.js : Node 26.12 suffit sur le poste (celui que donne winget) ; l'image garde le sien.
- Données écrites dans le code refusées dès l'écriture (S29, Python) : liste ou tableau de plus de 30
  valeurs (code, script, bloc d'un gabarit), gabarit de plus de 10 cellules ou montants écrits en dur, texte
  de plus de 2 000 caractères ou de plus de 30 nombres (CSV, JSON). Un nom de code (champ, type, statut) ne
  compte pas. Seuils `[donnees]` de `seuils.toml`, piège 092.
- Consignes Python et amorce : Claude est le développeur de l'app et en décide la construction ; aucune
  donnée dans le code, ni un taux ou un barème qui change ; les données avant les écrans ; se relire avant
  « c'est fini ».
- Un tableau existant (Excel, CSV) repris une seule fois, au départ, ne décide pas de la technique : seuls
  les fichiers du quotidien comptent dans `fichiers`. L'app a un écran pour cela, dont la personne se sert
  elle-même une fois l'app en ligne : envoi du fichier en Python, lignes collées en Next.js.
- Next.js : mêmes consignes, et ESLint refuse les données écrites dans le code (`scripts/donnees.mjs`, mêmes
  seuils `[donnees]`).
- Next.js : un refus annule maintenant tout ce que l'action a écrit.
- Next.js pour les apps simples (`nextjs/`, cinq réponses « non ») : la portée des données est tenue par
  SQLite (vues et déclencheurs par personne), les paquets sont ceux du socle, et `npm run verifier` fait
  tous les contrôles. Témoin `temoins/nextjs/`, pièges `pieges/nextjs/`, un job de plus dans la CI.
- `commun/` : hooks, noms de variables réservés et fins de ligne (`.gitattributes` : sous Windows, git les
  changeait et la zone socle paraissait modifiée), posés dans toute app ; ce qui dépend de la technique est
  dans `_technique.py`.
- Verrou des données (`pre-push`) fourni avec l'app et posé par `choisir.py` s'il manque : seul crochet git
  actif que la garde admet.
- `docs/` d'une app n'admet plus que `.md` et `.toml` : une donnée réelle n'a pas sa place dans le dépôt.
- Nouveau projet : le dépôt part sans code, avec de quoi recueillir le besoin (`amorce/` : `CLAUDE.md`,
  `docs/besoin.md`, `docs/cadrage.toml`). Ensuite `scripts/choisir.py` choisit la technique d'après
  les cinq réponses, vérifie ses outils, pose son code de départ et dit pourquoi en une phrase. La
  porte refait ce choix (C03) et refuse un dépôt sans code de départ ; une app en ligne garde sa
  technique (`cadrage.py --en-ligne`). Techniques disponibles : `STACKS` de `scripts/poser_socle.py`,
  seule liste. Retirés de l'amorce : garde, réglages, Makefile, `.amorce/`, `.squelette/`, gh.
- Import d'un fichier Excel ou d'une photo seule : `test_saisies` envoie l'exemple de la page en vrai
  classeur (tableau « a;b », si l'app a openpyxl) ou en octets d'image ; `zipfile.BadZipFile` admis pour
  refuser un classeur abîmé. `choisir.py` vérifie aussi la version de Node.
- `make verifier` passe sur un vrai poste : ruff ne lit plus `.cache/` (le cache de uv, propre à l'app).
- Mise en ligne sans compte GitHub ni gh : quand la personne dit que c'est prêt, le Claude de
  l'app pousse `git push origin HEAD:pret/<sujet>` ; la plateforme contrôle, puis fusionne, ou
  écrit un rapport sur la branche `controles/<sujet>`, qu'il lit et corrige (skill
  `mettre-en-ligne`). Échec après la fusion : rapport sur `controles/_mise-en-ligne`. Plus de
  clic du gestionnaire, plus de commande « ! » à faire taper.
- App « du socle » : reconnue à la description de son dépôt GitHub, plus à `.squelette/`.
- Consignes de l'app : besoin écrit dans `docs/besoin.md`, et accepté par la personne, avant de
  coder ; accès de 30 jours fini, la phrase à dire et la ligne à suivre.
- `uv.lock` fourni avec le squelette, au nom de l'app (`python/uv.lock`, jamais écrasé dans une
  app), et versionné pour le témoin : une app neuve n'a plus à lancer `make verrou`.
- Contrôles lancés par le deployer, avec le socle de son dépôt (dossier `socle/`), sur chaque
  branche prête puis sur le commit fusionné : les apps n'ont plus aucun workflow. Retirés : le workflow
  réutilisable, la porte d'organisation, l'action `outils`, l'appelant des apps,
  dependabot, et l'option `--organisation` de `publier.py`. `cadrage.py --porte` compare
  maintenant la zone socle de l'app au socle donné (S03) ; C05 refuse tout
  `.github/workflows` ; C02 n'admet que la version du socle qui contrôle. `controler.sh` écrit,
  avec `SOCLE_RESUME`, le résumé Markdown des échecs pour le rapport (`outillage/resume.py`).
  Une app posée retire ses anciens fichiers par `poser_socle.py --mise-a-jour`.
- Garde : `git push` seul admis hors de `main` (`push.default` simple ou current), et
  `git push origin --delete <branche>`, hors de `main` ; gh refusé en entier. Admis pour l'accès
  de 30 jours : `core.sshCommand` à la valeur exacte que pose la plateforme, et les lignes exactes
  de `relier.txt`. Les hooks lisent leur entrée en UTF-8 (sous Windows, un guillemet courbe
  mettait la garde en panne). Claude supprime lui-même (`rm`) un fichier de consignes ou un lien
  signalé hors de sa place. Une panne de la garde laisse passer l'action en prévenant la
  personne ; un refus reste un refus.
- Garde, après relecture : `git push` seul refusé dès qu'un réglage que git suit avant
  `push.default` est posé (`remote.<d>.push`, `remote.<d>.mirror`, `branch.<b>.pushRemote`,
  `remote.pushDefault`, configuration globale comprise) ; un chemin signalé avec une espace se supprime entre apostrophes ou
  guillemets ; une app trop grosse pour être parcourue (plus de 200 000 entrées) laisse Claude
  vider `.cache` et `.venv`, comme le message le dit. Le gabarit `docs/besoin.md`
  note les rôles par fonction, sans nom ni e-mail.
- Aucun réglage de poste supposé : bloc `sandbox` et `onFailure` retirés des réglages de
  l'app ; `docs/sessions-claude.md` ne demande plus de réglages gérés ni de compte
  dédié ; `make remettre` demande un dev si le poste refuse l'écriture.
- Rôles tenus dans l'app : `app/acces.py` liste, par e-mail, les personnes de chaque rôle
  (`Role("…", personnes=("paul@…",))`) et les admins de l'app (`roles(admins=(…), …)`) ; un
  changement se met en ligne comme le reste du code. Keycloak ne donne plus que l'e-mail et l'admin de la plateforme
  (`role:<ROLE_ADMIN>`) : `role:app-<nom>:<rôle>` et `aussi=` sont retirés. Adresses vérifiées
  à l'import et par S19 (adresse entière, une fois, en tuple écrit en clair). Les tests donnent
  les rôles par `connecte()`, pris seulement en essais. `make essayer` refuse `roles=` : les
  rôles d'une adresse sont ceux de `app/acces.py`.

## 0.1.0 — 2026-12-15

Première version, pour le pilote. Python seulement : Next.js viendra après. Les contrôles sont
des listes blanches de formes : ce qui n'est pas admis est refusé, avec la forme à employer. Les
noms sont résolus plutôt que comparés, et ce qui peut se garantir à l'exécution l'est.

- Amorce : dépôt « sans code » où Claude cadre le besoin (cinq questions, `docs/` seulement) et
  propose une stack (Python pour tous en v0.1).
- Squelette Python : FastAPI, SQLAlchemy, Jinja et htmx derrière le socle. Identité lue dans les
  en-têtes de la plateforme ; routes fermées par défaut (401 sans identité, chemin inconnu
  compris) ; GET sans écriture ; même origine pour les écritures ; en-têtes de sécurité, corps
  borné à 10 Mio.
- Portée de chaque personne garantie par la session de la requête : forme de la requête
  vérifiée à l'entrée (tables et colonnes nues, FROM implicite, jointure complète refusés) ;
  valeur de la condition de portée jamais remplacée (`.params()` et paramètres d'exécution
  refusés, valeurs finales vérifiées après compilation et après le traitement du type) ;
  fonctions et opérateurs SQL en liste blanche (`now`, `concat`, `random`… compris), motif de
  `LIKE` fixe et borné, clés JSON fixes, pour qu'aucune erreur ne dépende de la ligne d'autrui ;
  SQL émis vérifié (chaque table protégée de chaque SELECT porte la condition de la personne).
  SQL brut refusé ; écritures contrôlées au flush, recopies vers un objet commun comprises (texte
  privé, ou nom tiré de l'e-mail d'une personne ; valeurs fixées par le code admises ; e-mail
  d'un tiers d'un seul mot ignoré ; fichier d'un objet privé, par son empreinte) ; modèles revérifiés à chaque changement, types de colonne
  du socle ou de SQLAlchemy seulement. Chaque refus des valeurs imposées dit sa couche (entrée,
  exécution, résultat).
- Rôles : `exiger("valideur", "compta")` ouvre une route à plusieurs rôles, dont l'un suffit ;
  `voir_tout` et `ecrire_commun` acceptent un rôle ou un tuple de rôles, la même règle dans
  chaque dépôt d'un modèle ; le 403 d'une écriture commune journalise sa raison et nomme
  `ecrire_commun`.
- Dépôts : aucune lecture ne coupe en silence : `lister()` lève `TropDeLignes` (nom public,
  importable par l'app et les tests) au-delà de 500 lignes, avec les formes admises
  (`paginer`, `compter`, `somme`, `agreger`, `exporter`, `lister(limite=N)`). `agreger()` :
  agrégation groupée sous la portée (500 groupes au plus), par colonne, par expression (par
  mois) ou par `.label()`, jointure comprise. `exporter()` : export complet, lu par lots de 500
  sous la portée, 20 000 lignes au plus. `obtenir(…, charger=(Modele.lien,))` charge les
  relations sous la portée ; `requete_a_moi()` rend les objets de la personne, même pour un
  rôle qui voit tout ; `a_un_fichier()` dit si un fichier est joint sans le lire.
- Fichiers (`socle.fichiers`) : `colonne_fichier()` garde un fichier envoyé en base (colonne
  différée, jamais chargée avec l'objet ni par une option, jamais sélectionnée ni agrégée),
  `lire_envoi` le reçoit (5 Mio au plus, type reconnu à ses premiers octets, refus au champ ;
  `None` pour un fichier facultatif non choisi), `Depot.fichier` le relit sous la portée et
  `vue.telecharger` le rend ; un fichier calculé (export CSV, Excel, PDF) se rend de même
  (20 Mio au plus ; 5 Mio en base). Un objet commun ne garde jamais le fichier d'un objet
  privé ; dans une requête qui a lu des données privées, il ne garde que le fichier envoyé par
  le formulaire de la requête, et une requête qui lit un fichier privé n'en écrit aucun (refus
  au flush). Un formulaire, un
  fichier et un choix vont dans la même route ; un formulaire peut importer la `StrEnum` d'un
  modèle. Colonne `LargeBinary` ou fichier non différé refusés au démarrage.
- Pages : la pagination du socle garde les filtres de la liste (`parametres=`) ;
  `vue.rediriger` refuse une adresse hors de l'app ; `socle.http` refuse avant toute connexion
  un hôte non déclaré, un délai hors bornes ou un type de contenu sur plusieurs lignes.
- Migrations : en plus de socle_check (aucune ligne lue, colonnes de portée seulement à la
  création de leur table, opération d'alembic seule sur sa ligne, données de départ d'une table
  commune en valeurs écrites), une barrière d'exécution (`socle/barriere_migrations.py`, posée
  par `migrations/env.py`) juge chaque instruction envoyée à SQLite, en CI, sous pytest, pour
  `make migration` et au démarrage : lecture d'une table privée qui recopie ou rend des lignes,
  écriture de `proprietaire`, colonne de portée à valeur par défaut, renommage d'une table
  privée, vues, déclencheurs, `ATTACH`… refusés ; un refus ne se rattrape pas. La connexion
  brute est fermée : une migration n'a que `upgrade()` et `downgrade()`, des `default=` écrits
  et aucun nom qui mène à la connexion (S11) ; une valeur par défaut calculée en Python est
  refusée avant de tourner ; la barrière vérifie avant chaque instruction que l'autorisation,
  le schéma, la transaction et les fonctions SQL n'ont pas changé hors de SQLAlchemy. Les
  décisions de la barrière ont leurs mutants dans les tests du dépôt.
- Cadre vérifié au démarrage : modules du socle figés, classes du socle et du cadre (Starlette,
  FastAPI) relevées, middlewares et leurs réglages, pile, routes, état complet du bac à sable
  des gabarits et des fichiers statiques. Modèles, formulaires, routeurs et dépendances des
  routes gelés après `creer_app` (attributs du `Dependant` compris). Gabarits Jinja dans un bac à sable qui n'admet qu'une liste
  fermée d'appels ; formulaires qui ne lisent jamais les attributs d'un objet, quel que soit le
  point d'entrée.
- Noms de variables réservés dans une source unique (`python/.squelette/variables_reservees.toml`,
  version 1 : motif, noms, préfixes, sous-chaînes), lue par socle_check, la CI, la porte,
  `make migration`, `make essayer` et l'app au démarrage (l'image porte le fichier).
- Tests imposés (100 fonctions, 106 cas) : fermé par défaut, rôles (garde à plusieurs rôles
  comprise), objets d'autrui (textes et fichiers d'essai), saisies par formulaire (jamais
  recopiées ni montrées à autrui ; nombres essayés selon leur champ, `max_digits` compris ;
  identifiants existants essayés d'abord pour un choix, à chaque route de création ; exemple
  déclaré envoyé à un champ dont le validateur refuse le texte d'essai ; formulaire, fichier facultatif et
  choix dans la même route ; choix fixes jamais pris pour des noms ; raison du refus lue dans
  la page), portée (formes courantes admises, type maison refusé, valeur comparée après son
  type, recopies, règles d'accès en tuple), intégrité du cadre, déclarations gelées, variables
  réservées, GET sans écriture, en-têtes, redirection interne seulement, sorties réseau
  refusées avant la connexion, même origine, écritures simultanées, performances, volumes (501
  lignes par table, agrégation par mois et jointe sous la portée, export complet, pagination
  qui garde les filtres), fichiers (taille bornée, jamais chargés par une liste ni par une
  option, introuvables pour autrui, jamais gardés par un objet commun, ni calculés ni lus d'un
  objet privé) ; parcours jamais vides en silence, liens lus sur une page servie suivis d'abord,
  essai et autre connectés avec les rôles qu'aucun `voir_tout` ne cite, paramètres texte essayés aussi avec l'e-mail de chaque personne d'essai,
  exception de page rendue en échec explicite ; données fictives sans hasard, fichiers d'essai
  au contenu propre à chaque ligne.
- socle_check : structure en liste fermée, zone socle figée par manifeste, liste blanche des
  imports, des valeurs de module et des décorateurs (noms qualifiés, résolus par les imports),
  des mots-clés de route, des arguments dépliés, des mots-clés de fichier et des appels dans les
  gabarits (lexeur fidèle à Jinja) ; classes et routeurs jamais employés comme des valeurs ;
  formes pandas limitées ; tout type lu comme une annotation, où qu'il soit écrit (alias, `type
  X = …`, `TypeVar`…), seul `T` d'`Annotated[T, …]` étant un type ; d'un module de l'app, seuls
  ses propres noms s'importent ; migrations qui ne lisent aucune ligne et ne touchent pas aux
  colonnes de portée, SQL en forme et en positions listées ; miroir statique des refus de la
  portée (`.params()`, fonctions SQL) ; méthodes HTTP autres que GET et POST refusées dès la
  lecture ; colonne binaire renvoyée à la forme du fichier envoyé ; migrations sans code
  Python appelé avec la connexion ; un nom du socle importé du mauvais module reçoit son
  module ; `UploadFile` jamais construit par l'app ; règles S01 à S28, seuils de taille et de complexité, couverture par fichier et en
  taux global, contrôle de `uv.lock`.
- CI centrale : workflow réutilisable (cadrage, statique sans exécuter le code de l'app, mypy et
  tests en conteneur sans réseau, tests imposés et tests métier dans deux processus, couverture
  combinée, exécution et boîte noire), porte d'organisation (`porte.yml`, variables de
  `deploy.json` comprises), CI du socle avec pièges, mutants (chacun contrôlé sur l'app sans
  mutation) et inventaire des tests imposés, des gardes et décideurs du socle et des asserts ;
  job des pièges en 8 tranches parallèles réparties par budget de durée, un mutant ne relançant
  que ses tests nommés ; verdict du banc des pièges essayé ; essais optionnels relancés en CI
  avec les paquets épinglés du témoin ; versions canoniques (X.Y.Z sans zéro de tête) partout.
- Session de Claude dans une app : consignes qui donnent la forme admise de chaque refus, dont
  les blocs de code sont contrôlés par les tests du dépôt ; sandbox ; garde qui n'admet qu'un
  sous-langage de bash (programmes et options en liste fermée, git par sous-commande sans
  écriture de fichier, pas de curl), `.git` revérifié avant chaque commande, liens symboliques
  qui sortent de l'app bloqués ; contrôles après écriture et en fin de tour ; `make page` (page
  complète, page sur une table qui existe avec `modele=`, page sans table avec `sans_table=1` ;
  un seul à la fois, tout ou rien par comparaison avant échange, reprenable), `make migration`
  (valeurs fictives jamais exportées), `make essayer`, `make verifier` (comme la CI),
  `make verrou` (sans construire de paquet), `make remettre` ; `uv run pytest` avec ses
  options de lecture.
- Témoin (demandes privées avec justificatif facultatif, budgets communs écrits par un rôle,
  relation entre les deux, synthèse, bilans par mois et par budget et export CSV calculés dans
  le dépôt, rôles `valideur` et `compta`), 107 pièges (87 statiques, 20 d'exécution ; 8 en
  profondeur) et 157 mutants : le témoin passe tous les contrôles, chaque piège échoue pour sa
  raison (un test nommé échoue par un assert désigné par son motif, ou la barrière refuse la
  migration), chaque mutant est tué ; chaque test imposé et chaque garde ou décideur du socle
  (184) a ses mutants, ses pièges ou une exemption écrite (`pieges/python/INVENTAIRE.toml`).
  Tests du dépôt : 736 (21 sautés sans les variables des essais optionnels ni fastapi dans
  l'interpréteur).
- Scripts : pose et mise à jour reprenables, assemblage, référentiel (avec la source des
  variables réservées), publication rejouable.
- Documents pour la plateforme : prérequis bloquants avant la première app
  (`docs/prerequis-plateforme.md`) et réglages gérés des machines de session
  (`docs/sessions-claude.md`). Limites connues : `ARCHITECTURE.md` §13 (aucune critique) ;
  conditions du pilote : `README.md`.
