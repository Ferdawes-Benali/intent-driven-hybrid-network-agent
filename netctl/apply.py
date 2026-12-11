"""apply() : écrit la configuration candidate puis la charge (vtysh) sur les routeurs."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal, Optional

from contracts.interfaces import AnomalyDetector, ApplyResult
from contracts.io import read_candidate
from netctl.backend import get_backend
from netctl.configrepo import repo_for
from netctl.snapshot import snapshot

log = logging.getLogger("netctl")


class CandidateError(ValueError):
    """Candidate inutilisable (routeur inconnu ou dossier vide)."""


def check_candidate_routers(configs: dict[str, str]) -> None:
    backend = get_backend()
    known = set(backend.routers())
    if not configs:
        raise CandidateError("candidate vide : aucun fichier <routeur>.conf")
    unknown = sorted(set(configs) - known)
    if unknown:
        raise CandidateError(f"routeurs inconnus ou non gérés : {', '.join(unknown)}")


def load_routers(configs: dict[str, str], target: str) -> tuple[bool, str]:
    """Charge les configurations routeur par routeur ; s'arrête au premier refus."""
    backend = get_backend()
    for router in sorted(configs):
        ok, message = backend.load_config(router, configs[router], target)
        if not ok:
            return False, f"{router} : {message}"
    return True, ""


def apply(
    candidate: Path,
    mode: Literal["direct", "vagues"] = "vagues",
    target: str = "prod",
    stop_signal: Optional[AnomalyDetector] = None,
) -> ApplyResult:
    """Écrit la configuration candidate puis exécute vtysh.

    mode="direct" : tous les routeurs d'un coup ; en cas de refus, retour au
    commit précédent. mode="vagues" : délègue au module waves (lots,
    surveillance de la télémétrie, retour arrière) avec le détecteur fourni.
    """
    cand = read_candidate(Path(candidate))
    try:
        check_candidate_routers(cand.configs)
    except CandidateError as exc:
        return ApplyResult(ok=False, commit="", message=str(exc))
    if mode == "vagues":
        from waves.deploy import deploy

        result = deploy(cand, detector=stop_signal, target=target)
        commit = result.commit_apres or result.commit_avant
        return ApplyResult(ok=result.outcome == "deployed", commit=commit, message=result.message)
    before = snapshot(f"avant-{cand.intent_id or 'apply'}", target)
    ok, message = load_routers(cand.configs, target)
    if not ok:
        log.warning("apply refusé, retour à %s : %s", before, message)
        from netctl.rollback import rollback

        rollback(before, target)
        return ApplyResult(ok=False, commit=before, message=message)
    after = snapshot(f"apres-{cand.intent_id or 'apply'}", target)
    return ApplyResult(ok=True, commit=after, message="")


def current_commit(target: str = "prod") -> str:
    backend = get_backend()
    return repo_for(backend.addressing.topology, target).head()
