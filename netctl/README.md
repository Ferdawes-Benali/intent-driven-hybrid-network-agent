# netctl/ — API unique vers le réseau (P1)

API du rapport (§3.2.3) : `snapshot(name)`, `apply(candidate, mode)`,
`rollback(commit)`, `exec(router, command)`, `telemetry(duration_s)`,
`twin_test(candidate)`. Ajouts : `network_state()`, `probe(src, dst)`, `sample()`.

- Réseau choisi par `LAB_TARGET` : `fake` (FakeNetctl, modèle `model.py`) ou `lab` (`lab_backend.py`, docker exec).
- Versionnage dans un dépôt Git d'état local `var/state/` (`configrepo.py`), jamais poussé.
- `confedit.py` : fusion d'extraits vtysh dans une configuration complète.

Test : `pytest tests/netctl`.
