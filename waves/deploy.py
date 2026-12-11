"""Déploiement par vagues (rapport, partie A, §3.2.6).

1. découper les routeurs en lots ;
2. pour chaque lot, appliquer la configuration, attendre la convergence OSPF
   et lire la télémétrie ;
3. si la détection d'anomalies signale une dégradation, arrêter la vague,
   appeler rollback avec le commit précédent et enregistrer le verdict echec ;
4. sinon, passer au lot suivant ;
5. à la fin, enregistrer le verdict ok.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from typing import Optional

from contracts.interfaces import AnomalyDetector
from contracts.models import AnomalyVerdict, ConfigCandidate, DeploymentResult, TelemetrySample
from measure.loss import baseline_lost, downtime_ms, loss_pct
from netctl.apply import CandidateError, check_candidate_routers
from netctl.backend import get_backend
from netctl.rollback import rollback
from netctl.snapshot import read_running, snapshot
from netctl.telemetry import expected_neighbors, sample, wait_converged

log = logging.getLogger("waves")

LOSS_THRESHOLD = 0.05


class BuiltinLossGuard:
    """Garde minimale utilisée si aucun détecteur de la partie D n'est fourni.

    Anomalie si la perte moyenne des paires suivies dépasse 5 % ou si un
    routeur perd des voisins OSPF par rapport à la référence.
    """

    def __init__(self, ignore: Iterable[str] = ()) -> None:
        self.ignore = set(ignore)
        self.nbrs: dict[str, float] = {}

    def fit(self, normal: list[TelemetrySample]) -> None:
        self.ignore |= baseline_lost(normal)
        if normal:
            self.nbrs = {k: v for k, v in normal[-1].metrics.items() if k.startswith("ospf_nbrs:")}

    def score(self, window: TelemetrySample) -> AnomalyVerdict:
        keys = [k for k in window.metrics if k.startswith("loss:") and k not in self.ignore]
        loss = sum(window.metrics[k] for k in keys) / len(keys) if keys else 0.0
        dropped = [k for k, v in self.nbrs.items() if window.metrics.get(k, v) < v]
        if loss > LOSS_THRESHOLD:
            return AnomalyVerdict(anomalous=True, score=loss, reason=f"perte {loss:.0%}")
        if dropped:
            return AnomalyVerdict(anomalous=True, score=1.0, reason=f"voisins OSPF perdus : {dropped}")
        return AnomalyVerdict(anomalous=False, score=loss)


def make_batches(routers: Iterable[str], size: int = 1) -> list[list[str]]:
    """Découpe les routeurs modifiés en lots ; les routeurs d'accès d'abord, la bordure en dernier."""
    backend = get_backend()
    order = {"acces": 0, "distribution": 1, "coeur": 2, "bordure": 3}
    ranked = sorted(
        routers,
        key=lambda r: (order.get(backend.addressing.routers.get(r, {}).get("role", ""), 2), r),
    )
    return [ranked[i : i + size] for i in range(0, len(ranked), max(1, size))]


def _collect(n: int, target: str, interval_s: float) -> list[TelemetrySample]:
    backend = get_backend()
    out = []
    for _ in range(n):
        out.append(sample(target))
        if backend.realtime:
            time.sleep(interval_s)
    return out


def deploy(
    candidate: ConfigCandidate,
    detector: Optional[AnomalyDetector] = None,
    target: str = "prod",
    batch_size: int = 1,
    baseline_samples: int = 3,
    samples_per_wave: int = 3,
    interval_s: float = 1.0,
    convergence_timeout_s: float = 40.0,
    expected_loss: Iterable[str] = (),
) -> DeploymentResult:
    """Déploie la candidate lot par lot ; retour arrière au premier signal d'anomalie.

    expected_loss : métriques « loss:src>dst » qui doivent devenir nulles par
    construction (intention d'isolation) et que la surveillance ignore.
    """
    intent_id = candidate.intent_id
    try:
        check_candidate_routers(candidate.configs)
    except CandidateError as exc:
        return DeploymentResult(intent_id=intent_id, outcome="blocked", message=str(exc))

    commit_before = snapshot(f"avant-vagues-{intent_id or 'candidate'}", target)
    baseline = _collect(baseline_samples, target, interval_s)
    ignore = set(expected_loss) | baseline_lost(baseline)
    guard = detector if detector is not None else BuiltinLossGuard(ignore)
    guard.fit(baseline)

    window: list[TelemetrySample] = []
    running = read_running(target)
    batches = make_batches(candidate.configs, batch_size)
    backend = get_backend()
    for i, batch in enumerate(batches, start=1):
        reason = ""
        for router in batch:
            ok, message = backend.load_config(router, candidate.configs[router], target)
            if not ok:
                reason = f"configuration refusée sur {router} : {message}"
                break
            running[router] = candidate.configs[router]
        if not reason and not wait_converged(
            expected_neighbors(running), target, timeout_s=convergence_timeout_s
        ):
            reason = f"convergence OSPF non atteinte après la vague {i}"
        if not reason:
            for s in _collect(samples_per_wave, target, interval_s):
                window.append(s)
                verdict = _score(guard, s, ignore)
                if verdict.anomalous:
                    reason = f"anomalie après la vague {i} : {verdict.reason}"
                    break
        if reason:
            log.warning("arrêt du déploiement : %s", reason)
            t0 = time.perf_counter()
            rollback(commit_before, target)
            rollback_ms = int((time.perf_counter() - t0) * 1000)
            return DeploymentResult(
                intent_id=intent_id,
                outcome="rolled_back",
                mode="vagues",
                waves_done=i - 1,
                commit_avant=commit_before,
                commit_apres=None,
                loss_pct=loss_pct(window, ignore),
                downtime_ms=downtime_ms(window, interval_s, ignore),
                rollback_ms=rollback_ms,
                message=reason,
            )
    commit_after = snapshot(f"apres-vagues-{intent_id or 'candidate'}", target)
    return DeploymentResult(
        intent_id=intent_id,
        outcome="deployed",
        mode="vagues",
        waves_done=len(batches),
        commit_avant=commit_before,
        commit_apres=commit_after,
        loss_pct=loss_pct(window, ignore),
        downtime_ms=downtime_ms(window, interval_s, ignore),
        rollback_ms=None,
        message=f"{len(batches)} vague(s) déployée(s)",
    )


def deploy_direct(
    candidate: ConfigCandidate, target: str = "prod", expected_loss: Iterable[str] = ()
) -> DeploymentResult:
    """Une seule vague, sans surveillance entre lots (bras « ai_only » et ablation no_waves)."""
    intent_id = candidate.intent_id
    try:
        check_candidate_routers(candidate.configs)
    except CandidateError as exc:
        return DeploymentResult(intent_id=intent_id, outcome="blocked", mode="direct", message=str(exc))
    backend = get_backend()
    commit_before = snapshot(f"avant-direct-{intent_id or 'candidate'}", target)
    baseline = _collect(1, target, 0)
    ignore = set(expected_loss) | baseline_lost(baseline)
    for router in sorted(candidate.configs):
        ok, message = backend.load_config(router, candidate.configs[router], target)
        if not ok:
            rollback(commit_before, target)
            return DeploymentResult(
                intent_id=intent_id,
                outcome="aborted",
                mode="direct",
                commit_avant=commit_before,
                message=f"configuration refusée sur {router} : {message}",
            )
    after = _collect(1, target, 0)
    commit_after = snapshot(f"apres-direct-{intent_id or 'candidate'}", target)
    return DeploymentResult(
        intent_id=intent_id,
        outcome="deployed",
        mode="direct",
        waves_done=1,
        commit_avant=commit_before,
        commit_apres=commit_after,
        loss_pct=loss_pct(after, ignore),
        downtime_ms=downtime_ms(after, 1.0, ignore),
        message="déploiement direct",
    )


def _score(guard: AnomalyDetector, s: TelemetrySample, ignore: set[str]) -> AnomalyVerdict:
    """Retire les paires ignorées avant de transmettre l'échantillon au détecteur."""
    metrics = {k: v for k, v in s.metrics.items() if k not in ignore}
    return guard.score(TelemetrySample(ts=s.ts, target=s.target, metrics=metrics))
