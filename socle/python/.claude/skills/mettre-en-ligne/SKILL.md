---
name: mettre-en-ligne
description: Met en ligne une modification quand la personne dit que c'est prêt (« go », « mets en ligne », « publie ») - make verifier au vert, branche envoyée sous pret/<sujet>, rapport de la plateforme lu, corrections jusqu'à la fusion. À utiliser quand la personne veut publier, livrer ou mettre en ligne.
---

# Mettre en ligne

La personne dit que c'est prêt ; tu envoies ta branche et tu corriges jusqu'à la fusion. La
plateforme fait le reste : elle contrôle (« socle / contrôles »), fusionne si tout est vert,
contrôle de nouveau le résultat et met en ligne. Tout passe par git : ni compte GitHub, ni gh. Tu ne
pousses jamais sur `main` et tu ne forces jamais.

1. `make verifier` : tout doit être vert. Sinon, corrige d'abord (sans faire taire un contrôle). S'il
   manque make, uv ou python3 sur ce poste, continue : le rapport de l'étape 6 dira quoi corriger.
2. Si tu es sur `main`, crée une branche parlante : `git switch -c <sujet-court>`.
3. `git add` des fichiers concernés, puis `git commit -m "<ce qui change, en français>"`. La
   première ligne du dernier commit est le titre que lit la personne ; la suite dit les rôles
   concernés, une migration éventuelle. Sur plusieurs lignes, seule la forme
   `git commit -m "$(cat <<'EOF'` … `EOF` `)"` est admise (sans parenthèse dans le message).
4. `git push -u origin <branche>` la première fois, `git push` ensuite : ton travail est gardé sur
   GitHub, rien ne part en ligne.
5. Mets ta branche à jour, puis déclare-la prête : `git fetch --prune origin`,
   `git merge origin/main` (un conflit se règle avec Edit, puis `git add` et un commit), et
   `git push origin HEAD:pret/<sujet>` (`<sujet>` : minuscules sans accent, chiffres, tirets).
6. Attends que `origin/pret/<sujet>` disparaisse, en répétant
   `sleep 60 && git fetch --prune origin && git branch -r` (compte plusieurs minutes). Alors :
   - `origin/controles/<sujet>` existe : rien n'est fusionné. Lis pourquoi avec
     `git show origin/controles/<sujet>:rapport.md` (sa première ligne nomme le commit jugé),
     corrige sur la même branche, commit, et reprends à l'étape 5, jusqu'au vert. Si la raison sort
     du cadre (paquet hors de la liste, accès réseau, secret, fichier du socle à changer) : skill
     `hors-cadre` ;
   - sinon, c'est fusionné : étape 7.

   `origin/pret/<sujet>` encore là au bout de 45 minutes : c'est la plateforme, pas l'app. Elle
   relance seule ; dis-le à la personne et reviens voir plus tard, sans repousser.
7. Repars de la version fusionnée : `git switch main`, `git pull`, puis
   `git push origin --delete <branche>` si tu l'avais poussée (sinon, un autre ordinateur la croirait
   en cours). Ta branche locale peut rester.
8. Dis à la personne, simplement : « C'est parti : ce sera en ligne dans 10 à 20 minutes. » La
   première fois, ajoute qu'elle est seule à pouvoir ouvrir l'app, et qu'elle choisit qui d'autre y a
   accès sur la page de l'app dans le tableau de bord, bouton « Gérer ».

Cas particuliers :
- Tu ne pousses sous `pret/` que si la personne a dit que c'est prêt. Si elle veut seulement montrer
  ou faire relire, arrête-toi à l'étape 4 ; elle regarde l'app avec toi (`make essayer`).
- Un rôle donné ou retiré à quelqu'un : son e-mail ajouté ou retiré dans `app/acces.py`, mis en
  ligne de la même façon ; rien à faire dans Keycloak.
- Un changement de `pyproject.toml`, `uv.lock`, `deploy.json`, `app/acces.py` ou d'une migration
  suit le même chemin : les contrôles de la plateforme le jugent. Dis-le dans le message de
  commit.
- Échec après la fusion : l'ancienne version reste en ligne et la personne qui gère l'app est
  prévenue dans le chat. Après `git fetch --prune origin`, la raison est dans
  `git show origin/controles/_mise-en-ligne:rapport.md`. Corrige sur une nouvelle branche et reprends
  à l'étape 1.
- « ENVOI REFUSÉ » : le verrou des données a trouvé un fichier de données dans tes commits. Refais-les
  sans lui (étape 2 de son message), jamais avec `--no-verify`, même s'il est vide ou inventé, et
  demande à la personne de le sortir du dossier.
- `Permission denied (publickey)` : ton accès de 30 jours est fini ; CLAUDE.md donne la phrase à
  dire. Tout autre refus de GitHub : dis à la personne ce qui bloque, en une phrase, sans chercher
  d'autre voie.
