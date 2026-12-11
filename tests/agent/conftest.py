from pathlib import Path

import pytest

from agent.catalogue_io import load_intents
from agent.orchestrator import Orchestrator
from agent.runlog import RunLog
from agent.settings import Settings
from agent.stubs import FakeLab, GoldTranslatorStub, RulesRiskStub
from verifier import get_verifier

HERE = Path(__file__).parent
BASE = HERE.parent / "verifier" / "fixtures" / "base"
CATALOGUE = HERE / "fixtures" / "catalogue" / "intents"


@pytest.fixture
def intents():
    return load_intents(CATALOGUE)


@pytest.fixture
def base_texts():
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(BASE.glob("*.conf"))}


@pytest.fixture
def make_orch(tmp_path):
    def build(translator=None, verifier="static"):
        settings = Settings(base_dir=BASE, catalogue_dir=CATALOGUE, results=tmp_path / "runs.jsonl")
        gold = GoldTranslatorStub(CATALOGUE)
        return Orchestrator(
            settings,
            translator=translator or gold,
            verifier=get_verifier(verifier),
            risk=RulesRiskStub(),
            lab=FakeLab(BASE),
            runlog=RunLog(settings.results),
        )

    return build


@pytest.fixture
def gold():
    return GoldTranslatorStub(CATALOGUE)
