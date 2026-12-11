"""Perte de paquets et indisponibilité calculées sur les échantillons de télémétrie."""

from __future__ import annotations

from collections.abc import Iterable

from contracts.models import TelemetrySample


def loss_keys(sample: TelemetrySample, ignore: Iterable[str] = ()) -> list[str]:
    skip = set(ignore)
    return [k for k in sample.metrics if k.startswith("loss:") and k not in skip]


def baseline_lost(baseline: list[TelemetrySample]) -> set[str]:
    """Paires déjà en perte avant le changement (isolations voulues) : exclues de la mesure."""
    lost: set[str] = set()
    for s in baseline:
        lost |= {k for k in loss_keys(s) if s.metrics[k] > 0}
    return lost


def loss_pct(samples: list[TelemetrySample], ignore: Iterable[str] = ()) -> float:
    """Pourcentage de sondes perdues pendant la fenêtre (paires ignorées exclues)."""
    total = lost = 0
    for s in samples:
        for k in loss_keys(s, ignore):
            total += 1
            lost += s.metrics[k] > 0
    return round(100.0 * lost / total, 3) if total else 0.0


def downtime_ms(samples: list[TelemetrySample], interval_s: float = 1.0, ignore: Iterable[str] = ()) -> int:
    """Durée pendant laquelle au moins une paire suivie était en perte."""
    bad = sum(1 for s in samples if any(s.metrics[k] > 0 for k in loss_keys(s, ignore)))
    return int(bad * interval_s * 1000)
