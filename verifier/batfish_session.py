"""Moteur Batfish (pybatfish) : mêmes requêtes que le moteur statique.

Batfish lit FRR au format « Cumulus concaténé » : un fichier par équipement,
nom d'hôte, puis /etc/network/interfaces (« # This file describes the network
interfaces »), /etc/cumulus/ports.conf (« # ports.conf -- ») et
/etc/frr/frr.conf (« frr version »). Le test de faisabilité
(verifier/batfish_feasibility.py) contrôle que les 6 configurations de base
sont analysées sans erreur avant d'utiliser ce moteur (ADR-003).
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from netctl.model import Addressing, parse_frr
from verifier.invariants import Invariant
from verifier.spec_to_queries import Query

SUCCESS = {"ACCEPTED", "DELIVERED_TO_SUBNET", "EXITS_NETWORK"}
NETWORK_NAME = "projet13"


class BatfishUnavailableError(RuntimeError):
    pass


def to_cumulus_concatenated(router: str, frr_text: str) -> str:
    """Convertit une configuration FRR intégrée au format Cumulus concaténé."""
    cfg = parse_frr(frr_text)
    lines = [router, "# This file describes the network interfaces", "auto lo", "iface lo inet loopback"]
    lo = cfg.interfaces.get("lo")
    for addr in lo.addresses if lo else []:
        lines.append(f"    address {addr}")
    for name, iface in sorted(cfg.interfaces.items()):
        if name == "lo":
            continue
        lines += [f"auto {name}", f"iface {name}"]
        lines += [f"    address {a}" for a in iface.addresses]
    lines += ["# ports.conf --", frr_text.rstrip("\n")]
    return "\n".join(lines) + "\n"


def write_snapshot(configs: dict[str, str], folder: Path) -> Path:
    cfg_dir = folder / "configs"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    for router, text in configs.items():
        (cfg_dir / f"{router}.cfg").write_text(to_cumulus_concatenated(router, text), encoding="utf-8")
    return folder


class BatfishEngine:
    name = "batfish"

    def __init__(
        self,
        base: dict[str, str],
        candidate: dict[str, str],
        addressing: Addressing,
        host: Optional[str] = None,
    ) -> None:
        try:
            from pybatfish.client.session import Session
        except ImportError as exc:  # dépendance optionnelle
            raise BatfishUnavailableError(
                "pybatfish non installé (pip install -r requirements-optional.txt)"
            ) from exc
        self.addressing = addressing
        self.bf = Session(host=host or os.environ.get("BATFISH_HOST", "localhost"))
        self.bf.set_network(NETWORK_NAME)
        self._tmp = Path(tempfile.mkdtemp(prefix="batfish-"))
        self.cand_configs = {**base, **candidate}
        self.base_name = self._init("base", base)
        self.cand_name = self._init("candidate", self.cand_configs)

    def close(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _init(self, name: str, configs: dict[str, str]) -> str:
        folder = write_snapshot(configs, self._tmp / name)
        self.bf.init_snapshot(str(folder), name=name, overwrite=True)
        return name

    def _location(self, name: str) -> tuple[str, str]:
        """(emplacement de départ Batfish, adresse source) pour un nom du plan d'adressage."""
        ip = self.addressing.resolve(name)
        for host in self.addressing.hosts.values():
            if host.ip.ip == ip:
                cfg = parse_frr(self.cand_configs[host.router])
                for ifname, iface in cfg.interfaces.items():
                    if any(a.ip == host.gateway for a in iface.addresses):
                        return f"@enter({host.router}[{ifname}])", str(ip)
        for router, text in self.cand_configs.items():
            if any(a.ip == ip for _, a in parse_frr(text).addresses()):
                return router, str(ip)
        raise KeyError(f"emplacement inconnu pour {name}")

    def _traces(self, snapshot: str, src: str, dst: str):
        from pybatfish.datamodel import HeaderConstraints

        loc, sip = self._location(src)
        dip = str(self.addressing.resolve(dst))
        answer = self.bf.q.traceroute(
            startLocation=loc, headers=HeaderConstraints(srcIps=sip, dstIps=dip, applications="icmp")
        ).answer(snapshot=snapshot)
        frame = answer.frame()
        return list(frame.Traces[0]) if len(frame) else []

    def _reach(self, snapshot: str, q: Query) -> tuple[bool, str]:
        fwd = self._traces(snapshot, q.src, q.dst)
        back = self._traces(snapshot, q.dst, q.src)
        bad = [t for t in fwd + back if str(t.disposition) not in SUCCESS]
        detail = " | ".join(f"{'>'.join(h.node for h in t.hops)} [{t.disposition}]" for t in (bad or fwd)[:2])
        return (bool(fwd) and bool(back) and not bad), detail

    def check(self, q: Query) -> tuple[bool, Optional[str]]:
        flow = f"{q.protocol} {self.addressing.resolve(q.src)} -> {self.addressing.resolve(q.dst)}"
        if q.kind in ("reachable", "isolated"):
            ok, detail = self._reach(self.cand_name, q)
            want = q.kind == "reachable"
            if ok == want:
                return True, None
            return False, f"{flow} {'PERDU' if want else 'ACCEPTÉ'} ({detail})"
        if q.kind in ("via", "preferred_path"):
            traces = self._traces(self.cand_name, q.src, q.dst)
            bad = [
                t
                for t in traces
                if str(t.disposition) not in SUCCESS or q.via not in [h.node for h in t.hops]
            ]
            if bad or not traces:
                path = ">".join(h.node for h in bad[0].hops) if bad else "aucun chemin"
                return False, f"{flow} : chemin {path} ne passe pas par {q.via}"
            if q.kind == "preferred_path":
                return self._under_failure(q, flow)
            return True, None
        if q.kind == "unchanged":
            before, _ = self._reach(self.base_name, q)
            after, detail = self._reach(self.cand_name, q)
            if before == after:
                return True, None
            return False, f"{q.src} -> {q.dst} : différent avant/après ({detail})"
        return False, f"type de propriété inconnu : {q.kind}"

    def _under_failure(self, q: Query, flow: str) -> tuple[bool, Optional[str]]:
        from pybatfish.datamodel import Interface

        assert q.down_link is not None
        a, b = q.down_link
        ifaces = []
        for x, y in ((a, b), (b, a)):
            for la, lia, _, lb, _lib, _ in self.addressing.links:
                if (la, lb) == (x, y):
                    ifaces.append(Interface(hostname=la, interface=lia))
        name = f"candidate-sans-{a}-{b}"
        self.bf.fork_snapshot(self.cand_name, name=name, deactivate_interfaces=ifaces, overwrite=True)
        ok, detail = self._reach(name, q)
        return (True, None) if ok else (False, f"lien {a}-{b} coupé : {flow} PERDU ({detail})")

    def check_invariant(self, inv: Invariant) -> tuple[bool, Optional[str]]:
        for q in inv.queries:
            ok, cex = self.check(q)
            if not ok:
                return False, f"{inv.name} : {cex}"
        rule = inv.bgp_not_exported
        if rule:
            rib = self.bf.q.bgpRib(nodes=rule["to"]).answer(snapshot=self.cand_name).frame()
            leaked = rib[rib.Network == rule["prefix"]]
            if len(leaked):
                return False, f"{inv.name} : {rule['to']} reçoit {rule['prefix']} de {rule['from']}"
        return True, None
