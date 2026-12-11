"""Détecteur à seuil statique (v0, simulacre réel utilisable dès S1).

Anomalie si la perte moyenne des paires suivies dépasse 5 %, si un routeur
perd des voisins OSPF, si une session BGP tombe, ou si le RTT moyen est
multiplié par plus de rtt_factor par rapport à la référence.
"""

from __future__ import annotations

from contracts.models import AnomalyVerdict, TelemetrySample


class ThresholdDetector:
    def __init__(self, loss_threshold: float = 0.05, rtt_factor: float = 5.0, rtt_floor_ms: float = 50.0):
        self.loss_threshold = loss_threshold
        self.rtt_factor = rtt_factor
        self.rtt_floor_ms = rtt_floor_ms
        self.lost: set[str] = set()
        self.counters: dict[str, float] = {}
        self.rtt_ref = 0.0

    def fit(self, normal: list[TelemetrySample]) -> None:
        self.lost = {k for s in normal for k, v in s.metrics.items() if k.startswith("loss:") and v > 0}
        last = normal[-1].metrics if normal else {}
        self.counters = {k: v for k, v in last.items() if k.startswith(("ospf_nbrs:", "bgp_up:"))}
        rtts = [v for s in normal for k, v in s.metrics.items() if k.startswith("rtt_ms:")]
        self.rtt_ref = sum(rtts) / len(rtts) if rtts else 0.0

    def score(self, window: TelemetrySample) -> AnomalyVerdict:
        m = window.metrics
        keys = [k for k in m if k.startswith("loss:") and k not in self.lost]
        loss = sum(m[k] for k in keys) / len(keys) if keys else 0.0
        if loss > self.loss_threshold:
            return AnomalyVerdict(anomalous=True, score=min(1.0, loss), reason=f"perte {loss:.0%}")
        dropped = [k for k, v in self.counters.items() if m.get(k, v) < v]
        if dropped:
            return AnomalyVerdict(
                anomalous=True, score=1.0, reason=f"compteurs en baisse : {', '.join(sorted(dropped))}"
            )
        rtts = [v for k, v in m.items() if k.startswith("rtt_ms:")]
        rtt = sum(rtts) / len(rtts) if rtts else 0.0
        if self.rtt_ref and rtt > max(self.rtt_floor_ms, self.rtt_factor * self.rtt_ref):
            return AnomalyVerdict(anomalous=True, score=0.8, reason=f"RTT moyen {rtt:.1f} ms")
        return AnomalyVerdict(anomalous=False, score=loss)
