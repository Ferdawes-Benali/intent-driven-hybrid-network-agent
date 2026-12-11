"""Caractéristiques d'un changement, calculées sur le texte des configurations (sans réseau)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from contracts import ConfigCandidate, IntentSpec, VerificationReport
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
    "invariants_violated",
]
BORDER = {"r1"}  # routeur de bordure (session eBGP vers le fournisseur)


def base_texts(base_dir: Path) -> dict[str, str]:
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(Path(base_dir).glob("*.conf"))}


def compute(
    spec: Optional[IntentSpec],
    cand: ConfigCandidate,
    base: dict[str, str],
    report: Optional[VerificationReport] = None,
) -> dict[str, float]:
    f = dict.fromkeys(FEATURE_NAMES, 0.0)
    for router, text in cand.files.items():
        added, removed = diff_lines(base.get(router, ""), text)
        if not added and not removed:
            continue
        f["routers_touched"] += 1
        f["lines_changed"] += len(added) + len(removed)
        f["border_touched"] = max(f["border_touched"], float(router in BORDER))
        if any(ln.startswith(("router bgp", "neighbor", "address-family")) for ln in added + removed):
            f["touches_bgp"] = 1.0
        f["adds_blackhole"] += sum(ln.startswith("ip route") and "blackhole" in ln for ln in added)
        f["removes_blackhole"] += sum(ln.startswith("ip route") and "blackhole" in ln for ln in removed)
        f["removes_network"] += sum(ln.startswith("network ") for ln in removed)
        f["removes_address"] += sum(ln.startswith("ip address ") for ln in removed)
        f["shutdown"] += sum(ln == "shutdown" for ln in added)
        old = [int(ln.split()[-1]) for ln in removed if ln.startswith("ip ospf cost")]
        new = [int(ln.split()[-1]) for ln in added if ln.startswith("ip ospf cost")]
        f["cost_changes"] += len(new)
        if new:
            ref = old or [10] * len(new)
            delta = max(abs(a - b) for a, b in zip(ref, new, strict=False))
            f["max_cost_delta"] = max(f["max_cost_delta"], float(delta))
    if spec is not None:
        f["n_properties"] = float(len(spec.properties))
        f["isolation_props"] = float(sum(p.kind == "isolated" for p in spec.properties))
    if report is not None:
        f["invariants_violated"] = float(len(report.invariants_violated))
    return f


def vector(f: dict[str, float]) -> list[float]:
    return [float(f[name]) for name in FEATURE_NAMES]
