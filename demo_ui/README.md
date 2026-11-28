# demo_ui/ — interface web de démonstration

Interface locale pour présenter l'agent sans taper de commandes. Bibliothèque
standard uniquement : aucune dépendance à installer.

    make ui                  # ou : python -m demo_ui --port 8000
    # puis ouvrir http://localhost:8000 (sous WSL, dans le navigateur Windows)

Onglets :

- **Exécuter une intention** : choix de l'intention et de sa formulation (FR/EN),
  de la méthode (classique, IA seule, hybride), des ablations et des modules
  (traducteur, vérificateur, risque, détecteur). Affiche les 5 étapes, la
  spécification et ses preuves, la configuration proposée (diff), la topologie
  avec les routeurs modifiés, le risque et le déploiement.
- **Scénarios** : démonstration en 3 intentions, contre-exemple du vérificateur,
  retour arrière automatique sur une configuration cassée.
- **Tests et sécurité** : `make lint test`, `make catalogue`, `make attacks`,
  `make risk-train`, avec leur sortie.
- **Résultats** : tableaux et figures des campagnes de `eval/results/`.

Le réseau est celui de `LAB_TARGET` (simulé par défaut). L'interface n'ajoute
aucune logique : elle appelle l'orchestrateur et les modules du projet.
