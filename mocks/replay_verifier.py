"""Simulacres du vérificateur (partie C), pour tester les autres parties sans Batfish.

- AlwaysPassVerifier : accepte toute candidate.
- ReplayVerifier : rejoue des rapports enregistrés dans mocks/replays/<intent_id>.json
  (une liste de rapports : le 1er pour la 1re tentative, etc.). Sert à la partie B
  pour mettre au point sa boucle de correction avec de vrais contre-exemples.
"""

from __future__ import annotations

import json
from pathlib import Path

from contracts import ConfigCandidate, IntentSpec, PropertyResult, VerificationReport

REPLAYS = Path(__file__).with_name("replays")


class AlwaysPassVerifier:
    name = "always_pass"

    def verify(
        self,
        spec: IntentSpec,
        candidate: ConfigCandidate,
        base_dir: Path,
        intent_id: str = "",
        base_version: str = "",
    ) -> VerificationReport:
        props = [PropertyResult(index=i, satisfied=True) for i in range(len(spec.properties))]
        return VerificationReport(intent_id=intent_id, status="pass", properties=props)


class ReplayVerifier:
    name = "replay"

    def __init__(self, directory: Path = REPLAYS) -> None:
        self.directory = Path(directory)
        self.calls: dict[str, int] = {}

    def verify(
        self,
        spec: IntentSpec,
        candidate: ConfigCandidate,
        base_dir: Path,
        intent_id: str = "",
        base_version: str = "",
    ) -> VerificationReport:
        path = self.directory / f"{intent_id}.json"
        if not path.exists():
            return AlwaysPassVerifier().verify(spec, candidate, base_dir, intent_id)
        reports = json.loads(path.read_text(encoding="utf-8"))
        n = self.calls.get(intent_id, 0)
        self.calls[intent_id] = n + 1
        return VerificationReport.model_validate(reports[min(n, len(reports) - 1)])
