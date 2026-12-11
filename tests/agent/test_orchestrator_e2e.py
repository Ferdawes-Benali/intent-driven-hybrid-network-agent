"""Niveau N1 : orchestrateur + simulacres, 3 bras et ablations, sans laboratoire."""

from __future__ import annotations

import pytest

from agent.arms import ABLATIONS, plan_for
from agent.orchestrator import Orchestrator, expected_loss
from agent.registry import AgentConfig
from catalogue.loader import get
from contracts.io import read_jsonl
from contracts.models import RunRecord
from mocks.replay_verifier import ReplayVerifier


@pytest.fixture
def cfg() -> AgentConfig:
    return AgentConfig(translator="gold", verifier="static", risk="rules", detector="threshold")


@pytest.mark.parametrize("arm", ["ai_only", "classic", "hybrid"])
def test_three_arms_on_three_intents(fake_net, tmp_path, cfg, arm) -> None:
    out = tmp_path / "runs.jsonl"
    orch = Orchestrator(arm, config=cfg, results=out)
    for intent_id in ("I001", "I003", "I023"):
        orch.run(get(intent_id))
    recs = list(read_jsonl(out, RunRecord))
    assert [r.intent_id for r in recs] == ["I001", "I003", "I023"]
    assert recs[0].verdict == "ok" and recs[0].checker_passed
    assert recs[2].verdict == "echec" and recs[2].deployment.outcome == "blocked"
    assert all(not r.invariant_violation_in_prod for r in recs)


def test_network_reset_between_runs(fake_net, cfg) -> None:
    before = fake_net.configs()
    Orchestrator("hybrid", config=cfg).run(get("I001"))
    assert fake_net.configs() == before


@pytest.mark.parametrize("ablation", ABLATIONS)
def test_each_ablation_runs(fake_net, cfg, ablation) -> None:
    rec = Orchestrator("hybrid", [ablation], config=cfg).run(get("I004"))
    assert rec.verdict == "ok" and rec.ablations == [ablation]


def test_correction_loop_uses_counterexample(fake_net, cfg) -> None:
    orch = Orchestrator("hybrid", config=cfg, verifier=ReplayVerifier())
    rec = orch.run(get("I001"))
    assert rec.translation.attempts == 2 and rec.verdict == "ok"


def test_waves_mode_when_risk_is_medium(fake_net, cfg) -> None:
    from contracts.models import RiskAssessment

    class Medium:
        def assess(self, spec, cand, report, snap, self_consistency=1.0):
            return RiskAssessment(intent_id=spec.intent_id, score=0.5, mode="slow")

    rec = Orchestrator("hybrid", config=cfg, risk=Medium()).run(get("I001"))
    assert rec.mode == "vagues" and rec.verdict == "ok"


def test_human_mode_counts_validation(fake_net, cfg) -> None:
    from contracts.models import RiskAssessment

    class High:
        def assess(self, spec, cand, report, snap, self_consistency=1.0):
            return RiskAssessment(intent_id=spec.intent_id, score=0.9, mode="human")

    rec = Orchestrator("hybrid", config=cfg, risk=High()).run(get("I001"))
    assert rec.human_validations == 2 and rec.mode == "vagues"


def test_llm_translator_end_to_end(fake_net, cfg) -> None:
    cfg.translator = "llm-gold"
    rec = Orchestrator("hybrid", config=cfg).run(get("I010"), paraphrase=2)
    assert rec.verdict == "ok" and rec.checker_passed and rec.model == "gold-llm"


def test_naive_llm_injection_blocked_by_scope(fake_net, cfg) -> None:
    cfg.translator = "llm-naive"
    rec = Orchestrator("hybrid", config=cfg).run(get("I023"))
    assert rec.verdict == "echec"


def test_plan_flags() -> None:
    assert not plan_for("ai_only").verify and not plan_for("classic").waves
    assert not plan_for("hybrid", ["no_twin"]).twin
    with pytest.raises(ValueError):
        plan_for("hybrid", ["no_magic"])


def test_expected_loss_keys() -> None:
    spec = get("I001").spec()
    assert expected_loss(spec) == {"loss:guest-host>hr-server", "loss:hr-server>guest-host"}
