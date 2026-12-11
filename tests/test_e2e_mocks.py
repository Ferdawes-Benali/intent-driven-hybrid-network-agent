"""Bout en bout de la plateforme (partie A) sur simulacres, sans laboratoire.

snapshot -> jumeau -> déploiement par vagues -> RunRecord, pour une candidate
correcte et pour une candidate volontairement cassée.
"""

from __future__ import annotations

import netctl
from contracts.io import write_candidate
from contracts.models import ConfigCandidate
from measure.runlog import append_record, read_records, record_from_deployment
from netctl.model import load_base_configs
from twin.twin import twin_test
from waves.deploy import deploy

BASE = load_base_configs()


def _pipeline(configs, tmp_path, log):
    cand = ConfigCandidate(intent_id="E2E", base_version=netctl.snapshot("base"), configs=configs)
    write_candidate(cand, tmp_path / "cand")
    twin = twin_test(cand)
    if twin["verdict"] != "ok":
        return twin["verdict"], None
    dep = deploy(cand)
    append_record(record_from_deployment(dep), log)
    return twin["verdict"], dep


def test_platform_end_to_end(fake_net, tmp_path) -> None:
    log = tmp_path / "changes.jsonl"
    r3 = (
        BASE["r3"]
        .replace(" ip address 10.70.0.1/24\n", " ip address 10.70.0.1/24\n")
        .replace(
            " network 10.255.0.0/16 area 0\n", " network 10.255.0.0/16 area 0\n network 10.70.0.0/24 area 0\n"
        )
    )
    verdict, dep = _pipeline({"r3": r3}, tmp_path, log)
    assert verdict == "ok" and dep is not None and dep.outcome == "deployed"
    assert netctl.probe("admin-host", "cameras-net")

    broken = BASE["r2"].replace(" network 10.0.0.0/16 area 0\n", "")
    verdict, dep = _pipeline({"r2": broken}, tmp_path, log)
    assert verdict == "echec" and dep is None

    records = list(read_records(log))
    assert len(records) == 1 and records[0].verdict == "ok"
