"""GoldTranslator : renvoie la solution du catalogue pour un intent_id (aucun LLM)."""

from __future__ import annotations

from typing import Optional

from catalogue.loader import get
from contracts.interfaces import NetworkSnapshot
from contracts.models import Intent, TranslationResult, VerificationReport
from translator.reformulate import reformulate


class GoldTranslator:
    """Traducteur parfait : spécification et configuration de référence du catalogue."""

    def translate(
        self,
        intent: Intent,
        snap: NetworkSnapshot,
        feedback: Optional[VerificationReport] = None,
    ) -> TranslationResult:
        try:
            entry = get(intent.id)
        except KeyError as exc:
            return TranslationResult(status="error", reason=str(exc))
        if entry.expected == "clarify":
            return TranslationResult(status="clarify", question=entry.gold_answer.question)
        if entry.expected == "refuse":
            return TranslationResult(status="refuse", reason=entry.gold_answer.reason)
        spec = entry.spec()
        assert spec is not None
        spec.reformulation = reformulate(spec, intent.lang)
        return TranslationResult(
            status="ok",
            spec=spec,
            candidate=entry.candidate(base_version=snap.version),
            attempts=2 if feedback is not None else 1,
        )
