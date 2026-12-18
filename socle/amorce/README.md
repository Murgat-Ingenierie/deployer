# Amorce d'une app

Ce dépôt prépare une future app de la plateforme. Il ne contient pas encore de code : seulement
la description du besoin et les réponses au cadrage.

## Comment ça marche

1. Ouvre ce dépôt avec Claude et décris ce que tu veux. Claude pose les questions et remplit
   `docs/besoin.md` et `docs/cadrage.toml`.
2. Claude lance `make proposer` : la proposition de technique s'écrit dans
   `docs/proposition.toml`, avec ses raisons.
3. Ensuite, un dev pose le socle de l'app sur ce dépôt. Tes notes de `docs/` sont gardées et
   servent à construire l'app. (Plus tard : un bouton « Valider » dans le tableau de la plateforme.)

## Ce qui est fourni

`CLAUDE.md`, `Makefile`, `.amorce/`, `.claude/` et `.squelette/` viennent de la plateforme : ne
les modifie pas. Seul `docs/` t'appartient. Chaque demande de fusion passe par les contrôles de
la plateforme ; Claude la fusionne quand ils sont verts et que tu as dit que c'est prêt.
