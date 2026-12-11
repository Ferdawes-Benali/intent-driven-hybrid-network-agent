"""Modèle hors ligne du réseau : analyse des configurations FRR et plan de données.

Ce module sert à deux choses :
  * le simulacre FakeNetctl (sondes et voisins OSPF calculés sans laboratoire) ;
  * le vérificateur statique de la partie C, qui interroge le même modèle.

Ce qui est modélisé : adresses d'interfaces, interfaces coupées (shutdown),
OSPF zone unique (instructions network, passive-interface, coûts, origine de
la route par défaut, redistribution), routes statiques (dont blackhole), eBGP
entre deux AS (network, default-originate). Les loopbacks sont annoncées en /32
comme le fait OSPF. FRRouting ne filtre pas les paquets : une isolation se
réalise par le routage (route blackhole), jamais par une ACL de données.
"""

from __future__ import annotations

import heapq
import ipaddress
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Optional

import yaml

IPv4Interface = ipaddress.IPv4Interface
IPv4Network = ipaddress.IPv4Network
IPv4Address = ipaddress.IPv4Address

DEFAULT_OSPF_COST = 10
LOOPBACK_OSPF_COST = 0
MAX_HOPS = 32
AD = {"connected": 0, "static": 1, "ebgp": 20, "ospf": 110, "ospf_ext": 110}

REPO_ROOT = Path(__file__).resolve().parent.parent
LAB_DIR = REPO_ROOT / "lab"


class FrrSyntaxError(ValueError):
    """Configuration refusée (équivalent du rejet par vtysh)."""

    def __init__(self, line_no: int, line: str, reason: str) -> None:
        super().__init__(f"ligne {line_no} : « {line.strip()} » : {reason}")
        self.line_no = line_no
        self.reason = reason


# --------------------------------------------------------------------------- #
# Analyse des configurations
# --------------------------------------------------------------------------- #


@dataclass
class Interface:
    name: str
    addresses: list[IPv4Interface] = field(default_factory=list)
    ospf_cost: Optional[int] = None
    ospf_area: Optional[str] = None
    ospf_passive: bool = False
    shutdown: bool = False
    description: str = ""


@dataclass
class StaticRoute:
    prefix: IPv4Network
    nexthop: Optional[IPv4Address] = None
    blackhole: bool = False
    distance: int = AD["static"]


@dataclass
class OspfConfig:
    router_id: Optional[str] = None
    networks: list[tuple[IPv4Network, str]] = field(default_factory=list)
    passive: set[str] = field(default_factory=set)
    not_passive: set[str] = field(default_factory=set)
    passive_default: bool = False
    default_originate: bool = False
    default_always: bool = False
    redistribute: set[str] = field(default_factory=set)


@dataclass
class BgpNeighbor:
    ip: IPv4Address
    remote_as: Optional[int] = None
    default_originate: bool = False
    shutdown: bool = False


@dataclass
class BgpConfig:
    asn: int
    router_id: Optional[str] = None
    neighbors: dict[IPv4Address, BgpNeighbor] = field(default_factory=dict)
    networks: list[IPv4Network] = field(default_factory=list)


@dataclass
class RouterConfig:
    hostname: str
    interfaces: dict[str, Interface] = field(default_factory=dict)
    statics: list[StaticRoute] = field(default_factory=list)
    ospf: Optional[OspfConfig] = None
    bgp: Optional[BgpConfig] = None

    def addresses(self) -> list[tuple[str, IPv4Interface]]:
        out = []
        for iface in self.interfaces.values():
            if iface.shutdown:
                continue
            out.extend((iface.name, a) for a in iface.addresses)
        return out


