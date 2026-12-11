"""Partie D — prédiction du risque d'un changement et choix du mode de déploiement.

``RuleRisk`` (règles) et ``ModelRisk`` (modèle appris) ont la méthode
``assess(spec, cand, report, snap=None) -> RiskAssessment`` attendue par
l'orchestrateur (agent/adapters.py, AGENT_RISK=rules|model).
"""
