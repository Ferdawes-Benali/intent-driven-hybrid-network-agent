"""Ligne de commande de l'agent.

python -m agent run --intent I001 --arm hybrid [--ablation no_twin] [--paraphrase 1]
python -m agent demo                  # 3 intentions de démonstration, bras hybride
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from agent.arms import ABLATIONS, ARMS
from agent.orchestrator import Orchestrator
from catalogue.loader import get

DEMO = ["I001", "I003", "I023"]


def _print(rec) -> None:
    dep = rec.deployment
    status = rec.translation.status if rec.translation else "-"
    outcome = dep.outcome if dep else "-"
    print(
        f"{rec.intent_id:5} bras={rec.arm:8} traduction={status:8} déploiement={outcome:11} "
        f"verdict={rec.verdict:5} vérificateurs={'ok' if rec.checker_passed else 'non':3} "
        f"perte={rec.loss_pct}% total={rec.total_ms} ms"
    )
    if dep and dep.message:
        print(f"      {dep.message}")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s : %(message)s")
    parser = argparse.ArgumentParser(prog="agent")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--intent", required=True)
    run.add_argument("--arm", default="hybrid", choices=ARMS)
    run.add_argument("--ablation", action="append", default=[], choices=ABLATIONS)
    run.add_argument("--paraphrase", type=int, default=0)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--results", type=Path, default=None)
    demo = sub.add_parser("demo")
    demo.add_argument("--results", type=Path, default=Path("var/runs/demo.jsonl"))
    args = parser.parse_args(argv)
    if args.cmd == "run":
        orch = Orchestrator(args.arm, args.ablation, results=args.results)
        _print(orch.run(get(args.intent), args.paraphrase, args.seed))
        return 0
    orch = Orchestrator("hybrid", results=args.results)
    for intent_id in DEMO:
        _print(orch.run(get(intent_id)))
    print(f"enregistrements ajoutés à {args.results}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
