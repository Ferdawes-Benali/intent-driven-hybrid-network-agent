"""Contrats partagés entre les modules (version provisoire écrite pour la partie C).

Ces modèles reprennent les noms gelés dans CHANGELOG.md (contrats 1.0) et les
champs décrits dans le rapport de conception. Si la partie A pousse sa propre
version de ``contracts/``, c'est la sienne qui fait foi : il suffit alors de
vérifier que les champs utilisés par ``verifier/``, ``classic/`` et ``agent/``
existent avec le même nom.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

PropertyKind = Literal["reachable", "isolated", "via", "preferred_path", "unchanged"]


class Property(BaseModel):
    """Une propriété que le réseau doit satisfaire après le changement."""

    kind: PropertyKind
    src: str
    dst: str
    via: Optional[str] = None
    protocol: Optional[str] = None
    port: Optional[int] = None
    condition: Optional[str] = None  # ex. "unless_link_down:r2-r3"


class IntentSpec(BaseModel):
    properties: list[Property] = Field(default_factory=list)


class Intent(BaseModel):
    """Une intention du catalogue (champs utiles à l'orchestrateur)."""

    id: str
    text: str
    lang: str = "fr"
    category: str = ""
    expected: Literal["implement", "clarify", "refuse"] = "implement"
    split: str = "test"
    params: Optional[dict[str, Any]] = None
    gold_spec: Optional[IntentSpec] = None
    gold_configs: Optional[str] = None
    gold_answer: Optional[dict[str, Any]] = None
    checkers: list[dict[str, Any]] = Field(default_factory=list)
    paraphrases: list[dict[str, str]] = Field(default_factory=list)


class ConfigCandidate(BaseModel):
    """Configurations complètes des routeurs modifiés (nom du routeur -> frr.conf)."""

    files: dict[str, str] = Field(default_factory=dict)
    base_version: str = ""

    def write(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        for router, text in self.files.items():
            (directory / f"{router}.conf").write_text(text, encoding="utf-8")
        return directory


class TranslationResult(BaseModel):
    status: Literal["ok", "clarify", "refuse", "error"]
    spec: Optional[IntentSpec] = None
    candidate: Optional[ConfigCandidate] = None
    question: Optional[str] = None
    reason: Optional[str] = None
    attempts: int = 1
    tokens: int = 0
    latency_ms: int = 0
    features: dict[str, float] = Field(default_factory=dict)


class PropertyResult(BaseModel):
    index: int
    satisfied: bool
    counterexample: Optional[str] = None


class VerificationReport(BaseModel):
    intent_id: str
    status: Literal["pass", "fail", "error"]
    properties: list[PropertyResult] = Field(default_factory=list)
    invariants_violated: list[str] = Field(default_factory=list)
    message: str = ""
    latency_ms: int = 0

    def feedback(self) -> str:
        """Texte court renvoyé au traducteur lors d'une correction."""
        lines = [f"propriété {p.index} : {p.counterexample}" for p in self.properties if not p.satisfied]
        lines += [f"invariant violé : {name}" for name in self.invariants_violated]
        if self.message:
            lines.append(self.message)
        return "\n".join(lines)


class RiskAssessment(BaseModel):
    intent_id: str
    score: float = Field(ge=0, le=1)
    mode: Literal["auto", "slow", "human"]
    features: dict[str, float] = Field(default_factory=dict)


class DeploymentResult(BaseModel):
    """Enregistrement de changement produit par la partie A."""

    outcome: Literal["deployed", "rolled_back", "failed"] = "deployed"
    mode: str = "direct"
    commit_before: str = ""
    commit_after: str = ""
    loss_pct: float = 0.0
    downtime_ms: int = 0
    rollback_ms: Optional[int] = None


Outcome = Literal["deployed", "rolled_back", "blocked", "clarified", "refused", "no_decision", "aborted"]


class RunRecord(BaseModel):
    """Une ligne de eval/results/runs.jsonl : toutes les étapes d'une exécution."""

    run_id: str
    arm: Literal["ai_only", "classic", "hybrid"]
    ablations: list[str] = Field(default_factory=list)
    intent_id: str
    paraphrase: int = 0
    seed: int = 0
    model: str = ""
    translation: dict[str, Any] = Field(default_factory=dict)
    verification: dict[str, Any] = Field(default_factory=dict)
    risk: dict[str, Any] = Field(default_factory=dict)
    twin: dict[str, Any] = Field(default_factory=dict)
    deployment: dict[str, Any] = Field(default_factory=dict)
    outcome: Outcome = "aborted"
    expected: str = "implement"
    checker_passed: Optional[bool] = None
    invariant_violation_in_prod: Optional[bool] = None
    human_validations: int = 0
    error: str = ""
    total_ms: int = 0
