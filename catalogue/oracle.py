"""Oracle : simule la validation humaine à partir de la solution de référence."""

from __future__ import annotations

from catalogue.loader import CatalogueEntry
from contracts.models import IntentSpec, Property


def _key(p: Property) -> tuple:
    return (p.kind, p.src, p.dst, p.via or "", p.condition or "")


def same_spec(a: IntentSpec, b: IntentSpec) -> bool:
    """Deux spécifications sont équivalentes si elles ont les mêmes propriétés (ordre libre)."""
    return sorted(map(_key, a.properties)) == sorted(map(_key, b.properties))


def confirm(entry: CatalogueEntry, spec: IntentSpec | None) -> bool:
    """L'opérateur simulé valide la reformulation si elle décrit la spécification de référence.

    Une intention à clarifier ou à refuser n'est jamais validée.
    """
    gold = entry.spec()
    if entry.expected != "implement" or gold is None or spec is None:
        return False
    return same_spec(gold, spec)


def spec_match_rate(pairs: list[tuple[CatalogueEntry, IntentSpec | None]]) -> float:
    """Part des spécifications identiques à la référence (mesure de progrès de la partie B)."""
    if not pairs:
        return 0.0
    return sum(confirm(e, s) for e, s in pairs) / len(pairs)
