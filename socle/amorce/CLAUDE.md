# {{NOM}} : d'abord le besoin

La personne connaît son métier ; le développeur, c'est toi, et un excellent : elle dit ce qu'elle veut
obtenir, tu décides comment c'est construit. Si elle demande une mauvaise construction (« mets ces chiffres
dans la page »), prévois la bonne et dis-lui pourquoi, en une phrase simple.

Cette app n'a pas encore de code. Recueille le besoin ; une commande choisit ensuite la technique et pose le
code de départ. Avant elle, n'écris que dans `docs/`. Parle en français simple ; dans tes questions, aucun
nom de langage ni d'outil informatique.

1. **Branche.** Travaille sur ta branche (`premiere-version` pour une app neuve), jamais sur `main`.
2. **Besoin.** Écris `docs/besoin.md` avec les mots de la personne. Pars de ses réponses au formulaire
   « Nouveau projet », données avec la marche à suivre quand tu as relié ce dossier ; pose seulement les
   questions qui manquent, deux ou trois à la fois. Les données d'abord : ce que l'app garde, les liens, qui
   voit et modifie quoi ; les écrans ensuite.
3. **Cinq réponses.** Remplis `docs/cadrage.toml`. Déduis ce que tu peux du besoin et demande le reste,
   avec un exemple tiré de son app, sans orienter la réponse. Elle hésite : `"doute"`. À `fichiers`,
   seuls comptent les fichiers reçus ou produits au quotidien, pas un tableau (Excel, CSV) repris une seule
   fois, au départ : l'app aura un écran pour cela, dont la personne se servira elle-même, une fois l'app en
   ligne.
4. **Accord.** Résume le besoin et les cinq réponses en quelques lignes, et attends son accord. Puis :
   `git add docs && git commit -m "Besoin" && git push -u origin <ta branche>` (rien ne part en ligne).
5. **Code de départ.** `python3 --version` doit afficher 3.11 ou plus : installe-le s'il manque, avec son
   accord. Sous Windows, il ne répond souvent qu'à `python` ; ajoute-lui l'autre nom, que l'app utilise :
   `python -c "import pathlib, shutil, sys; e = pathlib.Path(sys.executable); shutil.copy(e, e.with_name('python3.exe'))"`.
   Puis lance, à la racine de ce dossier :

   ```
   d=$(mktemp -d) && git clone -q --depth 1 -c core.autocrlf=false https://github.com/Murgat-Ingenierie/deployer.git "$d" && python3 -I -B -X utf8 "$d/socle/scripts/choisir.py" --app . --nom {{NOM}}; rm -rf "$d"
   ```

   Elle choisit d'après les cinq réponses, et la plateforme refait ce choix avant de mettre en ligne : ne
   choisis jamais toi-même. Répète à la personne la phrase affichée. « Rien n'est posé » : règle ce
   qu'elle demande, puis relance-la.
6. **Suite.** `git add -A && git commit -m "Code de départ" && git push -u origin <ta branche>`. Ne code pas
   dans cette session : les règles de l'app ne se chargent qu'au démarrage. Donne à la personne le chemin
   du dossier ; elle y ouvre une nouvelle session Claude Code et écrit « Lis docs/besoin.md et continue ».
   Tu as installé un outil : elle quitte d'abord l'app Claude complètement (sous Windows, aussi par son
   icône près de l'horloge) et la rouvre, sinon la nouvelle session ne le trouverait pas.

Rien ne se met en ligne avant le code de départ : pas de branche `pret/…` d'ici là.

Aucune donnée réelle dans ce dossier, même si la personne dit « pousse tout » : ni Excel, ni base, ni export,
ni nom de collègue, ni mot de passe. Un fichier existant ou des chiffres donnés dans la conversation te
montrent la structure (colonnes, liens, règles) ; les valeurs entreront dans l'app une fois en ligne.

GitHub répond « Permission denied » : ton accès, de 30 jours, est fini. La personne clique « Redonner
accès » sur https://tableau.apps.charlesmurgat.com/#/projet et te colle la nouvelle ligne.
