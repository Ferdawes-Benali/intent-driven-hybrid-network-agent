"""Fixtures communes : réseau simulé (FakeNetctl) isolé pour chaque test."""

from __future__ import annotations

import pytest


@pytest.fixture
def fake_net(tmp_path):
    """Installe un FakeNetctl neuf avec un dépôt d'état temporaire."""
    from mocks.fake_netctl import install
    from netctl.backend import set_backend

    fake = install(state_dir=str(tmp_path / "state"))
    yield fake
    set_backend(None)
