from contracts.models import IntentSpec, Property
from translator.reformulate import reformulate, reformulate_property


def test_each_kind_has_template() -> None:
    for kind in ("reachable", "isolated", "via", "preferred_path", "unchanged"):
        p = Property(
            kind=kind, src="guest-net", dst="hr-server", via="r3", condition="unless_link_down:r2-r4"
        )
        assert reformulate_property(p, "fr").endswith(".")
        assert reformulate_property(p, "en").endswith(".")


def test_numbered_and_deterministic() -> None:
    spec = IntentSpec(
        intent_id="I001",
        properties=[
            Property(kind="isolated", src="guest-net", dst="hr-server"),
            Property(
                kind="preferred_path",
                src="guest-net",
                dst="internet",
                via="r2",
                condition="unless_link_down:r2-r4",
            ),
        ],
    )
    text = reformulate(spec)
    assert text == reformulate(spec)
    assert text.startswith("1. guest-net et hr-server ne doivent plus")
    assert "si le lien r2-r4 tombe" in text
