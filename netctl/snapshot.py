"""snapshot() : enregistre la configuration courante et renvoie le commit."""

from __future__ import annotations

from contracts.interfaces import NetworkSnapshot
from netctl.backend import LabUnavailableError, get_backend
from netctl.configrepo import repo_for


def read_running(target: str = "prod") -> dict[str, str]:
    """Configurations courantes de tous les routeurs gérés."""
    backend = get_backend()
    if not backend.available(target):
        raise LabUnavailableError(f"laboratoire « {target} » non démarré")
    return {r: backend.read_config(r, target) for r in backend.routers()}


def snapshot(name: str, target: str = "prod") -> str:
    """Enregistre la configuration courante et retourne le commit."""
    backend = get_backend()
    repo = repo_for(backend.addressing.topology, target)
    return repo.commit(read_running(target), name)


def network_state(commit: str | None = None, target: str = "prod") -> NetworkSnapshot:
    """État complet du réseau (configurations, hôtes, liens) au commit donné.

    Sans commit : prend d'abord un snapshot de l'état courant.
    """
    backend = get_backend()
    repo = repo_for(backend.addressing.topology, target)
    version = commit or snapshot("etat-courant", target)
    addressing = backend.addressing
    # Les routeurs non gérés (fournisseur) ne sont jamais modifiés par netctl :
    # leur configuration de référence complète l'état pour la vérification.
    from netctl.model import load_base_configs

    unmanaged = {
        r: t for r, t in load_base_configs(addressing.topology).items() if r not in backend.routers()
    }
    configs = {**unmanaged, **repo.read(version)}
    links = [(a, b) for a, _, _, b, _, _ in addressing.links]
    return NetworkSnapshot(
        version=version,
        configs=configs,
        hosts=addressing.host_ips(),
        links=links,
        topology=addressing.topology,
    )
