from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, IntentSpec, Property
from mocks.replay_verifier import AlwaysPassVerifier, ReplayVerifier

SNAP = NetworkSnapshot(version="v", configs={}, hosts={})
CAND = ConfigCandidate(intent_id="I001", base_version="v", configs={})
SPEC = IntentSpec(intent_id="I001", properties=[Property(kind="isolated", src="guest-net", dst="hr-server")])


def test_replay_then_pass() -> None:
    v = ReplayVerifier()
    first = v.verify(SPEC, CAND, SNAP)
    assert first.status == "fail" and first.properties[0].counterexample
    assert v.verify(SPEC, CAND, SNAP).status == "pass"


def test_always_pass() -> None:
    assert AlwaysPassVerifier().verify(SPEC, CAND, SNAP).status == "pass"
