"""FakeNetctl : un faux réseau en mémoire, sans laboratoire.

Les configurations sont gardées en mémoire (réseau principal et jumeau) et
versionnées par netctl dans un dossier Git temporaire. Les sondes, les voisins
OSPF et les sessions BGP sont calculés par le modèle hors ligne
(netctl/model.py) : une configuration cassée produit donc de vraies pertes.
"""

from __future__ import annotations

import hashlib
from typing import Optional

from netctl.model import Addressing, IPv4Address, Network, check_syntax, load_base_configs


class FakeNetctl:
    realtime = False

    def __init__(self, topology: str = "main", configs: Optional[dict[str, str]] = None) -> None:
        self.addressing = Addressing.load(topology)
        base = configs or load_base_configs(topology)
        self._configs: dict[str, dict[str, str]] = {"prod": dict(base), "twin": dict(base)}
        self._down: dict[str, set[tuple[str, str]]] = {"prod": set(), "twin": set()}
        self._running: dict[str, bool] = {"prod": True, "twin": True}
        self._fail_next: set[str] = set()
        self._cache: dict[str, Network] = {}
        self.loads: list[tuple[str, str]] = []  # journal (cible, routeur) pour les tests

    # -- injection de pannes (tests) -------------------------------------- #

    def fail_next_load(self, router: str) -> None:
        """Le prochain chargement sur ce routeur sera refusé (simule un rejet vtysh)."""
        self._fail_next.add(router)

    def set_link_down(self, a: str, b: str, target: str = "prod") -> None:
        self._down[target].add((a, b))
        self._cache.clear()

    def set_running(self, target: str, running: bool) -> None:
        self._running[target] = running

    def configs(self, target: str = "prod") -> dict[str, str]:
        return dict(self._configs[target])

    def network(self, target: str = "prod") -> Network:
        cfgs = self._configs[target]
        key = (
            target
            + hashlib.sha1(
                "".join(cfgs[r] for r in sorted(cfgs)).encode() + str(sorted(self._down[target])).encode()
            ).hexdigest()
        )
        if key not in self._cache:
            self._cache[key] = Network(cfgs, self.addressing, self._down[target])
        return self._cache[key]

    # -- interface Backend ------------------------------------------------- #

    def routers(self) -> list[str]:
        return self.addressing.managed_routers()

    def available(self, target: str) -> bool:
        return self._running.get(target, False)

    def read_config(self, router: str, target: str) -> str:
        return self._configs[target][router]

    def load_config(self, router: str, text: str, target: str) -> tuple[bool, str]:
        self.loads.append((target, router))
        if router in self._fail_next:
            self._fail_next.discard(router)
            return False, "% Unknown command (rejet simulé)"
        error = check_syntax(text)
        if error:
            return False, error
        self._configs[target][router] = text if text.endswith("\n") else text + "\n"
        return True, ""

    def vtysh(self, router: str, command: str, target: str) -> str:
        if command.startswith("show running-config"):
            return self._configs[target][router]
        if command.startswith("show ip ospf neighbor"):
            return f"voisins OSPF pleins : {self.ospf_neighbors(router, target)}\n"
        if command.startswith("show ip route ") and command.endswith(" json"):
            return self._route_json(router, command.split()[3], target)
        if command.startswith("show ip route"):
            net = self.network(target)
            lines = []
            for pfx, routes in sorted(net.ribs[router].items()):
                for rt in routes:
                    via = "blackhole" if rt.blackhole else ",".join(rt.nexthops) or "directe"
                    lines.append(f"{rt.proto:9} {pfx} [{rt.distance}/{rt.metric}] via {via}")
            return "\n".join(lines) + "\n"
        return f"(simulacre) commande non simulée : {command}\n"

    def _route_json(self, router: str, dst: str, target: str) -> str:
        """Imite « show ip route <adresse> json » de FRR (route sélectionnée seulement)."""
        import json

        net = self.network(target)
        route = net.lookup(router, IPv4Address(dst))
        if route is None:
            return "{}"
        if route.blackhole:
            nexthops = [{"blackhole": True, "active": True}]
        elif route.proto == "connected":
            nexthops = [{"directlyConnected": True, "active": True}]
        else:
            nexthops = [{"ip": str(net._peer_ip(router, n)), "active": True} for n in route.nexthops]
        proto = {"ebgp": "bgp", "ospf_ext": "ospf"}.get(route.proto, route.proto)
        entry = {"prefix": str(route.prefix), "protocol": proto, "selected": True, "nexthops": nexthops}
        return json.dumps({str(route.prefix): [entry]})

    def ping(self, src_host: str, dst_ip: str, target: str) -> tuple[bool, Optional[float]]:
        net = self.network(target)
        host = self.addressing.hosts[src_host]
        fwd = net.trace(host.ip.ip, IPv4Address(dst_ip))
        back = net.trace(IPv4Address(dst_ip), host.ip.ip)
        ok = all(p.outcome == "delivered" for p in fwd + back)
        if not ok:
            return False, None
        hops = max(len(p.hops) for p in fwd) + max(len(p.hops) for p in back)
        return True, 0.1 * hops

    def ospf_neighbors(self, router: str, target: str) -> int:
        return self.network(target).ospf_neighbors(router)

    def bgp_established(self, router: str, target: str) -> int:
        return self.network(target).bgp_established(router)


def install(topology: str = "main", state_dir: Optional[str] = None) -> FakeNetctl:
    """Crée un FakeNetctl, le branche dans netctl et isole son dépôt d'état."""
    import tempfile
    from pathlib import Path

    from netctl import configrepo
    from netctl.backend import set_backend

    fake = FakeNetctl(topology=topology)
    set_backend(fake)
    configrepo.reset_cache(Path(state_dir or tempfile.mkdtemp(prefix="fake-netctl-")))
    return fake
