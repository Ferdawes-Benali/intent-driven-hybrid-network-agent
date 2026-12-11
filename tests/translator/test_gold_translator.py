from catalogue.loader import load_all
from contracts.interfaces import NetworkSnapshot
from mocks.gold_translator import GoldTranslator
from netctl.model import Addressing, load_base_configs


def test_gold_translator_returns_catalogue_answers() -> None:
    snap = NetworkSnapshot(version="abc1234", configs=load_base_configs(), hosts=Addressing.load().host_ips())
    for e in load_all():
        res = GoldTranslator().translate(e.intent(), snap)
        assert res.status == ("ok" if e.expected == "implement" else e.expected)
        if res.status == "ok":
            assert res.candidate.base_version == "abc1234"
