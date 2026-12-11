"""Chargement et évaluation des invariants (verifier/invariants.yaml)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

from verifier.spec_to_queries import Query

INVARIANTS_FILE = Path(__file__).resolve().parent / "invariants.yaml"


@dataclass
class Invariant:
    name: str
    description: str
    queries: list[Query] = field(default_factory=list)
    bgp_not_exported: Optional[dict] = None


def load_invariants(path: Path = INVARIANTS_FILE) -> list[Invariant]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    out = []
    for name, body in data.get("invariants", {}).items():
        queries = [
            Query(index=i, kind=c["kind"], src=c["src"], dst=c["dst"], via=c.get("via"))
            for i, c in enumerate(body.get("checks", []))
        ]
        out.append(
            Invariant(
                name=name,
                description=body.get("description", ""),
                queries=queries,
                bgp_not_exported=body.get("bgp_not_exported"),
            )
        )
    return out
