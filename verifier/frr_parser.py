"""Lecture d'un fichier frr.conf vers une structure Python.

Seules les constructions utilisées dans le projet sont reconnues : interfaces
(adresses, coût OSPF, arrêt), routes statiques (y compris ``blackhole``),
processus OSPF (``network``, ``passive-interface``, ``default-information
originate``) et BGP (voisins, préfixes annoncés). Toute autre ligne est notée
dans ``issues`` : le vérificateur la traite comme une erreur d'analyse, ce qui
reproduit le comportement de Batfish sur une ligne inconnue.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from pathlib import Path

IPv4Interface = ipaddress.IPv4Interface
IPv4Network = ipaddress.IPv4Network
IPv4Address = ipaddress.IPv4Address

DEFAULT_OSPF_COST = 10

# Lignes globales acceptées sans effet sur le plan de données.
_IGNORED_GLOBAL = (
    "frr version",
    "frr defaults",
    "log ",
    "no ipv6 forwarding",
    "ip forwarding",
    "service integrated-vtysh-config",
    "line vty",
    "end",
    "!",
)
_IGNORED_OSPF = ("ospf router-id", "log-adjacency-changes", "auto-cost")
_IGNORED_BGP = (
    "bgp router-id",
    "no bgp ebgp-requires-policy",
    "no bgp network import-check",
    "exit-address-family",
)


@dataclass
class Interface:
    name: str
    addresses: list[IPv4Interface] = field(default_factory=list)
    cost: int | None = None
    description: str = ""
    shutdown: bool = False

    @property
    def ospf_cost(self) -> int:
        return self.cost if self.cost is not None else DEFAULT_OSPF_COST


@dataclass
class StaticRoute:
    prefix: IPv4Network
    nexthop: IPv4Address | None = None
    blackhole: bool = False


@dataclass
class OspfConfig:
    networks: list[tuple[IPv4Network, str]] = field(default_factory=list)
    passive: set[str] = field(default_factory=set)
    default_originate: bool = False
    default_originate_always: bool = False


@dataclass
class BgpConfig:
    asn: int
    neighbors: dict[IPv4Address, int] = field(default_factory=dict)
    networks: list[IPv4Network] = field(default_factory=list)


@dataclass
class RouterConfig:
    hostname: str
    interfaces: dict[str, Interface] = field(default_factory=dict)
    statics: list[StaticRoute] = field(default_factory=list)
    ospf: OspfConfig | None = None
    bgp: BgpConfig | None = None
    issues: list[str] = field(default_factory=list)
    complete: bool = False

    def ospf_enabled(self, address: IPv4Interface) -> bool:
        """Vrai si une instruction ``network`` de l'OSPF couvre cette adresse."""
        if self.ospf is None:
            return False
        return any(address.ip in net for net, _area in self.ospf.networks)

    def loopback(self) -> IPv4Address | None:
        lo = self.interfaces.get("lo")
        if lo is None:
            return None
        for addr in lo.addresses:
            if addr.network.prefixlen == 32:
                return addr.ip
        return lo.addresses[0].ip if lo.addresses else None


