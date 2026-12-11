"""Déploiement par vagues : réussite, rejet de syntaxe, anomalie et retour arrière."""

from __future__ import annotations

from contracts.models import AnomalyVerdict, ConfigCandidate
from netctl.model import load_base_configs
from waves.deploy import BuiltinLossGuard, deploy, deploy_direct, make_batches

BASE = load_base_configs()


def _cand(configs, intent_id="T"):
    return ConfigCandidate(intent_id=intent_id, base_version="", configs=configs)


def test_batches_order(fake_net) -> None:
    assert make_batches(["r1", "r5", "r2"], 1) == [["r5"], ["r2"], ["r1"]]
    assert make_batches(["r1", "r5", "r2"], 2) == [["r5", "r2"], ["r1"]]


def test_good_change_is_deployed(fake_net) -> None:
    r2 = BASE["r2"].replace(
        "description lien-r4\n ip address 10.0.24.1/30\n ip ospf cost 10",
        "description lien-r4\n ip address 10.0.24.1/30\n ip ospf cost 30",
    )
    r4 = BASE["r4"].replace(
        "description lien-r2\n ip address 10.0.24.2/30\n ip ospf cost 10",
        "description lien-r2\n ip address 10.0.24.2/30\n ip ospf cost 30",
    )
    res = deploy(_cand({"r2": r2, "r4": r4}))
    assert res.outcome == "deployed", res.message
    assert res.waves_done == 2 and res.loss_pct == 0.0 and res.commit_apres
    assert fake_net.configs()["r2"] == r2


def test_broken_change_triggers_rollback(fake_net) -> None:
    broken = (
        BASE["r4"].replace(" network 10.30.0.0/24 area 0\n", "").replace(" network 10.0.0.0/16 area 0\n", "")
    )
    res = deploy(_cand({"r4": broken}))
    assert res.outcome == "rolled_back"
    assert res.rollback_ms is not None and res.loss_pct > 0
    assert fake_net.configs()["r4"] == BASE["r4"]


def test_rollback_five_times_in_a_row(fake_net) -> None:
    broken = BASE["r2"].replace(" network 10.0.0.0/16 area 0\n", "")
    for _ in range(5):
        assert deploy(_cand({"r2": broken})).outcome == "rolled_back"
        assert fake_net.configs()["r2"] == BASE["r2"]


def test_syntax_error_stops_before_next_router(fake_net) -> None:
    fake_net.fail_next_load("r5")
    good_r2 = BASE["r2"]
    res = deploy(_cand({"r5": BASE["r5"], "r2": good_r2}))
    assert res.outcome == "rolled_back" and res.waves_done == 0
    assert ("prod", "r2") not in fake_net.loads


def test_expected_isolation_is_not_an_anomaly(fake_net) -> None:
    r5 = BASE["r5"].replace("!\ninterface eth1", "ip route 10.30.0.0/24 blackhole\n!\ninterface eth1", 1)
    res = deploy(
        _cand({"r5": r5}),
        expected_loss={"loss:guest-host>hr-server", "loss:hr-server>guest-host"},
    )
    assert res.outcome == "deployed", res.message


def test_custom_detector_is_used(fake_net) -> None:
    class AlwaysAlarm:
        def fit(self, normal):
            self.fitted = len(normal)

        def score(self, window):
            return AnomalyVerdict(anomalous=True, score=1.0, reason="test")

    res = deploy(_cand({"r2": BASE["r2"]}), detector=AlwaysAlarm())
    assert res.outcome == "rolled_back" and "test" in res.message


def test_builtin_guard_detects_neighbor_loss() -> None:
    from contracts.models import TelemetrySample

    g = BuiltinLossGuard()
    g.fit([TelemetrySample(ts=0, metrics={"ospf_nbrs:r2": 3.0, "loss:a>b": 0.0})])
    assert g.score(TelemetrySample(ts=1, metrics={"ospf_nbrs:r2": 2.0, "loss:a>b": 0.0})).anomalous
    assert not g.score(TelemetrySample(ts=1, metrics={"ospf_nbrs:r2": 3.0, "loss:a>b": 0.0})).anomalous


def test_direct_deploy(fake_net) -> None:
    res = deploy_direct(_cand({"r2": BASE["r2"]}))
    assert res.outcome == "deployed" and res.mode == "direct"
