"""Vérificateurs exécutés sur le réseau après déploiement (ou sur le jumeau).

Ils n'utilisent que l'API netctl : probe() pour les pings depuis les hôtes et
exec() en lecture seule (« show ip route <adresse> json ») pour suivre le
chemin routeur par routeur.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import netctl
from catalogue.loader import CatalogueEntry, Checker
from netctl.backend import get_backend
from netctl.model import IPv4Address, IPv4Interface


def reachable(src: str, dst: str, target: str = "prod") -> bool:
    return netctl.probe(src, dst, target)


def isolated(src: str, dst: str, target: str = "prod") -> bool:
    return not netctl.probe(src, dst, target) and not _reverse_probe(src, dst, target)


def _reverse_probe(src: str, dst: str, target: str) -> bool:
    """Si dst est aussi un hôte, on sonde dans l'autre sens."""
    addressing = get_backend().addressing
    host = next((h for h in addressing.hosts.values() if h.name == dst or h.net == dst), None)
    return netctl.probe(host.name, src, target) if host else False


def forward_paths(src: str, dst: str, target: str = "prod", max_hops: int = 16) -> list[list[str]]:
    """Chemins routeur par routeur (toutes les branches ECMP) depuis la passerelle de src."""
    addressing = get_backend().addressing
    dst_ip = addressing.resolve(dst)
    owner = _ip_owner(addressing)
    start = addressing.hosts[src].router
    managed = set(get_backend().routers())
    paths: list[list[str]] = []

    def walk(router: str, seen: list[str]) -> None:
        hops = seen + [router]
        if router in seen or len(hops) > max_hops:
            paths.append(hops + ["(boucle)"])
            return
        out = netctl.exec(router, f"show ip route {dst_ip} json", target)
        data = json.loads(out or "{}")
        entries = [e for v in data.values() for e in v if e.get("selected", True)]
        if not entries:
            paths.append(hops + ["(pas de route)"])
            return
        nexthops = entries[0].get("nexthops", [])
        if any(nh.get("blackhole") for nh in nexthops):
            paths.append(hops + ["(blackhole)"])
            return
        if entries[0].get("protocol") in ("connected", "local") or any(
            nh.get("directlyConnected") for nh in nexthops
        ):
            paths.append(hops)
            return
        for nh in nexthops:
            nxt = owner.get(IPv4Address(nh["ip"])) if "ip" in nh else None
            if nxt is None:
                paths.append(hops + [f"({nh.get('ip', '?')})"])
            elif nxt not in managed:
                paths.append(hops + [nxt])  # sortie du réseau géré (fournisseur)
            else:
                walk(nxt, hops)

    if start not in managed:  # source côté fournisseur (internet-host)
        return _from_unmanaged(start, dst_ip, owner, managed, target, walk, paths)
    walk(start, [])
    return paths


def _from_unmanaged(start, dst_ip, owner, managed, target, walk, paths):
    """Le fournisseur n'est pas interrogeable : on part du routeur géré qui lui fait face."""
    addressing = get_backend().addressing
    for a, _, _, b, _, _ in addressing.links:
        if start in (a, b):
            peer = b if a == start else a
            if peer in managed:
                walk(peer, [start])
    return paths


def path_via(src: str, dst: str, via: str, target: str = "prod") -> bool:
    paths = forward_paths(src, dst, target)
    return bool(paths) and all(via in p and not p[-1].startswith("(") for p in paths)


def _ip_owner(addressing) -> dict[IPv4Address, str]:
    owner: dict[IPv4Address, str] = {}
    for a, _, aa, b, _, ab in addressing.links:
        owner[IPv4Interface(aa).ip] = a
        owner[IPv4Interface(ab).ip] = b
    return owner


def run_checker(c: Checker, target: str = "prod") -> tuple[bool, str]:
    if c.fn == "reachable":
        ok = reachable(c.src, c.dst, target)
    elif c.fn == "isolated":
        ok = isolated(c.src, c.dst, target)
    else:
        assert c.via is not None
        ok = path_via(c.src, c.dst, c.via, target)
    label = f"{c.fn}({c.src} -> {c.dst}{' via ' + c.via if c.via else ''})"
    return ok, label


def run_all(entry: CatalogueEntry, target: str = "prod") -> list[tuple[bool, str]]:
    return [run_checker(c, target) for c in entry.checkers]


def as_twin_checkers(entry: CatalogueEntry) -> list[Callable[[str], tuple[bool, str]]]:
    """Vérificateurs au format attendu par twin_test (fonction de la cible)."""
    return [lambda target, c=c: run_checker(c, target) for c in entry.checkers]