def parse_config(text: str, name: str = "") -> RouterConfig:
    """Analyse le texte d'un frr.conf. ``name`` sert dans les messages d'erreur."""
    cfg = RouterConfig(hostname=name)
    block: str | None = None  # "interface", "ospf", "bgp", "bgp-af"
    current_if: Interface | None = None

    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        where = f"{name or cfg.hostname} ligne {number}"
        try:
            if stripped == "end":
                cfg.complete = True
                block = None
                continue
            if stripped == "!":
                if block == "bgp-af":
                    block = "bgp"
                continue
            if stripped in ("exit", "exit-vrf"):
                block = None
                current_if = None
                continue
            indented = line.startswith(" ")

            if not indented:
                block, current_if = None, None
                if stripped.startswith("hostname "):
                    cfg.hostname = stripped.split()[1]
                elif stripped.startswith("interface "):
                    iname = stripped.split()[1]
                    current_if = cfg.interfaces.setdefault(iname, Interface(iname))
                    block = "interface"
                elif stripped.startswith("ip route "):
                    cfg.statics.append(_parse_static(stripped))
                elif stripped == "router ospf":
                    cfg.ospf = cfg.ospf or OspfConfig()
                    block = "ospf"
                elif stripped.startswith("router bgp "):
                    cfg.bgp = cfg.bgp or BgpConfig(asn=int(stripped.split()[2]))
                    block = "bgp"
                elif not stripped.startswith(_IGNORED_GLOBAL):
                    cfg.issues.append(f"{where} : ligne non reconnue « {stripped} »")
                continue

            if block == "interface" and current_if is not None:
                _parse_interface_line(current_if, stripped, cfg, where)
            elif block == "ospf" and cfg.ospf is not None:
                _parse_ospf_line(cfg.ospf, stripped, cfg, where)
            elif block in ("bgp", "bgp-af") and cfg.bgp is not None:
                if stripped.startswith("address-family ipv4"):
                    block = "bgp-af"
                else:
                    _parse_bgp_line(cfg.bgp, stripped, cfg, where)
            else:
                cfg.issues.append(f"{where} : ligne hors bloc « {stripped} »")
        except (ValueError, IndexError) as exc:
            cfg.issues.append(f"{where} : valeur invalide « {stripped} » ({exc})")
    return cfg


def _parse_static(line: str) -> StaticRoute:
    parts = line.split()
    prefix = ipaddress.ip_network(parts[2], strict=True)
    target = parts[3]
    if target in ("blackhole", "Null0", "null0", "reject"):
        return StaticRoute(prefix=prefix, blackhole=True)
    return StaticRoute(prefix=prefix, nexthop=ipaddress.ip_address(target))


def _parse_interface_line(iface: Interface, line: str, cfg: RouterConfig, where: str) -> None:
    if line.startswith("ip address "):
        iface.addresses.append(ipaddress.ip_interface(line.split()[2]))
    elif line.startswith("ip ospf cost "):
        iface.cost = int(line.split()[3])
    elif line.startswith("description "):
        iface.description = line.split(" ", 1)[1]
    elif line == "shutdown":
        iface.shutdown = True
    elif line == "no shutdown":
        iface.shutdown = False
    elif line.startswith(("ip ospf hello-interval", "ip ospf dead-interval", "ip ospf network")):
        pass
    else:
        cfg.issues.append(f"{where} : ligne d'interface non reconnue « {line} »")


def _parse_ospf_line(ospf: OspfConfig, line: str, cfg: RouterConfig, where: str) -> None:
    parts = line.split()
    if line.startswith("network ") and len(parts) == 4 and parts[2] == "area":
        ospf.networks.append((ipaddress.ip_network(parts[1], strict=True), parts[3]))
    elif line.startswith("passive-interface "):
        ospf.passive.add(parts[1])
    elif line.startswith("default-information originate"):
        ospf.default_originate = True
        ospf.default_originate_always = "always" in parts
    elif line.startswith(_IGNORED_OSPF):
        pass
    else:
        cfg.issues.append(f"{where} : ligne OSPF non reconnue « {line} »")


def _parse_bgp_line(bgp: BgpConfig, line: str, cfg: RouterConfig, where: str) -> None:
    parts = line.split()
    if line.startswith("neighbor ") and len(parts) >= 4 and parts[2] == "remote-as":
        bgp.neighbors[ipaddress.ip_address(parts[1])] = int(parts[3])
    elif line.startswith("network "):
        bgp.networks.append(ipaddress.ip_network(parts[1], strict=True))
    elif line.startswith(_IGNORED_BGP):
        pass
    else:
        cfg.issues.append(f"{where} : ligne BGP non reconnue « {line} »")


def load_directory(directory: Path) -> dict[str, RouterConfig]:
    """Lit tous les ``*.conf`` d'un dossier ; la clé est le nom du fichier sans extension."""
    configs: dict[str, RouterConfig] = {}
    for path in sorted(directory.glob("*.conf")):
        configs[path.stem] = parse_config(path.read_text(encoding="utf-8"), name=path.stem)
    return configs
