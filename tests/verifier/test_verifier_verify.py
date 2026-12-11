import pytest

from contracts import ConfigCandidate, IntentSpec, Property
from verifier import get_verifier

ISOLATE = IntentSpec(
    properties=[
        Property(kind="isolated", src="guest-net", dst="voip-net"),
        Property(kind="reachable", src="guest-net", dst="internet"),
    ]
)


def _with_blackhole(text: str, prefix: str) -> str:
    return text.replace(
        "service integrated-vtysh-config\n!\n",
        f"service integrated-vtysh-config\n!\nip route {prefix} blackhole\n!\n",
    )


@pytest.fixture
def verifier():
    return get_verifier("static")


def test_correct_candidate_passes(verifier, base_dir, base_texts):
    cand = ConfigCandidate(files={"r5": _with_blackhole(base_texts["r5"], "10.40.0.0/24")})
    report = verifier.verify(ISOLATE, cand, base_dir, "I013")
    assert report.status == "pass", report
    assert [p.satisfied for p in report.properties] == [True, True]


def test_unchanged_candidate_fails_with_counterexample(verifier, base_dir, base_texts):
    report = verifier.verify(ISOLATE, ConfigCandidate(files={"r5": base_texts["r5"]}), base_dir, "I013")
    assert report.status == "fail"
    assert "r5 -> r4 -> r3" in report.properties[0].counterexample
    assert "propriété 0" in report.feedback()


def test_too_broad_blackhole_breaks_internet(verifier, base_dir, base_texts):
    cand = ConfigCandidate(files={"r5": _with_blackhole(base_texts["r5"], "0.0.0.0/0")})
    report = verifier.verify(ISOLATE, cand, base_dir, "I013")
    assert report.status == "fail" and report.properties[1].satisfied is False


def test_invariant_violation_is_detected(verifier, base_dir, base_texts):
    leaky = base_texts["r1"].replace("ip route 10.30.0.0/24 blackhole\n", "")
    report = verifier.verify(IntentSpec(), ConfigCandidate(files={"r1": leaky}), base_dir, "X")
    assert report.status == "fail"
    assert "hr_isolated_from_internet" in report.invariants_violated


def test_lost_adjacency_is_detected(verifier, base_dir, base_texts):
    broken = base_texts["r4"].replace(
        " passive-interface eth4\n", " passive-interface eth4\n passive-interface eth3\n"
    )
    report = verifier.verify(IntentSpec(), ConfigCandidate(files={"r4": broken}), base_dir, "X")
    assert "ospf_adjacencies" in report.invariants_violated


def test_scope_unknown_router_and_forbidden_line(verifier, base_dir, base_texts):
    report = verifier.verify(ISOLATE, ConfigCandidate(files={"r9": base_texts["r5"]}), base_dir, "X")
    assert report.status == "fail" and "routeur inconnu" in report.message
    bad = base_texts["r5"].replace("end", "no router ospf\nend")
    report = verifier.verify(ISOLATE, ConfigCandidate(files={"r5": bad}), base_dir, "X")
    assert "hors périmètre" in report.message


def test_incomplete_file_and_syntax_error(verifier, base_dir, base_texts):
    report = verifier.verify(
        ISOLATE, ConfigCandidate(files={"r5": base_texts["r5"].replace("end\n", "")}), base_dir
    )
    assert "incomplet" in report.message
    typo = base_texts["r5"].replace(" ip ospf cost 10", " ip ospf cots 10", 1)
    report = verifier.verify(ISOLATE, ConfigCandidate(files={"r5": typo}), base_dir)
    assert report.status == "fail" and "erreur d'analyse" in report.message


def test_stale_base_and_missing_base_give_error(verifier, base_dir, base_texts, tmp_path):
    cand = ConfigCandidate(files={"r5": base_texts["r5"]}, base_version="aaaa")
    assert verifier.verify(ISOLATE, cand, base_dir, base_version="bbbb").status == "error"
    assert verifier.verify(ISOLATE, cand, tmp_path).status == "error"


def test_unknown_name_fails_not_crashes(verifier, base_dir, base_texts):
    spec = IntentSpec(properties=[Property(kind="reachable", src="guest-net", dst="printer-net")])
    report = verifier.verify(spec, ConfigCandidate(files={"r5": base_texts["r5"]}), base_dir)
    assert report.status == "fail" and "inconnu" in report.properties[0].counterexample


def test_preferred_path_needs_backup(verifier, base_dir, base_texts):
    raised = base_texts["r2"].replace(
        " description lien-r1\n ip address 10.0.12.2/30\n ip ospf cost 10",
        " description lien-r1\n ip address 10.0.12.2/30\n ip ospf cost 30",
    )
    spec = IntentSpec(
        properties=[
            Property(
                kind="preferred_path",
                src="admin-net",
                dst="internet",
                via="r3",
                condition="unless_link_down:r2-r3",
            )
        ]
    )
    assert verifier.verify(spec, ConfigCandidate(files={"r2": raised}), base_dir).status == "pass"
    spec.properties[
        0
    ].condition = "unless_link_down:r4-r5"  # couper ce lien n'isole pas admin : toujours vrai
    assert verifier.verify(spec, ConfigCandidate(files={"r2": raised}), base_dir).status == "pass"


def test_mocks(base_dir, base_texts):
    cand = ConfigCandidate(files={"r5": base_texts["r5"]})
    assert get_verifier("always_pass").verify(ISOLATE, cand, base_dir, "I013").status == "pass"
    replay = get_verifier("replay")
    assert replay.verify(ISOLATE, cand, base_dir, "I013").status == "fail"
    assert replay.verify(ISOLATE, cand, base_dir, "I013").status == "pass"
