"""Modèle statique du plan de données, calculé à partir des fichiers frr.conf.

C'est une version simplifiée de ce que fait Batfish, suffisante pour le réseau
du projet (OSPF zone 0, routes statiques, sortie Internet par BGP) :

1. adjacences OSPF : deux interfaces non passives dans le même sous-réseau,
   toutes deux couvertes par une instruction ``network`` ;
2. plus courts chemins (Dijkstra) avec le coût de l'interface de sortie ;
3. table de routage de chaque routeur : préfixe le plus long, puis distance
   administrative (connecté 0, statique 1, eBGP 20, OSPF 110) ;
4. suivi d'un flux de routeur en routeur, en gardant tous les chemins de même
   coût (ECMP).

Limites connues, listées dans docs/decisions/ADR-003 : pas de filtrage de
paquets (FRR n'en fait pas), une seule zone OSPF, flux étudiés dans un seul
sens, une adresse représentative par réseau.
"""

from __future__ import annotations

import heapq
import ipaddress
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from verifier.frr_parser import IPv4Address, IPv4Network, RouterConfig

AD = {"connected": 0, "static": 1, "external": 20, "ospf": 110}
MAX_HOPS = 16
MAX_TRACES = 64
DEFAULT_ROUTE = ipaddress.ip_network("0.0.0.0/0")
INVENTORY_PATH = Path(__file__).with_name("inventory.yaml")


class UnknownEndpoint(ValueError):
    """Nom d'hôte, de réseau ou de routeur absent de l'inventaire et des configurations."""


@dataclass(frozen=True)
class Endpoint:
    name: str
    address: IPv4Address
    router: str
    external: bool = False

    def __str__(self) -> str:
        return f"{self.name} ({self.address})" if self.name != str(self.address) else self.name


@dataclass
class Route:
    prefix: IPv4Network
    kind: str  # connected | static | external | ospf
    action: str  # deliver | forward | blackhole | external
    nexthops: tuple[str, ...] = ()


@dataclass
class Trace:
    hops: list[str]
    disposition: str  # delivered | blackhole | no_route | loop | exits_network

    @property
    def delivered(self) -> bool:
        return self.disposition == "delivered"

    def describe(self) -> str:
        labels = {
            "delivered": "délivré",
            "blackhole": f"jeté (blackhole sur {self.hops[-1]})",
            "no_route": f"aucune route sur {self.hops[-1]}",
            "loop": "boucle de routage",
            "exits_network": f"sort vers Internet par {self.hops[-1]}",
        }
        return f"{labels.get(self.disposition, self.disposition)} ({' -> '.join(self.hops)})"


def load_inventory(path: Path = INVENTORY_PATH) -> dict:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def link_name(a: str, b: str) -> str:
    return "-".join(sorted((a, b)))


