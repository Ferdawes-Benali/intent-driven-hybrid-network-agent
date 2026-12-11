# eval/ — banc d'évaluation (partie D)

- `run_campaign.py` : bras x ablations x intentions x paraphrases x graines, avec reprise
  (l'orchestrateur écrit une ligne RunRecord par exécution dans `eval/results/<nom>/runs.jsonl`).
- `stats.py` : taux de changements corrects, décisions correctes (refus / clarification),
  violations en production, retours arrière, temps, IC à 95 % par bootstrap -> `summary.csv`, `summary.md`.
- `figures.py` : une figure par mesure -> `eval/results/<nom>/figures/`.

    make campaign NAME=pilote SEEDS=1
    make figures NAME=pilote

Par défaut les modules sont ceux de `agent/config.yaml` (traducteur « gold », vérificateur
statique, labo simulé). Pour le vrai LLM : `AGENT_TRANSLATOR=llm make campaign NAME=finale`.
Test : `pytest tests/eval`.
