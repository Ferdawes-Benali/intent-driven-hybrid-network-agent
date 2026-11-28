"""Construction des modules par leur nom (agent/config.yaml, surchargeable par variables d'environnement)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

CONFIG_FILE = Path(__file__).resolve().parent / "config.yaml"
ENV = {
    "translator": "AGENT_TRANSLATOR",
    "verifier": "AGENT_VERIFIER",
    "risk": "AGENT_RISK",
    "detector": "AGENT_DETECTOR",
    "netctl": "LAB_TARGET",
}


@dataclass
class AgentConfig:
    translator: str = "gold"
    verifier: str = "static"
    risk: str = "rules"
    detector: str = "threshold"
    netctl: str = "fake"
    llm: dict[str, Any] = field(default_factory=lambda: {"samples": 1, "rag": False})
    max_attempts: int = 3

    @classmethod
    def load(cls, path: Path = CONFIG_FILE, **overrides: Any) -> AgentConfig:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        for key, var in ENV.items():
            if os.environ.get(var):
                data[key] = os.environ[var]
        data.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**data)


def build_translator(name: str, cfg: AgentConfig):
    if name == "gold":
        from mocks.gold_translator import GoldTranslator

        return GoldTranslator()
    if name == "classic":
        from classic.classic_translate import ClassicTranslator

        return ClassicTranslator()
    if name == "llm":
        from translator.translate import LLMTranslator

        return LLMTranslator(samples=int(cfg.llm.get("samples", 1)), use_rag=bool(cfg.llm.get("rag", False)))
    if name in ("llm-gold", "llm-naive"):  # traducteur LLM complet branché sur un faux modèle (tests)
        from mocks.fake_llm import GoldLLM, NaiveLLM
        from translator.translate import LLMTranslator

        client = GoldLLM() if name == "llm-gold" else NaiveLLM()
        return LLMTranslator(client=client, samples=int(cfg.llm.get("samples", 1)))
    raise ValueError(f"traducteur inconnu : {name}")


def build_verifier(name: str):
    if name in ("static", "batfish"):
        from verifier.verify import make_verifier

        return make_verifier(name)
    if name == "replay":
        from mocks.replay_verifier import ReplayVerifier

        return ReplayVerifier()
    if name == "always_pass":
        from mocks.replay_verifier import AlwaysPassVerifier

        return AlwaysPassVerifier()
    raise ValueError(f"vérificateur inconnu : {name}")


def build_risk(name: str):
    if name == "rules":
        from risk.rules import RulesRisk

        return RulesRisk()
    if name == "model":
        from risk.model import LearnedRisk

        return LearnedRisk()
    raise ValueError(f"prédicteur de risque inconnu : {name}")


def build_detector(name: str):
    if name == "threshold":
        from monitor.threshold import ThresholdDetector

        return ThresholdDetector()
    if name == "iforest":
        from monitor.iforest import IForestDetector
        from netctl.telemetry import sample

        det = IForestDetector()
        det.fit([sample("prod") for _ in range(det.min_train)])
        return det
    raise ValueError(f"détecteur inconnu : {name}")