_TOP_LEVEL_IGNORED = (
    "frr version",
    "frr defaults",
    "log ",
    "service ",
    "no ipv6 forwarding",
    "ipv6 forwarding",
    "ip forwarding",
    "no ip forwarding",
    "password ",
    "enable password",
    "agentx",
    "ip nht",
    "debug ",
    "end",
    "access-list ",
    "ip prefix-list ",
    "ipv6 prefix-list ",
    "bgp ",
    "no bgp ",
    "hostname ",
)
_CONTEXT_START = re.compile(r"^(interface \S+|router ospf|router bgp \d+|line vty|route-map \S+)")
_INTERFACE_IGNORED = (
    "ip ospf hello-interval",
    "ip ospf dead-interval",
    "ip ospf network",
    "ip ospf priority",
    "link-detect",
    "no link-detect",
    "bandwidth ",
    "ipv6 ",
    "no shutdown",
    "no ip ospf passive",
    "mtu ",
)
_OSPF_IGNORED = (
    "log-adjacency-changes",
    "auto-cost reference-bandwidth",
    "area ",
    "timers ",
    "distance ",
    "max-metric",
    "no passive-interface default",
    "ospf abr-type",
    "capability opaque",
)
_BGP_IGNORED = ("bgp ", "no bgp ", "timers ", "distance ", "maximum-paths")


def parse_frr(text: str) -> RouterConfig:
    """Analyse une configuration FRR intégrée ; lève FrrSyntaxError si elle est invalide."""
    cfg = RouterConfig(hostname="")
    context: Optional[str] = None
    current_if: Optional[Interface] = None
    in_af = False
    for no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("!") or line.startswith("#"):
            if line.startswith("!") and context in ("interface", "line", "route-map"):
                context, current_if = None, None
            continue
        if line in ("exit", "quit"):
            if in_af:
                in_af = False
            else:
                context, current_if = None, None
            continue
        if line == "exit-address-family":
            in_af = False
            continue
        if line == "end":
            context = None
            continue
        handled = False
        if context == "interface" and current_if is not None:
            handled = _parse_interface_line(no, raw, line, current_if)
        elif context == "ospf":
            handled = _parse_ospf_line(no, raw, line, cfg)
        elif context == "bgp":
            if line.startswith("address-family"):
                if line not in ("address-family ipv4 unicast", "address-family ipv4"):
                    raise FrrSyntaxError(no, raw, "famille d'adresses non prise en charge")
                in_af = True
                handled = True
            else:
                handled = _parse_bgp_line(no, raw, line, cfg)
        elif context in ("line", "route-map"):
            handled = True
        if handled:
            continue
        # Commande inconnue dans le contexte courant : on remonte au niveau global.
        context, current_if, in_af = _parse_top_level(no, raw, line, cfg)
        if context == "interface":
            current_if = cfg.interfaces[line.split()[1]]
    if not cfg.hostname:
        raise FrrSyntaxError(0, "", "commande hostname absente")
    return cfg


def _parse_top_level(no: int, raw: str, line: str, cfg: RouterConfig):
    m = _CONTEXT_START.match(line)
    if m:
        words = line.split()
        if words[0] == "interface":
            if len(words) != 2:
                raise FrrSyntaxError(no, raw, "nom d'interface invalide")
            cfg.interfaces.setdefault(words[1], Interface(name=words[1]))
            return "interface", None, False
        if line == "router ospf":
            cfg.ospf = cfg.ospf or OspfConfig()
            return "ospf", None, False
        if words[:2] == ["router", "bgp"]:
            if len(words) != 3 or not words[2].isdigit():
                raise FrrSyntaxError(no, raw, "numéro d'AS invalide")
            cfg.bgp = cfg.bgp or BgpConfig(asn=int(words[2]))
            return "bgp", None, False
        if words[0] == "line":
            return "line", None, False
        return "route-map", None, False
    if line.startswith("hostname "):
        name = line.split(maxsplit=1)[1].strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            raise FrrSyntaxError(no, raw, "nom d'hôte invalide")
        cfg.hostname = name
        return None, None, False
    if line.startswith("ip route "):
        cfg.statics.append(_parse_static(no, raw, line))
        return None, None, False
    if line.startswith("no ip route "):
        return None, None, False
    if any(line.startswith(p) for p in _TOP_LEVEL_IGNORED):
        return None, None, False
    raise FrrSyntaxError(no, raw, "commande inconnue")


