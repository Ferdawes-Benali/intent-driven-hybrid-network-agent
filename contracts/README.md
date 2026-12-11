# contracts/ — contrats partagés (saisis par P1, validés par les 4)

- `models.py` : modèles Pydantic (plan §8.1 ; RunRecord étendu au format du rapport, §3.2.5).
- `interfaces.py` : API netctl du rapport (ApplyResult, TelemetryWindow) et Protocol
  Translator, Verifier, RiskModel, AnomalyDetector.
- `io.py` : candidate sur disque (un `<routeur>.conf` complet par routeur modifié), JSONL.
- `fixtures/` : un exemple JSON valide par modèle.

Test : `make test-contracts`. Toute modification après le gel : procédure §6.3
(champ optionnel seulement, CONTRACT_VERSION, CHANGELOG.md, 4 approbations).
