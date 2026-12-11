from __future__ import annotations

import numpy as np

import eval.run_campaign as rc
import eval.stats as st


def test_bootstrap_ci() -> None:
    lo, hi = st.bootstrap_ci(np.array([1.0] * 8 + [0.0] * 2))
    assert lo < 0.8 < hi


def test_small_campaign_resumes_and_summarizes(fake_net, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(rc, "RESULTS", tmp_path)
    monkeypatch.setattr(st, "RESULTS", tmp_path)
    args = dict(
        name="t", arms=["classic", "hybrid"], ablations=["no_twin"], split="tune", paraphrases=[0], seeds=[1]
    )
    path = rc.run(**args)
    n = len(path.read_text().splitlines())
    assert n == 3 * 10
    rc.run(**args)  # reprise : rien de nouveau
    assert len(path.read_text().splitlines()) == n
    summary = st.summarize(st.to_frame(path))
    assert set(summary.config) == {"classic", "hybrid", "hybrid+no_twin"}
    assert summary.set_index("config").loc["hybrid", "violations_prod"] == 0


def test_figures(fake_net, tmp_path, monkeypatch) -> None:
    import eval.figures as fg

    for mod in (rc, st, fg):
        monkeypatch.setattr(mod, "RESULTS", tmp_path)
    rc.run("f", ["hybrid"], [], "tune", [0], [1])
    paths = fg.make("f")
    assert paths and all(p.exists() for p in paths)
