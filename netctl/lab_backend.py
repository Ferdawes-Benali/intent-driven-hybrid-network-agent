"""Accès au laboratoire Containerlab réel par docker exec.

Conteneurs : clab-<lab_name>-<nœud> (réseau principal) et
clab-twin-<lab_name>-<nœud> (jumeau numérique).
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from typing import Optional

from netctl.backend import LabUnavailableError
from netctl.model import Addressing

log = logging.getLogger("netctl")

_RTT = re.compile(r"time[=<]([0-9.]+)\s*ms")
_HEADER = ("Building configuration", "Current configuration")
_RELOAD = (
    "if [ -x /usr/lib/frr/frr-reload.py ]; then "
    "/usr/lib/frr/frr-reload.py --reload /etc/frr/frr.conf; "
    "else vtysh -b; fi"
)


def normalize_running(text: str) -> str:
    """Retire l'en-tête de « show running-config » pour comparer des configurations."""
    lines = [ln.rstrip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith(_HEADER)]
    while lines and lines[0] == "!":
        lines.pop(0)
    return "\n".join(lines) + "\n"


class LabBackend:
    realtime = True

    def __init__(self, topology: str = "main", timeout_s: float = 30.0) -> None:
        self.addressing = Addressing.load(topology)
        self.timeout_s = timeout_s

    # -- utilitaires ------------------------------------------------------- #

    def container(self, node: str, target: str) -> str:
        prefix = "twin-" if target == "twin" else ""
        return f"clab-{prefix}{self.addressing.lab_name}-{node}"

    def _docker(
        self, node: str, target: str, argv: list[str], stdin: Optional[str] = None
    ) -> subprocess.CompletedProcess:
        cmd = ["docker", "exec"] + (["-i"] if stdin is not None else [])
        cmd += [self.container(node, target), *argv]
        try:
            return subprocess.run(
                cmd,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
                check=False,
            )
        except FileNotFoundError as exc:
            raise LabUnavailableError("docker introuvable sur cette machine") from exc
        except subprocess.TimeoutExpired as exc:
            raise LabUnavailableError(f"{node} ne répond pas ({target})") from exc

    # -- interface Backend ------------------------------------------------- #

    def routers(self) -> list[str]:
        return self.addressing.managed_routers()

    def available(self, target: str) -> bool:
        nodes = list(self.addressing.routers) + list(self.addressing.hosts)
        for node in nodes:
            proc = subprocess.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", self.container(node, target)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0 or proc.stdout.strip() != "true":
                log.warning("conteneur absent ou arrêté : %s", self.container(node, target))
                return False
        return True

    def read_config(self, router: str, target: str) -> str:
        proc = self._docker(router, target, ["vtysh", "-c", "show running-config"])
        if proc.returncode != 0:
            raise LabUnavailableError(f"{router} : {proc.stderr.strip()}")
        return normalize_running(proc.stdout)

    def load_config(self, router: str, text: str, target: str) -> tuple[bool, str]:
        steps = [
            (["sh", "-c", "cat > /tmp/candidate.conf"], text),
            (["vtysh", "-C", "-f", "/tmp/candidate.conf"], None),  # contrôle de syntaxe
            (["cp", "/tmp/candidate.conf", "/etc/frr/frr.conf"], None),
            (["sh", "-c", _RELOAD], None),
            (["vtysh", "-c", "write memory"], None),
        ]
        for argv, stdin in steps:
            proc = self._docker(router, target, argv, stdin)
            if proc.returncode != 0:
                message = (proc.stdout + proc.stderr).strip().splitlines()
                return False, " / ".join(message[-3:]) or f"échec de {' '.join(argv)}"
        return True, ""

    def vtysh(self, router: str, command: str, target: str) -> str:
        proc = self._docker(router, target, ["vtysh", "-c", command])
        if proc.returncode != 0:
            raise LabUnavailableError(f"{router} : {proc.stderr.strip()}")
        return proc.stdout

    def ping(self, src_host: str, dst_ip: str, target: str) -> tuple[bool, Optional[float]]:
        proc = self._docker(src_host, target, ["ping", "-c", "1", "-W", "1", dst_ip])
        if proc.returncode != 0:
            return False, None
        m = _RTT.search(proc.stdout)
        return True, float(m.group(1)) if m else None

    def ospf_neighbors(self, router: str, target: str) -> int:
        out = self.vtysh(router, "show ip ospf neighbor json", target)
        try:
            data = json.loads(out or "{}")
        except json.JSONDecodeError:
            return 0
        count = 0
        for entries in data.get("neighbors", {}).values():
            for nb in entries if isinstance(entries, list) else [entries]:
                state = str(nb.get("nbrState") or nb.get("state") or "")
                if state.startswith("Full"):
                    count += 1
        return count

    def bgp_established(self, router: str, target: str) -> int:
        out = self.vtysh(router, "show bgp ipv4 unicast summary json", target)
        try:
            data = json.loads(out or "{}")
        except json.JSONDecodeError:
            return 0
        peers = data.get("peers") or data.get("ipv4Unicast", {}).get("peers", {})
        return sum(1 for p in peers.values() if p.get("state") == "Established")
