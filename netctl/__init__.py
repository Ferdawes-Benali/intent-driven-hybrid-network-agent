"""API netctl (rapport, partie A, §3.2.3) : point d'entrée unique vers le réseau.

from netctl import snapshot, apply, rollback, exec, telemetry, twin_test
"""

from __future__ import annotations

from pathlib import Path

from contracts.interfaces import ApplyResult, TelemetryWindow
from netctl.apply import apply
from netctl.backend import LabUnavailableError, get_backend, set_backend
from netctl.configrepo import CommitNotFoundError
from netctl.exec import CommandRefusedError, exec, probe
from netctl.rollback import RollbackError, rollback
from netctl.snapshot import network_state, snapshot
from netctl.telemetry import sample, telemetry


def twin_test(candidate: Path) -> dict:
    """Clone le labo en twin-, applique la candidate, exécute vérificateurs et sondes.

    Retourne {"verdict": "ok" | "echec", ...} en moins de 90 s (voir twin/twin.py).
    """
    from twin.twin import twin_test as _twin_test

    return _twin_test(candidate)


__all__ = [
    "ApplyResult",
    "CommandRefusedError",
    "CommitNotFoundError",
    "LabUnavailableError",
    "RollbackError",
    "TelemetryWindow",
    "apply",
    "exec",
    "get_backend",
    "network_state",
    "probe",
    "rollback",
    "sample",
    "set_backend",
    "snapshot",
    "telemetry",
    "twin_test",
]
