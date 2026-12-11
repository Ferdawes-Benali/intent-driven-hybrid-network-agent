"""telemetry() : ping-mesh entre hôtes et compteurs OSPF/BGP, en JSON Lines."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional

from contracts.interfaces import TelemetryWindow
from contracts.io import append_jsonl
from contracts.models import TelemetrySample
from netctl.backend import get_backend
from netctl.model import REPO_ROOT, Network

TELEMETRY_DIR = REPO_ROOT / "var" / "telemetry"


def sample(target: str = "prod", ts: Optional[float] = None) -> TelemetrySample:
    """Un échantillon : perte et RTT pour chaque paire d'hôtes, voisins OSPF, sessions BGP."""
    backend = get_backend()
    hosts = backend.addressing.host_ips()
    pairs = [(s, d) for s in hosts for d in hosts if s != d]
    metrics: dict[str, float] = {}

    def one(pair: tuple[str, str]) -> tuple[str, str, bool, Optional[float]]:
        ok, rtt = backend.ping(pair[0], hosts[pair[1]], target)
        return pair[0], pair[1], ok, rtt

    workers = 8 if backend.realtime else 1
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for src, dst, ok, rtt in pool.map(one, pairs):
            metrics[f"loss:{src}>{dst}"] = 0.0 if ok else 1.0
            if ok and rtt is not None:
                metrics[f"rtt_ms:{src}>{dst}"] = round(rtt, 3)
    for router in backend.routers():
        metrics[f"ospf_nbrs:{router}"] = float(backend.ospf_neighbors(router, target))
        if backend.addressing.routers[router].get("role") == "bordure":
            metrics[f"bgp_up:{router}"] = float(backend.bgp_established(router, target))
    return TelemetrySample(ts=ts if ts is not None else time.time(), target=target, metrics=metrics)


def telemetry(
    duration_s: int,
    target: str = "prod",
    interval_s: float = 1.0,
    out: Optional[Path] = None,
) -> TelemetryWindow:
    """Collecte ping-mesh et compteurs OSPF/BGP pendant la durée donnée."""
    backend = get_backend()
    if out is None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        out = TELEMETRY_DIR / f"{stamp}-{target}.jsonl"
    out = Path(out)
    start = time.time()
    for i in range(max(1, int(duration_s / interval_s))):
        tick = time.time()
        ts = tick if backend.realtime else start + i * interval_s
        append_jsonl(out, sample(target, ts=ts))
        if backend.realtime:
            time.sleep(max(0.0, interval_s - (time.time() - tick)))
    return TelemetryWindow(path=out, duration_s=int(duration_s))


def expected_neighbors(configs: dict[str, str]) -> dict[str, int]:
    """Nombre de voisins OSPF attendu par routeur pour un jeu de configurations."""
    backend = get_backend()
    net = Network(configs, backend.addressing)
    return {r: net.ospf_neighbors(r) for r in configs}


def wait_converged(
    expected: dict[str, int], target: str = "prod", timeout_s: float = 40.0, poll_s: float = 1.0
) -> bool:
    """Attend que chaque routeur ait le nombre de voisins OSPF attendu."""
    backend = get_backend()
    deadline = time.time() + timeout_s
    while True:
        if all(backend.ospf_neighbors(r, target) == n for r, n in expected.items()):
            return True
        if not backend.realtime or time.time() >= deadline:
            return False
        time.sleep(poll_s)
