---
name: ajouter-une-page
description: Ajoute une page à l'app (page complète, page sur une table qui existe, ou page sans table) à partir du générateur du socle. À utiliser dès que la personne veut un nouvel écran, une nouvelle liste ou une nouvelle fiche.
argument-hint: "<ressource, ex. : demandes>"
---

# Ajouter une page

Ressource demandée : $ARGUMENTS (minuscules, sans accent, `_` admis, au pluriel de préférence :
`demandes`, `salles`, `inscriptions`). Si elle manque, propose un nom à la personne.

1. Relis `docs/besoin.md` : quelles données, leurs liens, qui les voit et les modifie, puis ce que
   montre la page. S'il manque (app neuve), écris-le d'abord avec la personne (Write), en quelques
   lignes.
2. Lance `make page nom=<ressource>`. Le générateur crée la tranche complète sur le modèle
   du socle : `app/pages`, `app/services`, `app/depots`, `app/modeles`, `app/formulaires`,
   gabarits, CSS, tests ; il inscrit aussi le routeur dans `app/principal.py`, le modèle dans
   `app/modeles/__init__.py` et le générateur de données fictives. Ne crée pas ces fichiers à
   la main. Si le nom de classe deviné (singulier) est faux ou refusé, relance avec la
   commande que donne le refus. Si la classe est déjà celle d'une table et que la page montre
   cette table, le refus propose `make page nom=<ressource> modele=<Classe>` : prends cette
   commande. Suis la suite qu'il affiche (migration).
   Page sur une table qui existe déjà (autre vue des mêmes lignes : validation, suivi) :
   `make page nom=<ressource> modele=<Classe du modèle>` ; elle réutilise le dépôt du modèle et
   la feuille de style de sa table (`app/static/css/<module du modèle>.css` ; une feuille propre
   si la table n'en a pas) : ni modèle, ni formulaire, ni composant, ni migration. Pour montrer
   une ligne comme la page de la table, importe une macro de `composants/<module du modèle>.html`.
   Si le dépôt du modèle a un `voir_tout`, la page lit toutes les lignes pour ces rôles, et
   make page pose un test de périmètre par rôle (`tests/services/test_<ressource>.py`) qui
   échoue tant que tu n'as pas tranché : un rôle qui ne voit qu'une partie des lignes (« le chef
   ne voit que son service ») reçoit sa condition dans `page()` et `fiche()` du service, et son
   test passe ; un rôle qui voit vraiment tout (la direction) : retire son test.
   Page qui ne montre que des calculs sur d'autres
   tables (synthèse, tableau de bord) : `make page nom=<ressource> sans_table=1` ; écris
   `Resume` et `resume()` dans le service, avec le dépôt d'une autre page passé par
   `fabriquer_service`. Ne supprime rien de ce que make page produit, sauf le test de
   périmètre d'un rôle qui voit vraiment toutes les lignes.
   Un seul `make page` à la fois, jamais en arrière-plan : sur « un autre make page tourne dans
   cette app », attends qu'il ait fini, puis relance la même commande. S'il s'arrête sur
   « écriture interrompue », ou si un dossier `.page-en-cours/` reste (constat S01) : corrige la
   cause donnée puis relance exactement la même commande (celle que nomme le message), qui
   termine le travail ; elle garde tels quels les fichiers retouchés depuis l'arrêt (« Gardés
   tels quels »). Un refus « … a été arrêté en cours d'écriture » : lance d'abord la commande
   qu'il nomme. Si la classe du modèle a été renommée depuis l'arrêt, redonne-lui le nom que
   cite le message, puis relance la même commande, sans `classe=`.
   Ne touche pas à `.page-en-cours/` à la main, sauf comme le dit le message : sans journal,
   supprime le dossier puis relance `make page` si la page manque ; pour abandonner la page,
   supprime le dossier, les fichiers qu'il liste et ce qui la nomme dans les fichiers qu'il cite.
3. Adapte, couche par couche, en gardant la forme générée :
   - modèle : les champs réels (`ModeleProprietaire` si chaque fiche appartient à quelqu'un,
     `ModeleCommun` si tout le monde voit tout : son dépôt nomme alors le rôle qui l'écrit,
     `ecrire_commun = "valideur"` ou `("valideur", "compta")`, sinon seul l'admin de l'app
     l'écrit) ; un fichier joint : `colonne_fichier()` (rules/services-et-depots.md) ;
   - formulaire : champs typés et bornés ;
   - service : les règles métier de `docs/besoin.md`, un `Refus("...")` lisible pour chaque refus
     (`Refus` se définit une fois dans l'app : rules/services-et-depots.md) ;
   - dépôt : requêtes nommées, toujours depuis `self.requete()` ; un total par `compter`,
     `somme` ou `agreger`, jamais `len(self.lister())` ;
   - page : le gestionnaire appelle le service et rend la vue, rien d'autre ;
   - gabarits : textes en français pour la personne, composants du socle pour les champs ;
   - tableau existant à reprendre (Excel, CSV) : une route `/import` de cette page (rules/pages.md,
     `importer`), réservée à qui a le droit (`exiger`), dont la personne se sert elle-même une fois
     l'app en ligne ; jamais ses lignes dans le code.
4. Un rôle nouveau (ex. `valideur`, minuscules et chiffres, sans `_` ni `-`) : déclare-le dans
   `app/acces.py` avec l'e-mail de chaque personne qui l'a (`personnes=`, demande-les à la
   personne), puis `exiger("valideur")` sur la route (plusieurs rôles dont l'un suffit :
   `exiger("valideur", "compta")`) et `moi.a_le_role("valideur")` dans le service.
5. Vérifie ce que le générateur a inscrit : le routeur dans `routeurs=[...]` de
   `app/principal.py`, le modèle dans `app/modeles/__init__.py`.
6. Modèle créé ou changé : `make migration message="ajout des <ressource>"`.
7. Tests : complète `tests/pages/test_<ressource>.py` et `tests/services/test_<ressource>.py`
   (chaque règle, chaque refus, objet d'autrui invisible, rôle manquant refusé).
8. `make verifier` jusqu'au vert et la relecture de `CLAUDE.md` (« Avant de dire « c'est fini » »),
   puis dis à la personne qu'elle peut essayer avec `make essayer`.

Le générateur laisse 30 % de marge sous chaque seuil : si un fichier grossit trop, applique la
skill `ranger` au lieu de tout mettre au même endroit.
