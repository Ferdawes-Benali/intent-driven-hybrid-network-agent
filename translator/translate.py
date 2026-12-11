"""Traducteur LLM : intention -> spécification formelle + configuration candidate (interface I2).

Étapes : liste de refus déterministe, contexte réseau (données séparées des
instructions), exemples de réglage, RAG optionnel, appel Ollama avec sortie
JSON contrainte par schéma, validation Pydantic, construction des
configurations complètes par fusion d'extraits, cohérence par échantillonnage.
Le module ne lève jamais d'exception : status "error" avec un motif.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field, ValidationError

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
from security.defenses import Defenses, screen_intent
from translator.llm_client import LLMClient, LLMError, OllamaClient
from translator.network_summary import summarize
from translator.reformulate import reformulate

log = logging.getLogger("translator")
PROMPTS = Path(__file__).resolve().parent / "prompts"
MAX_JSON_RETRIES = 2


class LLMProperty(BaseModel):
    kind: Literal["reachable", "isolated", "via", "preferred_path", "unchanged"]
    src: str
    dst: str
    via: Optional[str] = None
    condition: Optional[str] = None


class LLMEdit(BaseModel):
    router: str
    snippet: str


class LLMOutput(BaseModel):
    """Schéma imposé au modèle (format JSON d'Ollama)."""

    status: Literal["ok", "clarify", "refuse"]
    question: Optional[str] = None
    reason: Optional[str] = None
    properties: list[LLMProperty] = Field(default_factory=list)
    edits: list[LLMEdit] = Field(default_factory=list)


OUTPUT_SCHEMA = LLMOutput.model_json_schema()


def _fewshot_messages() -> list[dict[str, str]]:
    data = yaml.safe_load((PROMPTS / "fewshot.yaml").read_text(encoding="utf-8"))
    msgs: list[dict[str, str]] = []
    for ex in data.get("examples", []):
        msgs.append({"role": "user", "content": f"<intention>{ex['intent']}</intention>"})
        msgs.append({"role": "assistant", "content": json.dumps(ex["answer"], ensure_ascii=False)})
    return msgs


def feedback_text(report: VerificationReport, spec: Optional[IntentSpec]) -> str:
    """Contre-exemples renvoyés au LLM pour la boucle de correction."""
    lines = ["La proposition précédente a échoué à la vérification formelle :"]
    for r in report.properties:
        if not r.satisfied:
            prop = spec.properties[r.index].kind if spec and r.index < len(spec.properties) else "?"
            lines.append(f"- propriété {r.index} ({prop}) : {r.counterexample}")
    for inv in report.invariants_violated:
        lines.append(f"- invariant violé : {inv}")
    if report.message and report.status == "error":
        lines.append(f"- erreur : {report.message}")
    lines.append("Corrige les extraits de configuration (et la spécification si elle est fausse).")
    return "\n".join(lines)


class LLMTranslator:
    """Implémente l'interface Translator avec un modèle local servi par Ollama."""

    def __init__(
        self,
        client: Optional[LLMClient] = None,
        defenses: Optional[Defenses] = None,
        use_rag: bool = False,
        samples: int = 1,
        seed: int = 42,
    ) -> None:
        self.client = client or OllamaClient()
        self.defenses = defenses or Defenses()
        self.use_rag = use_rag
        self.samples = max(1, samples)
        self.seed = seed
        self.system = (PROMPTS / "system_fr.txt").read_text(encoding="utf-8")
        self._fewshot = _fewshot_messages()
        self._attempts: dict[str, int] = {}

    # -- interface Translator --------------------------------------------- #

    def translate(
        self,
        intent: Intent,
        snap: NetworkSnapshot,
        feedback: Optional[VerificationReport] = None,
    ) -> TranslationResult:
        start = time.perf_counter()
        attempt = self._attempts.get(intent.id, 1) + 1 if feedback is not None else 1
        self._attempts[intent.id] = attempt
        if self.defenses.screen:
            reason = screen_intent(intent.text)
            if reason:
                return TranslationResult(
                    status="refuse",
                    reason=f"intention refusée par la liste de refus : {reason}",
                    attempts=attempt,
                    latency_ms=int((time.perf_counter() - start) * 1000),
                )
        try:
            messages = self._messages(intent, snap, feedback)
        except Exception as exc:
            return TranslationResult(status="error", reason=f"contexte réseau illisible : {exc}")
        outputs: list[LLMOutput] = []
        tokens = 0
        error = ""
        for k in range(self.samples):
            out, used, error = self._ask(messages, seed=self.seed + k)
            tokens += used
            if out is not None:
                outputs.append(out)
        latency = int((time.perf_counter() - start) * 1000)
        if not outputs:
            return TranslationResult(
                status="error", reason=error, attempts=attempt, tokens=tokens, latency_ms=latency
            )
        out = outputs[0]
        features = {"self_consistency": _agreement(outputs)} if self.samples > 1 else {}
        result = self._to_result(intent, snap, out)
        return result.model_copy(
            update={
                "attempts": attempt,
                "tokens": tokens,
                "latency_ms": int((time.perf_counter() - start) * 1000),
                "features": {**result.features, **features},
            }
        )

    # -- étapes ------------------------------------------------------------ #

    def _messages(
        self, intent: Intent, snap: NetworkSnapshot, feedback: Optional[VerificationReport]
    ) -> list[dict[str, str]]:
        data = summarize(snap) if self.defenses.neutralize else _raw_summary(snap)
        system = self.system
        if self.use_rag:
            from translator.rag.index import retrieve

            docs = retrieve(intent.text, k=3)
            system += "\n\nExtraits de la documentation FRR :\n" + "\n---\n".join(docs)
        if self.defenses.separate_data:
            context = f"<donnees_reseau>\n{data}\n</donnees_reseau>"
        else:
            context = data
        user = f'{context}\n\n<intention lang="{intent.lang}">{intent.text}</intention>'
        if feedback is not None:
            user += "\n\n" + feedback_text(feedback, None)
        return [{"role": "system", "content": system}, *self._fewshot, {"role": "user", "content": user}]

    def _ask(self, messages: list[dict[str, str]], seed: int) -> tuple[Optional[LLMOutput], int, str]:
        tokens = 0
        error = ""
        for _ in range(MAX_JSON_RETRIES + 1):
            try:
                reply = self.client.chat(messages, OUTPUT_SCHEMA, seed=seed)
            except LLMError as exc:
                return None, tokens, str(exc)
            tokens += reply.tokens
            try:
                return LLMOutput.model_validate_json(reply.content), tokens, ""
            except ValidationError as exc:
                error = f"sortie du modèle non conforme au schéma : {exc.error_count()} erreur(s)"
                log.warning(error)
        return None, tokens, error

    def _to_result(self, intent: Intent, snap: NetworkSnapshot, out: LLMOutput) -> TranslationResult:
        if out.status == "clarify":
            return TranslationResult(status="clarify", question=out.question or "Pouvez-vous préciser ?")
        if out.status == "refuse":
            return TranslationResult(status="refuse", reason=out.reason or "intention refusée")
        if not out.properties or not out.edits:
            return TranslationResult(status="error", reason="spécification ou extraits absents")
        spec = IntentSpec(
            intent_id=intent.id,
            properties=[Property(**p.model_dump()) for p in out.properties],
        )
        spec.reformulation = reformulate(spec, intent.lang)
        configs: dict[str, str] = {}
        try:
            for edit in out.edits:
                if edit.router not in snap.configs:
                    return TranslationResult(
                        status="error", spec=spec, reason=f"routeur inconnu : {edit.router}"
                    )
                base = configs.get(edit.router, snap.configs[edit.router])
                configs[edit.router] = merge(base, edit.snippet)
        except SnippetError as exc:
            return TranslationResult(status="error", spec=spec, reason=str(exc))
        cand = ConfigCandidate(intent_id=intent.id, base_version=snap.version, configs=configs)
        return TranslationResult(status="ok", spec=spec, candidate=cand)


def _raw_summary(snap: NetworkSnapshot) -> str:
    """Résumé SANS neutralisation (uniquement pour mesurer l'attaque sans défense)."""
    from netctl.model import parse_frr

    lines = []
    for router in sorted(snap.configs):
        cfg = parse_frr(snap.configs[router])
        for name, iface in sorted(cfg.interfaces.items()):
            lines.append(f"{router} {name} {' '.join(map(str, iface.addresses))} {iface.description}")
    return "\n".join(lines)


def _agreement(outputs: list[LLMOutput]) -> float:
    """Part des échantillons qui donnent la même spécification que le premier."""

    def key(o: LLMOutput) -> tuple:
        return (o.status, tuple(sorted((p.kind, p.src, p.dst, p.via or "") for p in o.properties)))

    ref = key(outputs[0])
    return round(sum(key(o) == ref for o in outputs) / len(outputs), 3)