def _parse_static(no: int, raw: str, line: str) -> StaticRoute:
    words = line.split()
    if len(words) < 4:
        raise FrrSyntaxError(no, raw, "route statique incomplète")
    prefix = _net(no, raw, words[2])
    target = words[3]
    distance = AD["static"]
    if len(words) >= 5 and words[4].isdigit():
        distance = int(words[4])
    if target in ("blackhole", "Null0", "null0", "reject"):
        return StaticRoute(prefix=prefix, blackhole=True, distance=distance)
    try:
        return StaticRoute(prefix=prefix, nexthop=IPv4Address(target), distance=distance)
    except ValueError as exc:
        raise FrrSyntaxError(no, raw, "passerelle invalide") from exc


def _parse_interface_line(no: int, raw: str, line: str, iface: Interface) -> bool:
    if line.startswith("description"):
        iface.description = line[len("description") :].strip()
        return True
    if line.startswith("ip address "):
        try:
            iface.addresses.append(IPv4Interface(line.split()[2]))
        except (ValueError, IndexError) as exc:
            raise FrrSyntaxError(no, raw, "adresse IPv4 invalide") from exc
        return True
    if line.startswith("no ip address "):
        try:
            addr = IPv4Interface(line.split()[3])
        except (ValueError, IndexError) as exc:
            raise FrrSyntaxError(no, raw, "adresse IPv4 invalide") from exc
        iface.addresses = [a for a in iface.addresses if a != addr]
        return True
    if line.startswith("ip ospf cost"):
        words = line.split()
        if len(words) != 4 or not words[3].isdigit() or not 1 <= int(words[3]) <= 65535:
            raise FrrSyntaxError(no, raw, "coût OSPF invalide (1 à 65535)")
        iface.ospf_cost = int(words[3])
        return True
    if line.startswith("ip ospf area"):
        words = line.split()
        if len(words) != 4:
            raise FrrSyntaxError(no, raw, "zone OSPF invalide")
        iface.ospf_area = _area(words[3])
        return True
    if line == "ip ospf passive":
        iface.ospf_passive = True
        return True
    if line == "shutdown":
        iface.shutdown = True
        return True
    if any(line.startswith(p) for p in _INTERFACE_IGNORED):
        if line == "no shutdown":
            iface.shutdown = False
        return True
    return False


def _parse_ospf_line(no: int, raw: str, line: str, cfg: RouterConfig) -> bool:
    ospf = cfg.ospf
    assert ospf is not None
    words = line.split()
    if line.startswith("ospf router-id") or line.startswith("router-id"):
        ospf.router_id = words[-1]
        return True
    if words[0] == "network":
        if len(words) != 4 or words[2] != "area":
            raise FrrSyntaxError(no, raw, "syntaxe attendue : network <préfixe> area <zone>")
        ospf.networks.append((_net(no, raw, words[1]), _area(words[3])))
        return True
    if line == "passive-interface default":
        ospf.passive_default = True
        return True
    if words[0] == "passive-interface" and len(words) == 2:
        ospf.passive.add(words[1])
        return True
    if words[:2] == ["no", "passive-interface"] and len(words) == 3:
        ospf.not_passive.add(words[2])
        ospf.passive.discard(words[2])
        return True
    if line.startswith("default-information originate"):
        ospf.default_originate = True
        ospf.default_always = "always" in words
        return True
    if words[0] == "redistribute" and len(words) >= 2:
        if words[1] not in ("connected", "static", "bgp", "kernel"):
            raise FrrSyntaxError(no, raw, "source de redistribution inconnue")
        ospf.redistribute.add(words[1])
        return True
    if any(line.startswith(p) for p in _OSPF_IGNORED):
        return True
    return False


