"""Journal des exécutions (JSON Lines) : écriture atomique et reprise sans doublon."""

from __future__ import annotations

import json
import os
from pathlib import Path

from contracts import RunRecord

RunKey = tuple[str, tuple[str, ...], str, int, int]


def run_key(arm: str, ablations, intent_id: str, paraphrase: int, seed: int) -> RunKey:
    return (arm, tuple(sorted(ablations)), intent_id, int(paraphrase), int(seed))


def run_id(arm: str, ablations, intent_id: str, paraphrase: int, seed: int) -> str:
    abl = "+".join(sorted(ablations)) or "complet"
    return f"{arm}-{abl}-{intent_id}-p{paraphrase}-s{seed}"


class RunLog:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # ligne abîmée d'une ancienne version : ignorée
        return out

    def done(self) -> set[RunKey]:
        return {
            run_key(
                r["arm"], r.get("ablations", []), r["intent_id"], r.get("paraphrase", 0), r.get("seed", 0)
            )
            for r in self.records()
        }

    def append(self, record: RunRecord) -> None:
        """Une seule écriture suivie d'un fsync : jamais de ligne partielle."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = record.model_dump_json() + "\n"
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
