from __future__ import annotations

from catalogue.loader import load_all, splits
from catalogue.oracle import confirm, same_spec
from catalogue.validate import validate


def test_catalogue_is_valid() -> None:
    assert validate() == []


def test_split_file() -> None:
    """splits.yaml est gelé avec les 30 identifiants dès le départ ; les fichiers
    arrivent par PR (une par auteur) et doivent tous y figurer."""
    sp = splits()
    assert len(sp["tune"]) == 10 and len(sp["test"]) == 20
    listed = set(sp["tune"]) | set(sp["test"])
    assert {e.id for e in load_all()} <= listed


def test_oracle() -> None:
    e = load_all()[0]
    spec = e.spec()
    assert confirm(e, spec)
    reordered = spec.model_copy(update={"properties": list(reversed(spec.properties))})
    assert same_spec(spec, reordered)
    assert not confirm(e, spec.model_copy(update={"properties": spec.properties[:1]}))


def test_checkers_on_fake_network(fake_net) -> None:
    from catalogue.checkers import run_all
    from waves.deploy import deploy_direct

    e = load_all()[0]
    assert not all(ok for ok, _ in run_all(e))
    deploy_direct(e.candidate())
    assert all(ok for ok, _ in run_all(e))


def test_path_checker_from_internet(fake_net) -> None:
    from catalogue.checkers import forward_paths

    paths = forward_paths("internet-host", "voip-host")
    assert paths and all(p[0] == "r6" and p[1] == "r1" for p in paths)
