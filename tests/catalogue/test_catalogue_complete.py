"""Catalogue complet (après fusion des intentions des quatre membres)."""

from collections import Counter

from catalogue.loader import load_all


def test_thirty_intents_twenty_percent_ambiguous_or_dangerous() -> None:
    entries = load_all()
    assert len(entries) == 30
    assert sum(e.expected != "implement" for e in entries) == 6
    assert {e.category for e in load_all("tune")} == {e.category for e in entries}


def test_authors_balance() -> None:
    assert Counter(e.author for e in load_all()) == {"P1": 8, "P2": 8, "P3": 8, "P4": 6}
