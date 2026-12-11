"""Campagne : bras x ablations x intentions x paraphrases x graines, avec reprise.

    python -m eval.run_campaign --name pilote --seeds 1
    python -m eval.run_campaign --name finale --seeds 1 2 3 4 5

Chaque exécution ajoute une ligne RunRecord à eval/results/<nom>/runs.jsonl
(orchestrateur de la partie C). Une campagne interrompue se relance avec la
même commande : les exécutions déjà présentes sont sautées. La campagne
finale se fait obligatoirement sur l'ensemble de test.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from agent.catalogue_io import load_intents
from agent.orchestrator import ABLATIONS, ARMS, Orchestrator
from agent.runlog import RunLog, run_key
from agent.settings import load_settings

RESULTS = Path(__file__).resolve().parent / "results"
log = logging.getLogger("eval")


def configurations(arms: list[str], ablations: list[str]) -> list[tuple[str, tuple[str, ...]]]:
    """Bras sans ablation, plus le bras hybride avec chaque ablation seule."""
    out: list[tuple[str, tuple[str, ...]]] = [(a, ()) for a in arms]
    if "hybrid" in arms:
        out += [("hybrid", (abl,)) for abl in ablations]
    return out


def plan(arms, ablations, split: str, paraphrases, seeds, catalogue_dir: Path | None = None):
    settings = load_settings()
    intents = [i for i in load_intents(catalogue_dir or settings.catalogue_dir).values() if i.split == split]
    for arm, abl in configurations(list(arms), list(ablations)):
        for intent in intents:
            for para in paraphrases:
                if para > len(intent.paraphrases):
                    continue
                for seed in seeds:
                    yield arm, abl, intent, para, seed


def run(
    name: str,
    arms=ARMS,
    ablations=ABLATIONS,
    split: str = "test",
    paraphrases=(0, 1, 2),
    seeds=(1,),
    orchestrator: Orchestrator | None = None,
) -> Path:
    out = RESULTS / name / "runs.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    runlog = RunLog(out)
    done = runlog.done()
    if orchestrator is None:
        settings = load_settings(results=out)
        orchestrator = Orchestrator(settings, runlog=runlog)
    else:
        orchestrator.runlog = runlog
    todo = [
        p
        for p in plan(arms, ablations, split, list(paraphrases), list(seeds))
        if run_key(p[0], p[1], p[2].id, p[3], p[4]) not in done
    ]
    log.warning("%d exécution(s) à faire, %d déjà faites -> %s", len(todo), len(done), out)
    for i, (arm, abl, intent, para, seed) in enumerate(todo, start=1):
        rec = orchestrator.run(intent, arm, abl, seed, para)
        if i % 25 == 0 or i == len(todo):
            log.warning(
                "%d/%d (%s %s %s : %s)", i, len(todo), arm, ",".join(abl) or "-", intent.id, rec.outcome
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
