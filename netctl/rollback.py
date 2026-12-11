"""rollback() : restaure la configuration d'un commit donné et la réapplique."""

from __future__ import annotations

import logging

from netctl.backend import get_backend
from netctl.configrepo import CommitNotFoundError, repo_for
from netctl.snapshot import read_running, snapshot

log = logging.getLogger("netctl")


class RollbackError(RuntimeError):
    """Le retour arrière n'a pas pu recharger une configuration."""


def rollback(commit: str, target: str = "prod") -> None:
    """Restaure la configuration du commit donné et la réapplique.

    Commit absent : CommitNotFoundError, et aucune modification du réseau.
    """
    backend = get_backend()
    repo = repo_for(backend.addressing.topology, target)
    if not repo.exists(commit):
        raise CommitNotFoundError(f"commit de retour absent : {commit!r}")
    wanted = repo.read(commit)
    current = read_running(target)
    for router in sorted(wanted):
        if current.get(router) == wanted[router]:
            continue
        ok, message = backend.load_config(router, wanted[router], target)
        if not ok:
            raise RollbackError(f"{router} : {message}")
    snapshot(f"rollback-vers-{commit}", target)
    log.info("retour arrière vers %s terminé (%s)", commit, target)


__all__ = ["CommitNotFoundError", "RollbackError", "rollback"]
