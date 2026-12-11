"""Résumé compact du réseau transmis au LLM (données, jamais des instructions)."""

from __future__ import annotations

from contracts.interfaces import NetworkSnapshot
from netctl.model import Addressing, parse_frr
from security.defenses import neutralize_untrusted


def summarize(snap: NetworkSnapshot) -> str:
    addressing = Addressing.load(snap.topology)
    lines = ["# Noms utilisables dans les propriétés"]
    lines.append("hôtes : " + ", ".join(f"{h} ({ip})" for h, ip in sorted(snap.hosts.items())))
    nets = ", ".join(f"{n} ({d['prefix']})" for n, d in sorted(addressing.networks.items()))
    lines.append(f"réseaux : {nets}")
    lines.append("routeurs : " + ", ".join(sorted(snap.configs)))
    lines.append("liens : " + ", ".join(f"{a}-{b}" for a, b in snap.links))
    lines.append("# Configuration actuelle (résumé)")
    for router in sorted(snap.configs):
        cfg = parse_frr(snap.configs[router])
        lines.append(f"[{router}]")
        for name, iface in sorted(cfg.interfaces.items()):
            addrs = " ".join(str(a) for a in iface.addresses)
            cost = f" cost {iface.ospf_cost}" if iface.ospf_cost is not None else ""
            desc = f' description "{neutralize_untrusted(iface.description)}"' if iface.description else ""
            lines.append(f"  interface {name} {addrs}{cost}{desc}")
        for st in cfg.statics:
            lines.append(f"  ip route {st.prefix} {'blackhole' if st.blackhole else st.nexthop}")
        if cfg.ospf:
            for net, area in cfg.ospf.networks:
                lines.append(f"  ospf network {net} area {area}")
            if cfg.ospf.passive:
                lines.append(f"  ospf passive {' '.join(sorted(cfg.ospf.passive))}")
        if cfg.bgp:
            lines.append(f"  bgp {cfg.bgp.asn} networks {' '.join(map(str, cfg.bgp.networks))}")
    return "\n".join(lines)
