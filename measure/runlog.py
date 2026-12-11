"""Journal des changements : une ligne RunRecord (JSON) par exécution."""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional

from contracts.io import append_jsonl, read_jsonl
from contracts.models import DeploymentResult, RunRecord
from netctl.model import REPO_ROOT

DEFAULT_LOG = REPO_ROOT / "var" / "runs" / "changes.jsonl"


def new_run_id(now: Optional[datetime] = None) -> str:
    """Identifiant horodaté : 2026-11-27T10:14:00Z-a3f9."""
    now = now or datetime.now(UTC)
    return f"{now.strftime('%Y-%m-%dT%H:%M:%SZ')}-{secrets.token_hex(2)}"


def record_from_deployment(dep: DeploymentResult, **fields) -> RunRecord:
    """Construit l'enregistrement de changement (format du rapport, §3.2.5)."""
    data = dict(
        mode=dep.mode,
        commit_avant=dep.commit_avant,
        commit_apres=dep.commit_apres,
        loss_pct=dep.loss_pct,
        downtime_ms=dep.downtime_ms,
        rollback_ms=dep.rollback_ms,
        verdict="ok" if dep.outcome == "deployed" else "echec",
        intent_id=dep.intent_id,
        deployment=dep,
    )
    data.update(fields)
    data["id"] = data.get("id") or new_run_id()
    return RunRecord(**data)


def append_record(record: RunRecord, path: Optional[Path] = None) -> Path:
    target = Path(path) if path else DEFAULT_LOG
    append_jsonl(target, record)
    return target


def read_records(path: Optional[Path] = None) -> Iterator[RunRecord]:
    return read_jsonl(Path(path) if path else DEFAULT_LOG, RunRecord)
