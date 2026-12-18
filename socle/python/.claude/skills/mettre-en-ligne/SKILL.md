---
name: mettre-en-ligne
description: Prépare la mise en ligne d'une modification - contrôles verts, commit sur une branche, demande de fusion (PR) - puis explique à la personne le clic final dans le tableau de la plateforme. À utiliser quand la personne veut publier, livrer ou mettre en ligne.
---

# Mettre en ligne

Tu prépares ; la plateforme publie. Tu ne fusionnes jamais et tu ne pousses jamais sur `main`.

1. `make verifier` : tout doit être vert. Sinon, corrige d'abord (sans faire taire un contrôle).
2. Si tu es sur `main`, crée une branche parlante : `git switch -c <sujet-court>`.
3. `git add` des fichiers concernés, puis `git commit -m "<ce qui change, en français>"`. Le
   message dit ce qui change pour les personnes, les rôles concernés, une migration éventuelle ;
   sur plusieurs lignes, seule la forme `git commit -m "$(cat <<'EOF'` … `EOF` `)"` est admise
   (sans parenthèse dans le message).
4. `git push -u origin <branche>` (jamais `--force`).
5. Ouvre la demande de fusion vers `main` : `gh pr create --fill` (titre et description viennent
   des messages de commit ; pas de heredoc ni de `$(...)` pour `--body`).
   Dans la sandbox, `git push` et `gh` n'ont pas les accès de la personne : s'ils échouent pour
   cette raison, demande-lui de taper elle-même, dans Claude Code, `!git push -u origin <branche>`
   puis `!gh pr create --fill` (le `!` lance la commande hors de la sandbox, en son nom).
6. Attends le résultat des contrôles de la PR (`gh pr checks`). S'ils sont rouges, lis le
   message, corrige sur la même branche, pousse à nouveau.
7. Quand c'est vert, dis à la personne, simplement : « La modification est prête. La personne qui
   gère l'app la met en ligne d'un clic dans le tableau de la plateforme. »

Cas particuliers :
- Un fichier sensible a changé (`deploy.json`, `pyproject.toml`, `app/acces.py`, une migration) :
  préviens la personne qu'un dev devra relire avant la mise en ligne.
- Un nouveau rôle : après la mise en ligne, la personne qui gère l'app l'attribue dans Keycloak.
