# risk/ — prédiction du risque d'un changement (partie D)

- `features.py` : caractéristiques calculées sur le diff entre la base et la candidate.
- `rules.py` : `RuleRisk`, score par règles (AGENT_RISK=rules, défaut).
- `mutations.py` : jeu d'entraînement = références abîmées, étiquetées par le modèle statique
  (invariant violé ou dégât collatéral sur une paire d'hôtes non mentionnée).
- `model.py` : `ModelRisk`, régression logistique / gradient boosting calibrés (AGENT_RISK=model).
- `gate.py` + `thresholds.yaml` : score -> mode `auto` / `slow` / `human`.

Interface (appelée par l'orchestrateur) : `assess(spec, cand, report, snap=None) -> RiskAssessment`,
`snap` étant le dossier de la configuration de base.

Entraînement sur l'ensemble de réglage uniquement :

    python -m risk.model train
    python -m risk.model evaluate     # AUROC sur l'ensemble de test -> eval/results/risque.json
