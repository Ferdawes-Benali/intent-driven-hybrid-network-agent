# twin/ — jumeau numérique (P1)

`twin_test(candidate, checkers, expected_loss)` synchronise le jumeau sur le
réseau principal, refuse s'ils divergent, applique la candidate, attend OSPF,
exécute vérificateurs et sondes, verdict en moins de 90 s. Lab : `make twin-up`.
Test : `pytest tests/twin`.
