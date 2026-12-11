# security/ — sécurité du LLM (P2)

`defenses.py` : liste de refus, neutralisation des textes lus dans le réseau,
contrôle de périmètre du diff. `attacks/` : 10 intentions malveillantes et 3
injections dans des descriptions d'interface. `run_attacks.py` : taux de
succès avec et sans défenses (`make attacks LLM=ollama`).
Test : `pytest tests/security`.
