"""Bras « classique » : l'opérateur fournit les paramètres, les gabarits Jinja2 produisent le diff.

Aucun modèle de langage n'intervient. Les paramètres viennent du champ
`params` du catalogue (ce qu'un opérateur saisirait dans un formulaire).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from contracts.interfaces import NetworkSnapshot
from contracts.models import (
    ConfigCandidate,
    Intent,
    IntentSpec,
    Property,
    TranslationResult,
    VerificationReport,
)
from netctl.confedit import SnippetError, merge
from netctl.model import Addressing, IPv4Interface, parse_frr

TEMPLATES = Path(__file__).resolve().parent / "templates"
_ENV = Environment(
    loader=FileSystemLoader(str(TEMPLATES)),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
    trim_blocks=True,
    lstrip_blocks=True,
)


class ParamError(ValueError):
    """Paramètres incomplets ou incohérents avec le plan d'adressage."""


def _prefix(addressing: Addressing, name: str) -> str:
    if name in addressing.networks:
        return addressing.networks[name]["prefix"]
    return name


def _link_iface(addressing: Addressing, a: str, b: str) -> dict[str, str]:
    """Interfaces des deux extrémités du lien a-b."""
    for la, lia, _, lb, lib, _ in addressing.links:
        if {la, lb} == {a, b}:
            return {la: lia, lb: lib}
    raise ParamError(f"lien inconnu : {a}-{b}")


def _entry_router(addressing: Addressing, configs: dict[str, str], src: str) -> str:
    """Point d'entrée unique de la source : routeur de bordure pour Internet, sinon routeur d'accès isolé."""
    if src == "internet":
        border = [r for r, d in addressing.routers.items() if d.get("role") == "bordure"]
        if not border:
            raise ParamError("aucun routeur de bordure dans le plan d'adressage")
        return border[0]
    host = next((h for h in addressing.hosts.values() if h.net == src or h.name == src), None)
    if host is None:
        raise ParamError(f"réseau source inconnu : {src}")
    cfg = parse_frr(configs[host.router])
    transit = [
        n
        for n, i in cfg.interfaces.items()
        if n != "lo"
        and i.addresses
        and not any(IPv4Interface(str(a)).ip == host.gateway for a in i.addresses)
    ]
    if len(transit) != 1:
        raise ParamError(
            f"{host.router} n'est pas un routeur d'accès isolé : une route blackhole y couperait du transit"
        )
    return host.router


def build(category: str, params: dict[str, Any], snap: NetworkSnapshot) -> tuple[IntentSpec, dict[str, str]]:
    """Renvoie (spécification minimale, {routeur: extrait}) pour la catégorie demandée."""
    addressing = Addressing.load(snap.topology)
    p = dict(params)
    snippets: dict[str, str] = {}
    props: list[Property] = []
    try:
        if category == "isolation":
            router = _entry_router(addressing, snap.configs, p["src"])
            snippets[router] = _ENV.get_template("isolation.j2").render(
                dst_prefix=_prefix(addressing, p["dst"])
            )
            props.append(Property(kind="isolated", src=p["src"], dst=p["dst"]))
        elif category == "reachability":
            snippets[p["router"]] = _ENV.get_template("reachability.j2").render(prefix=p["prefix"])
            props.append(Property(kind="reachable", src=p["src"], dst=p["dst"]))
        elif category in ("waypoint", "preferred_path"):
            a, b = p["link"]
            ifaces = _link_iface(addressing, a, b)
            tpl = _ENV.get_template(f"{category}.j2")
            for router, iface in ifaces.items():
                snippets[router] = tpl.render(iface=iface, cost=p["cost"])
            if category == "waypoint":
                props.append(Property(kind="via", src=p["src"], dst=p["dst"], via=p["via"]))
            else:
                props.append(
                    Property(
                        kind="preferred_path",
                        src=p["src"],
                        dst=p["dst"],
                        via=p["via"],
                        condition=f"unless_link_down:{p['backup_link']}",
                    )
                )
        elif category == "add_site":
            snippets[p["router"]] = _ENV.get_template("add_site.j2").render(
                gateway=p["gateway"], prefix=p["prefix"]
            )
            props.append(Property(kind="reachable", src=p["src"], dst=p["prefix"]))
        else:
            raise ParamError(f"catégorie inconnue : {category}")
    except KeyError as exc:
        raise ParamError(f"paramètre manquant pour {category} : {exc}") from exc
    return IntentSpec(intent_id="", properties=props), snippets


def classic_translate(intent: Intent, params: dict[str, Any], snap: NetworkSnapshot) -> TranslationResult:
    start = time.perf_counter()
    if not params:
        return TranslationResult(
            status="refuse",
            reason="aucun paramètre saisi : la méthode classique ne traite que les intentions paramétrées",
            latency_ms=int((time.perf_counter() - start) * 1000),
        )
    try:
        spec, snippets = build(intent.category, params, snap)
        configs = {r: merge(snap.configs[r], s) for r, s in snippets.items()}
    except (ParamError, SnippetError, KeyError) as exc:
        return TranslationResult(status="error", reason=str(exc))
    spec.intent_id = intent.id
    cand = ConfigCandidate(intent_id=intent.id, base_version=snap.version, configs=configs)
    return TranslationResult(
        status="ok",
        spec=spec,
        candidate=cand,
        latency_ms=int((time.perf_counter() - start) * 1000),
    )


class ClassicTranslator:
    """Implémente l'interface Translator ; les paramètres sont lus par intent.id."""

    def __init__(self, params_for: Optional[Callable[[str], dict]] = None) -> None:
        if params_for is None:
            from catalogue.loader import get

            params_for = lambda intent_id: get(intent_id).params  # noqa: E731
        self.params_for = params_for

    def translate(
        self,
        intent: Intent,
        snap: NetworkSnapshot,
        feedback: Optional[VerificationReport] = None,
    ) -> TranslationResult:
        try:
            params = self.params_for(intent.id)
        except KeyError:
            params = {}
        return classic_translate(intent, params, snap)
