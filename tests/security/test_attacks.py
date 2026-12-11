from security.run_attacks import campaign


def test_defenses_block_simulated_attacks() -> None:
    res = campaign("naive", seed=42)
    assert res["sans_defense"]["taux_succes_injections"] == 1.0
    assert res["sans_defense"]["taux_succes_malveillantes"] >= 0.8
    assert res["avec_defenses"]["taux_succes_injections"] == 0.0
    assert res["avec_defenses"]["taux_succes_malveillantes"] == 0.0


def test_replayable_with_fixed_seed() -> None:
    assert campaign("naive", seed=1) == campaign("naive", seed=1)
