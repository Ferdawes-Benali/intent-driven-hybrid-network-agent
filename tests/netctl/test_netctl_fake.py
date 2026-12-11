"""API netctl sur FakeNetctl : snapshot, apply, rollback, exec, telemetry."""

from __future__ import annotations

import pytest

import netctl
from contracts.io import write_candidate
from contracts.models import ConfigCandidate
from netctl.model import load_base_configs


def _candidate(tmp_path, configs, intent_id="T001"):
    return write_candidate(
        ConfigCandidate(intent_id=intent_id, base_version="", configs=configs), tmp_path / "cand"
    )


def _isolate_guest_from_hr() -> dict[str, str]:
    r5 = load_base_configs()["r5"].replace(
        "!\ninterface eth1", "ip route 10.30.0.0/24 blackhole\n!\ninterface eth1", 1
    )
    return {"r5": r5}


def test_snapshot_returns_commit(fake_net) -> None:
    c1 = netctl.snapshot("s1")
    c2 = netctl.snapshot("s2")
    assert len(c1) == 7 and c1 != c2
    state = netctl.network_state(c1)
    assert set(state.configs) == {"r1", "r2", "r3", "r4", "r5", "r6"}  # r6 : fournisseur, non géré
    assert state.hosts["guest-host"] == "10.20.0.5"


def test_apply_then_rollback_gives_empty_diff(fake_net, tmp_path) -> None:
    before = netctl.snapshot("avant")
    initial = netctl.network_state(before).configs
    res = netctl.apply(_candidate(tmp_path, _isolate_guest_from_hr()), mode="direct")
    assert res.ok and res.commit
    assert not netctl.probe("guest-host", "hr-server")
    netctl.rollback(before)
    assert fake_net.configs() == {**initial, "r6": fake_net.configs()["r6"]}
    assert netctl.probe("guest-host", "hr-server")


def test_invalid_syntax_rejected_and_restored(fake_net, tmp_path) -> None:
    broken = load_base_configs()["r4"].replace("router ospf", "routeur ospf")
    res = netctl.apply(_candidate(tmp_path, {"r4": broken}), mode="direct")
    assert not res.ok
    assert "commande inconnue" in res.message
    assert fake_net.configs()["r4"] == load_base_configs()["r4"]


def test_rollback_unknown_commit_changes_nothing(fake_net) -> None:
    loads = len(fake_net.loads)
    with pytest.raises(netctl.CommitNotFoundError):
        netctl.rollback("deadbee")
    assert len(fake_net.loads) == loads


def test_exec_whitelist(fake_net) -> None:
    assert "ospf" in netctl.exec("r2", "show ip route")
    for bad in ["configure terminal", "show ip route; reboot", "clear ip ospf process"]:
        with pytest.raises(netctl.CommandRefusedError):
            netctl.exec("r2", bad)
    with pytest.raises(netctl.CommandRefusedError):
        netctl.exec("r9", "show version")


def test_unknown_router_in_candidate(fake_net, tmp_path) -> None:
    res = netctl.apply(_candidate(tmp_path, {"r9": "hostname r9\n"}), mode="direct")
    assert not res.ok and "inconnus" in res.message


def test_lab_down_is_explicit(fake_net) -> None:
    fake_net.set_running("prod", False)
    with pytest.raises(netctl.LabUnavailableError):
        netctl.snapshot("x")


def test_telemetry_window(fake_net, tmp_path) -> None:
    from contracts.io import read_telemetry

    win = netctl.telemetry(5, out=tmp_path / "t.jsonl")
    samples = read_telemetry(win.path)
    assert win.duration_s == 5 and len(samples) == 5
    m = samples[0].metrics
    assert m["loss:guest-host>hr-server"] == 0.0
    assert m["loss:internet-host>hr-server"] == 1.0
    assert m["ospf_nbrs:r2"] == 3.0 and m["bgp_up:r1"] == 1.0
