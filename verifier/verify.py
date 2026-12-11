"""verify() : spécification + candidate -> VerificationReport (interface I3).

Règles du contrat : une entrée PropertyResult par propriété, dans l'ordre ;
contre-exemple d'une ligne obligatoire si une propriété n'est pas satisfaite ;
aucune exception vers l'extérieur (status "error" à la place) ; délai 60 s.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, IntentSpec, PropertyResult, VerificationReport
from netctl.model import Addressing, FrrSyntaxError
from verifier.invariants import Invariant, load_invariants
from verifier.spec_to_queries import SpecError, spec_to_queries

log = logging.getLogger("verifier")
VERIFY_TIMEOUT_S = 60.0


class _BaseVerifier:
    backend_name = "base"

    def __init__(self, invariants: list[Invariant] | None = None, timeout_s: float = VERIFY_TIMEOUT_S):
        self.invariants = invariants if invariants is not None else load_invariants()
        self.timeout_s = timeout_s

    def _engine(self, snap: NetworkSnapshot, cand: ConfigCandidate):  # pragma: no cover
        raise NotImplementedError

    def verify(self, spec: IntentSpec, cand: ConfigCandidate, snap: NetworkSnapshot) -> VerificationReport:
        start = time.perf_counter()
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(self._verify, spec, cand, snap)
        try:
            report = future.result(timeout=self.timeout_s)
        except FutureTimeout:
            report = self._error(spec, f"vérification interrompue après {self.timeout_s:.0f} s")
        except Exception as exc:  # aucune exception ne sort du module
            log.exception("erreur de vérification")
            report = self._error(spec, f"{type(exc).__name__} : {exc}")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        report.latency_ms = int((time.perf_counter() - start) * 1000)
        return report

    def _error(self, spec: IntentSpec, message: str) -> VerificationReport:
        return VerificationReport(
            intent_id=spec.intent_id, status="error", backend=self.backend_name, message=message
        )

    def _verify(self, spec: IntentSpec, cand: ConfigCandidate, snap: NetworkSnapshot) -> VerificationReport:
        try:
            queries = spec_to_queries(spec)
        except SpecError as exc:
            return self._error(spec, str(exc))
        if cand.base_version and snap.version and cand.base_version != snap.version:
            log.warning("candidate construite sur %s, état courant %s", cand.base_version, snap.version)
        try:
            engine = self._engine(snap, cand)
        except FrrSyntaxError as exc:
            return VerificationReport(
                intent_id=spec.intent_id,
                status="fail",
                backend=self.backend_name,
                properties=[
                    PropertyResult(index=i, satisfied=False, counterexample=f"configuration refusée : {exc}")
                    for i in range(len(queries))
                ],
                message="configuration candidate syntaxiquement invalide",
            )
        results = []
        for q in queries:
            ok, cex = engine.check(q)
            results.append(
                PropertyResult(
                    index=q.index,
                    satisfied=ok,
                    counterexample=None if ok else (cex or f"{q.label()} non satisfaite"),
                )
            )
        violated = []
        for inv in self.invariants:
            ok, cex = engine.check_invariant(inv)
            if not ok:
                violated.append(inv.name)
                log.info("invariant violé : %s", cex)
        if hasattr(engine, "close"):
            engine.close()
        status = "pass" if all(r.satisfied for r in results) and not violated else "fail"
        message = "" if not violated else f"invariants violés : {', '.join(violated)}"
        return VerificationReport(
            intent_id=spec.intent_id,
            status=status,
            properties=results,
            invariants_violated=violated,
            backend=self.backend_name,
            message=message,
        )


class StaticVerifier(_BaseVerifier):
    """Vérificateur par défaut : modèle statique du plan de données (sans Docker)."""

    backend_name = "static"

    def _engine(self, snap: NetworkSnapshot, cand: ConfigCandidate):
        from verifier.static_backend import StaticEngine

        return StaticEngine(snap.configs, cand.configs, Addressing.load(snap.topology))


class BatfishVerifier(_BaseVerifier):
    """Vérificateur Batfish (service docker-compose « batfish »)."""

    backend_name = "batfish"

    def _engine(self, snap: NetworkSnapshot, cand: ConfigCandidate):
        from verifier.batfish_session import BatfishEngine

        return BatfishEngine(snap.configs, cand.configs, Addressing.load(snap.topology))


def check_invariants_now(configs: dict[str, str], topology: str = "main") -> list[str]:
    """Invariants violés par un état du réseau (mesure « violation en production »)."""
    from verifier.static_backend import StaticEngine

    engine = StaticEngine(configs, {}, Addressing.load(topology))
    return [inv.name for inv in load_invariants() if not engine.check_invariant(inv)[0]]


def make_verifier(name: str) -> Callable:
    """Fabrique utilisée par agent/registry.py : static | batfish."""
    if name == "static":
        return StaticVerifier()
    if name == "batfish":
        return BatfishVerifier()
    raise ValueError(f"vérificateur inconnu : {name}")
