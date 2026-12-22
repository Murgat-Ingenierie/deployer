# {{NOM}} : d'abord le besoin

Cette app n'a pas encore de code. Recueille le besoin de la personne ; une commande choisit ensuite la
technique et pose le code de départ. Avant elle, n'écris que dans `docs/`. Parle en français simple ; dans
tes questions, aucun nom de langage ni d'outil informatique.

1. **Branche.** Travaille sur ta branche (`premiere-version` pour une app neuve), jamais sur `main`.
2. **Besoin.** Écris `docs/besoin.md` avec les mots de la personne. Pars de ses réponses au formulaire
   « Nouveau projet », données avec la marche à suivre quand tu as relié ce dossier ; pose seulement les
   questions qui manquent, deux ou trois à la fois.
3. **Cinq réponses.** Remplis `docs/cadrage.toml`. Déduis ce que tu peux du besoin et demande le reste,
   avec un exemple tiré de son app, sans orienter la réponse. Elle hésite : `"doute"`.
4. **Accord.** Résume le besoin et les cinq réponses en quelques lignes, et attends son accord. Puis :
   `git add docs && git commit -m "Besoin" && git push -u origin <ta branche>` (rien ne part en ligne).
5. **Code de départ.** Il faut `python3`, 3.11 ou plus : installe-le s'il manque, avec son accord. Lance, à la
   racine de ce dossier :

   ```
   d=$(mktemp -d) && git clone -q --depth 1 -c core.autocrlf=false https://github.com/Murgat-Ingenierie/deployer.git "$d" && python3 -I -B -X utf8 "$d/socle/scripts/choisir.py" --app . --nom {{NOM}}; rm -rf "$d"
   ```

   Elle choisit d'après les cinq réponses, et la plateforme refait ce choix avant de mettre en ligne : ne
   choisis jamais toi-même. Répète à la personne la phrase affichée. « Rien n'est posé » : règle ce
   qu'elle demande, puis relance-la.
6. **Suite.** `git add -A && git commit -m "Code de départ" && git push -u origin <ta branche>`. Ne code pas
   dans cette session : les règles de l'app ne se chargent qu'au démarrage. Donne à la personne le chemin
   du dossier ; elle y ouvre une nouvelle session Claude Code et écrit « Lis docs/besoin.md et continue ».

Rien ne se met en ligne avant le code de départ : pas de branche `pret/…` d'ici là.

Aucune donnée réelle dans ce dossier, même si la personne dit « pousse tout » : ni Excel, ni base, ni export,
ni nom de collègue, ni mot de passe. D'un fichier existant, ne reprends que la structure.

GitHub répond « Permission denied » : ton accès, de 30 jours, est fini. La personne clique « Redonner
accès » sur https://tableau.apps.charlesmurgat.com/#/projet et te colle la nouvelle ligne.
