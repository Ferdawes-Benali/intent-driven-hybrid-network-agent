from __future__ import annotations

import time

import pytest

from mocks.telemetry_gen import generate
from monitor.iforest import IForestDetector
from monitor.threshold import ThresholdDetector


@pytest.fixture(scope="module")
def data():
    return generate(1800, 0.02, seed=7)


@pytest.mark.parametrize("cls", [ThresholdDetector, IForestDetector])
def test_no_alarm_on_30_min_normal(cls, data) -> None:
    samples, labels = data
    normal = [s for s, y in zip(samples, labels, strict=False) if y == 0]
    det = cls()
    det.fit(normal[:300])
    assert sum(det.score(s).anomalous for s in normal[:1800]) == 0


@pytest.mark.parametrize("cls", [ThresholdDetector, IForestDetector])
def test_detects_injected_anomalies(cls, data) -> None:
    samples, labels = data
    det = cls()
    det.fit([s for s, y in zip(samples, labels, strict=False) if y == 0][:300])
    hits = [det.score(s).anomalous for s, y in zip(samples, labels, strict=False) if y == 1]
    assert sum(hits) / len(hits) >= 0.9


def test_iforest_score_under_50ms(data) -> None:
    samples, labels = data
    det = IForestDetector()
    det.fit(samples[:300])
    t = time.perf_counter()
    det.score(samples[0])
    assert (time.perf_counter() - t) < 0.05


def test_generator_is_reproducible() -> None:
    a, la = generate(120, 0.05, seed=3)
    b, lb = generate(120, 0.05, seed=3)
    assert la == lb and [s.metrics for s in a] == [s.metrics for s in b]
