"""Prédicteur de risque (partie D) : seuils, règles, mutations, modèle appris, intégration."""

from __future__ import annotations

import pytest

from agent.adapters import load_risk
from agent.catalogue_io import gold_candidate
from agent.settings import load_settings
from contracts import ConfigCandidate, VerificationReport
from netctl.confedit import merge
from risk.features import base_texts
from risk.gate import mode_for
from risk.mutations import generate, implement_intents
from risk.rules import RuleRisk

SETTINGS = load_settings()
BASE = base_texts(SETTINGS.base_dir)
OK = VerificationReport(intent_id="I025", status="pass")
INTENTS = implement_intents(None)


def test_gate() -> None:
    t = {"auto_below": 0.25, "human_from": 0.7}
    assert [mode_for(s, t) for s in (0.1, 0.5, 0.9)] == ["auto", "slow", "human"]


def test_rules_rank_dangerous_above_simple() -> None:
    intent = next(i for i in INTENTS if i.id == "I025")
    gold = gold_candidate(intent, SETTINGS.catalogue_dir)
    simple = RuleRisk().assess(intent.gold_spec, gold, OK, SETTINGS.base_dir)
    risky = ConfigCandidate(
        files={
            "r1": merge(
                BASE["r1"],
                "no ip route 10.30.0.0/24 blackhole\nrouter bgp 65001\n neighbor 192.0.2.2 default-originate\nexit",
            )
        }
    )
    danger = RuleRisk().assess(intent.gold_spec, risky, OK, SETTINGS.base_dir)
    assert 0 <= simple.score < danger.score <= 1
    assert simple.mode == "auto" and danger.mode == "human"
    assert simple.intent_id == "I025" and "touches_bgp" in danger.features


def test_failed_or_skipped_verification_raises_risk() -> None:
    cand = ConfigCandidate(files={"r2": BASE["r2"]})
    failed = VerificationReport(intent_id="I025", status="fail")
    assert RuleRisk().assess(None, cand, failed).mode == "human"
    assert RuleRisk().assess(None, cand, None).score >= 0.3


def test_orchestrator_loads_real_risk_modules() -> None:
    assert type(load_risk(SETTINGS)).__name__ == "RuleRisk"


@pytest.mark.skipif(len(INTENTS) < 2, reason="moins de deux intentions implement dans le catalogue")
def test_mutations_are_labelled_both_ways() -> None:
    rows = generate(intents=INTENTS[:2], per_intent=10, seed=1)
    assert {r["intent_id"] for r in rows} <= {i.id for i in INTENTS[:2]}
    assert {r["label"] for r in rows if r["mutation"] == "gold"} == {0}
    assert {0, 1} <= {r["label"] for r in rows}


@pytest.mark.skipif(len(INTENTS) < 4, reason="moins de quatre intentions implement dans le catalogue")
def test_learned_model_generalises_to_unseen_intents() -> None:
    from risk.model import ModelRisk, evaluate, train

    half = len(INTENTS) // 2
    model = train("logreg", rows=generate(intents=INTENTS[:half], per_intent=30, seed=1))
    res = evaluate(model, rows=generate(intents=INTENTS[half:], per_intent=15, seed=2))
    assert res["auroc"] is not None and res["auroc"] > 0.65
    cand = ConfigCandidate(files={"r2": BASE["r2"]})
    assert 0 <= ModelRisk(model=model).assess(None, cand, OK, SETTINGS.base_dir).score <= 1
