"""Remplaçants minimaux des modules des autres parties, utilisés tant qu'ils ne sont pas fusionnés.

Ils respectent les mêmes signatures que celles du rapport (API netctl de la
partie A, traducteur de référence de la partie B, prédicteur par règles de la
partie D). Dès qu'un module réel existe, agent/adapters.py le choisit à la
place du remplaçant : rien n'est à modifier dans l'orchestrateur.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from agent.catalogue_io import gold_candidate
from contracts import (
    ConfigCandidate,
    Intent,
    IntentSpec,
    RiskAssessment,
    TranslationResult,
    VerificationReport,
)
from verifier.frr_parser import parse_config
from verifier.invariants import load_invariants, violated_invariants
from verifier.model import NetworkModel


class GoldTranslatorStub:
    """Renvoie la solution de référence du catalogue (comme mocks/gold_translator.py de la partie B)."""

    name = "gold"

    def __init__(self, catalogue_dir: Path) -> None:
        self.catalogue_dir = Path(catalogue_dir)

    def translate(
        self, intent: Intent, base_dir: Path, feedback: VerificationReport | None = None
    ) -> TranslationResult:
        if intent.expected in ("clarify", "refuse"):
            answer = intent.gold_answer or {}
            return TranslationResult(
                status=intent.expected,
                question=answer.get("question"),
                reason=answer.get("reason", "intention à refuser"),
            )
        candidate = gold_candidate(intent, self.catalogue_dir)
        if candidate is None or intent.gold_spec is None:
            return TranslationResult(status="error", reason="pas de solution de référence")
        return TranslationResult(status="ok", spec=intent.gold_spec, candidate=candidate)


@dataclass
class ApplyResult:
    ok: bool
    commit: str
    message: str = ""


class FakeLab:
    """Réseau simulé en mémoire : l'état est l'ensemble des frr.conf « appliqués »."""

    name = "fake"

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.state: dict[str, str] = {
            p.stem: p.read_text(encoding="utf-8") for p in sorted(self.base_dir.glob("*.conf"))
        }
        self.commits: dict[str, dict[str, str]] = {}
        self.invariants = load_invariants()

    def _commit(self, state: dict[str, str]) -> str:
        digest = hashlib.sha1("".join(f"{k}{v}" for k, v in sorted(state.items())).encode()).hexdigest()[:7]
        self.commits[digest] = dict(state)
        return digest

    def snapshot(self, name: str = "") -> str:
        return self._commit(self.state)

    def apply(self, candidate: ConfigCandidate, mode: str = "vagues") -> ApplyResult:
        for router, text in candidate.files.items():
            if parse_config(text, router).issues:
                return ApplyResult(False, self._commit(self.state), f"vtysh -b : erreur sur {router}")
        self.state.update(candidate.files)
        return ApplyResult(True, self._commit(self.state))

    def rollback(self, commit: str) -> None:
        self.state = dict(self.commits[commit])

    def model(self) -> NetworkModel:
        return NetworkModel({r: parse_config(t, r) for r, t in self.state.items()})

    def anomalies(self, base_commit: str) -> list[str]:
        """Ce que la télémétrie verrait : un invariant cassé en production."""
        base = NetworkModel({r: parse_config(t, r) for r, t in self.commits[base_commit].items()})
        return [name for name, _ in violated_invariants(self.model(), base, self.invariants)]

    def twin_test(self, candidate: ConfigCandidate) -> dict:
        base_commit = self.snapshot()
        twin = FakeLab(self.base_dir)
        twin.state = dict(self.state)
        twin.commits = dict(self.commits)
        applied = twin.apply(candidate, "direct")
        if not applied.ok:
            return {"verdict": "echec", "reason": applied.message}
        problems = twin.anomalies(base_commit)
        return {"verdict": "echec" if problems else "ok", "reason": ", ".join(problems)}


class RulesRiskStub:
    """Version minimale du prédicteur par règles de la partie D (seuils 0,3 et 0,6)."""

    name = "rules"

    def assess(
        self, spec: IntentSpec, cand: ConfigCandidate, report: VerificationReport | None, snap=None
    ) -> RiskAssessment:
        score = 0.15 * min(len(cand.files) / 5, 1)
        text = "\n".join(cand.files.values())
        if "router bgp" in text and any("neighbor" in t for t in cand.files.values()):
            score += 0.05
        if report is None:
            score += 0.3
        elif report.status != "pass":
            score += 0.6
        score = min(score, 1.0)
        mode = "auto" if score < 0.3 else "slow" if score < 0.6 else "human"
        return RiskAssessment(intent_id=report.intent_id if report else "", score=round(score, 3), mode=mode)
