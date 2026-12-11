from pathlib import Path

import pytest

from verifier.frr_parser import load_directory
from verifier.model import NetworkModel

BASE = Path(__file__).parents[1] / "verifier" / "fixtures" / "base"


@pytest.fixture
def base_dir() -> Path:
    return BASE


@pytest.fixture
def base_texts() -> dict[str, str]:
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(BASE.glob("*.conf"))}


@pytest.fixture
def base_model() -> NetworkModel:
    return NetworkModel(load_directory(BASE))
