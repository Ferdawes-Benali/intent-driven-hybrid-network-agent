"""Prédicteur de risque par règles (AGENT_RISK=rules, valeur par défaut)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from contracts import ConfigCandidate, IntentSpec, RiskAssessment, VerificationReport
from risk.features import base_texts, compute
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


def default_base_dir() -> Path:
    from agent.settings import load_settings

    return load_settings().base_dir


class RuleRisk:
    name = "rules"

    def __init__(self, thresholds: dict[str, float] | None = None) -> None:
        self.thresholds = thresholds or load_thresholds()
        self._bases: dict[Path, dict[str, str]] = {}

    def base(self, snap=None) -> dict[str, str]:
        """``snap`` : dossier de la configuration de base (ce que passe l'orchestrateur)."""
        key = Path(snap) if snap is not None else default_base_dir()
        if key not in self._bases:
            self._bases[key] = base_texts(key)
        return self._bases[key]

    def score(self, f: dict[str, float]) -> float:
        s = 0.05 * max(0.0, f["routers_touched"] - 1) + 0.01 * f["lines_changed"]
        for name, w in WEIGHTS.items():
            s += w * min(1.0, f[name])
        if f["max_cost_delta"] >= 50:
            s += 0.15
        return round(min(1.0, s), 4)

    def assess(
        self,
        spec: Optional[IntentSpec],
        cand: ConfigCandidate,
        report: Optional[VerificationReport] = None,
        snap=None,
    ) -> RiskAssessment:
        f = compute(spec, cand, self.base(snap), report)
        if report is None:  # vérification sautée (ablation) : prudence
            f["unverified"] = 1.0
        score = self.score(f)
        if report is None:
            score = round(min(1.0, score + 0.3), 4)
        elif report.status != "pass":
            score = 1.0
        return RiskAssessment(
            intent_id=report.intent_id if report else "",
            score=score,
            mode=mode_for(score, self.thresholds),
            features=f,
        )


RulesRisk = RuleRisk  # ancien nom
