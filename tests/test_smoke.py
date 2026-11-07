"""Test de fumée du squelette : la CI doit être verte avant tout module."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_repository_layout() -> None:
    for name in ("Makefile", "requirements.txt", "pyproject.toml", ".github/workflows/ci.yml"):
        assert (ROOT / name).exists(), name
