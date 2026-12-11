"""Ligne de commande de l'orchestrateur.

python -m agent demo                         trois intentions, trois bras
python -m agent run --intent I013 --arm hybrid --ablations no_verify --seed 1
"""

from __future__ import annotations

import argparse
from pathlib import Path

from agent.catalogue_io import load_intents
from agent.orchestrator import ABLATIONS, ARMS, Orchestrator
from agent.runlog import RunLog
from agent.settings import load_settings


def _print(records) -> None:
    print(f"{'exécution':<42} {'résultat':<12} {'vérif.':<7} {'mode':<6} {'checkers':<9} {'ms':>6}")
    for r in records:
        print(
            f"{r.run_id:<42} {r.outcome:<12} {r.verification.get('status', '-'):<7} "
            f"{r.risk.get('mode', '-'):<6} {str(r.checker_passed):<9} {r.total_ms:>6}"
        )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agent")
    sub = parser.add_subparsers(dest="cmd", required=True)
    demo = sub.add_parser("demo", help="intentions de démonstration sur les trois bras")
    demo.add_argument("--results", type=Path)
    demo.add_argument("--seed", type=int, default=1)
    run = sub.add_parser("run", help="une exécution")
    run.add_argument("--intent", required=True)
    run.add_argument("--arm", choices=ARMS, default="hybrid")
    run.add_argument("--ablations", nargs="*", choices=ABLATIONS, default=[])
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--paraphrase", type=int, default=0)
    run.add_argument("--results", type=Path)
    args = parser.parse_args(argv)

    settings = load_settings()
    if args.results:
        settings.results = args.results
    if not settings.catalogue_dir.exists():
        print(f"catalogue introuvable : {settings.catalogue_dir}")
        return 2
    intents = load_intents(settings.catalogue_dir)
    orch = Orchestrator(settings, runlog=RunLog(settings.results))
    print(
        f"réseau de base : {settings.base_dir} | vérificateur : {settings.verifier} | journal : {settings.results}"
    )

    records = []
    if args.cmd == "demo":
        for intent_id in settings.demo_intents:
            if intent_id not in intents:
                print(f"intention absente du catalogue : {intent_id}")
                continue
            for arm in ARMS:
                records.append(orch.run(intents[intent_id], arm, seed=args.seed))
    else:
        records.append(orch.run(intents[args.intent], args.arm, args.ablations, args.seed, args.paraphrase))
    _print(records)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
