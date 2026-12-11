"""Contrats de données partagés entre les modules (Pydantic v2).

Ce fichier reprend le §8.1 du plan de travail et le rapport de la partie A
(§3.2.5 : format de l'enregistrement de changement). Toute modification après
le gel suit la procédure §6.3 du plan : ajout d'un champ optionnel uniquement,
CONTRACT_VERSION incrémentée, entrée dans CHANGELOG.md.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "1.0"

Category = Literal["reachability", "isolation", "waypoint", "preferred_path", "add_site"]
Expected = Literal["implement", "clarify", "refuse"]
PropertyKind = Literal["reachable", "isolated", "via", "preferred_path", "unchanged"]


class Intent(BaseModel):
    """Intention exprimée par l'opérateur (une entrée du catalogue)."""

    id: str  # "I017"
    text: str  # "Isoler le VLAN invités du serveur RH"
    lang: Literal["fr", "en"]
    category: Category
    expected: Expected
    topology: str = "main"


class Property(BaseModel):
    """Propriété vérifiable de la spécification formelle."""

    kind: PropertyKind
    src: str  # nom d'hôte ou de réseau : "guest-net"
    dst: str
    protocol: Optional[Literal["icmp", "tcp", "udp"]] = None
    port: Optional[int] = None
    via: Optional[str] = None  # routeur de passage : "r3"
    condition: Optional[str] = None  # "unless_link_down:r2-r4"


class IntentSpec(BaseModel):
    intent_id: str
    properties: list[Property]
    reformulation: str = ""  # remplie par gabarit, jamais par le LLM


class ConfigCandidate(BaseModel):
    intent_id: str
    base_version: str  # sha Git de la configuration de départ
    configs: dict[str, str]  # {"r3": "<frr.conf COMPLET>"} : routeurs modifiés seulement


class TranslationResult(BaseModel):
    status: Literal["ok", "clarify", "refuse", "error"]
    spec: Optional[IntentSpec] = None
    candidate: Optional[ConfigCandidate] = None
    question: Optional[str] = None  # si status == "clarify"
    reason: Optional[str] = None  # si status == "refuse" ou "error"
    attempts: int = 1
    tokens: int = 0
    latency_ms: int = 0
    features: dict[str, float] = Field(default_factory=dict)


class PropertyResult(BaseModel):
    index: int
    satisfied: bool
    counterexample: Optional[str] = None  # une ligne : flux, routeur, action


class VerificationReport(BaseModel):
    intent_id: str
    status: Literal["pass", "fail", "error"]
    properties: list[PropertyResult] = Field(default_factory=list)
    invariants_violated: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    backend: str = ""  # "static" | "batfish" | "replay" | "always_pass"
    message: str = ""


class RiskAssessment(BaseModel):
    intent_id: str
    score: float = Field(ge=0, le=1)
    mode: Literal["auto", "slow", "human"]
    features: dict[str, float] = Field(default_factory=dict)


class TelemetrySample(BaseModel):
    """Une ligne du fichier JSONL de télémétrie (un échantillon par seconde).

    Le plan nommait ce modèle « TelemetryWindow » ; ce nom est réservé par le
    rapport de la partie A (§3.2.3) à la fenêtre (fichier JSONL + durée)
    renvoyée par netctl.telemetry(). Les clés de métriques sont inchangées.
    """

    ts: float  # horodatage Unix
    target: Literal["prod", "twin"] = "prod"
    metrics: dict[str, float]  # {"loss:guest-host>hr-server": 0.0, "ospf_nbrs:r2": 3, ...}


class AnomalyVerdict(BaseModel):
    anomalous: bool
    score: float
    reason: str = ""


class DeploymentResult(BaseModel):
    intent_id: str
    outcome: Literal["deployed", "rolled_back", "blocked", "aborted"]
    mode: Literal["direct", "vagues"] = "vagues"
    waves_done: int = 0
    commit_avant: str = ""
    commit_apres: Optional[str] = None
    loss_pct: float = 0.0
    downtime_ms: int = 0
    rollback_ms: Optional[int] = None
    message: str = ""


class RunRecord(BaseModel):
    """Enregistrement de changement : une ligne JSONL par exécution.

    Les huit premiers champs sont exactement ceux du rapport de la partie A
    (§3.2.5). Les champs suivants sont ceux du plan (§8.1) utilisés par
    l'orchestrateur (partie C) et par l'évaluation (partie D).
    """

    id: str  # "2026-11-27T10:14:00Z-a3f9"
    mode: Optional[Literal["direct", "vagues"]] = None
    commit_avant: str = ""
    commit_apres: Optional[str] = None
    loss_pct: float = 0.0
    downtime_ms: int = 0
    rollback_ms: Optional[int] = None
    verdict: Literal["ok", "echec"] = "echec"

    seed: int = 0
    arm: Literal["ai_only", "classic", "hybrid"] = "hybrid"
    ablations: list[str] = Field(default_factory=list)
    intent_id: str = ""
    paraphrase: int = 0
    translation: Optional[TranslationResult] = None
    verification: Optional[VerificationReport] = None
    risk: Optional[RiskAssessment] = None
    deployment: Optional[DeploymentResult] = None
    human_validations: int = 0
    checker_passed: bool = False
    invariant_violation_in_prod: bool = False
    total_ms: int = 0
    latencies_ms: dict[str, int] = Field(default_factory=dict)
    model: str = ""
    contract_version: str = CONTRACT_VERSION
