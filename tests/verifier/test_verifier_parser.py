from verifier.frr_parser import parse_config


def test_base_configs_parse_without_issue(base_model):
    assert sorted(base_model.configs) == ["r1", "r2", "r3", "r4", "r5"]
    assert all(not cfg.issues and cfg.complete for cfg in base_model.configs.values())


def test_parse_interfaces_statics_ospf_bgp(base_model):
    r1 = base_model.configs["r1"]
    assert str(r1.loopback()) == "10.255.0.1"
    assert {str(s.prefix) for s in r1.statics if s.blackhole} == {"10.0.0.0/8", "10.30.0.0/24"}
    assert r1.ospf.default_originate and r1.bgp.asn == 65001
    assert r1.interfaces["eth1"].cost == 10


def test_unknown_line_is_reported():
    cfg = parse_config("hostname r9\ninterface eth1\n ip adress 10.0.0.1/30\nexit\nend\n", "r9")
    assert cfg.issues and "non reconnue" in cfg.issues[0]


def test_invalid_prefix_is_reported():
    cfg = parse_config("hostname r9\nip route 10.40.0.1/24 blackhole\nend\n", "r9")
    assert cfg.issues and "valeur invalide" in cfg.issues[0]
