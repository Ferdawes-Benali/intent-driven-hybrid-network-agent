from __future__ import annotations

from contracts.models import DeploymentResult, TelemetrySample
from measure.loss import baseline_lost, downtime_ms, loss_pct
from measure.runlog import append_record, new_run_id, read_records, record_from_deployment


def _s(**loss) -> TelemetrySample:
    return TelemetrySample(ts=0, metrics={f"loss:{k.replace('_', '-')}": v for k, v in loss.items()})


def test_loss_and_downtime() -> None:
    samples = [_s(a=0.0, b=0.0), _s(a=1.0, b=0.0), _s(a=1.0, b=1.0), _s(a=0.0, b=0.0)]
    assert loss_pct(samples) == 37.5
    assert downtime_ms(samples, 1.0) == 2000
    assert loss_pct(samples, ignore={"loss:a"}) == 25.0


def test_baseline_lost() -> None:
    assert baseline_lost([_s(a=1.0, b=0.0)]) == {"loss:a"}


def test_run_id_format() -> None:
    rid = new_run_id()
    assert rid[4] == "-" and rid[10] == "T" and rid.count("-") >= 3


def test_record_roundtrip(tmp_path) -> None:
    dep = DeploymentResult(intent_id="I001", outcome="rolled_back", commit_avant="abc1234", rollback_ms=120)
    rec = record_from_deployment(dep, arm="hybrid", seed=1)
    assert rec.verdict == "echec" and rec.mode == "vagues" and rec.rollback_ms == 120
    path = append_record(rec, tmp_path / "runs.jsonl")
    assert [r.id for r in read_records(path)] == [rec.id]
