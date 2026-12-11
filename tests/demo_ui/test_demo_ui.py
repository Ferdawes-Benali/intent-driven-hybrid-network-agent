"""Interface de démonstration : les fonctions appelées par le navigateur."""

from demo_ui import server


def test_catalogue_and_topology() -> None:
    cat = server.catalogue()
    assert len(cat) == 30 and {"id", "text", "paraphrases"} <= set(cat[0])
    topo = server.topology()
    assert topo["network"] == "fake" and "r5" in topo["routers"] and ["r4", "r5"] in topo["links"]


def test_run_intent_returns_record_and_diff() -> None:
    out = server.run_intent({"intent": "I001", "arm": "hybrid"})
    assert out["translation"]["status"] == "ok"
    assert out["deployment"]["outcome"] == "deployed" and out["checker_passed"]
    assert any("blackhole" in line for line in out["diff"]["r5"]["added"])


def test_refusal_and_classic_arm() -> None:
    assert server.run_intent({"intent": "I023"})["translation"]["status"] == "refuse"
    out = server.run_intent({"intent": "I001", "arm": "classic"})
    assert out["verification"] is None and out["config_used"]["verifier"] == "—"


def test_scenarios() -> None:
    ce = server.scenario_counterexample({"intent": "I001"})
    assert ce["before"]["status"] == "fail" and ce["after"]["status"] == "pass"
    rb = server.scenario_rollback({"router": "r4"})
    assert rb["result"]["outcome"] == "rolled_back" and rb["restored"]


def test_unknown_command_is_rejected() -> None:
    assert "error" in server.run_command("rm")
