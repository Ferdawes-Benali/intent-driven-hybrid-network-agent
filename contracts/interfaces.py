"""Signatures que chaque module implémente.

L'API netctl suit exactement le rapport de la partie A (§3.2.3) : fonctions
de module, dataclasses ApplyResult et TelemetryWindow. Les autres interfaces
reprennent le §8.1 du plan.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from contracts.models import (
    AnomalyVerdict,
    ConfigCandidate,
    Intent,
    IntentSpec,
    RiskAssessment,
    TelemetrySample,
    TranslationResult,
    VerificationReport,
)

Target = Literal["prod", "twin"]
DeployMode = Literal["direct", "vagues"]


@dataclass
class ApplyResult:
    ok: bool
    commit: str  # identifiant Git de la configuration appliquée
    message: str  # erreur vtysh si ok est faux


@dataclass
class TelemetryWindow:
    path: Path  # fichier JSONL (une ligne = un TelemetrySample)
    duration_s: int


class NetworkSnapshot(BaseModel):
    """État complet du réseau à un commit donné (lu par netctl.network_state)."""

    version: str  # sha Git
    configs: dict[str, str]  # toutes les configurations
    hosts: dict[str, str]  # {"guest-host": "10.20.0.5"}
    links: list[tuple[str, str]] = Field(default_factory=list)  # [("r1", "r2"), ...]
    topology: str = "main"


@runtime_checkable
class Translator(Protocol):  # partie B (et bras classique, partie C)
    def translate(
        self,
        intent: Intent,
        snap: NetworkSnapshot,
        feedback: Optional[VerificationReport] = None,
    ) -> TranslationResult: ...


@runtime_checkable
class Verifier(Protocol):  # partie C
    def verify(
        self, spec: IntentSpec, cand: ConfigCandidate, snap: NetworkSnapshot
    ) -> VerificationReport: ...


@runtime_checkable
class RiskModel(Protocol):  # partie D
    def assess(
        self,
        spec: IntentSpec,
        cand: ConfigCandidate,
        report: VerificationReport,
        snap: NetworkSnapshot,
    ) -> RiskAssessment: ...


@runtime_checkable
class AnomalyDetector(Protocol):  # partie D
    def fit(self, normal: list[TelemetrySample]) -> None: ...

    def score(self, window: TelemetrySample) -> AnomalyVerdict: ...
