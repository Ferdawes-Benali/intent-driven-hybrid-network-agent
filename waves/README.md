# waves/ — déploiement par vagues (P1)

`deploy(candidate, detector)` : lots (accès d'abord, bordure en dernier),
convergence OSPF, télémétrie, détecteur de la partie D, retour arrière au
premier signal. `deploy_direct()` : une vague, pour le bras ai_only et no_waves.
Sans détecteur fourni : garde minimale BuiltinLossGuard (perte > 5 %).
Test : `pytest tests/waves`.
