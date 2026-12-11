"""Générateur de télémétrie simulée étiquetée (normale + anomalies injectées), sans labo.

python -m mocks.telemetry_gen --seconds 3600 --out var/telemetry/sim-1h.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from contracts.models import TelemetrySample


def _template() -> dict[str, float]:
    """Métriques de la configuration de base, calculées par le simulacre."""
    from mocks.fake_netctl import FakeNetctl
    from netctl.backend import set_backend
    from netctl.telemetry import sample

    set_backend(FakeNetctl())
    try:
        return sample("prod", ts=0.0).metrics
    finally:
        set_backend(None)


def generate(
    seconds: int = 3600, anomaly_rate: float = 0.02, seed: int = 42, start_ts: float = 1_795_000_000.0
) -> tuple[list[TelemetrySample], list[int]]:
    """Renvoie (échantillons, étiquettes) ; étiquette 1 = anomalie injectée."""
    rng = np.random.default_rng(seed)
    base = _template()
    loss_keys = [k for k, v in base.items() if k.startswith("loss:") and v == 0.0]
    nbr_keys = [k for k in base if k.startswith("ospf_nbrs:") and base[k] > 0]
    samples, labels = [], []
    t = 0
    while t < seconds:
        if rng.random() < anomaly_rate:
            kind = rng.choice(["burst", "nbr", "rtt"])
            length = int(rng.integers(3, 11))
            pairs = rng.choice(loss_keys, size=int(rng.integers(2, 8)), replace=False)
            router = rng.choice(nbr_keys)
            for _ in range(min(length, seconds - t)):
                m = _noisy(base, rng)
                if kind == "burst":
                    for k in pairs:
                        m[k] = 1.0
                        m.pop(k.replace("loss:", "rtt_ms:"), None)
                elif kind == "nbr":
                    m[router] = base[router] - 1
                    for k in pairs[:2]:
                        m[k] = 1.0
                else:
                    for k in m:
                        if k.startswith("rtt_ms:"):
                            m[k] *= rng.uniform(80, 200)
                samples.append(TelemetrySample(ts=start_ts + t, metrics=m))
                labels.append(1)
                t += 1
        else:
            samples.append(TelemetrySample(ts=start_ts + t, metrics=_noisy(base, rng)))
            labels.append(0)
            t += 1
    return samples, labels


def _noisy(base: dict[str, float], rng: np.random.Generator) -> dict[str, float]:
    m = dict(base)
    for k, v in base.items():
        if k.startswith("rtt_ms:"):
            m[k] = round(max(0.05, v * rng.normal(1.0, 0.1)), 3)
    return m


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=3600)
    parser.add_argument("--rate", type=float, default=0.02)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("var/telemetry/simulee.jsonl"))
    args = parser.parse_args()
    samples, labels = generate(args.seconds, args.rate, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as fh:
        for s, y in zip(samples, labels, strict=False):
            fh.write(json.dumps({**s.model_dump(), "label": y}) + "\n")
    print(f"{len(samples)} échantillons, {sum(labels)} anomalies -> {args.out}")


if __name__ == "__main__":
    main()
