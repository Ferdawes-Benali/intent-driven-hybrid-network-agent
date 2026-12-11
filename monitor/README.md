# monitor/ — détection d'anomalies (P4)

`ThresholdDetector` (perte > 5 %, voisins OSPF, BGP, RTT) et `IForestDetector`
(Isolation Forest, < 50 ms par échantillon). Données sans labo :
`python -m mocks.telemetry_gen`. Test : `pytest tests/monitor`.
