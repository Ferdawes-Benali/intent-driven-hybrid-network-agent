"""Vérificateurs simulés : AlwaysPassVerifier et ReplayVerifier (rapports pré-enregistrés)."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Optional

from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, IntentSpec, PropertyResult, VerificationReport

REPLAYS = Path(__file__).resolve().parent / "replays"


class AlwaysPassVerifier:
    def verify(self, spec: IntentSpec, cand: ConfigCandidate, snap: NetworkSnapshot) -> VerificationReport:
        return VerificationReport(
            intent_id=spec.intent_id,
            status="pass",
            properties=[PropertyResult(index=i, satisfied=True) for i in range(len(spec.properties))],
            backend="always_pass",
        )


class ReplayVerifier:
    """Rejoue des rapports enregistrés, dans l'ordre, puis renvoie « pass ».

    Fichiers : mocks/replays/<intent_id>.<n>.json (n = 1, 2, ...). Exemple :
    I001.1.json est un échec avec contre-exemple ; le deuxième appel passe.
    Sert à tester la boucle de correction sans Batfish.
    """

    def __init__(self, folder: Path = REPLAYS, reports: Optional[dict[str, list[VerificationReport]]] = None):
        self.queue: dict[str, list[VerificationReport]] = defaultdict(list)
        if reports:
            for k, v in reports.items():
                self.queue[k] = list(v)
        else:
            for path in sorted(Path(folder).glob("*.json")):
                intent_id = path.name.split(".")[0]
                self.queue[intent_id].append(VerificationReport.model_validate_json(path.read_text("utf-8")))

    def verify(self, spec: IntentSpec, cand: ConfigCandidate, snap: NetworkSnapshot) -> VerificationReport:
        pending = self.queue.get(spec.intent_id)
        if pending:
            report = pending.pop(0)
            return report.model_copy(update={"backend": "replay"})
        return AlwaysPassVerifier().verify(spec, cand, snap).model_copy(update={"backend": "replay"})