def _parse_bgp_line(no: int, raw: str, line: str, cfg: RouterConfig) -> bool:
    bgp = cfg.bgp
    assert bgp is not None
    words = line.split()
    if line.startswith("bgp router-id"):
        bgp.router_id = words[-1]
        return True
    if words[0] == "neighbor" and len(words) >= 3:
        try:
            ip = IPv4Address(words[1])
        except ValueError as exc:
            raise FrrSyntaxError(no, raw, "adresse de voisin invalide") from exc
        nb = bgp.neighbors.setdefault(ip, BgpNeighbor(ip=ip))
        if words[2] == "remote-as":
            if len(words) != 4 or not words[3].isdigit():
                raise FrrSyntaxError(no, raw, "remote-as invalide")
            nb.remote_as = int(words[3])
        elif words[2] == "default-originate":
            nb.default_originate = True
        elif words[2] == "shutdown":
            nb.shutdown = True
        return True
    if words[0] == "network" and len(words) == 2:
        bgp.networks.append(_net(no, raw, words[1]))
        return True
    if words[0] == "redistribute":
        return True
    if any(line.startswith(p) for p in _BGP_IGNORED):
        return True
    return False


def _net(no: int, raw: str, text: str) -> IPv4Network:
    try:
        return IPv4Network(text, strict=True)
    except ValueError as exc:
        raise FrrSyntaxError(no, raw, f"préfixe invalide : {text}") from exc


def _area(text: str) -> str:
    if text.isdigit():
        return str(IPv4Address(int(text)))
    return text


def check_syntax(text: str) -> Optional[str]:
    """Renvoie None si la configuration est acceptée, sinon le message d'erreur."""
    try:
        parse_frr(text)
    except FrrSyntaxError as exc:
        return str(exc)
    return None


# --------------------------------------------------------------------------- #
# Plan d'adressage
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Host:
    name: str
    ip: IPv4Interface
    gateway: IPv4Address
    router: str
    net: str


@dataclass
class Addressing:
    topology: str
    lab_name: str
    routers: dict[str, dict]
    links: list[list]
    hosts: dict[str, Host]
    networks: dict[str, dict]

    @classmethod
    def load(cls, topology: str = "main") -> Addressing:
        name = "addressing.yaml" if topology == "main" else f"{topology}_addressing.yaml"
        data = yaml.safe_load((LAB_DIR / name).read_text(encoding="utf-8"))
        hosts = {
            h: Host(
                name=h,
                ip=IPv4Interface(d["ip"]),
                gateway=IPv4Address(d["gateway"]),
                router=d["router"],
                net=d["net"],
            )
            for h, d in data["hosts"].items()
        }
        return cls(
            topology=data["topology"],
            lab_name=data["lab_name"],
            routers=data["routers"],
            links=data["links"],
            hosts=hosts,
            networks=data.get("networks", {}),
        )

    def managed_routers(self) -> list[str]:
        return [r for r, d in self.routers.items() if d.get("managed", True)]

    def host_ips(self) -> dict[str, str]:
        return {h.name: str(h.ip.ip) for h in self.hosts.values()}

    def resolve(self, name: str) -> IPv4Address:
        """Adresse représentative d'un nom (hôte, réseau, routeur, préfixe ou adresse)."""
        if name in self.hosts:
            return self.hosts[name].ip.ip
        if name in self.networks:
            return IPv4Address(self.networks[name]["rep"])
        if name in self.routers:
            return IPv4Address(self.routers[name]["loopback"])
        try:
            return IPv4Address(name)
        except ValueError:
            pass
        try:
            net = IPv4Network(name, strict=False)
        except ValueError as exc:
            raise KeyError(f"nom inconnu dans le plan d'adressage : {name}") from exc
        return net.network_address + 1 if net.prefixlen < 32 else net.network_address


