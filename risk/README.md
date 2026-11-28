# risk/ — prédicteur de risque (P4)

`RulesRisk` (v0) et `LearnedRisk` (régression logistique ou gradient boosting
calibré) -> RiskAssessment ; `gate.py` : score -> auto / slow / human
(`thresholds.yaml`). `mutations.py` : jeu étiqueté par le vérificateur
(réglage seulement). `make risk-train`. Test : `pytest tests/risk`.
