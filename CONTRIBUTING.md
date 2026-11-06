# Contribuer

1. Une branche courte par tâche : `type/pN-sujet-court` (ex. `feat/p3-verifier`).
2. On ne modifie que ses dossiers (`.github/CODEOWNERS`). Un champ de contrat
   manquant : issue « contrat », jamais de modification directe.
3. Avant d'ouvrir une PR : `git fetch origin && git rebase origin/main`
   (branche pas encore poussée) puis `make lint test`.
4. Après le premier push, on met la branche à jour avec
   `git merge origin/main` (jamais de `--force` sur une branche partagée).
5. Une PR = une tâche, moins de 400 lignes si possible, modèle de PR rempli.
6. `main` est protégée : CI verte + 1 approbation (le propriétaire du dossier).
7. Fusion en « Squash and merge » ; la branche est supprimée après fusion.
8. Messages de commit : Conventional Commits, en français
   (`feat(verifier): requête waypoint via traceroute`).
9. Régression sur `main` : `git revert <sha>` par la gestionnaire du dépôt,
   jamais de réécriture de l'historique de `main`.