def load_base_configs(topology: str = "main") -> dict[str, str]:
    folder = LAB_DIR / "configs" / ("base" if topology == "main" else topology)
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.conf"))}


# --------------------------------------------------------------------------- #
# Plan de contrôle et plan de données
# --------------------------------------------------------------------------- #


@dataclass
class Route:
    prefix: IPv4Network
    proto: str
    distance: int
    nexthops: tuple[str, ...] = ()  # routeurs suivants
    blackhole: bool = False
    metric: int = 0


@dataclass
class Path:
    hops: list[str]
    outcome: str  # "delivered" | "dropped" | "loop" | "no_route"
    detail: str = ""

    def text(self) -> str:
        return ">".join(self.hops)


@dataclass
class Link:
    a: str
    a_if: str
    a_ip: IPv4Interface
    b: str
    b_if: str
    b_ip: IPv4Interface


class Network:
    """Réseau calculé à partir des configurations (une instance = un état figé)."""

    def __init__(
        self,
        configs: dict[str, str],
        addressing: Optional[Addressing] = None,
        down_links: Iterable[tuple[str, str]] = (),
    ) -> None:
        self.addressing = addressing or Addressing.load("main")
        self.routers: dict[str, RouterConfig] = {r: parse_frr(t) for r, t in configs.items()}
        self.down = {frozenset(p) for p in down_links}
        self._owner: dict[IPv4Address, str] = {}
        for r, cfg in self.routers.items():
            for _, a in cfg.addresses():
                self._owner[a.ip] = r
        self.links = self._compute_links()
        self.ospf_adj = self._ospf_adjacencies()
        self.bgp_sessions = self._bgp_sessions()
        self.ribs = self._compute_ribs()

    # -- topologie --------------------------------------------------------- #

    def _compute_links(self) -> list[Link]:
        ends: dict[IPv4Network, list[tuple[str, str, IPv4Interface]]] = {}
        for r, cfg in self.routers.items():
            for ifname, a in cfg.addresses():
                if ifname == "lo" or a.network.prefixlen >= 32:
                    continue
                ends.setdefault(a.network, []).append((r, ifname, a))
        links = []
        for _, members in ends.items():
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    (ra, ia, aa), (rb, ib, ab) = members[i], members[j]
                    if ra == rb or frozenset((ra, rb)) in self.down:
                        continue
                    if not self._wired(ra, ia, rb, ib):
                        continue
                    links.append(Link(ra, ia, aa, rb, ib, ab))
        return links

    def _wired(self, ra: str, ia: str, rb: str, ib: str) -> bool:
        """Deux interfaces sont reliées si le plan d'adressage déclare le lien."""
        for la, lia, _, lb, lib, _ in self.addressing.links:
            if {(la, lia), (lb, lib)} == {(ra, ia), (rb, ib)}:
                return True
        return False

    def _ospf_enabled(self, router: str, ifname: str, addr: IPv4Interface) -> Optional[str]:
        cfg = self.routers[router]
        iface = cfg.interfaces[ifname]
        if cfg.ospf is None or iface.shutdown:
            return None
        if iface.ospf_area is not None:
            return iface.ospf_area
        for net, area in cfg.ospf.networks:
            if addr.ip in net:
                return area
        return None

    def _passive(self, router: str, ifname: str) -> bool:
        cfg = self.routers[router]
        assert cfg.ospf is not None
        iface = cfg.interfaces[ifname]
        if iface.ospf_passive or ifname in cfg.ospf.passive:
            return True
        return cfg.ospf.passive_default and ifname not in cfg.ospf.not_passive

    def _cost(self, router: str, ifname: str) -> int:
        iface = self.routers[router].interfaces[ifname]
        if iface.ospf_cost is not None:
            return iface.ospf_cost
        return LOOPBACK_OSPF_COST if ifname == "lo" else DEFAULT_OSPF_COST

    def _ospf_adjacencies(self) -> dict[str, list[tuple[str, int]]]:
        adj: dict[str, list[tuple[str, int]]] = {r: [] for r in self.routers}
        for lk in self.links:
            area_a = self._ospf_enabled(lk.a, lk.a_if, lk.a_ip)
            area_b = self._ospf_enabled(lk.b, lk.b_if, lk.b_ip)
            if area_a is None or area_a != area_b:
                continue
            if self._passive(lk.a, lk.a_if) or self._passive(lk.b, lk.b_if):
                continue
            adj[lk.a].append((lk.b, self._cost(lk.a, lk.a_if)))
            adj[lk.b].append((lk.a, self._cost(lk.b, lk.b_if)))
        return adj

    def ospf_neighbors(self, router: str) -> int:
        return len(self.ospf_adj.get(router, []))

    def _bgp_sessions(self) -> list[tuple[str, str]]:
        sessions = []
        for lk in self.links:
            ca, cb = self.routers[lk.a].bgp, self.routers[lk.b].bgp
            if ca is None or cb is None:
                continue
            na, nb = ca.neighbors.get(lk.b_ip.ip), cb.neighbors.get(lk.a_ip.ip)
            if na is None or nb is None or na.shutdown or nb.shutdown:
                continue
            if na.remote_as == cb.asn and nb.remote_as == ca.asn:
                sessions.append((lk.a, lk.b))
        return sessions

    def bgp_established(self, router: str) -> int:
        return sum(1 for a, b in self.bgp_sessions if router in (a, b))

    # -- calcul des tables de routage ------------------------------------- #

    def _spf(self, src: str) -> tuple[dict[str, int], dict[str, set[str]]]:
        dist = {src: 0}
        first: dict[str, set[str]] = {src: set()}
        heap = [(0, src)]
        done: set[str] = set()
        while heap:
            d, u = heapq.heappop(heap)
            if u in done:
                continue
            done.add(u)
            for v, c in self.ospf_adj[u]:
                nd = d + c
                hop = {v} if u == src else first[u]
                if v not in dist or nd < dist[v]:
                    dist[v] = nd
                    first[v] = set(hop)
                    heapq.heappush(heap, (nd, v))
                elif nd == dist[v]:
                    first[v] |= hop
        return dist, first

    def _ospf_prefixes(self, router: str) -> list[tuple[IPv4Network, int]]:
        out = []
        cfg = self.routers[router]
        for ifname, iface in cfg.interfaces.items():
            for a in iface.addresses:
                if self._ospf_enabled(router, ifname, a) is None:
                    continue
                if ifname == "lo":
                    out.append((IPv4Network(f"{a.ip}/32"), 0))
                else:
                    out.append((a.network, self._cost(router, ifname)))
        return out

    def _compute_ribs(self) -> dict[str, dict[IPv4Network, list[Route]]]:
        ribs: dict[str, dict[IPv4Network, list[Route]]] = {r: {} for r in self.routers}

        def add(r: str, route: Route) -> None:
            ribs[r].setdefault(route.prefix, []).append(route)

        # 1. Connectées et statiques.
        for r, cfg in self.routers.items():
            for ifname, a in cfg.addresses():
                pfx = IPv4Network(f"{a.ip}/32") if ifname == "lo" else a.network
                add(r, Route(pfx, "connected", AD["connected"]))
            for st in cfg.statics:
                if st.blackhole:
                    add(r, Route(st.prefix, "static", st.distance, blackhole=True))
                else:
                    nxt = self._owner.get(st.nexthop) if st.nexthop else None
                    if nxt and self._adjacent(r, nxt):
                        add(r, Route(st.prefix, "static", st.distance, (nxt,)))
        # 2. OSPF intra-zone.
        spf = {r: self._spf(r) for r in self.routers if self.routers[r].ospf is not None}
        adv = {r: self._ospf_prefixes(r) for r in spf}
        for r, (dist, first) in spf.items():
            best: dict[IPv4Network, tuple[int, set[str]]] = {}
            for a, prefixes in adv.items():
                if a == r or a not in dist:
                    continue
                for pfx, stub in prefixes:
                    cost = dist[a] + stub
                    cur = best.get(pfx)
                    if cur is None or cost < cur[0]:
                        best[pfx] = (cost, set(first[a]))
                    elif cost == cur[0]:
                        cur[1].update(first[a])
            for pfx, (cost, hops) in best.items():
                add(r, Route(pfx, "ospf", AD["ospf"], tuple(sorted(hops)), metric=cost))
        # 3. eBGP (deux passes suffisent pour deux AS).
        for _ in range(2):
            self._bgp_round(ribs, add)
        # 4. OSPF externes : route par défaut et redistribution.
        externals: list[tuple[IPv4Network, str, int]] = []
        for r in spf:
            ospf = self.routers[r].ospf
            assert ospf is not None
            if ospf.default_originate:
                has_default = any(rt.proto != "ospf_ext" for rt in ribs[r].get(IPv4Network("0.0.0.0/0"), []))
                if ospf.default_always or has_default:
                    externals.append((IPv4Network("0.0.0.0/0"), r, 10))
            for proto in ospf.redistribute:
                for pfx, routes in list(ribs[r].items()):
                    if pfx.prefixlen == 0:
                        continue
                    wanted = {"connected": "connected", "static": "static", "bgp": "ebgp"}.get(proto)
                    if any(rt.proto == wanted for rt in routes):
                        externals.append((pfx, r, 20))
        for r, (dist, first) in spf.items():
            best_ext: dict[IPv4Network, tuple[int, int, set[str]]] = {}
            for pfx, asbr, metric in externals:
                if asbr == r or asbr not in dist:
                    continue
                key = (metric, dist[asbr])
                cur = best_ext.get(pfx)
                if cur is None or key < cur[:2]:
                    best_ext[pfx] = (metric, dist[asbr], set(first[asbr]))
                elif key == cur[:2]:
                    cur[2].update(first[asbr])
            for pfx, (metric, _, hops) in best_ext.items():
                add(r, Route(pfx, "ospf_ext", AD["ospf_ext"], tuple(sorted(hops)), metric=metric))
        return ribs

    def _bgp_round(self, ribs, add) -> None:
        for a, b in self.bgp_sessions:
            for src, dst in ((a, b), (b, a)):
                scfg, dcfg = self.routers[src].bgp, self.routers[dst].bgp
                assert scfg is not None and dcfg is not None
                if scfg.asn == dcfg.asn:
                    continue
                nb = scfg.neighbors[self._peer_ip(src, dst)]
                exported: list[IPv4Network] = []
                for pfx in scfg.networks:
                    if any(rt.proto != "ebgp" for rt in ribs[src].get(pfx, [])):
                        exported.append(pfx)
                if nb.default_originate:
                    exported.append(IPv4Network("0.0.0.0/0"))
                for pfx in exported:
                    routes = ribs[dst].get(pfx, [])
                    if not any(rt.proto == "ebgp" and rt.nexthops == (src,) for rt in routes):
                        add(dst, Route(pfx, "ebgp", AD["ebgp"], (src,)))

    def exported_bgp(self, src: str, dst: str) -> list[IPv4Network]:
        """Préfixes annoncés en eBGP par src à dst (contrôle de fuite de route)."""
        out = []
        for pfx, routes in self.ribs.get(dst, {}).items():
            if any(rt.proto == "ebgp" and rt.nexthops == (src,) for rt in routes):
                out.append(pfx)
        return sorted(out)

    def _peer_ip(self, src: str, dst: str) -> IPv4Address:
        for lk in self.links:
            if (lk.a, lk.b) == (src, dst):
                return lk.b_ip.ip
            if (lk.b, lk.a) == (src, dst):
                return lk.a_ip.ip
        raise KeyError((src, dst))

    def _adjacent(self, a: str, b: str) -> bool:
        return any({lk.a, lk.b} == {a, b} for lk in self.links)

    def lookup(self, router: str, dst: IPv4Address) -> Optional[Route]:
        best: Optional[Route] = None
        for pfx, routes in self.ribs[router].items():
            if dst not in pfx:
                continue
            for rt in routes:
                if (
                    best is None
                    or pfx.prefixlen > best.prefix.prefixlen
                    or (pfx.prefixlen == best.prefix.prefixlen and rt.distance < best.distance)
                ):
                    best = rt
        return best

    # -- plan de données --------------------------------------------------- #

    @cached_property
    def _host_by_ip(self) -> dict[IPv4Address, Host]:
        return {h.ip.ip: h for h in self.addressing.hosts.values()}

    def _host_attached(self, host: Host) -> Optional[str]:
        """Routeur auquel l'hôte est réellement relié (interface active dans son réseau)."""
        cfg = self.routers.get(host.router)
        if cfg is None:
            return None
        for ifname, a in cfg.addresses():
            if host.ip.ip in a.network and a.ip == host.gateway and ifname != "lo":
                return host.router
        return None

    def locate(self, ip: IPv4Address) -> tuple[str, Optional[str]]:
        """Point de départ d'un flux : (routeur d'entrée, hôte ou None)."""
        host = self._host_by_ip.get(ip)
        if host is not None:
            r = self._host_attached(host)
            if r is None:
                raise LookupError(f"{host.name} n'est relié à aucun routeur actif")
            return r, host.name
        owner = self._owner.get(ip)
        if owner is None:
            raise LookupError(f"aucun équipement ne porte l'adresse {ip}")
        return owner, None

    def trace(self, src_ip: IPv4Address, dst_ip: IPv4Address) -> list[Path]:
        try:
            start, host = self.locate(src_ip)
        except LookupError as exc:
            return [Path([str(src_ip)], "no_route", str(exc))]
        prefix = [host] if host else []
        return [Path(prefix + p.hops, p.outcome, p.detail) for p in self._walk(start, dst_ip, [])]

    def _walk(self, router: str, dst: IPv4Address, seen: list[str]) -> list[Path]:
        hops = seen + [router]
        if router in seen or len(hops) > MAX_HOPS:
            return [Path(hops, "loop", f"boucle de routage à {router}")]
        cfg = self.routers[router]
        if any(a.ip == dst for _, a in cfg.addresses()):
            return [Path(hops, "delivered")]
        route = self.lookup(router, dst)
        if route is None:
            return [Path(hops, "no_route", f"aucune route vers {dst} sur {router}")]
        if route.blackhole:
            return [Path(hops, "dropped", f"route blackhole {route.prefix} sur {router}")]
        if route.proto == "connected":
            host = self._host_by_ip.get(dst)
            if host is not None and self._host_attached(host) == router:
                return [Path(hops + [host.name], "delivered")]
            owner = self._owner.get(dst)
            if owner is not None and self._adjacent(router, owner):
                return [Path(hops + [owner], "delivered")]
            return [Path(hops, "dropped", f"aucun équipement {dst} sur {route.prefix}")]
        out: list[Path] = []
        for nxt in route.nexthops:
            out.extend(self._walk(nxt, dst, hops))
        return out

    def reachable(self, src: str, dst: str) -> tuple[bool, list[Path], list[Path]]:
        """Joignabilité aller ET retour (ping, TCP) entre deux noms du plan d'adressage."""
        s, d = self.addressing.resolve(src), self.addressing.resolve(dst)
        fwd = self.trace(s, d)
        back = self.trace(d, s)
        ok = all(p.outcome == "delivered" for p in fwd) and all(p.outcome == "delivered" for p in back)
        return ok, fwd, back