@dataclass
class NetworkModel:
    configs: dict[str, RouterConfig]
    inventory: dict = field(default_factory=load_inventory)
    down_links: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        self.links = self._compute_links()
        self.adjacencies = self._compute_adjacencies()
        self._spf_cache: dict[str, tuple[dict[str, int], dict[str, set[str]]]] = {}
        self._rib_cache: dict[str, list[Route]] = {}

    # ------------------------------------------------------------------ topologie
    def _live_interfaces(self, router: str):
        cfg = self.configs[router]
        for iface in cfg.interfaces.values():
            if iface.shutdown:
                continue
            peer = self._iface_peer.get((router, iface.name)) if hasattr(self, "_iface_peer") else None
            if peer and link_name(router, peer) in self.down_links:
                continue
            yield iface

    def _compute_links(self) -> dict[str, tuple[tuple[str, str], tuple[str, str]]]:
        """Liens physiques : deux interfaces de routeurs différents dans le même sous-réseau."""
        by_subnet: dict[IPv4Network, list[tuple[str, str]]] = {}
        for router, cfg in self.configs.items():
            for iface in cfg.interfaces.values():
                if iface.name == "lo":
                    continue
                for addr in iface.addresses:
                    if addr.network.prefixlen >= 29:
                        by_subnet.setdefault(addr.network, []).append((router, iface.name))
        links: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {}
        self._iface_peer: dict[tuple[str, str], str] = {}
        for ends in by_subnet.values():
            if len(ends) == 2 and ends[0][0] != ends[1][0]:
                (ra, ia), (rb, ib) = ends
                links[link_name(ra, rb)] = ((ra, ia), (rb, ib))
                self._iface_peer[(ra, ia)] = rb
                self._iface_peer[(rb, ib)] = ra
        return links

    def _ospf_iface_active(self, router: str, iface_name: str) -> bool:
        cfg = self.configs[router]
        iface = cfg.interfaces.get(iface_name)
        if iface is None or iface.shutdown or cfg.ospf is None or iface_name in cfg.ospf.passive:
            return False
        return any(cfg.ospf_enabled(a) for a in iface.addresses)

    def _compute_adjacencies(self) -> dict[str, dict[str, int]]:
        """Graphe OSPF orienté : adj[a][b] = coût de l'interface de a vers b."""
        adj: dict[str, dict[str, int]] = {r: {} for r in self.configs}
        for name, ((ra, ia), (rb, ib)) in self.links.items():
            if name in self.down_links:
                continue
            if self._ospf_iface_active(ra, ia) and self._ospf_iface_active(rb, ib):
                adj[ra][rb] = self.configs[ra].interfaces[ia].ospf_cost
                adj[rb][ra] = self.configs[rb].interfaces[ib].ospf_cost
        return adj

    def adjacency_set(self) -> set[str]:
        return {link_name(a, b) for a, peers in self.adjacencies.items() for b in peers}

    def _spf(self, source: str) -> tuple[dict[str, int], dict[str, set[str]]]:
        """Dijkstra depuis ``source`` ; renvoie les distances et les premiers sauts (ECMP)."""
        if source in self._spf_cache:
            return self._spf_cache[source]
        dist = {source: 0}
        first: dict[str, set[str]] = {source: set()}
        heap = [(0, source)]
        done: set[str] = set()
        while heap:
            d, node = heapq.heappop(heap)
            if node in done:
                continue
            done.add(node)
            for peer, cost in self.adjacencies[node].items():
                nd = d + cost
                hops = {peer} if node == source else first[node]
                if peer not in dist or nd < dist[peer]:
                    dist[peer] = nd
                    first[peer] = set(hops)
                    heapq.heappush(heap, (nd, peer))
                elif nd == dist[peer]:
                    first[peer] |= hops
        self._spf_cache[source] = (dist, first)
        return dist, first

    # ------------------------------------------------------------------ routage
    def _ospf_prefixes(self, router: str) -> list[tuple[IPv4Network, int]]:
        cfg = self.configs[router]
        out = []
        for iface in self._live_interfaces(router):
            for addr in iface.addresses:
                if cfg.ospf_enabled(addr):
                    stub = 0 if iface.name == "lo" else iface.ospf_cost
                    out.append((addr.network, stub))
        return out

    def _external_peer(self, router: str) -> bool:
        """Vrai si ce routeur a une session BGP vers un pair externe déclaré dans l'inventaire."""
        cfg = self.configs[router]
        if cfg.bgp is None:
            return False
        peers = {
            ipaddress.ip_address(e["peer"])
            for e in self.inventory.get("external", {}).values()
            if e.get("router") == router
        }
        connected = [a.network for i in self._live_interfaces(router) for a in i.addresses]
        return any(p in cfg.bgp.neighbors and any(p in n for n in connected) for p in peers)

    def _has_default(self, router: str) -> bool:
        cfg = self.configs[router]
        return self._external_peer(router) or any(s.prefix == DEFAULT_ROUTE for s in cfg.statics)

    def rib(self, router: str) -> list[Route]:
        """Toutes les routes candidates d'un routeur (la sélection se fait dans lookup)."""
        if router in self._rib_cache:
            return self._rib_cache[router]
        cfg = self.configs[router]
        routes: list[Route] = []
        for iface in self._live_interfaces(router):
            for addr in iface.addresses:
                routes.append(Route(addr.network, "connected", "deliver"))
        for st in cfg.statics:
            if st.blackhole:
                routes.append(Route(st.prefix, "static", "blackhole"))
            elif st.nexthop is not None:
                peer = self._router_owning(st.nexthop, router)
                if peer:
                    routes.append(Route(st.prefix, "static", "forward", (peer,)))
                elif self._is_external_peer_address(st.nexthop, router):
                    routes.append(Route(st.prefix, "static", "external"))
        if self._external_peer(router):
            routes.append(Route(DEFAULT_ROUTE, "external", "external"))

        dist, first = self._spf(router)
        best: dict[IPv4Network, tuple[int, set[str]]] = {}
        for other in self.configs:
            if other == router or other not in dist:
                continue
            for prefix, stub in self._ospf_prefixes(other):
                cost = dist[other] + stub
                if prefix not in best or cost < best[prefix][0]:
                    best[prefix] = (cost, set(first[other]))
                elif cost == best[prefix][0]:
                    best[prefix][1].update(first[other])
        for prefix, (_cost, hops) in best.items():
            routes.append(Route(prefix, "ospf", "forward", tuple(sorted(hops))))

        originators = [
            r
            for r, c in self.configs.items()
            if r != router
            and r in dist
            and c.ospf is not None
            and c.ospf.default_originate
            and (c.ospf.default_originate_always or self._has_default(r))
        ]
        if originators:
            nearest = min(dist[r] for r in originators)
            hops = set().union(*(first[r] for r in originators if dist[r] == nearest))
            routes.append(Route(DEFAULT_ROUTE, "ospf", "forward", tuple(sorted(hops))))
        self._rib_cache[router] = routes
        return routes

    def _router_owning(self, address: IPv4Address, exclude: str) -> str | None:
        for router in self.configs:
            if router == exclude:
                continue
            for iface in self._live_interfaces(router):
                if any(a.ip == address for a in iface.addresses):
                    return router
        return None

    def _is_external_peer_address(self, address: IPv4Address, router: str) -> bool:
        return any(
            e.get("router") == router and ipaddress.ip_address(e["peer"]) == address
            for e in self.inventory.get("external", {}).values()
        )

    def lookup(self, router: str, address: IPv4Address) -> Route | None:
        matches = [r for r in self.rib(router) if address in r.prefix]
        if not matches:
            return None
        longest = max(r.prefix.prefixlen for r in matches)
        candidates = [r for r in matches if r.prefix.prefixlen == longest]
        return min(candidates, key=lambda r: AD[r.kind])

    # ------------------------------------------------------------------ flux
    def resolve(self, name: str) -> list[Endpoint]:
        """Nom de la spécification -> point(s) de départ ou d'arrivée."""
        inv = self.inventory
        if name == "all-routers":
            skip = set(inv.get("unmanaged", []))  # pair externe (r6) : pas administré par nous
            return [ep for r in sorted(self.configs) if r not in skip for ep in self.resolve(r)]
        if name in self.configs:
            lo = self.configs[name].loopback()
            if lo is None:
                raise UnknownEndpoint(f"le routeur {name} n'a pas d'adresse de bouclage")
            return [Endpoint(name, lo, name)]
        if name in inv.get("hosts", {}):
            h = inv["hosts"][name]
            net = inv["networks"][h["network"]]
            return [Endpoint(name, ipaddress.ip_address(h["address"]), net["router"])]
        if name in inv.get("networks", {}):
            net = inv["networks"][name]
            return [Endpoint(name, _sample(ipaddress.ip_network(net["prefix"])), net["router"])]
        if name in inv.get("external", {}):
            e = inv["external"][name]
            return [Endpoint(name, ipaddress.ip_address(e["sample"]), e["router"], external=True)]
        try:
            target = ipaddress.ip_network(name, strict=False)
        except ValueError as exc:
            raise UnknownEndpoint(f"nom inconnu « {name} »") from exc
        address = _sample(target) if target.prefixlen < 32 else target.network_address
        router = self._router_for(address)
        if router is None:
            raise UnknownEndpoint(f"aucun routeur n'est relié à {name}")
        return [Endpoint(name, address, router)]

    def _router_for(self, address: IPv4Address) -> str | None:
        best: tuple[int, str] | None = None
        for router in self.configs:
            for iface in self._live_interfaces(router):
                for a in iface.addresses:
                    if address in a.network and (best is None or a.network.prefixlen > best[0]):
                        best = (a.network.prefixlen, router)
        return best[1] if best else None

    def trace(self, src: Endpoint, dst: Endpoint) -> list[Trace]:
        """Tous les chemins possibles (ECMP) d'un flux de ``src`` vers ``dst``."""
        traces: list[Trace] = []
        stack: list[list[str]] = [[src.router]]
        while stack and len(traces) < MAX_TRACES:
            path = stack.pop()
            router = path[-1]
            if len(path) > MAX_HOPS or path.count(router) > 1:
                traces.append(Trace(path, "loop"))
                continue
            route = self.lookup(router, dst.address)
            if route is None:
                traces.append(Trace(path, "no_route"))
            elif route.action == "deliver":
                traces.append(Trace(path, "delivered"))
            elif route.action == "blackhole":
                traces.append(Trace(path, "blackhole"))
            elif route.action == "external":
                traces.append(Trace(path, "delivered" if dst.external else "exits_network"))
            else:
                for hop in reversed(route.nexthops):
                    stack.append([*path, hop])
        return traces


def _sample(network: IPv4Network) -> IPv4Address:
    """Adresse représentative d'un réseau : .10 si possible, sinon la première utilisable."""
    if network.num_addresses > 11:
        return network.network_address + 10
    return network.network_address + (1 if network.num_addresses > 1 else 0)
