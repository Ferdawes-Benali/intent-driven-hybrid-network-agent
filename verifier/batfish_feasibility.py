"""Test de faisabilité de l'ADR-003 : Batfish lit-il nos configurations FRR ?

Usage : docker compose up -d batfish
        python -m verifier.batfish_feasibility --configs lab/configs/base

Affiche l'état d'analyse de chaque fichier et les routes OSPF calculées par
Batfish, à comparer avec le modèle statique (``--compare``).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from verifier.batfish_verifier import BatfishVerifier
from verifier.frr_parser import load_directory
from verifier.model import NetworkModel


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configs", type=Path, default=Path("lab/configs/base"))
    parser.add_argument(
        "--compare", action="store_true", help="compare les routes à celles du modèle statique"
    )
    args = parser.parse_args()

    cfgs = load_directory(args.configs)
    texts = {p.stem: p.read_text(encoding="utf-8") for p in sorted(args.configs.glob("*.conf"))}
    bf = BatfishVerifier()
    snap = bf._init_snapshot("feasibility", cfgs, texts)
    problems = bf.parse_problems(snap)
    print("Analyse :", "toutes les configurations sont lues" if not problems else problems)
    issues = bf.session().q.initIssues().answer(snapshot=snap).frame()
    print(f"Problèmes d'initialisation : {len(issues)}")
    if len(issues):
        print(issues.head(20).to_string())
    routes = bf.session().q.routes(protocols="ospf").answer(snapshot=snap).frame()
    print(f"Routes OSPF calculées par Batfish : {len(routes)}")
    if args.compare:
        model = NetworkModel(cfgs)
        static = sum(1 for r in cfgs for route in model.rib(r) if route.kind == "ospf")
        print(f"Routes OSPF du modèle statique : {static}")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
