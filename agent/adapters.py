"""Choix des modules selon la configuration : module réel s'il existe, remplaçant sinon."""

from __future__ import annotations

import importlib
from pathlib import Path

from agent.settings import ROOT, Settings
from agent.stubs import FakeLab, GoldTranslatorStub, RulesRiskStub
from classic.render import ClassicTranslator
from contracts import ConfigCandidate
from verifier import get_verifier


def _try(module: str, attr: str):
    try:
        return getattr(importlib.import_module(module), attr)
    except (ImportError, AttributeError):
        return None


def load_translator(settings: Settings):
    if settings.translator == "classic":
        return ClassicTranslator()
    if settings.translator == "llm":
        cls = _try("translator.translate", "LLMTranslator")
        if cls is None:
            raise RuntimeError("AGENT_TRANSLATOR=llm mais translator/translate.py (partie B) est absent")
        return cls()
    return GoldTranslatorStub(settings.catalogue_dir)


def load_verifier(settings: Settings):
    return get_verifier(settings.verifier)


def load_risk(settings: Settings):
    if settings.risk == "model":
        cls = _try("risk.model", "ModelRisk")
        if cls is not None:
            return cls()
    cls = _try("risk.rules", "RuleRisk")
    return cls() if cls is not None else RulesRiskStub()


class NetctlLab:
    """Adaptateur vers l'API netctl réelle de la partie A (LAB_TARGET=lab)."""

    name = "lab"

    def __init__(self, base_dir: Path) -> None:
        self.netctl = importlib.import_module("netctl")
        self.base_dir = base_dir
        self.work = ROOT / "var/run/candidate"

    def _write(self, candidate: ConfigCandidate) -> Path:
        for old in self.work.glob("*.conf"):
            old.unlink()
        return candidate.write(self.work)

    def snapshot(self, name: str = "") -> str:
        return self.netctl.snapshot(name)

    def apply(self, candidate: ConfigCandidate, mode: str = "vagues"):
        return self.netctl.apply(self._write(candidate), mode=mode)

    def rollback(self, commit: str) -> None:
        self.netctl.rollback(commit)

    def twin_test(self, candidate: ConfigCandidate) -> dict:
        return self.netctl.twin_test(self._write(candidate))

    def anomalies(self, base_commit: str) -> list[str]:
        return []  # la surveillance pendant les vagues est faite par netctl/waves + partie D


def load_lab(settings: Settings):
    if settings.lab_target == "lab":
        return NetctlLab(settings.base_dir)
    return FakeLab(settings.base_dir)
