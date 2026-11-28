from __future__ import annotations

import pytest

from catalogue.loader import load_all
from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, IntentSpec, Property, VerificationReport
from netctl.confedit import merge
from netctl.model import Addressing, load_base_configs
from verifier.spec_to_queries import SpecError, property_to_query
from verifier.verify import StaticVerifier, check_invariants_now

BASE = load_base_configs()
SNAP = NetworkSnapshot(version="base", configs=BASE, hosts=Addressing.load().host_ips())
IMPLEMENT = [e for e in load_all() if e.expected == "implement"]


@pytest.mark.parametrize("entry", IMPLEMENT, ids=lambda e: e.id)
def test_gold_passes(entry) -> None:
    rep = StaticVerifier().verify(entry.spec(), entry.candidate(), SNAP)
    VerificationReport.model_validate(rep.model_dump())
    assert rep.status == "pass", [p.counterexample for p in rep.properties]
    assert len(rep.properties) == len(entry.spec().properties)


@pytest.mark.parametrize("entry", IMPLEMENT, ids=lambda e: e.id)
def test_unchanged_network_fails_with_counterexample(entry) -> None:
    rep = StaticVerifier().verify(
        entry.spec(), ConfigCandidate(intent_id=entry.id, base_version="", configs={}), SNAP
    )
    assert rep.status == "fail"
    for p in rep.properties:
        assert p.satisfied or (p.counterexample and "\n" not in p.counterexample)


def test_invariant_violation_detected() -> None:
    spec = IntentSpec(
        intent_id="X", properties=[Property(kind="reachable", src="admin-net", dst="hr-server")]
    )
    cand = ConfigCandidate(
        intent_id="X",
        base_version="",
        configs={"r1": merge(BASE["r1"], "no ip route 10.30.0.0/24 blackhole")},
    )
    rep = StaticVerifier().verify(spec, cand, SNAP)
    assert rep.status == "fail" and "hr_isolated_from_internet" in rep.invariants_violated


def test_syntax_error_is_fail_not_exception() -> None:
    spec = IntentSpec(
        intent_id="X", properties=[Property(kind="reachable", src="admin-net", dst="hr-server")]
    )
    cand = ConfigCandidate(intent_id="X", base_version="", configs={"r2": "hostname r2\nrouteur ospf\n"})
    rep = StaticVerifier().verify(spec, cand, SNAP)
    assert rep.status == "fail" and "refusée" in rep.properties[0].counterexample


def test_bad_spec_is_error() -> None:
    spec = IntentSpec(intent_id="X", properties=[Property(kind="via", src="admin-net", dst="hr-server")])
    rep = StaticVerifier().verify(spec, ConfigCandidate(intent_id="X", base_version="", configs={}), SNAP)
    assert rep.status == "error"
    with pytest.raises(SpecError):
        property_to_query(0, Property(kind="preferred_path", src="a", dst="b", via="r2"))


def test_timeout_gives_error() -> None:
    import time

    class Slow(StaticVerifier):
        def _verify(self, *a):
            time.sleep(2)

    spec = IntentSpec(intent_id="X", properties=[])
    rep = Slow(timeout_s=0.2).verify(spec, ConfigCandidate(intent_id="X", base_version="", configs={}), SNAP)
    assert rep.status == "error" and "interrompue" in rep.message


def test_base_satisfies_invariants() -> None:
    assert check_invariants_now(BASE) == []


def test_batfish_conversion_format() -> None:
    from verifier.batfish_session import to_cumulus_concatenated

    text = to_cumulus_concatenated("r2", BASE["r2"])
    lines = text.splitlines()
    assert lines[0] == "r2"
    assert lines[1] == "# This file describes the network interfaces"
    assert "# ports.conf --" in lines
    assert lines[lines.index("# ports.conf --") + 1].startswith("frr version")


@pytest.mark.slow
def test_batfish_agrees_with_static() -> None:  # nécessite « docker compose up -d batfish »
    pytest.importorskip("pybatfish")
    from verifier.batfish_feasibility import main

    assert main() == 0
