"""Banc d'évaluation (partie D) : campagne avec reprise, statistiques, figures."""

from __future__ import annotations

import numpy as np
import pytest

import eval.figures as fg
import eval.run_campaign as rc
import eval.stats as st
from agent.catalogue_io import load_intents
from agent.settings import load_settings

TUNE = [i for i in load_intents(load_settings().catalogue_dir).values() if i.split == "tune"]


@pytest.fixture
def results(tmp_path, monkeypatch):
    for mod in (rc, st, fg):
        monkeypatch.setattr(mod, "RESULTS", tmp_path)
    return tmp_path


def test_bootstrap_ci() -> None:
    lo, hi = st.bootstrap_ci(np.array([1.0] * 8 + [0.0] * 2))
    assert lo < 0.8 < hi


def test_configurations() -> None:
    assert rc.configurations(["classic", "hybrid"], ["no_twin"]) == [
        ("classic", ()),
        ("hybrid", ()),
        ("hybrid", ("no_twin",)),
    ]


@pytest.mark.skipif(not TUNE, reason="pas d'intentions de réglage dans le catalogue")
def test_small_campaign_resumes_and_summarizes(results) -> None:
    args = dict(
        name="t", arms=["classic", "hybrid"], ablations=["no_twin"], split="tune", paraphrases=[0], seeds=[1]
    )
    path = rc.run(**args)
    n = len(path.read_text(encoding="utf-8").splitlines())
    assert n == 3 * len(TUNE)
    rc.run(**args)  # reprise : rien de nouveau
    assert len(path.read_text(encoding="utf-8").splitlines()) == n
    summary = st.summarize(st.to_frame(path)).set_index("config")
    assert set(summary.index) == {"classic", "hybrid", "hybrid+no_twin"}
    assert summary.loc["hybrid", "violations_prod"] == 0
    assert 0 <= summary.loc["hybrid", "taux_corrects"] <= 1


@pytest.mark.skipif(not TUNE, reason="pas d'intentions de réglage dans le catalogue")
def test_figures(results) -> None:
    rc.run("f", ["hybrid"], [], "tune", [0], [1])
    paths = fg.make("f")
    assert paths and all(p.exists() for p in paths)
