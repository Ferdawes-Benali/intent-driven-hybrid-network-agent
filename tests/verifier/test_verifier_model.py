from verifier.model import NetworkModel


def _traces(model, src, dst):
    return [t for s in model.resolve(src) for d in model.resolve(dst) for t in model.trace(s, d)]


def test_ospf_adjacencies(base_model):
    assert base_model.adjacency_set() == {"r1-r2", "r1-r3", "r2-r3", "r2-r4", "r3-r4", "r4-r5"}


def test_guest_reaches_hr_directly(base_model):
    traces = _traces(base_model, "guest-host", "hr-server")
    assert [t.hops for t in traces] == [["r5", "r4"]] and traces[0].delivered


def test_internet_cannot_reach_hr(base_model):
    traces = _traces(base_model, "internet-host", "hr-server")
    assert traces and all(t.disposition == "blackhole" for t in traces)


def test_internet_exit_uses_ecmp(base_model):
    traces = _traces(base_model, "guest-net", "internet")
    assert {tuple(t.hops) for t in traces} == {("r5", "r4", "r2", "r1"), ("r5", "r4", "r3", "r1")}
    assert all(t.delivered for t in traces)


def test_link_down_reroutes(base_model):
    degraded = NetworkModel(base_model.configs, base_model.inventory, down_links=frozenset({"r4-r5"}))
    traces = _traces(degraded, "guest-host", "hr-server")
    assert traces and not any(t.delivered for t in traces)  # r5 n'a qu'un lien
