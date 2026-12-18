---
name: mettre-en-ligne
description: Met en ligne une modification quand la personne dit que c'est prêt (« go », « mets en ligne », « publie ») - contrôles verts, branche, demande de fusion (PR), contrôles de la plateforme sur la PR, corrections jusqu'au vert, fusion. À utiliser quand la personne veut publier, livrer ou mettre en ligne.
---

# Mettre en ligne

La personne dit que c'est prêt ; tu fais le reste, jusqu'à la fusion. La plateforme passe ses
contrôles sur la demande de fusion, puis de nouveau sur le commit fusionné, avant la mise en
ligne : ce sont eux qui décident. Tu ne pousses jamais sur `main` et tu ne forces jamais.

1. `make verifier` : tout doit être vert. Sinon, corrige d'abord (sans faire taire un contrôle).
2. Si tu es sur `main`, crée une branche parlante : `git switch -c <sujet-court>`.
3. `git add` des fichiers concernés, puis `git commit -m "<ce qui change, en français>"`. Le
   message dit ce qui change pour les personnes, les rôles concernés, une migration éventuelle ;
   sur plusieurs lignes, seule la forme `git commit -m "$(cat <<'EOF'` … `EOF` `)"` est admise
   (sans parenthèse dans le message).
4. `git push -u origin <branche>` la première fois, `git push` ensuite (jamais `--force`).
5. Ouvre la demande de fusion vers `main` : `gh pr create --fill` (titre et description viennent
   des messages de commit ; pas de heredoc ni de `$(...)` pour `--body`). gh affiche son adresse,
   qui finit par son numéro `<n>`.
6. Attends le résultat des contrôles de la plateforme : `gh pr checks <n> --watch`. Le contrôle
   s'appelle « socle / contrôles » ; c'est la plateforme qui le pose sur la demande de fusion
   (l'app n'a aucun workflow). Il prend quelques minutes. Si gh répond qu'aucun contrôle n'est
   encore annoncé, attends une minute (`sleep 60`) puis relance la même commande. Toujours rien
   au bout de 10 minutes, toujours « en cours » au bout de 45 minutes, ou contrôles « pas allés
   au bout » (souci passager de la plateforme) : relance-les par un commit vide,
   `git commit --allow-empty -m 'Relance des contrôles'` puis `git push`, et reviens à
   l'étape 6. Si cela recommence, dis-le à la personne.
7. Rouge : la plateforme écrit pourquoi dans un commentaire de la demande de fusion :
   `gh pr view <n> --comments` (le commentaire « Contrôles du socle » de la plateforme, mis à
   jour à chaque poussée). Corrige sur la même branche (`make verifier` vert d'abord), commit,
   `git push`, puis reviens à l'étape 6.
   Recommence jusqu'au vert. Si la raison sort du cadre (paquet hors de la liste, accès réseau,
   secret, fichier du socle à changer) : skill `hors-cadre`, et tu ne fusionnes pas.
8. Vert : fusionne, si la personne a dit que c'est prêt : `gh pr merge <n> --squash
   --delete-branch`. Si gh répond que la demande est un brouillon (draft), `gh pr ready <n>`
   d'abord. Puis `git switch main` et `git pull`, pour repartir de la version en ligne.
9. Dis à la personne, simplement : « C'est parti : ce sera en ligne dans 5 à 10 minutes. La
   personne qui gère l'app est prévenue dans le chat. »

Cas particuliers :
- Tu ne fusionnes que si la personne a dit que c'est prêt. Si elle veut seulement montrer ou
  faire relire, arrête-toi à l'étape 6 et donne-lui l'adresse de la demande de fusion.
- Un rôle donné ou retiré à quelqu'un : son e-mail ajouté ou retiré dans `app/acces.py`, mis en
  ligne avec la PR ; rien à faire dans Keycloak.
- Un changement de `pyproject.toml`, `uv.lock`, `deploy.json`, `app/acces.py` ou d'une migration
  suit le même chemin : les contrôles de la plateforme le jugent. Dis-le dans le message de
  commit.
- Après la fusion, la plateforme refait ses contrôles sur le commit fusionné. S'ils échouent,
  rien ne change en ligne : elle l'écrit sur la demande de fusion et prévient la personne qui
  gère l'app. Lis la raison (`gh pr view <n> --comments`), corrige sur une nouvelle branche et
  reprends à l'étape 1.
- `git push` ou `gh` échoue faute d'accès à GitHub : dis à la personne ce qui bloque, en une
  phrase, sans chercher d'autre voie.
