"""Le catalogue fusionné est valide (même contrôle que « make catalogue »)."""

from pathlib import Path

import pytest

from agent.settings import load_settings
from catalogue.validate import INTENTS, check_intent, load_splits
from verifier import get_verifier

PATHS = sorted(INTENTS.glob("*.yaml"))


def test_splits_are_disjoint_and_sized():
    splits = load_splits()
    assert sum(s == "tune" for s in splits.values()) == 10
    assert sum(s == "test" for s in splits.values()) == 20


@pytest.mark.parametrize("path", PATHS, ids=[p.stem for p in PATHS])
def test_intent_is_valid(path: Path):
    errors = check_intent(path, load_splits(), load_settings().base_dir, get_verifier("static"))
    assert errors == [], errors


def test_trivial_intent_is_rejected(tmp_path):
    """Une intention déjà vraie sur le réseau de base doit être refusée."""
    text = (INTENTS / "I025.yaml").read_text(encoding="utf-8")
    fake = tmp_path / "I025.yaml"
    fake.write_text(
        text.replace(
            "kind: reachable, src: voip-net, dst: lab-net", "kind: reachable, src: admin-net, dst: voip-net"
        ),
        encoding="utf-8",
    )
    errors = check_intent(fake, load_splits(), load_settings().base_dir, get_verifier("static"))
    assert any("déjà vraie" in e for e in errors)
