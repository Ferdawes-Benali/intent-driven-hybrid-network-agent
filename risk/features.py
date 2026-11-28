"""Caractéristiques d'un changement, calculées sans exécuter le réseau."""

from __future__ import annotations

from typing import Optional

from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, IntentSpec, VerificationReport
from netctl.confedit import diff_lines

FEATURE_NAMES = [
    "routers_touched",
    "lines_changed",
    "border_touched",
    "touches_bgp",
    "adds_blackhole",
    "removes_blackhole",
    "removes_network",
    "removes_address",
    "shutdown",
    "cost_changes",
    "max_cost_delta",
    "n_properties",
    "isolation_props",
    "self_consistency",
    "invariants_violated",
]


def compute(
    spec: Optional[IntentSpec],
    cand: ConfigCandidate,
    snap: NetworkSnapshot,
    report: Optional[VerificationReport] = None,
    self_consistency: float = 1.0,
) -> dict[str, float]:
    f = dict.fromkeys(FEATURE_NAMES, 0.0)
    f["self_consistency"] = self_consistency
    border = {"r1"}
    for router, text in cand.configs.items():
        before = snap.configs.get(router, "")
        added, removed = diff_lines(before, text)
        if not added and not removed:
            continue
        f["routers_touched"] += 1
        f["lines_changed"] += len(added) + len(removed)
        f["border_touched"] = max(f["border_touched"], float(router in border))
        for line in added + removed:
            if line.startswith(("router bgp", "neighbor", "address-family")):
                f["touches_bgp"] = 1.0
        f["adds_blackhole"] += sum(1 for ln in added if ln.startswith("ip route") and "blackhole" in ln)
        f["removes_blackhole"] += sum(1 for ln in removed if ln.startswith("ip route") and "blackhole" in ln)
        f["removes_network"] += sum(1 for ln in removed if ln.startswith("network "))
        f["removes_address"] += sum(1 for ln in removed if ln.startswith("ip address "))
        f["shutdown"] += sum(1 for ln in added if ln == "shutdown")
        old = [int(ln.split()[-1]) for ln in removed if ln.startswith("ip ospf cost")]
        new = [int(ln.split()[-1]) for ln in added if ln.startswith("ip ospf cost")]
        f["cost_changes"] += len(new)
        if old and new:
            f["max_cost_delta"] = max(
                f["max_cost_delta"], max(abs(a - b) for a, b in zip(old, new, strict=False))
            )
        elif new:
            f["max_cost_delta"] = max(f["max_cost_delta"], max(abs(n - 10) for n in new))
    if spec is not None:
        f["n_properties"] = float(len(spec.properties))
        f["isolation_props"] = float(sum(p.kind == "isolated" for p in spec.properties))
    if report is not None:
        f["invariants_violated"] = float(len(report.invariants_violated))
    return f


def vector(f: dict[str, float]) -> list[float]:
    return [float(f[name]) for name in FEATURE_NAMES]
