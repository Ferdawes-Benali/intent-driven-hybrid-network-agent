"""Évaluation d'une propriété de la spécification sur le modèle statique.

Chaque règle reprend le tableau « Règles de traduction des propriétés » du
rapport : la condition de succès est la même que celle de la question Batfish
équivalente, et le premier flux qui la contredit sert de contre-exemple.
"""

from __future__ import annotations

from dataclasses import dataclass

from contracts import Property
from verifier.model import Endpoint, NetworkModel, Trace, UnknownEndpoint, link_name


@dataclass
class Outcome:
    satisfied: bool
    counterexample: str | None = None


def _flows(model: NetworkModel, prop: Property) -> list[tuple[Endpoint, Endpoint, list[Trace]]]:
    flows = []
    for src in model.resolve(prop.src):
        for dst in model.resolve(prop.dst):
            if src.router == dst.router and src.address == dst.address:
                continue
            flows.append((src, dst, model.trace(src, dst)))
    return flows


def _flow_text(src: Endpoint, dst: Endpoint, trace: Trace, prop: Property) -> str:
    proto = f"{prop.protocol} " if prop.protocol else ""
    port = f":{prop.port}" if prop.port else ""
    return f"{proto}{src} -> {dst}{port} {trace.describe()}"


def check_reachable(model: NetworkModel, prop: Property) -> Outcome:
    for src, dst, traces in _flows(model, prop):
        for t in traces:
            if not t.delivered:
                return Outcome(False, _flow_text(src, dst, t, prop))
    return Outcome(True)


def check_isolated(model: NetworkModel, prop: Property) -> Outcome:
    for src, dst, traces in _flows(model, prop):
        for t in traces:
            if t.delivered:
                return Outcome(False, _flow_text(src, dst, t, prop))
    return Outcome(True)


def check_via(model: NetworkModel, prop: Property) -> Outcome:
    if not prop.via:
        return Outcome(False, "propriété « via » sans routeur de passage")
    if prop.via not in model.configs:
        return Outcome(False, f"routeur de passage inconnu : {prop.via}")
    for src, dst, traces in _flows(model, prop):
        for t in traces:
            if not t.delivered:
                return Outcome(False, _flow_text(src, dst, t, prop))
            if prop.via not in t.hops:
                return Outcome(False, f"{_flow_text(src, dst, t, prop)} ne passe pas par {prop.via}")
    return Outcome(True)


def parse_condition(condition: str | None) -> str | None:
    """« unless_link_down:r2-r3 » -> nom normalisé du lien (« r2-r3 »)."""
    if not condition:
        return None
    if not condition.startswith("unless_link_down:"):
        raise UnknownEndpoint(f"condition non reconnue : {condition}")
    a, _, b = condition.split(":", 1)[1].partition("-")
    return link_name(a.strip(), b.strip())


def check_preferred_path(model: NetworkModel, prop: Property) -> Outcome:
    nominal = check_via(model, prop)
    if not nominal.satisfied:
        return Outcome(False, f"chemin nominal : {nominal.counterexample}")
    link = parse_condition(prop.condition)
    if link is None:
        return Outcome(True)
    if link not in model.links:
        return Outcome(False, f"lien inconnu dans la condition : {link}")
    degraded = NetworkModel(model.configs, model.inventory, down_links=model.down_links | {link})
    backup = check_reachable(degraded, prop)
    if not backup.satisfied:
        return Outcome(False, f"lien {link} coupé, pas de secours : {backup.counterexample}")
    return Outcome(True)


def check_unchanged(model: NetworkModel, base: NetworkModel, prop: Property) -> Outcome:
    after = _flows(model, prop)
    before = {(s.name, d.name): traces for s, d, traces in _flows(base, prop)}
    for src, dst, traces in after:
        old = before.get((src.name, dst.name), [])
        was = (all(t.delivered for t in old), any(t.delivered for t in old))
        now = (all(t.delivered for t in traces), any(t.delivered for t in traces))
        if was != now:
            old_txt = old[0].describe() if old else "aucun flux"
            return Outcome(False, f"{src} -> {dst} : avant {old_txt}, après {traces[0].describe()}")
    return Outcome(True)


def check_property(model: NetworkModel, base: NetworkModel, prop: Property) -> Outcome:
    try:
        if prop.kind == "reachable":
            return check_reachable(model, prop)
        if prop.kind == "isolated":
            return check_isolated(model, prop)
        if prop.kind == "via":
            return check_via(model, prop)
        if prop.kind == "preferred_path":
            return check_preferred_path(model, prop)
        if prop.kind == "unchanged":
            return check_unchanged(model, base, prop)
    except UnknownEndpoint as exc:
        return Outcome(False, str(exc))
    return Outcome(False, f"type de propriété inconnu : {prop.kind}")
