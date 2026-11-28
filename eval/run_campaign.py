"""Campagne : bras x ablations x intentions x paraphrases x graines, avec reprise.

    python -m eval.run_campaign --name pilote --seeds 1            # campagne pilote (S6)
    python -m eval.run_campaign --name finale --seeds 1 2 3 4 5    # campagne finale (S7)

Chaque exécution ajoute une ligne RunRecord à eval/results/<nom>/runs.jsonl.
Une campagne interrompue se relance avec la même commande : les exécutions
déjà présentes sont sautées. Le mode réglage (--split tune) est refusé pour
la campagne finale afin qu'aucune intention de test ne serve au réglage.
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Iterator
from pathlib import Path

from agent.arms import ABLATIONS, ARMS
from agent.orchestrator import Orchestrator
from catalogue.loader import load_all
from contracts.io import read_jsonl
from contracts.models import RunRecord

RESULTS = Path(__file__).resolve().parent / "results"
log = logging.getLogger("eval")


def configurations(arms: list[str], ablations: list[str]) -> list[tuple[str, tuple[str, ...]]]:
    """Bras sans ablation, plus le bras hybride avec chaque ablation seule."""
    out: list[tuple[str, tuple[str, ...]]] = [(a, ()) for a in arms]
    if "hybrid" in arms:
        out += [("hybrid", (abl,)) for abl in ablations]
    return out


def key(arm: str, ablations, intent_id: str, paraphrase: int, seed: int) -> tuple:
    return (arm, tuple(sorted(ablations)), intent_id, paraphrase, seed)


def done_keys(path: Path) -> set[tuple]:
    return {key(r.arm, r.ablations, r.intent_id, r.paraphrase, r.seed) for r in read_jsonl(path, RunRecord)}


def plan(
    arms: list[str], ablations: list[str], split: str, paraphrases: list[int], seeds: list[int]
) -> Iterator[tuple[str, tuple[str, ...], object, int, int]]:
    entries = load_all(split)
    for arm, abl in configurations(arms, ablations):
        for entry in entries:
            for para in paraphrases:
                if para >= len(entry.variants()):
                    continue
                for seed in seeds:
                    yield arm, abl, entry, para, seed


def run(
    name: str,
    arms: list[str],
    ablations: list[str],
    split: str = "test",
    paraphrases: list[int] = (0, 1, 2),
    seeds: list[int] = (1,),
) -> Path:
    out = RESULTS / name / "runs.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    done = done_keys(out)
    orchestrators: dict[tuple, Orchestrator] = {}
    todo = [
        p
        for p in plan(arms, ablations, split, list(paraphrases), list(seeds))
        if key(p[0], p[1], p[2].id, p[3], p[4]) not in done
    ]
    log.warning("%d exécution(s) à faire, %d déjà faites -> %s", len(todo), len(done), out)
    for i, (arm, abl, entry, para, seed) in enumerate(todo, start=1):
        orch = orchestrators.get((arm, abl))
        if orch is None:
            orch = orchestrators[(arm, abl)] = Orchestrator(arm, list(abl), results=out)
        rec = orch.run(entry, para, seed)
        if i % 25 == 0 or i == len(todo):
            log.warning(
                "%d/%d (%s %s %s : %s)", i, len(todo), arm, ",".join(abl) or "-", entry.id, rec.verdict
            )
    return out


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--arms", nargs="+", default=list(ARMS), choices=ARMS)
    parser.add_argument("--ablations", nargs="*", default=list(ABLATIONS), choices=ABLATIONS)
    parser.add_argument("--split", default="test", choices=["tune", "test"])
    parser.add_argument("--paraphrases", nargs="+", type=int, default=[0, 1, 2])
    parser.add_argument("--seeds", nargs="+", type=int, default=[1])
    args = parser.parse_args()
    if args.split == "tune" and args.name.startswith("finale"):
        parser.error("la campagne finale se fait sur l'ensemble de test")
    path = run(args.name, args.arms, args.ablations, args.split, args.paraphrases, args.seeds)
    print(f"résultats : {path}")


if __name__ == "__main__":
    main()
