from pathlib import Path

import pytest
import yaml

from classic.render import ClassicError, ClassicTranslator, apply_edits, plan, render
from contracts import ConfigCandidate, Intent, IntentSpec, Property
from verifier import get_verifier
from verifier.frr_parser import parse_config

ROOT = Path(__file__).resolve().parents[2]


def _semantic(text: str) -> list[str]:
    return [line.rstrip() for line in text.splitlines() if line.strip() not in ("", "!")]


def test_isolation_adds_blackhole_on_source_gateway(base_dir):
    cand = render({"src": "guest-net", "dst": "voip-net"}, "isolation", base_dir)
    assert list(cand.files) == ["r5"]
    cfg = parse_config(cand.files["r5"], "r5")
    assert [str(s.prefix) for s in cfg.statics if s.blackhole] == ["10.40.0.0/24"] and not cfg.issues


def test_waypoint_sets_cost_on_both_ends(base_dir):
    cand = render(
        {"src": "voip-net", "dst": "hr-net", "via": "r2", "link": ["r3", "r4"], "cost": 30},
        "waypoint",
        base_dir,
    )
    assert sorted(cand.files) == ["r3", "r4"]
    assert parse_config(cand.files["r3"], "r3").interfaces["eth3"].cost == 30
    assert parse_config(cand.files["r4"], "r4").interfaces["eth2"].cost == 30


def test_add_site_and_reachability(base_dir):
    cand = render({"router": "r5", "prefix": "10.51.0.0/24", "gateway": "10.51.0.1/24"}, "add_site", base_dir)
    cfg = parse_config(cand.files["r5"], "r5")
    assert "10.51.0.1/24" in {str(a) for a in cfg.interfaces["lo"].addresses}
    assert any(str(n) == "10.51.0.0/24" for n, _ in cfg.ospf.networks)
    cand = render(
        {"src": "guest-net", "dst": "lab-net", "router": "r2", "prefix": "10.80.0.0/24"},
        "reachability",
        base_dir,
    )
    assert " network 10.80.0.0/24 area 0" in cand.files["r2"].splitlines()


def test_edits_are_idempotent(base_texts):
    edits = plan("isolation", {"src": "guest-net", "dst": "voip-net"}, Path("unused"))["r5"]
    once = apply_edits(base_texts["r5"], edits)
    assert apply_edits(once, edits) == once


def test_errors(base_dir):
    with pytest.raises(ClassicError):
        render({}, "ospf_area", base_dir)
    with pytest.raises(ClassicError):
        render({"link": ["r1", "r5"], "cost": 5}, "waypoint", base_dir)
    result = ClassicTranslator().translate(Intent(id="I012", text="?", expected="clarify"), base_dir)
    assert result.status == "error"


def test_classic_output_is_verified(base_dir):
    cand = render({"src": "guest-net", "dst": "voip-net"}, "isolation", base_dir)
    spec = IntentSpec(properties=[Property(kind="isolated", src="guest-net", dst="voip-net")])
    assert get_verifier("static").verify(spec, cand, base_dir).status == "pass"


CATALOGUE = ROOT / "catalogue" / "intents"


@pytest.mark.skipif(not CATALOGUE.exists(), reason="catalogue pas encore fusionné")
def test_classic_matches_gold_solutions(base_dir):
    """EB3 : le bras classique reproduit les solutions de référence (comparaison sans les « ! »)."""
    checked = 0
    for path in sorted(CATALOGUE.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not raw.get("params") or not raw.get("gold_configs"):
            continue
        cand = render(raw["params"], raw["category"], base_dir)
        gold = {p.stem: p.read_text() for p in (CATALOGUE.parent / raw["gold_configs"]).glob("*.conf")}
        assert sorted(cand.files) == sorted(gold), raw["id"]
        for router, text in gold.items():
            assert _semantic(cand.files[router]) == _semantic(text), (raw["id"], router)
        assert isinstance(cand, ConfigCandidate)
        checked += 1
    assert checked > 0
