"""Moteur de vérification statique : modèle du plan de données calculé depuis les configs.

Il répond aux mêmes requêtes que Batfish (joignabilité, isolation, point de
passage, chemin préféré sous panne, différentiel) à partir de netctl.model.
Il sert de moteur par défaut dans la CI et de repli si le test de faisabilité
Batfish échoue (plan §11, ADR-003).
"""

from __future__ import annotations

from ipaddress import IPv4Network
from typing import Optional

from netctl.model import Addressing, Network, Path
from verifier.invariants import Invariant
from verifier.spec_to_queries import Query


class StaticEngine:
    name = "static"

    def __init__(self, base: dict[str, str], candidate: dict[str, str], addressing: Addressing):
        self.addressing = addressing
        self.base_configs = dict(base)
        self.cand_configs = {**base, **candidate}
        self.base = Network(self.base_configs, addressing)
        self.cand = Network(self.cand_configs, addressing)

    # -- requêtes ---------------------------------------------------------- #

    def check(self, q: Query) -> tuple[bool, Optional[str]]:
        if q.kind in ("reachable", "isolated"):
            return self._reach(self.cand, q, want=q.kind == "reachable")
        if q.kind == "via":
            return self._via(self.cand, q)
        if q.kind == "preferred_path":
            ok, cex = self._via(self.cand, q)
            if not ok:
                return ok, cex
            assert q.down_link is not None
            degraded = Network(self.cand_configs, self.addressing, down_links=[q.down_link])
            ok, cex = self._reach(degraded, q, want=True)
            if not ok:
                a, b = q.down_link
                return False, f"lien {a}-{b} coupé : {cex}"
            return True, None
        if q.kind == "unchanged":
            before, _, _ = self.base.reachable(q.src, q.dst)
            after, fwd, back = self.cand.reachable(q.src, q.dst)
            if before == after:
                return True, None
            state = lambda b: "joignable" if b else "injoignable"  # noqa: E731
            return False, (
                f"{q.src} -> {q.dst} : {state(before)} avant, {state(after)} après "
                f"({self._describe(fwd + back)})"
            )
        return False, f"type de propriété inconnu : {q.kind}"

    def check_invariant(self, inv: Invariant) -> tuple[bool, Optional[str]]:
        for q in inv.queries:
            ok, cex = self.check(q)
            if not ok:
                return False, f"{inv.name} : {cex}"
        rule = inv.bgp_not_exported
        if rule:
            pfx = IPv4Network(rule["prefix"])
            if rule["from"] in self.cand.routers and rule["to"] in self.cand.routers:
                if pfx in self.cand.exported_bgp(rule["from"], rule["to"]):
                    return False, f"{inv.name} : {rule['from']} annonce {pfx} à {rule['to']}"
        return True, None

    # -- utilitaires ------------------------------------------------------- #

    def _flow(self, q: Query) -> str:
        s, d = self.addressing.resolve(q.src), self.addressing.resolve(q.dst)
        return f"{q.protocol} {s} -> {d}"

    def _reach(self, net: Network, q: Query, want: bool) -> tuple[bool, Optional[str]]:
        try:
            ok, fwd, back = net.reachable(q.src, q.dst)
        except KeyError as exc:
            return False, str(exc)
        if ok == want:
            return True, None
        if want:
            bad = [p for p in fwd + back if p.outcome != "delivered"]
            return False, f"{self._flow(q)} PERDU : {self._describe(bad)}"
        return False, f"{self._flow(q)} ACCEPTÉ (chemin {self._describe(fwd)})"

    def _via(self, net: Network, q: Query) -> tuple[bool, Optional[str]]:
        s, d = self.addressing.resolve(q.src), self.addressing.resolve(q.dst)
        paths = net.trace(s, d)
        bad = [p for p in paths if p.outcome != "delivered" or q.via not in p.hops]
        if not bad:
            return True, None
        return False, f"{self._flow(q)} : chemin {self._describe(bad)} ne passe pas par {q.via}"

    @staticmethod
    def _describe(paths: list[Path]) -> str:
        parts = []
        for p in paths[:2]:
            txt = p.text()
            if p.outcome != "delivered":
                txt += f" [{p.detail or p.outcome}]"
            parts.append(txt)
        return " | ".join(parts) if parts else "aucun chemin"
