"""Jumeau numérique sur FakeNetctl."""

from __future__ import annotations

import netctl
from contracts.models import ConfigCandidate
from netctl.model import load_base_configs
from twin.twin import twin_test

BASE = load_base_configs()


def _cand(configs):
    return ConfigCandidate(intent_id="T", base_version="", configs=configs)


def test_good_candidate_ok(fake_net) -> None:
    res = twin_test(_cand({"r2": BASE["r2"]}))
    assert res["verdict"] == "ok", res
    assert res["duration_s"] < 90


def test_broken_candidate_fails_and_prod_untouched(fake_net) -> None:
    broken = BASE["r4"].replace(" network 10.0.0.0/16 area 0\n", "")
    res = twin_test(_cand({"r4": broken}))
    assert res["verdict"] == "echec"
    assert fake_net.configs("prod")["r4"] == BASE["r4"]


def test_checkers_are_run(fake_net) -> None:
    calls = []

    def checker(target):
        calls.append(target)
        return netctl.probe("guest-host", "hr-server", target), "guest-host -> hr-server"

    res = twin_test(_cand({"r2": BASE["r2"]}), checkers=[checker])
    assert calls == ["twin"] and res["verdict"] == "ok"


def test_twin_not_running(fake_net) -> None:
    fake_net.set_running("twin", False)
    assert twin_test(_cand({"r2": BASE["r2"]}))["verdict"] == "echec"


def test_divergence_detected(fake_net, monkeypatch) -> None:
    import twin.twin as tw

    monkeypatch.setattr(tw, "sync_twin", lambda: "jumeau et réseau principal divergents avant test")
    res = twin_test(_cand({"r2": BASE["r2"]}))
    assert res["verdict"] == "echec" and "divergents" in res["message"]


def test_netctl_twin_test_entry_point(fake_net, tmp_path) -> None:
    from contracts.io import write_candidate

    path = write_candidate(_cand({"r2": BASE["r2"]}), tmp_path / "c")
    assert netctl.twin_test(path)["verdict"] == "ok"
