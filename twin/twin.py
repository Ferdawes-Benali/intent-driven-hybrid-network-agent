"""Jumeau numérique (rapport, partie A, BF5 et §3.2.7).

twin_test(candidate) : synchronise le jumeau sur la configuration courante du
réseau principal, vérifie qu'ils ne divergent pas, applique la candidate sur
le jumeau, attend la convergence, puis exécute les vérificateurs et les
sondes. Verdict « echec » si une étape échoue ou si le total dépasse 90 s.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Optional, Union

from contracts.io import read_candidate
from contracts.models import ConfigCandidate
from measure.loss import baseline_lost, loss_pct
from netctl.backend import LabUnavailableError, get_backend
from netctl.snapshot import read_running
from netctl.telemetry import expected_neighbors, sample, wait_converged

TWIN_TIMEOUT_S = 90.0

# Un vérificateur reçoit la cible ("twin") et renvoie (succès, description).
Checker = Callable[[str], tuple[bool, str]]


def sync_twin() -> Optional[str]:
    """Recopie la configuration courante du réseau principal sur le jumeau."""
    backend = get_backend()
    prod = read_running("prod")
    for router, text in prod.items():
        if backend.read_config(router, "twin") == text:
            continue
        ok, message = backend.load_config(router, text, "twin")
        if not ok:
            return f"synchronisation du jumeau refusée sur {router} : {message}"
    if read_running("twin") != prod:
        return "jumeau et réseau principal divergents avant test"
    return None


def twin_test(
    candidate: Union[Path, ConfigCandidate],
    checkers: Iterable[Checker] = (),
    expected_loss: Iterable[str] = (),
    timeout_s: float = TWIN_TIMEOUT_S,
) -> dict:
    """Clone le labo en twin-, applique la candidate, exécute vérificateurs et sondes."""
    start = time.perf_counter()
    cand = candidate if isinstance(candidate, ConfigCandidate) else read_candidate(Path(candidate))
    backend = get_backend()
    result: dict = {"verdict": "echec", "checks": [], "loss_pct": None, "message": ""}

    def done(message: str, verdict: str = "echec") -> dict:
        elapsed = time.perf_counter() - start
        if elapsed > timeout_s:
            verdict, message = "echec", f"dépassement de {timeout_s:.0f} s ({elapsed:.0f} s)"
        result.update(verdict=verdict, message=message, duration_s=round(elapsed, 2))
        return result

    if not backend.available("twin"):
        return done("jumeau non démarré (make twin-up)")
    try:
        error = sync_twin()
    except LabUnavailableError as exc:
        return done(str(exc))
    if error:
        return done(error)
    baseline = [sample("twin")]
    ignore = set(expected_loss) | baseline_lost(baseline)
    running = read_running("twin")
    for router in sorted(cand.configs):
        if router not in running:
            return done(f"routeur inconnu dans la candidate : {router}")
        ok, message = backend.load_config(router, cand.configs[router], "twin")
        if not ok:
            return done(f"configuration refusée sur {router} : {message}")
        running[router] = cand.configs[router]
    remaining = max(1.0, timeout_s - (time.perf_counter() - start))
    if not wait_converged(expected_neighbors(running), "twin", timeout_s=min(40.0, remaining)):
        return done("convergence OSPF non atteinte sur le jumeau")
    probes = [sample("twin")]
    result["loss_pct"] = loss_pct(probes, ignore)
    failed = []
    for check in checkers:
        ok, description = check("twin")
        result["checks"].append({"ok": ok, "check": description})
        if not ok:
            failed.append(description)
    if failed:
        return done(f"vérificateurs en échec : {failed}")
    if result["loss_pct"] > 0:
        return done(f"perte sur le jumeau : {result['loss_pct']} %")
    return done("candidate validée sur le jumeau", verdict="ok")
