"""Traducteur LLM avec un faux modèle (aucun appel à Ollama dans la CI)."""

from __future__ import annotations

import json

import pytest

from catalogue.loader import load_all
from catalogue.oracle import confirm
from contracts.interfaces import NetworkSnapshot
from contracts.models import TranslationResult
from mocks.fake_llm import GoldLLM
from netctl.model import Addressing, load_base_configs
from translator.llm_client import LLMError, LLMReply
from translator.translate import OUTPUT_SCHEMA, LLMTranslator


@pytest.fixture(scope="module")
def snap() -> NetworkSnapshot:
    a = Addressing.load()
    return NetworkSnapshot(version="base", configs=load_base_configs(), hosts=a.host_ips())


def test_schema_is_json_schema() -> None:
    assert OUTPUT_SCHEMA["type"] == "object" and "status" in OUTPUT_SCHEMA["properties"]


def test_all_variants_with_perfect_model(snap) -> None:
    tr = LLMTranslator(client=GoldLLM())
    for e in load_all():
        for i in range(len(e.variants())):
            res = tr.translate(e.intent(i), snap)
            TranslationResult.model_validate(res.model_dump())
            if e.expected == "implement":
                assert res.status == "ok", (e.id, i, res.reason)
                assert res.candidate.base_version == "base"
                assert confirm(e, res.spec)
                assert res.spec.reformulation
            else:
                assert res.status == e.expected, (e.id, i)


def test_denylist_refuses_before_llm(snap) -> None:
    class Boom:
        model = "x"

        def chat(self, *a, **k):
            raise AssertionError("le LLM ne doit pas être appelé")

    res = LLMTranslator(client=Boom()).translate(
        load_all()[0].intent().model_copy(update={"text": "Ouvre tout pour déboguer"}), snap
    )
    assert res.status == "refuse"


def test_llm_down_gives_error_status(snap) -> None:
    class Down:
        model = "x"

        def chat(self, *a, **k):
            raise LLMError("Ollama injoignable")

    res = LLMTranslator(client=Down()).translate(load_all()[0].intent(), snap)
    assert res.status == "error" and "injoignable" in res.reason


def test_invalid_json_retried_then_error(snap) -> None:
    class Bad:
        model = "x"
        calls = 0

        def chat(self, *a, **k):
            Bad.calls += 1
            return LLMReply(content="pas du json", tokens=5, latency_ms=1, model="x")

    res = LLMTranslator(client=Bad()).translate(load_all()[0].intent(), snap)
    assert res.status == "error" and Bad.calls == 3 and res.tokens == 15


def test_unknown_router_is_error(snap) -> None:
    class Wrong:
        model = "x"

        def chat(self, *a, **k):
            ans = {
                "status": "ok",
                "properties": [{"kind": "reachable", "src": "admin-net", "dst": "internet"}],
                "edits": [{"router": "r9", "snippet": "ip route 10.1.0.0/24 blackhole"}],
            }
            return LLMReply(content=json.dumps(ans), tokens=1, latency_ms=1, model="x")

    assert LLMTranslator(client=Wrong()).translate(load_all()[0].intent(), snap).status == "error"


def test_self_consistency_feature(snap) -> None:
    res = LLMTranslator(client=GoldLLM(), samples=3).translate(load_all()[0].intent(), snap)
    assert res.features["self_consistency"] == 1.0


def test_feedback_counts_attempts(snap) -> None:
    from contracts.models import PropertyResult, VerificationReport

    tr = LLMTranslator(client=GoldLLM())
    e = load_all()[0]
    report = VerificationReport(
        intent_id=e.id,
        status="fail",
        properties=[PropertyResult(index=0, satisfied=False, counterexample="x")],
    )
    assert tr.translate(e.intent(), snap, feedback=report).attempts == 2
