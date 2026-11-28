"""Traduction des propriétés de la spécification en requêtes indépendantes du moteur."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from contracts.models import IntentSpec, Property


@dataclass(frozen=True)
class Query:
    """Une question posée au moteur (modèle statique ou Batfish).

    kind :
      reachable / isolated : joignabilité aller-retour ;
      via : tous les chemins aller passent par `via` ;
      preferred_path : via en régime nominal ET joignable quand `down_link` est coupé ;
      unchanged : même joignabilité qu'avant le changement (différentiel).
    """

    index: int
    kind: str
    src: str
    dst: str
    via: Optional[str] = None
    down_link: Optional[tuple[str, str]] = None
    protocol: str = "icmp"

    def label(self) -> str:
        extra = f" via {self.via}" if self.via else ""
        return f"{self.kind}({self.src} -> {self.dst}{extra})"


class SpecError(ValueError):
    """Propriété incomplète ou condition illisible."""


def parse_condition(condition: Optional[str]) -> Optional[tuple[str, str]]:
    if not condition:
        return None
    if not condition.startswith("unless_link_down:"):
        raise SpecError(f"condition non prise en charge : {condition!r}")
    a, _, b = condition.split(":", 1)[1].partition("-")
    if not a or not b:
        raise SpecError(f"lien illisible dans la condition : {condition!r}")
    return a, b


def property_to_query(index: int, prop: Property) -> Query:
    if prop.kind in ("via", "preferred_path") and not prop.via:
        raise SpecError(f"propriété {index} ({prop.kind}) sans routeur de passage")
    down = parse_condition(prop.condition)
    if prop.kind == "preferred_path" and down is None:
        raise SpecError(f"propriété {index} : preferred_path exige unless_link_down:rA-rB")
    return Query(
        index=index,
        kind=prop.kind,
        src=prop.src,
        dst=prop.dst,
        via=prop.via,
        down_link=down,
        protocol=prop.protocol or "icmp",
    )


def spec_to_queries(spec: IntentSpec) -> list[Query]:
    return [property_to_query(i, p) for i, p in enumerate(spec.properties)]
