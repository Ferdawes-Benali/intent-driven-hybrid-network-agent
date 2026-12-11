# agent/ — orchestrateur (P3)

`Orchestrator(arm, ablations).run(entry, paraphrase, seed)` -> RunRecord.
Bras : ai_only, classic, hybrid ; ablations : no_verify, no_twin, no_waves,
no_risk, no_reform. Modules choisis dans `config.yaml`.
`python -m agent run --intent I001 --arm hybrid`, `python -m agent demo`.
Test : `pytest tests/agent`.
