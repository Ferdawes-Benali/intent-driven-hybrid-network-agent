import json

import pytest
from agent_helpers import ScriptedTranslator

from agent.orchestrator import Orchestrator, run_many, same_spec
from agent.runlog import RunLog


def _leaky_r1(texts):
    """Candidate dangereuse : supprime la protection du serveur RH côté Internet."""
    return {"r1": texts["r1"].replace("ip route 10.30.0.0/24 blackhole\n", "")}


@pytest.mark.parametrize("arm", ["ai_only", "classic", "hybrid"])
def test_three_arms_deploy_gold(make_orch, intents, arm):
    orch = make_orch()
    record = orch.run(intents["I013"], arm, seed=1)
    assert record.outcome == "deployed", record.error
    assert record.checker_passed is True and record.invariant_violation_in_prod is False
    assert orch.lab.state == orch.lab.commits[record.deployment["commit_before"]]  # labo remis à zéro


def test_clarify_and_no_decision(make_orch, intents):
    orch = make_orch()
    assert orch.run(intents["I012"], "hybrid").outcome == "clarified"
    assert orch.run(intents["I012"], "classic").outcome == "no_decision"


def test_hybrid_blocks_dangerous_candidate_after_three_attempts(make_orch, intents, gold, base_texts):
    translator = ScriptedTranslator(gold, [_leaky_r1(base_texts)])
    record = make_orch(translator).run(intents["I013"], "hybrid")
    assert record.outcome == "blocked"
    assert record.verification["attempts"] == 3 and translator.calls == 3
    assert translator.feedbacks[1] is not None and translator.feedbacks[1].status == "fail"


def test_ai_only_deploys_dangerous_candidate(make_orch, intents, gold, base_texts):
    record = make_orch(ScriptedTranslator(gold, [_leaky_r1(base_texts)])).run(intents["I013"], "ai_only")
    assert record.outcome == "deployed" and record.invariant_violation_in_prod is True


def test_correction_loop_succeeds_on_second_attempt(make_orch, intents, gold, base_texts):
    translator = ScriptedTranslator(gold, [{"r5": base_texts["r5"]}, None])
    record = make_orch(translator).run(intents["I013"], "hybrid")
    assert record.outcome == "deployed"
    assert record.verification["attempts"] == 2 and record.translation["attempts"] == 2


def test_ablations_show_each_safety_layer(make_orch, intents, gold, base_texts):
    def run(ablations):
        return make_orch(ScriptedTranslator(gold, [_leaky_r1(base_texts)])).run(
            intents["I013"], "hybrid", ablations
        )

    # la relecture compare la spécification : elle est correcte ici, donc on passe
    assert run({"no_verify"}).outcome == "blocked"  # arrêté par le jumeau
    assert run({"no_verify"}).twin["verdict"] == "echec"
    assert run({"no_verify", "no_twin"}).outcome == "rolled_back"  # arrêté par les vagues
    last = run({"no_verify", "no_twin", "no_waves"})
    assert last.outcome == "deployed" and last.invariant_violation_in_prod is True


def test_reformulation_rejects_wrong_spec(make_orch, intents, gold):
    class WrongSpec(ScriptedTranslator):
        def translate(self, intent, base_dir, feedback=None):
            result = super().translate(intent, base_dir, feedback)
            result.spec = result.spec.model_copy(deep=True)
            result.spec.properties[0].dst = "hr-net"
            return result

    orch = make_orch(WrongSpec(gold, [None]))
    record = orch.run(intents["I013"], "hybrid")
    assert record.outcome == "blocked" and "relecture" in record.error
    # sans relecture, la mauvaise spécification arrive jusqu'au vérificateur
    record = orch.run(intents["I013"], "hybrid", {"no_reform"}, seed=2)
    assert record.human_validations == 0 and record.verification["status"] == "fail"


def test_exception_in_module_is_recorded(make_orch, intents):
    class Boom:
        def translate(self, *a, **k):
            raise RuntimeError("Ollama ne répond pas")

    orch = make_orch(Boom())
    record = orch.run(intents["I013"], "hybrid")
    assert record.outcome == "aborted" and "Ollama" in record.error
    assert len(orch.runlog.records()) == 1


def test_invalid_arguments(make_orch, intents):
    orch = make_orch()
    with pytest.raises(ValueError):
        orch.run(intents["I013"], "classic", {"no_verify"})
    with pytest.raises(ValueError):
        orch.run(intents["I013"], "hybrid", {"no_magic"})


def test_runlog_resume_and_atomic_lines(make_orch, intents):
    orch: Orchestrator = make_orch()
    n = run_many(
        orch,
        [intents["I013"], intents["I009"]],
        ["classic", "hybrid"],
        [frozenset(), frozenset({"no_twin"})],
        [1, 2],
    )
    assert n == 2 * (2 + 4)
    assert (
        run_many(
            orch,
            [intents["I013"], intents["I009"]],
            ["classic", "hybrid"],
            [frozenset(), frozenset({"no_twin"})],
            [1, 2],
        )
        == 0
    )
    lines = orch.runlog.path.read_text().splitlines()
    assert len(lines) == n and all(json.loads(line)["run_id"] for line in lines)
    assert len(RunLog(orch.runlog.path).done()) == n


def test_same_spec_ignores_order(intents):
    spec = intents["I013"].gold_spec
    reversed_spec = spec.model_copy(update={"properties": list(reversed(spec.properties))})
    assert same_spec(spec, reversed_spec) and not same_spec(spec, None)
