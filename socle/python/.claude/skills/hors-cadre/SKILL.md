---
name: hors-cadre
description: Que faire quand la demande sort du cadre du socle - paquet non autorisé, service extérieur, accès système, fichier du socle à changer, contrôle qui semble faux, refus de la garde. À utiliser au lieu de chercher un contournement.
argument-hint: "<besoin en une phrase>"
---

# Besoin hors cadre

Besoin : $ARGUMENTS

Le cadre protège les données et la plateforme. On ne le contourne jamais : pas de fichier
ailleurs, pas de directive qui fait taire un contrôle, pas de copie du socle, pas d'astuce shell.

1. Cherche d'abord une solution dans le cadre :
   - réglage ou clé : variable déclarée dans `deploy.json` (`variables`, avec `"secret": true`
     pour une clé), lue par `socle.reglages.variable()` ; sa valeur n'est jamais écrite dans le
     dépôt ;
   - rôle : `app/acces.py` (le rôle, et l'e-mail de chaque personne qui l'a) ;
   - paquet Python : seulement ceux de la liste du socle (contrôle S24), ajouté par Edit dans
     `pyproject.toml` (`dependencies`, en `nom==version`), puis `make verrou` et `make verifier` ;
   - module ou nom importé : seulement ceux de la liste blanche du socle
     (`.squelette/outils/configs/imports.toml`, contrôle S11). Le message de socle_check dit
     quoi utiliser à la place (socle.http, un dépôt, socle.reglages.variable...) ; ne recopie
     pas la liste, ne la contourne pas (import dynamique, alias, autre module) ;
   - fichier trop gros ou trop complexe : skill `ranger`.
   Toujours hors cadre (un dev décide) : appel vers un service extérieur (`sorties_reseau` de
   `deploy.json` reste vide sans lui), tâche planifiée, envoi d'e-mail ou de SMS, fichier du socle.
2. Si rien ne convient, explique à la personne, sans jargon : ce qui manque, pourquoi la
   plateforme ne le permet pas seule, et ce qui reste possible tout de suite.
3. Note la demande pour un dev : `make demande-dev sujet="<besoin en une phrase>"`. Elle s'ajoute
   à `docs/demandes-dev.md`, avec la date. Complète l'entrée par le contexte (écran, données,
   fréquence) avec Edit.
4. Continue le reste du travail qui ne dépend pas de ce besoin.

Un contrôle qui semble faux se signale de la même façon : décris le cas exact dans la demande,
sans modifier le contrôle ni le code pour lui échapper.

Un refus de la garde se lit de même : il donne la forme simple admise (option écrite en
entier, `cd <dossier> && ...`, Write ou Edit pour écrire un fichier). Écris cette forme ; ne
cherche pas une autre écriture de la même commande.

Un fichier du socle modifié par erreur (constat S03) n'est pas hors cadre : remets-le avec
`make remettre fichier=<chemin>`. Si la commande répond qu'il faut un dev, note la demande comme
ci-dessus.

Un contrôle de la plateforme rouge sur la demande de fusion se lit dans son commentaire
(`gh pr view <n> --comments`) : corrige dans le cadre et repousse (skill `mettre-en-ligne`).
Seul ce qui sort du cadre (point 1) attend un dev ; tu ne fusionnes pas une demande rouge.
