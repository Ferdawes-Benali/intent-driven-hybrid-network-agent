"""Lecture de agent/config.yaml et des surcharges par variables d'environnement."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = Path(__file__).with_name("config.yaml")

_ENV = {
    "translator": "AGENT_TRANSLATOR",
    "verifier": "AGENT_VERIFIER",
    "risk": "AGENT_RISK",
    "detector": "AGENT_DETECTOR",
    "lab_target": "LAB_TARGET",
}


@dataclass
class Settings:
    translator: str = "gold"
    verifier: str = "static"
    risk: str = "rules"
    detector: str = "threshold"
    lab_target: str = "fake"
    max_attempts: int = 3
    base_dir: Path = ROOT / "lab/configs/base"
    catalogue_dir: Path = ROOT / "catalogue/intents"
    results: Path = ROOT / "eval/results/runs.jsonl"
    demo_intents: list[str] = field(default_factory=list)


def load_settings(path: Path = CONFIG_PATH, **overrides) -> Settings:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    for key, var in _ENV.items():
        value = os.environ.get(var)
        if value:
            raw[key] = value.split("#")[0].strip()
    base = ROOT / raw.get("base_dir", "lab/configs/base")
    if not any(base.glob("*.conf")) and raw.get("fallback_base_dir"):
        base = ROOT / raw["fallback_base_dir"]
    settings = Settings(
        translator=raw.get("translator", "gold"),
        verifier=raw.get("verifier", "static"),
        risk=raw.get("risk", "rules"),
        detector=raw.get("detector", "threshold"),
        lab_target=raw.get("lab_target", "fake"),
        max_attempts=int(raw.get("max_attempts", 3)),
        base_dir=base,
        catalogue_dir=ROOT / raw.get("catalogue_dir", "catalogue/intents"),
        results=ROOT / raw.get("results", "eval/results/runs.jsonl"),
        demo_intents=list(raw.get("demo_intents", [])),
    )
    for key, value in overrides.items():
        if value is not None:
            setattr(settings, key, value)
    return settings
