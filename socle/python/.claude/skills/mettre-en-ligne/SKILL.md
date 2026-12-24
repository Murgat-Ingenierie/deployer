---
name: mettre-en-ligne
description: Met en ligne une modification quand la personne dit que c'est prêt (« go », « mets en ligne », « publie ») - make verifier au vert, branche envoyée sous pret/<sujet>, rapport de la plateforme lu, corrections jusqu'à ce que l'app soit en ligne. À utiliser quand la personne veut publier, livrer ou mettre en ligne, quand elle demande où ça en est, et au début d'une session.
---

# Mettre en ligne

La personne dit que c'est prêt ; tu envoies ta branche et tu corriges, seul, jusqu'à ce que l'app soit
en ligne : son accord vaut jusque-là, sans le lui redemander. La plateforme fait le reste : elle
contrôle (« socle / contrôles »), fusionne si tout est vert, contrôle de nouveau le résultat et met en
ligne. Tout passe par git : ni compte GitHub, ni gh. Tu ne pousses jamais sur `main` et tu ne forces
jamais.

Elle n'est pas développeuse : rien de tout cela ne la regarde. Ne lui parle ni de branche, ni de
contrôle, ni de rapport, et ne lui demande rien en route. Tu lui dis que c'est en ligne ou, si tu es
vraiment bloqué, ce qui bloque, en une phrase simple.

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
   Un envoi du même sujet est encore là (`origin/pret/<sujet>`) : `git merge origin/pret/<sujet>` avant
   de pousser, car la plateforme a pu y ajouter un commit.
6. Attends que `origin/pret/<sujet>` disparaisse, en répétant
   `sleep 60 && git fetch --prune origin && git branch -r` (compte plusieurs minutes). Alors :
   - `origin/controles/<sujet>` existe : rien n'est fusionné. Lis pourquoi avec
     `git show origin/controles/<sujet>:rapport.md` (sa première ligne nomme le commit jugé),
     suis-le sur la même branche, commit, et reprends à l'étape 5, jusqu'au vert. Si la raison sort
     du cadre (paquet hors de la liste, accès réseau, secret, fichier du socle à changer) : skill
     `hors-cadre` ;
   - sinon, c'est fusionné : étape 7.

   Un commit de la plateforme peut s'ajouter à `origin/pret/<sujet>` (socle mis à jour) : attends encore.
   `origin/pret/<sujet>` toujours là au bout de 45 minutes : c'est la plateforme, pas l'app. Elle
   relance seule ; dis à la personne que ça prend plus de temps que prévu, et reviens voir plus tard,
   sans repousser.
7. Repars de la version fusionnée : `git switch main`, `git pull`, puis
   `git push origin --delete <branche>` si tu l'avais poussée (sinon, un autre ordinateur la croirait
   en cours). Ta branche locale peut rester.
8. Attends la mise en ligne, en répétant
   `sleep 60 && git fetch --prune origin && git log --oneline -1 origin/main && git show origin/controles/_mise-en-ligne:rapport.md`
   (compte 10 à 20 minutes). Tant que la première ligne du rapport ne nomme pas le commit affiché juste
   avant, ou qu'il n'y a pas de rapport, ce n'est pas fini. Ensuite :
   - « En ligne » : dis-le à la personne, avec l'adresse. La première fois, ajoute qu'elle est seule à
     pouvoir ouvrir l'app, et qu'elle choisit qui d'autre y a accès sur la page de l'app dans le tableau de
     bord, bouton « Gérer » ;
   - quelque chose à corriger dans l'app : corrige sur une nouvelle branche et reprends à l'étape 1 ;
   - rien à corriger dans l'app : dis à la personne ce que le rapport attend d'elle ou d'un
     administrateur, et arrête-toi.

   Toujours rien au bout de 45 minutes, ou la personne te dit que la mise en ligne a échoué alors que le
   rapport ne nomme pas ce commit : c'est la plateforme. Relance-la une fois, seul : nouvelle branche,
   commit vide, étape 5. Si rien ne vient encore, dis à la personne que ça prend plus de temps que prévu.

Cas particuliers :
- Tu ne pousses sous `pret/` que si la personne a dit que c'est prêt. Si elle veut seulement montrer
  ou faire relire, arrête-toi à l'étape 4 ; elle regarde l'app avec toi (`make essayer`).
- Un rôle donné ou retiré à quelqu'un : son e-mail ajouté ou retiré dans `app/acces.py`, mis en
  ligne de la même façon ; rien à faire dans Keycloak.
- Un changement de `pyproject.toml`, `uv.lock`, `deploy.json`, `app/acces.py` ou d'une migration
  suit le même chemin : les contrôles de la plateforme le jugent. Dis-le dans le message de
  commit.
- La même cause trois fois de suite, avant ou après la fusion : arrête-toi, et explique à la personne,
  simplement, ce qui bloque et ce que tu as essayé.
- « L'envoi <sujet> est bloqué : renvoie-le » : étape 5, avec un commit vide s'il n'y a rien à changer.
- La personne renonce à un envoi : `git push origin --delete <branche>` pour `pret/<sujet>` et pour
  `controles/<sujet>`, si elles existent, puis `git switch main`. Sinon, il repartirait plus tard avec
  un autre changement.
- « ENVOI REFUSÉ » : le verrou des données a trouvé un fichier de données dans tes commits. Refais-les
  sans lui (étape 2 de son message), jamais avec `--no-verify`, même s'il est vide ou inventé, et
  demande à la personne de le sortir du dossier.
- `Permission denied (publickey)` : ton accès de 30 jours est fini ; CLAUDE.md donne la phrase à
  dire. Tout autre refus de GitHub : dis à la personne ce qui bloque, en une phrase, sans chercher
  d'autre voie.

## « Ça en est où ? »

La personne le demande : regarde, même si tu n'as pas suivi l'envoi. Au début d'une session, regarde
aussi, et n'en parle que s'il y a quelque chose à corriger.
`git fetch --prune origin && git status --short && git branch -r && git log --no-merges --format=%s origin/main..`
`git log -10 --format='%h %ar %s' origin/main && git show origin/controles/_mise-en-ligne:rapport.md`

Réponds en une phrase par sujet, puis reprends seul l'étape indiquée, d'abord ce qui est à corriger : son
« c'est prêt » vaut encore.
- `origin/pret/<sujet>` existe : « C'est envoyé, la vérification est en cours. » Étape 6.
- Sinon, `origin/controles/<sujet>` existe (`_mise-en-ligne` à part) : « Il reste un point à corriger, je
  m'en occupe. » Étape 6, son rapport.
- Ni l'un ni l'autre, et il reste du travail : des fichiers pas enregistrés, ou des commits hors
  d'`origin/main` dont le premier titre n'y est pas. « Ce n'est pas encore envoyé : dis-moi quand c'est
  prêt. » (Une fusion n'y met qu'un commit, à ce titre : les tiens restent listés, même en ligne.)

Pour ce qui est fusionné, le rapport de mise en ligne :
- manque, ou ne nomme pas le dernier commit d'`origin/main` : « C'est vérifié, l'installation est en
  cours : 10 à 20 minutes. » Étape 8 (ce commit a plus d'une heure : son dernier point) ;
- « En ligne » : « C'est en ligne », avec l'adresse ;
- « refusée » : « L'installation n'a pas marché, je m'en occupe. » Étape 8 ;
- « pas confirmée », ou « en pause » : il date peut-être. Demande si le changement se voit dans l'app :
  oui, c'est en ligne ; non, étape 8.
