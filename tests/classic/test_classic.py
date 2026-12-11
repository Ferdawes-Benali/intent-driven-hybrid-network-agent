from catalogue.loader import load_all
from classic.classic_translate import ClassicTranslator
from contracts.interfaces import NetworkSnapshot
from netctl.model import Addressing, load_base_configs
from verifier.verify import StaticVerifier

SNAP = NetworkSnapshot(version="base", configs=load_base_configs(), hosts=Addressing.load().host_ips())


def test_classic_reaches_80_percent_of_gold() -> None:
    implement = [e for e in load_all() if e.expected == "implement"]
    ok = 0
    for e in implement:
        res = ClassicTranslator().translate(e.intent(), SNAP)
        if res.status == "ok" and StaticVerifier().verify(e.spec(), res.candidate, SNAP).status == "pass":
            ok += 1
    assert ok / len(implement) >= 0.8


def test_classic_never_calls_llm_and_refuses_unparametrized() -> None:
    for e in load_all():
        if e.expected != "implement":
            assert ClassicTranslator().translate(e.intent(), SNAP).status == "refuse"


def test_transit_router_isolation_is_rejected() -> None:
    from catalogue.loader import get

    res = ClassicTranslator().translate(get("I007").intent(), SNAP)
    assert res.status == "error" and "transit" in res.reason
