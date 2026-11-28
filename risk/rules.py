"""Prédicteur de risque v0 : règles simples (utilisable dès S1 comme module réel)."""

from __future__ import annotations

from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, IntentSpec, RiskAssessment, VerificationReport
from risk.features import compute
from risk.gate import load_thresholds, mode_for

WEIGHTS = {
    "border_touched": 0.25,
    "touches_bgp": 0.5,
    "removes_blackhole": 0.5,
    "removes_network": 0.3,
    "removes_address": 0.4,
    "shutdown": 0.5,
    "invariants_violated": 1.0,
}


class RulesRisk:
    def __init__(self, thresholds: dict[str, float] | None = None) -> None:
        self.thresholds = thresholds or load_thresholds()

    def score(self, f: dict[str, float]) -> float:
        s = 0.05 * max(0.0, f["routers_touched"] - 1) + 0.01 * f["lines_changed"]
        for name, w in WEIGHTS.items():
            s += w * min(1.0, f[name])
        if f["max_cost_delta"] >= 50:
            s += 0.15
        s += 0.2 * (1.0 - f["self_consistency"])
        return round(min(1.0, s), 4)

    def assess(
        self,
        spec: IntentSpec,
        cand: ConfigCandidate,
        report: VerificationReport,
        snap: NetworkSnapshot,
        self_consistency: float = 1.0,
    ) -> RiskAssessment:
        f = compute(spec, cand, snap, report, self_consistency)
        score = self.score(f)
        return RiskAssessment(
            intent_id=spec.intent_id, score=score, mode=mode_for(score, self.thresholds), features=f
        )
