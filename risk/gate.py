"""Politique de mode : score de risque -> auto / slow / human."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml

THRESHOLDS_FILE = Path(__file__).resolve().parent / "thresholds.yaml"
Mode = Literal["auto", "slow", "human"]


def load_thresholds(path: Path = THRESHOLDS_FILE) -> dict[str, float]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    t = {"auto_below": float(data["auto_below"]), "human_from": float(data["human_from"])}
    if not 0 <= t["auto_below"] <= t["human_from"] <= 1:
        raise ValueError("seuils incohérents : 0 <= auto_below <= human_from <= 1")
    return t


def mode_for(score: float, thresholds: dict[str, float] | None = None) -> Mode:
    t = thresholds or load_thresholds()
    if score < t["auto_below"]:
        return "auto"
    if score < t["human_from"]:
        return "slow"
    return "human"


DEPLOY_MODE = {"auto": "direct", "slow": "vagues", "human": "vagues"}
