"""Détecteur appris : Isolation Forest sur des caractéristiques de chaque échantillon."""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import IsolationForest

from contracts.models import AnomalyVerdict, TelemetrySample

FEATURES = ["loss_mean", "loss_max_router", "ospf_deficit", "bgp_deficit", "log_rtt_ratio"]


class IForestDetector:
    """Entraîné sur la référence normale + une heure de télémétrie non étiquetée ; score() < 50 ms."""

    def __init__(
        self,
        contamination: float = 0.02,
        seed: int = 42,
        min_train: int = 64,
        background_seconds: int = 3600,
        margin: float = 0.05,
    ):
        self.margin = margin
        self.threshold = 0.0
        self.contamination = contamination
        self.background_seconds = background_seconds
        self.seed = seed
        self.min_train = min_train
        self.model: IsolationForest | None = None
        self.lost: set[str] = set()
        self.counters: dict[str, float] = {}
        self.rtt_ref = 1.0

    def _features(self, s: TelemetrySample) -> list[float]:
        m = s.metrics
        keys = [k for k in m if k.startswith("loss:") and k not in self.lost]
        losses = [m[k] for k in keys]
        per_src: dict[str, list[float]] = {}
        for k in keys:
            per_src.setdefault(k.split(":", 1)[1].split(">")[0], []).append(m[k])
        loss_max = max((sum(v) / len(v) for v in per_src.values()), default=0.0)
        ospf = sum(max(0.0, v - m.get(k, v)) for k, v in self.counters.items() if k.startswith("ospf_nbrs:"))
        bgp = sum(max(0.0, v - m.get(k, v)) for k, v in self.counters.items() if k.startswith("bgp_up:"))
        rtts = [v for k, v in m.items() if k.startswith("rtt_ms:")]
        rtt = (sum(rtts) / len(rtts)) / self.rtt_ref if rtts and self.rtt_ref else 1.0
        return [
            sum(losses) / len(losses) if losses else 0.0,
            loss_max,
            ospf,
            bgp,
            float(np.log(max(rtt, 1e-3))),
        ]

    def fit(self, normal: list[TelemetrySample]) -> None:
        """Entraîne la forêt ; avec peu d'échantillons (référence prise juste avant un
        déploiement) et une forêt déjà entraînée, met seulement les références à jour."""
        if self.model is not None and len(normal) < self.min_train:
            self._set_reference(normal)
            return
        self._set_reference(normal)
        self._train(normal)

    def _set_reference(self, normal: list[TelemetrySample]) -> None:
        self.lost = {k for s in normal for k, v in s.metrics.items() if k.startswith("loss:") and v > 0}
        last = normal[-1].metrics if normal else {}
        self.counters = {k: v for k, v in last.items() if k.startswith(("ospf_nbrs:", "bgp_up:"))}
        rtts = [v for s in normal for k, v in s.metrics.items() if k.startswith("rtt_ms:")]
        self.rtt_ref = (sum(rtts) / len(rtts)) if rtts else 1.0

    def _train(self, normal: list[TelemetrySample]) -> None:
        X = np.array([self._features(s) for s in normal] or [[0, 0, 0, 0, 0]], dtype=float)
        X_ref = X.copy()
        rng = np.random.default_rng(self.seed)
        # Les colonnes de perte et de déficit sont constantes (nulles) en régime
        # normal : sans bruit, l'Isolation Forest ne peut pas les découper. On
        # complète l'ensemble par des copies légèrement bruitées.
        reps = max(1, int(np.ceil(self.min_train / len(X))))
        X_normal = np.repeat(X, reps, axis=0)
        X = X_normal + rng.normal(0, [0.005, 0.005, 0.02, 0.02, 0.05], size=X_normal.shape)
        if self.background_seconds:
            # Apprentissage non supervisé : la forêt voit aussi une heure de
            # télémétrie réaliste NON étiquetée, avec de rares événements
            # (sinon elle ne sait pas isoler une valeur hors de la plage normale).
            from mocks.telemetry_gen import generate

            background, _ = generate(self.background_seconds, self.contamination, self.seed)
            X = np.vstack([X, np.array([self._features(s) for s in background])])
        self.model = IsolationForest(
            n_estimators=100, contamination=self.contamination, random_state=self.seed
        ).fit(X)
        # Seuil calé sur la référence normale (et non sur la contamination
        # supposée) : 0,5e centile des scores normaux, moins une marge.
        normal_scores = self.model.decision_function(X_ref)
        self.threshold = float(np.percentile(normal_scores, 0.5)) - self.margin

    def score(self, window: TelemetrySample) -> AnomalyVerdict:
        if self.model is None:
            raise RuntimeError("IForestDetector.fit() doit être appelé avant score()")
        x = np.array([self._features(window)])
        s = float(self.model.decision_function(x)[0])
        anomalous = s < self.threshold
        feats = dict(zip(FEATURES, x[0].round(3).tolist(), strict=False))
        reason = f"isolation forest {s:.3f} {feats}" if anomalous else ""
        return AnomalyVerdict(anomalous=anomalous, score=round(-s, 4), reason=reason)
