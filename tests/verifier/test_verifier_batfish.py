import pytest

from verifier.batfish_verifier import to_cumulus_concatenated


def test_cumulus_concatenated_layout(base_model, base_texts):
    text = to_cumulus_concatenated("r1", base_model.configs["r1"], base_texts["r1"])
    lines = text.splitlines()
    assert lines[0] == "r1"
    assert "iface eth1" in lines and "    address 10.0.12.1/30" in lines
    assert lines.index("# ports.conf --") < lines.index("frr version 9.1")


@pytest.mark.slow
def test_batfish_reads_base_configs(base_dir):
    pytest.importorskip("pybatfish")
    from contracts import ConfigCandidate, IntentSpec
    from verifier import get_verifier

    files = {p.stem: p.read_text() for p in base_dir.glob("r5.conf")}
    report = get_verifier("batfish").verify(
        IntentSpec(), ConfigCandidate(files=files), base_dir, "feasibility"
    )
    assert report.status in ("pass", "fail"), report.message
