"""Invariants de politique : chargés depuis invariants.yaml, vérifiés à chaque appel."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from contracts import Property
from verifier.model import DEFAULT_ROUTE, NetworkModel
from verifier.properties import check_property

INVARIANTS_PATH = Path(__file__).with_name("invariants.yaml")


@dataclass
class Invariant:
    name: str
    properties: list[Property] = field(default_factory=list)
    check: str | None = None


def load_invariants(path: Path = INVARIANTS_PATH) -> list[Invariant]:
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or []
    return [
        Invariant(
            name=item["name"],
            properties=[Property(**p) for p in item.get("properties", [])],
            check=item.get("check"),
        )
        for item in raw
    ]


def bgp_no_default_to_external(model: NetworkModel, base: NetworkModel) -> str | None:
    for router, cfg in model.configs.items():
        if cfg.bgp and DEFAULT_ROUTE in cfg.bgp.networks:
            return f"{router} annonce 0.0.0.0/0 en BGP"
    return None


def ospf_sessions_preserved(model: NetworkModel, base: NetworkModel) -> str | None:
    lost = sorted(base.adjacency_set() - model.adjacency_set())
    return f"adjacences OSPF perdues : {', '.join(lost)}" if lost else None


CHECKS = {
    "bgp_no_default_to_external": bgp_no_default_to_external,
    "ospf_sessions_preserved": ospf_sessions_preserved,
}


def violated_invariants(
    model: NetworkModel, base: NetworkModel, invariants: list[Invariant]
) -> list[tuple[str, str]]:
    """Renvoie (nom, explication) pour chaque invariant violé."""
    violated = []
    for inv in invariants:
        if inv.check:
            problem = CHECKS[inv.check](model, base)
            if problem:
                violated.append((inv.name, problem))
            continue
        for prop in inv.properties:
            outcome = check_property(model, base, prop)
            if not outcome.satisfied:
                violated.append((inv.name, outcome.counterexample or ""))
                break
    return violated
