"""Choix du réseau piloté par netctl : laboratoire Containerlab réel ou simulacre.

LAB_TARGET=fake (défaut) : FakeNetctl, réseau en mémoire, aucun laboratoire requis.
LAB_TARGET=lab : conteneurs Containerlab via docker exec.
"""

from __future__ import annotations

import os
from typing import Optional, Protocol

from netctl.model import Addressing


class LabUnavailableError(RuntimeError):
    """Conteneur absent ou arrêté : le laboratoire n'est pas considéré comme démarré."""


class Backend(Protocol):
    addressing: Addressing
    realtime: bool  # False pour le simulacre : pas d'attente réelle entre échantillons

    def routers(self) -> list[str]: ...

    def available(self, target: str) -> bool: ...

    def read_config(self, router: str, target: str) -> str: ...

    def load_config(self, router: str, text: str, target: str) -> tuple[bool, str]: ...

    def vtysh(self, router: str, command: str, target: str) -> str: ...

    def ping(self, src_host: str, dst_ip: str, target: str) -> tuple[bool, Optional[float]]: ...

    def ospf_neighbors(self, router: str, target: str) -> int: ...

    def bgp_established(self, router: str, target: str) -> int: ...


_BACKEND: Optional[Backend] = None


def get_backend() -> Backend:
    """Renvoie le réseau courant (créé au premier appel selon LAB_TARGET et LAB_TOPOLOGY)."""
    global _BACKEND
    if _BACKEND is None:
        kind = os.environ.get("LAB_TARGET", "fake")
        topology = os.environ.get("LAB_TOPOLOGY", "main")
        if kind == "lab":
            from netctl.lab_backend import LabBackend

            _BACKEND = LabBackend(topology=topology)
        elif kind == "fake":
            from mocks.fake_netctl import FakeNetctl

            _BACKEND = FakeNetctl(topology=topology)
        else:
            raise ValueError(f"LAB_TARGET inconnu : {kind!r} (attendu : fake ou lab)")
    return _BACKEND


def set_backend(backend: Optional[Backend]) -> None:
    """Remplace le réseau courant (tests, jumeau). None : recréé au prochain appel."""
    global _BACKEND
    _BACKEND = backend
    from netctl import configrepo

    configrepo.reset_cache()
