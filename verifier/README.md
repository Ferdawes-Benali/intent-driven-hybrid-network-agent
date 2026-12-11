# verifier/ — vérification formelle (P3)

`verify(spec, cand, snap)` -> VerificationReport : une entrée par propriété,
contre-exemple d'une ligne, invariants (`invariants.yaml`), jamais
d'exception, 60 s maximum. Moteurs : `static` (modèle du plan de données,
défaut CI) et `batfish` (pybatfish, format Cumulus concaténé).
Faisabilité Batfish : `docker compose up -d batfish && python -m verifier.batfish_feasibility`.
Test : `pytest tests/verifier`.
