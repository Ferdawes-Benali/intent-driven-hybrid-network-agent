"""Niveau N0 : chaque fixture JSON valide son modèle, les interfaces sont importables."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from contracts import models
from contracts.interfaces import AnomalyDetector, RiskModel, Translator, Verifier
from contracts.io import read_candidate, write_candidate

FIXTURES = Path(__file__).resolve().parents[2] / "contracts" / "fixtures"
MODEL_FOR = {
    "intent": models.Intent,
    "intent_spec": models.IntentSpec,
    "config_candidate": models.ConfigCandidate,
    "translation_result": models.TranslationResult,
    "verification_report": models.VerificationReport,
    "risk_assessment": models.RiskAssessment,
    "telemetry_sample": models.TelemetrySample,
    "anomaly_verdict": models.AnomalyVerdict,
    "deployment_result": models.DeploymentResult,
    "run_record": models.RunRecord,
}


def _model(name: str):
    for prefix in sorted(MODEL_FOR, key=len, reverse=True):
        if name.startswith(prefix):
            return MODEL_FOR[prefix]
    raise KeyError(name)


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.stem)
def test_fixture_validates(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    obj = _model(path.stem).model_validate(data)
    assert obj.model_dump(mode="json") == data


def test_run_record_keeps_part_a_fields() -> None:
    data = json.loads((FIXTURES / "run_record.json").read_text(encoding="utf-8"))
    for field in (
        "id",
        "mode",
        "commit_avant",
        "commit_apres",
        "loss_pct",
        "downtime_ms",
        "rollback_ms",
        "verdict",
    ):
        assert field in data


def test_risk_score_bounds() -> None:
    with pytest.raises(ValueError):
        models.RiskAssessment(intent_id="I001", score=1.5, mode="auto")


def test_protocols_are_runtime_checkable() -> None:
    class T:
        def translate(self, intent, snap, feedback=None):
            return None

    assert isinstance(T(), Translator)
    assert not isinstance(T(), Verifier)
    assert {Translator, Verifier, RiskModel, AnomalyDetector}


def test_candidate_roundtrip(tmp_path: Path) -> None:
    cand = models.ConfigCandidate.model_validate_json(
        (FIXTURES / "config_candidate.json").read_text(encoding="utf-8")
    )
    folder = write_candidate(cand, tmp_path / "cand")
    assert (folder / "r5.conf").exists()
    back = read_candidate(folder)
    assert back.configs == cand.configs
    assert back.intent_id == cand.intent_id
