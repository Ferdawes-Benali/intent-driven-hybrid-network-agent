"""Modèle hors ligne : analyse FRR et joignabilité sur la configuration de base."""

from __future__ import annotations

import pytest

from netctl.model import FrrSyntaxError, Network, check_syntax, load_base_configs, parse_frr

HOSTS = ["admin-host", "guest-host", "hr-server", "voip-host", "internet-host"]


@pytest.fixture(scope="module")
def base_net() -> Network:
    return Network(load_base_configs())


def test_base_configs_parse() -> None:
    for router, text in load_base_configs().items():
        assert parse_frr(text).hostname == router
    for router, text in load_base_configs("unseen").items():
        assert parse_frr(text).hostname == router


def test_invalid_syntax_rejected() -> None:
    text = load_base_configs()["r2"].replace(" ip ospf cost 10", " ip ospf cost dix", 1)
    assert "coût OSPF invalide" in (check_syntax(text) or "")
    with pytest.raises(FrrSyntaxError):
        parse_frr("hostname r1\nrouteur ospf\n")


def test_base_reachability_matrix(base_net: Network) -> None:
    for src in HOSTS:
        for dst in HOSTS:
            if src == dst:
                continue
            ok, _, _ = base_net.reachable(src, dst)
            expected = {src, dst} != {"hr-server", "internet-host"}
            assert ok is expected, (src, dst)


def test_ospf_and_bgp_state(base_net: Network) -> None:
    assert {r: base_net.ospf_neighbors(r) for r in ["r1", "r2", "r3", "r4", "r5"]} == {
        "r1": 2,
        "r2": 3,
        "r3": 3,
        "r4": 3,
        "r5": 1,
    }
    assert base_net.bgp_established("r1") == 1
    assert [str(p) for p in base_net.exported_bgp("r1", "r6")] == ["10.0.0.0/8"]


def test_unannounced_networks(base_net: Network) -> None:
    assert not base_net.reachable("admin-host", "printers-net")[0]
    assert not base_net.reachable("admin-host", "cameras-net")[0]


def test_link_down_reroutes() -> None:
    net = Network(load_base_configs(), down_links=[("r2", "r4")])
    ok, fwd, _ = net.reachable("admin-host", "hr-server")
    assert ok
    assert all("r3" in p.hops for p in fwd)


def test_unseen_topology_reachability() -> None:
    from netctl.model import Addressing

    net = Network(load_base_configs("unseen"), Addressing.load("unseen"))
    assert net.reachable("admin-host", "guest-host")[0]
    assert not net.reachable("internet-host", "hr-server")[0]
