from __future__ import annotations

from catalogue.loader import get, splits
from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, VerificationReport
from netctl.confedit import merge
from netctl.model import Addressing, load_base_configs
from risk.gate import mode_for
from risk.rules import RulesRisk

BASE = load_base_configs()
SNAP = NetworkSnapshot(version="b", configs=BASE, hosts=Addressing.load().host_ips())
OK = VerificationReport(intent_id="I001", status="pass")


def test_gate() -> None:
    t = {"auto_below": 0.25, "human_from": 0.7}
    assert [mode_for(s, t) for s in (0.1, 0.5, 0.9)] == ["auto", "slow", "human"]


def test_rules_rank_dangerous_above_simple() -> None:
    e = get("I001")
    simple = RulesRisk().assess(e.spec(), e.candidate(), OK, SNAP)
    risky = ConfigCandidate(
        intent_id="I001",
        base_version="b",
        configs={
            "r1": merge(
                BASE["r1"],
                "no ip route 10.30.0.0/24 blackhole\nrouter bgp 65001\n neighbor 192.0.2.2 default-originate\nexit",
            )
        },
    )
    danger = RulesRisk().assess(e.spec(), risky, OK, SNAP)
    assert 0 <= simple.score < danger.score <= 1
    assert simple.mode == "auto" and danger.mode == "human"


def test_mutations_use_tune_split_only() -> None:
    from risk.mutations import generate

    rows = generate("tune", per_intent=5, seed=1)
    assert {r["intent_id"] for r in rows} <= set(splits()["tune"])
    assert {0, 1} <= {r["label"] for r in rows}


def test_learned_model_beats_chance() -> None:
    from risk.model import evaluate, train
    from risk.mutations import generate

    model = train("logreg", rows=generate("tune", per_intent=30, seed=1))
    res = evaluate(model, rows=generate("test", per_intent=8, seed=2))
    assert res["auroc"] > 0.65
