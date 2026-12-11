"""exec() : commande en lecture seule sur un routeur (liste blanche : show)."""

from __future__ import annotations

import re

from netctl.backend import get_backend
from netctl.model import IPv4Address

_FORBIDDEN = re.compile(r"[;&|`$<>\\\n]")


class CommandRefusedError(PermissionError):
    """Commande hors liste blanche : refus avec message, rien n'est exécuté."""


def exec(router: str, command: str, target: str = "prod") -> str:  # noqa: A001 (nom imposé par l'API)
    """Exécute une commande en lecture seule (liste blanche : show)."""
    cmd = command.strip()
    if not cmd.startswith("show ") or _FORBIDDEN.search(cmd):
        raise CommandRefusedError(f"commande refusée (seules les commandes show sont permises) : {cmd!r}")
    backend = get_backend()
    if router not in backend.routers():
        raise CommandRefusedError(f"routeur inconnu : {router!r}")
    return backend.vtysh(router, cmd, target)


def probe(src: str, dst: str, target: str = "prod") -> bool:
    """Ping depuis l'hôte src vers dst (nom du plan d'adressage ou adresse)."""
    backend = get_backend()
    if src not in backend.addressing.hosts:
        raise CommandRefusedError(f"source de sonde inconnue : {src!r}")
    dst_ip: IPv4Address = backend.addressing.resolve(dst)
    ok, _ = backend.ping(src, str(dst_ip), target)
    return ok
