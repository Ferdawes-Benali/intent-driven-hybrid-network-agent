"""Doublures de test pour l'orchestrateur."""

from agent.stubs import GoldTranslatorStub
from contracts import ConfigCandidate, TranslationResult


class ScriptedTranslator:
    """Traducteur de test : renvoie, tentative après tentative, les candidates données."""

    def __init__(self, gold: GoldTranslatorStub, candidates: list[dict[str, str] | None]) -> None:
        self.gold, self.candidates, self.calls, self.feedbacks = gold, candidates, 0, []

    def translate(self, intent, base_dir, feedback=None):
        self.feedbacks.append(feedback)
        files = self.candidates[min(self.calls, len(self.candidates) - 1)]
        self.calls += 1
        reference = self.gold.translate(intent, base_dir)
        if files is None:
            return reference
        return TranslationResult(
            status="ok", spec=reference.spec, candidate=ConfigCandidate(files=files), tokens=100
        )
